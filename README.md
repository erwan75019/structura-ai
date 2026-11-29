# STRUCTURA AI

STRUCTURA AI is an open-source foundation for intelligent building digital twins. Its Python
engines validate IFC-SPF files, extract BIM metadata and spatial relationships, tessellate building
geometry, calculate model statistics, and export deterministic JSON reports.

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
- Triangulated 3D geometry extraction for walls, doors, windows, beams, columns, and slabs
- NumPy-backed local or world vertices, triangle indices, and local-to-world matrices
- Automatic normalization of project length units to metres
- Per-element handling of missing geometry and tessellation failures
- Geometry statistics by IFC class, plus total vertex and triangle counts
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

Extract world-coordinate triangular geometry:

```bash
structura geometry path/to/model.ifc --output build/geometry.json
```

Preserve local vertices and export their local-to-world matrices:

```bash
structura geometry path/to/model.ifc \
  --coordinate-space local \
  --output build/geometry-local.json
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

Geometry API:

```python
from structura.geometry import CoordinateSpace, GeometryEngine

engine = GeometryEngine()
geometry = engine.extract("path/to/model.ifc", coordinate_space=CoordinateSpace.WORLD)
engine.export_json(geometry, "build/geometry.json")
```

Each `GeometryMesh` keeps its STEP ID, IFC `GlobalId`, name, concrete IFC class, predefined type,
containing storey, vertices, triangular faces, and local-to-world matrix. All exported coordinates
are in metres; the source unit name and conversion factor are recorded at analysis level.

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
├── bim/
    ├── engine.py       # analysis orchestration and statistics
    ├── exceptions.py   # stable domain error hierarchy
    ├── exporter.py     # JSON serialization and persistence
    ├── extractor.py    # IFC entity and storey extraction
    ├── loader.py       # file loading and validation
    └── models.py       # immutable result models
└── geometry/
    ├── engine.py       # extraction orchestration, units, and statistics
    ├── exceptions.py   # geometry-specific domain errors
    ├── exporter.py     # NumPy-aware JSON serialization
    ├── extractor.py    # IfcOpenShell tessellation and transformations
    └── models.py       # meshes, issues, and statistics
tests/
├── conftest.py         # schema-valid IFC generation with IfcOpenShell
├── fixtures/external/  # attributed buildingSMART reference model
├── test_cli.py
├── test_engine.py
└── test_geometry_engine.py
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

The geometry tests include generated metre and millimetre models with translated and rotated
placements. They also exercise the official buildingSMART `Building-Architecture.ifc` reference
model. Its pinned source, licence, retrieval date, and checksum are documented in
[`tests/fixtures/external/README.md`](tests/fixtures/external/README.md).

Run the reproducible end-to-end geometry benchmark with:

```bash
python scripts/benchmark_geometry.py \
  tests/fixtures/external/Building-Architecture.ifc \
  --warmup 2 \
  --iterations 10
```

The benchmark reports cold latency, warm minimum/median/p95/maximum latency, extracted-element
throughput, and mesh sizes. It includes IFC loading, schema validation, tessellation, coordinate
transformation, metadata association, and statistics generation; JSON serialization is excluded.

## Validation boundaries

Validation checks IFC syntax, schema attributes and inverse relationships through IfcOpenShell,
then requires exactly one `IfcProject`. Geometry extraction validates finite coordinates and face
indices, but it does not certify manifoldness, watertightness, normals, building-code compliance,
quantities, or material assignments. Tessellation is currently single-process and returns complete
in-memory arrays and JSON, so very large federated models may require a future streaming pipeline.
Only uncompressed `.ifc` STEP files are accepted; IFCZIP, IFCXML, IFCSQLITE, GLB export, frontend
rendering, computer vision, and AI models are outside the current scope.
