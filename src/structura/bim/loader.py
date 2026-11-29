"""IFC file loading and validation."""

from pathlib import Path

import ifcopenshell
from ifcopenshell.validate import json_logger, validate

from structura.bim.exceptions import (
    IFCFileNotFoundError,
    IFCFileTypeError,
    IFCLoadError,
    IFCValidationError,
)


class IFCLoader:
    """Load IFC-SPF files and enforce baseline model validity."""

    def load(self, input_path: str | Path) -> tuple[Path, ifcopenshell.file]:
        """Load and validate an IFC file, returning its normalized path and model."""
        path = Path(input_path).expanduser()
        self._validate_path(path)

        try:
            model = ifcopenshell.open(path)
        except (OSError, RuntimeError, ValueError, ifcopenshell.Error) as error:
            raise IFCLoadError(path, str(error)) from error

        self._validate_model(path, model)
        return path, model

    @staticmethod
    def _validate_path(path: Path) -> None:
        """Validate that the input is a readable IFC-SPF file path."""
        if not path.is_file():
            raise IFCFileNotFoundError(path)
        if path.suffix.lower() != ".ifc":
            raise IFCFileTypeError(path)

    @staticmethod
    def _validate_model(path: Path, model: ifcopenshell.file) -> None:
        """Run IfcOpenShell schema checks and phase-one semantic checks."""
        logger = json_logger()
        try:
            validate(model, logger, express_rules=False)
        except (RuntimeError, ValueError, ifcopenshell.Error) as error:
            raise IFCValidationError(path, (f"Validator error: {error}",)) from error

        issues = tuple(statement["message"] for statement in logger.statements)
        projects = model.by_type("IfcProject")
        if len(projects) != 1:
            issues += (f"Expected exactly one IfcProject, found {len(projects)}",)
        if issues:
            raise IFCValidationError(path, issues)
