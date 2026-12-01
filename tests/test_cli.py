"""Tests for the STRUCTURA AI command-line interface."""

import hashlib
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
from pytest import CaptureFixture, MonkeyPatch

from structura.cli import main
from structura.vision.exceptions import ClassificationError


def test_cli_prints_analysis_to_stdout(
    sample_ifc_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """Without an output option, the CLI emits machine-readable JSON."""
    exit_code = main(["analyze", str(sample_ifc_path)])

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == 0
    assert captured.err == ""
    assert payload["statistics"]["building_components"] == 6


def test_cli_writes_analysis_file(
    sample_ifc_path: Path,
    tmp_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """The CLI exports a report when an output path is supplied."""
    output_path = tmp_path / "analysis.json"

    exit_code = main(["analyze", str(sample_ifc_path), "--output", str(output_path)])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.out == ""
    assert "Analysis written" in captured.err
    assert json.loads(output_path.read_text(encoding="utf-8"))["schema"] == "IFC4"


def test_cli_reports_domain_errors(tmp_path: Path, capsys: CaptureFixture[str]) -> None:
    """Expected BIM errors return a non-zero exit status without a traceback."""
    exit_code = main(["analyze", str(tmp_path / "missing.ifc")])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "Error:" in captured.err


def test_geometry_cli_prints_world_geometry(
    geometry_ifc_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """The geometry command emits world-coordinate JSON by default."""
    exit_code = main(["geometry", str(geometry_ifc_path)])

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == 0
    assert captured.err == ""
    assert payload["coordinate_space"] == "world"
    assert payload["statistics"]["extracted_elements"] == 6


def test_geometry_cli_exports_local_geometry(
    geometry_ifc_path: Path,
    tmp_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """The geometry command supports local coordinates and JSON files."""
    output_path = tmp_path / "geometry.json"

    exit_code = main(
        [
            "geometry",
            str(geometry_ifc_path),
            "--coordinate-space",
            "local",
            "--output",
            str(output_path),
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert captured.out == ""
    assert "Geometry written" in captured.err
    assert payload["coordinate_space"] == "local"


def test_mesh_analyze_cli_prints_quality_report(
    geometry_ifc_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """The nested mesh command emits an SI quality report by default."""
    exit_code = main(["mesh", "analyze", str(geometry_ifc_path)])

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == 0
    assert captured.err == ""
    assert payload["statistics"]["analyzed_elements"] == 6
    assert payload["units"]["volume"] == "cubic_metre"


def test_mesh_analyze_cli_exports_with_tolerance(
    geometry_ifc_path: Path,
    tmp_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """CLI tolerance options are recorded in the exported report."""
    output_path = tmp_path / "mesh-quality.json"

    exit_code = main(
        [
            "mesh",
            "analyze",
            str(geometry_ifc_path),
            "--absolute-tolerance",
            "1e-8",
            "--relative-tolerance",
            "1e-7",
            "--output",
            str(output_path),
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert captured.out == ""
    assert "Mesh analysis written" in captured.err
    assert payload["tolerance"] == {"absolute_m": 1e-8, "relative": 1e-7}


def test_glb_export_cli_writes_binary_artifact(
    geometry_ifc_path: Path,
    tmp_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """The GLB command writes an artifact without polluting standard output."""
    output_path = tmp_path / "model.glb"

    exit_code = main(["glb", "export", str(geometry_ifc_path), "--output", str(output_path)])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.out == ""
    assert "GLB written" in captured.err
    assert output_path.read_bytes()[:4] == b"glTF"


def test_dataset_prepare_cli_writes_reproducible_report(
    tmp_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    """The dataset command prepares a verified local archive without network access."""
    source = tmp_path / "source"
    (source / "images").mkdir(parents=True)
    (source / "masks").mkdir()
    Image.new("L", (3, 2), 80).save(source / "images" / "sample.png")
    Image.new("L", (3, 2), 255).save(source / "masks" / "sample.png")
    archive_path = tmp_path / "dataset.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.write(source / "images" / "sample.png", "images/sample.png")
        archive.write(source / "masks" / "sample.png", "masks/sample.png")
    payload = archive_path.read_bytes()
    catalog = {
        "schema_version": 1,
        "dataset_id": "cli-fixture",
        "snapshot": "v1",
        "title": "CLI fixture",
        "version": 1,
        "doi": "10.0000/cli.v1",
        "landing_page": "https://example.test/cli",
        "license": {
            "name": "CC BY 4.0",
            "url": "https://creativecommons.org/licenses/by/4.0/",
        },
        "creators": ["STRUCTURA AI tests"],
        "archive": {
            "filename": "dataset.zip",
            "url": "https://example.test/dataset.zip",
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size_bytes": len(payload),
            "media_type": "application/zip",
            "format": "zip",
        },
        "layout": {
            "image_patterns": ["images/*.png"],
            "mask_patterns": ["masks/*.png"],
            "pairing": "stem",
        },
        "expected_sample_count": 1,
    }
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    workspace = tmp_path / "workspace"

    exit_code = main(
        [
            "dataset",
            "prepare",
            str(catalog_path),
            "--workspace",
            str(workspace),
            "--archive",
            str(archive_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.out == ""
    assert "Dataset report written" in captured.err
    assert (
        json.loads((workspace / "dataset-report.json").read_text())["statistics"]["sample_count"]
        == 1
    )


def test_classifier_cli_passes_typed_reproducible_configuration(
    tmp_path: Path,
    capsys: CaptureFixture[str],
    monkeypatch: MonkeyPatch,
) -> None:
    """The nested vision command forwards explicit patch and training contracts."""
    captured_call: dict[str, object] = {}

    def fake_run(
        _self: object,
        workspace: Path,
        output: Path,
        *,
        patch_config: object,
        training_config: object,
    ) -> SimpleNamespace:
        captured_call.update(
            workspace=workspace,
            output=output,
            patch_config=patch_config,
            training_config=training_config,
        )
        return SimpleNamespace(report_path=output / "classifier-report.json")

    monkeypatch.setattr("structura.vision.classifier.CrackClassificationEngine.run", fake_run)
    exit_code = main(
        [
            "vision",
            "classifier",
            "train",
            str(tmp_path / "dataset"),
            "--output",
            str(tmp_path / "run"),
            "--patch-size",
            "32",
            "--input-size",
            "16",
            "--min-foreground-pixels",
            "8",
            "--training-samples-per-class",
            "2",
            "--epochs",
            "3",
            "--batch-size",
            "4",
            "--device",
            "cpu",
            "--seed",
            "17",
        ]
    )

    captured = capsys.readouterr()
    patch_config = captured_call["patch_config"]
    training_config = captured_call["training_config"]
    assert exit_code == 0
    assert captured.out == ""
    assert "Classifier report written" in captured.err
    assert patch_config.patch_size == 32
    assert patch_config.seed == 17
    assert training_config.epochs == 3
    assert training_config.device == "cpu"


def test_classifier_cli_reports_domain_failure_without_traceback(
    tmp_path: Path,
    capsys: CaptureFixture[str],
    monkeypatch: MonkeyPatch,
) -> None:
    """Expected training failures use the shared CLI error boundary."""

    def fail(*_args: object, **_kwargs: object) -> None:
        raise ClassificationError("invalid patch population")

    monkeypatch.setattr("structura.vision.classifier.CrackClassificationEngine.run", fail)
    exit_code = main(
        [
            "vision",
            "classifier",
            "train",
            str(tmp_path / "dataset"),
            "--output",
            str(tmp_path / "run"),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert captured.err == "Error: invalid patch population\n"
