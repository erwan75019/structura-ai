# STRUCTURA AI

STRUCTURA AI is an open-source foundation for intelligent building digital twins. This first
phase provides a typed Python BIM engine that validates IFC-SPF files, extracts core building
elements and spatial relationships, calculates model statistics, and exports deterministic JSON
reports.

The current scope is intentionally limited to BIM ingestion and analysis. It contains no frontend,
computer-vision pipeline, or deep-learning model.

## Features

- IFC loading through IfcOpenShell 0.9.0.post1
- IFC schema and baseline semantic validation
- Extraction of `IfcWall`, `IfcDoor`, `IfcWindow`, `IfcBeam`, `IfcColumn`, `IfcSlab`, and
  `IfcBuildingStorey` entities, including subtypes
- STEP entity IDs, IFC `GlobalId` values, names, IFC classes, and predefined types
- Resolution of each component's nearest containing building storey
- Counts by IFC class and building storey, including unassigned components
- UTF-8 JSON output through both a Python API and a command-line interface
- Explicit domain errors for loading, validation, extraction, and export failures

## Requirements

- Python 3.11 or newer
- macOS Apple Silicon, Linux, or another platform supported by the pinned IfcOpenShell release

## Installation

Create an isolated environment and install the package in editable mode:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

The `dev` extra installs Pytest, coverage support, and Ruff. Runtime installations can omit it:

```bash
python -m pip install .
```

## Command-line usage

Analyze a model and print JSON to standard output:

```bash
structura analyze path/to/model.ifc
```

Write the report to a JSON file:

```bash
structura analyze path/to/model.ifc --output build/analysis.json
```

Control JSON indentation when needed:

```bash
structura analyze path/to/model.ifc --output build/analysis.json --indent 4
```

The module entry point is also available without installing the console script:

```bash
python -m structura.cli analyze path/to/model.ifc
```

Expected BIM failures are written to standard error and return exit status `1`. Invalid CLI
arguments return the standard `argparse` exit status `2`.

## Python API

```python
from structura.bim import BIMEngine

engine = BIMEngine()
analysis = engine.analyze("path/to/model.ifc")
engine.export_json(analysis, "build/analysis.json")
```

`BIMAnalysis` is immutable and contains:

- the source filename and detected IFC schema;
- normalized supported elements;
- totals for elements, components, and storeys;
- component counts by IFC class and containing storey;
- the number of components without an assigned storey.

## Project structure

```text
src/structura/
├── cli.py
└── bim/
    ├── engine.py       # analysis orchestration and statistics
    ├── exceptions.py   # stable domain error hierarchy
    ├── exporter.py     # JSON serialization and persistence
    ├── extractor.py    # IFC entity and storey extraction
    ├── loader.py       # file loading and validation
    └── models.py       # immutable result models
tests/
├── conftest.py         # schema-valid IFC generation with IfcOpenShell
├── test_cli.py
└── test_engine.py
```

## Development

Run all quality gates locally:

```bash
ruff check .
ruff format --check .
pytest
```

Pytest enforces a minimum project coverage of 85%. GitHub Actions runs the same Ruff and Pytest
checks on pushes and pull requests.

## Validation boundaries

Phase-one validation checks IFC syntax, schema attributes and inverse relationships through
IfcOpenShell, then requires exactly one `IfcProject`. It does not currently validate geometric
solids, building-code compliance, quantities, material assignments, or domain-specific authoring
rules. Only uncompressed `.ifc` STEP files are accepted; IFCZIP, IFCXML, and IFCSQLITE containers
are outside the current scope.
