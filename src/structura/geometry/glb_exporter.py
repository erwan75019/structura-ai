"""Validated and atomic GLB serialization."""

import os
import tempfile
import warnings
from pathlib import Path

from pygltflib import GLTF2
from pygltflib.validator import GLTFValidatorException, validate

from structura.geometry.exceptions import GLBExportError
from structura.geometry.glb_builder import GLBBuildResult


class GLBExporter:
    """Validate, serialize, and atomically persist a binary glTF document."""

    @staticmethod
    def validate_output_path(output_path: str | Path) -> Path:
        """Normalize and validate a `.glb` destination."""
        path = Path(output_path).expanduser()
        if path.suffix.lower() != ".glb":
            raise GLBExportError(path, "Expected a .glb output path")
        return path

    def export(self, build: GLBBuildResult, output_path: str | Path) -> tuple[Path, int]:
        """Write one GLB artifact and return its path and byte size."""
        path = self.validate_output_path(output_path)
        try:
            payload = self._serialize(build)
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=path.parent,
                    prefix=f".{path.name}.",
                    suffix=".tmp",
                    delete=False,
                ) as temporary:
                    temporary.write(payload)
                    temporary.flush()
                    os.fsync(temporary.fileno())
                    temporary_path = Path(temporary.name)
                temporary_path.replace(path)
            finally:
                if temporary_path is not None and temporary_path.exists():
                    temporary_path.unlink()
        except GLBExportError:
            raise
        except (GLTFValidatorException, OSError, TypeError, ValueError) as error:
            raise GLBExportError(path, str(error)) from error
        return path, len(payload)

    @staticmethod
    def _serialize(build: GLBBuildResult) -> bytes:
        """Run structural validation and a parser round-trip before persistence."""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            validate(build.document)
        payload = b"".join(build.document.save_to_bytes())
        round_trip = GLTF2.load_from_bytes(payload)
        if round_trip.asset.version != "2.0" or round_trip.binary_blob() is None:
            raise ValueError("Serialized GLB failed its in-memory round-trip validation")
        return payload
