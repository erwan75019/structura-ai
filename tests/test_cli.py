"""Tests for the STRUCTURA AI command-line interface."""

import hashlib
import json
import zipfile
from pathlib import Path

from PIL import Image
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
