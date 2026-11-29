"""Tests for the STRUCTURA AI command-line interface."""

import json
from pathlib import Path

from pytest import CaptureFixture

from structura.cli import main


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
