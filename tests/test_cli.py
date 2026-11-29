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
