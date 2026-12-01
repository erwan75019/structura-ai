# STRUCTURA AI

STRUCTURA AI is an open-source foundation for intelligent building digital twins. Its Python
engines validate IFC-SPF files, extract BIM metadata and spatial relationships, tessellate building
geometry, analyze triangular-mesh quality, calculate model statistics, and export deterministic
JSON reports and binary glTF artifacts. A responsive engineering viewer connects those artifacts
to IFC identity and mesh-quality evidence in an interactive 3D workspace.

The current scope includes a licensed, reproducible construction-image dataset pipeline and
scientifically evaluated patch-level crack-classification baselines.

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
- Axis-aligned bounds, dimensions, vertex centroids, triangle areas, surface areas, and face normals
- Degenerate and duplicate face, boundary edge, non-manifold edge/vertex, and winding diagnostics
- Edge-connected components, watertightness, and translation-stable signed-volume calculations
- Conservative physical-volume reporting: invalid, open, or disconnected element meshes are marked
  unreliable instead of being silently repaired
- Configurable absolute and scale-relative numerical tolerances
- Per-element mesh quality linked to IFC metadata, plus model-wide quality statistics
- Deterministic GLB export with flat normals, PBR surface colors, storey hierarchy, and a stable
  IFC `GlobalId`-to-node mapping
- Precision-conscious IFC Z-up to glTF Y-up conversion with recorded world-origin metadata
- UTF-8 JSON output through both a Python API and a command-line interface
- Explicit domain errors for loading, validation, extraction, and export failures
- PostgreSQL persistence for projects, immutable IFC revisions, source lineage, normalized
  element/storey metadata, and versioned analysis history
- Durable analysis lifecycle states and content-addressed result-artifact lineage
- Alembic migrations, revision-scoped integrity constraints, and concurrency-safe revision numbers
- Versioned FastAPI REST service for projects, bounded IFC uploads, model revisions, geometry,
  mesh-quality reports, GLB generation, and durable analysis history
- Strict OpenAPI contracts, request identifiers, structured errors, and streaming upload limits
- Next.js, strict TypeScript, React Three Fiber, and Three.js interactive BIM viewer
- Orbit/pan/zoom, IFC selection, storey isolation, transparency, section planes, and exploded view
- Surface, reliable-volume, and mesh-anomaly visualization linked by IFC `GlobalId`
- Responsive evidence inspector, dark/light themes, and explicit loading, partial, and error states
- Versioned construction-image source catalogs with pinned licenses, URLs, sizes, and SHA-256 hashes
- Safe ZIP/RAR ingestion, image/mask validation, EXIF-aware dimensions, and deterministic JSONL
  manifests
- Content-grouped train/validation/test splits that keep exact duplicates and future derivatives of
  each source image in a single partition
- Deterministic 256 × 256 crack-patch manifests with parent-group inheritance and tri-state labels
- A twelve-feature classical NumPy/logistic baseline and a compact 23,649-parameter PyTorch CNN
- Validation-only threshold and checkpoint selection, sealed test evaluation, confusion matrices,
  PR-AUC, learning curves, error records, and parent-group bootstrap comparison
- CPU/CUDA/MPS device selection, deterministic reference training, secure weight-only checkpoint
  loading, artifact hashes, and measured inference latency

## Requirements

- Python 3.11 or newer
- macOS Apple Silicon, Linux, or another platform supported by the pinned IfcOpenShell release
- PostgreSQL 17 for persistence and persistence integration tests
- Node.js 20.9 or newer and npm 10 or newer for the web viewer
- `bsdtar` from libarchive when preparing the pinned Mendeley RAR dataset
- PyTorch 2.6 or newer from the optional `ml` extra when training vision models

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

Install the optional PyTorch baseline stack with:

```bash
python -m pip install -e ".[dev,ml]"
```

## REST API

Start PostgreSQL, apply migrations, and launch the development service:

```bash
docker compose up -d postgres
export STRUCTURA_DATABASE_URL='postgresql+psycopg://structura:structura_dev_only@127.0.0.1:5432/structura'
export STRUCTURA_STORAGE_ROOT='artifacts'
alembic upgrade head
uvicorn structura.api:app --host 127.0.0.1 --port 8000
```

Create a project and upload an uncompressed IFC-SPF revision:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/projects \
  -H 'Content-Type: application/json' \
  -d '{"name":"Office renovation"}'

curl -sS -X POST http://127.0.0.1:8000/api/v1/projects/PROJECT_UUID/revisions \
  -F 'file=@path/to/model.ifc;type=application/ifc'
```

Generate analyses from the returned revision UUID:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/revisions/REVISION_UUID/geometry
curl -sS -X POST http://127.0.0.1:8000/api/v1/revisions/REVISION_UUID/mesh-quality
curl -sS -X POST http://127.0.0.1:8000/api/v1/revisions/REVISION_UUID/glb \
  --output build/model.glb
```

Interactive OpenAPI documentation is available at `/docs`; the machine-readable contract is at
`/openapi.json`. The default decoded IFC limit is 100 MiB and can be changed with
`STRUCTURA_MAX_UPLOAD_BYTES`. Artifacts are stored below `STRUCTURA_STORAGE_ROOT` using portable,
content-addressed keys. The service has no authentication in this phase and must not be exposed to
an untrusted network. The complete endpoint, error, upload, and lifecycle contract is documented in
[`docs/api.md`](docs/api.md).

## Interactive BIM viewer

Install and start the frontend from a second terminal:

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

Open `http://127.0.0.1:3000`. With no query parameter, the viewer opens a reproducible GLB and mesh
report generated from the pinned buildingSMART `Building-Architecture.ifc` reference. To inspect a
persisted API revision, paste its UUID into the header or open:

```text
http://127.0.0.1:3000/?revision=REVISION_UUID
```

`STRUCTURA_API_URL` defaults to `http://127.0.0.1:8000/api/v1`. The Next.js server exposes only
three revision-scoped adapters for metadata, GLB, and mesh quality; it does not enable wildcard
CORS or act as a general-purpose proxy. FastAPI and PostgreSQL must be running for revision UUIDs,
while the attributed reference model works offline.

Viewer controls support orbit, pan, zoom, keyboard-selectable IFC elements, storey visibility,
opacity, section planes, exploded geometry, and material/surface/volume/quality modes. Physical
volume is displayed only when the mesh engine marks it reliable. The design contract, content
states, and evidence are documented in
[`docs/viewer-design-contract.md`](docs/viewer-design-contract.md) and
[`docs/evidence/viewer-evidence.json`](docs/evidence/viewer-evidence.json).

## Construction-image dataset

The first pinned source is Mendeley Data's CC BY 4.0 Concrete Crack Segmentation Dataset v1: 458
high-resolution RGB photographs with paired binary masks. Its source archive, license, DOI, byte
size, SHA-256, layout, decoding contract, verified counts, and known leakage limitations are
documented in
[`docs/datasets/concrete-crack-segmentation-v1.md`](docs/datasets/concrete-crack-segmentation-v1.md).
Large source bytes remain under the Git-ignored `datasets/` directory.

Prepare the official snapshot and generate deterministic manifests:

```bash
structura dataset prepare \
  config/datasets/concrete-crack-segmentation-v1.json \
  --workspace datasets/concrete-crack-segmentation-v1
```

The default 70/15/15 split uses a stable seed and exact image hashes as indivisible group IDs. Any
future patches or augmentations must inherit the parent group rather than being split independently.
This prevents exact-file and source-image derivative leakage. The publisher does not expose building
or capture-session IDs, so the split cannot claim building-level independence.

Train and evaluate the reproducible crack-classification baselines:

```bash
structura vision classifier train \
  datasets/prepared/concrete-crack-segmentation-v1 \
  --output datasets/runs/crack-baseline \
  --epochs 12 \
  --batch-size 64 \
  --device cpu
```

The task classifies deterministic patch images because every source photograph contains annotated
crack pixels. On the pinned 8,916-patch test population, the handcrafted baseline reached F1 0.7517
and PR-AUC 0.8121; the CNN reached F1 0.8644 and PR-AUC 0.8934. The complete label contract,
learning curve, confusion matrices, group-bootstrap comparison, performance measurements, artifact
hashes, and limitations are documented in
[`docs/models/crack-classifier-baseline-v1.md`](docs/models/crack-classifier-baseline-v1.md).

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

Analyze world-coordinate IFC meshes and print a quality report:

```bash
structura mesh analyze path/to/model.ifc
```

Export the report and configure its metre-based numerical tolerances:

```bash
structura mesh analyze path/to/model.ifc \
  --absolute-tolerance 1e-9 \
  --relative-tolerance 1e-9 \
  --output build/mesh-quality.json
```

Export renderable IFC geometry to binary glTF:

```bash
structura glb export path/to/model.ifc --output build/model.glb
```

Prepare a locally downloaded licensed dataset archive without another network request:

```bash
structura dataset prepare config/datasets/concrete-crack-segmentation-v1.json \
  --workspace datasets/concrete-crack-segmentation-v1 \
  --archive path/to/concreteCrackSegmentationDataset.rar
```

Run the classifier with automatic CUDA/MPS/CPU device selection:

```bash
structura vision classifier train datasets/prepared/concrete-crack-segmentation-v1 \
  --output datasets/runs/crack-baseline \
  --device auto
```

The GLB contains one node per exported IFC element, building-storey grouping nodes, flat face
normals, IfcOpenShell surface colors, and namespaced `extras.structura` metadata. The command
requires a `.glb` destination and writes progress only to standard error.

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

Mesh quality API:

```python
from structura.geometry import MeshAnalysisEngine, MeshTolerance

engine = MeshAnalysisEngine(tolerance=MeshTolerance(absolute_m=1e-9, relative=1e-9))
report = engine.analyze("path/to/model.ifc")
engine.export_json(report, "build/mesh-quality.json")
```

For direct NumPy array analysis, use `MeshAnalyzer().analyze(vertices, faces)`. This API expects
metre coordinates and integer triangle indices and never mutates or repairs the supplied mesh.

GLB API:

```python
from structura.geometry import GLBExportEngine

report = GLBExportEngine().export("path/to/model.ifc", "build/model.glb")
node_index = report.node_by_global_id["2O2Fr$t4X7Zf8NOew3FLOH"]
```

The report records artifact size, export counts, the IFC world origin, and the deterministic node
mapping. The GLB repeats that mapping under top-level `extras.structura.ifcGuidToNode` so a viewer
can join selection events back to IFC metadata without a sidecar file.

Dataset API:

```python
from structura.vision import DatasetPipeline, SplitPolicy

pipeline = DatasetPipeline(split_policy=SplitPolicy(seed=20261130))
report = pipeline.prepare(
    "config/datasets/concrete-crack-segmentation-v1.json",
    "datasets/concrete-crack-segmentation-v1",
)
```

The immutable report contains verified source evidence, sample and group counts, split counts, mask
statistics, and hashes for the complete and per-split manifests. Reports and manifests contain only
relative source paths; source image bytes are never embedded in JSON.

Classifier API:

```python
from structura.vision.classifier import CrackClassificationEngine
from structura.vision.cnn import TrainingConfig

run = CrackClassificationEngine().run(
    "datasets/prepared/concrete-crack-segmentation-v1",
    "datasets/runs/crack-baseline",
    training_config=TrainingConfig(device="cpu", seed=20261130),
)
```

The generated report binds the source and patch manifests, preprocessing contract, model artifacts,
hyperparameters, environment, validation history, sealed test metrics, errors, and performance by
SHA-256. Large derived manifests and weights are intentionally not committed.

Persistence API:

```python
from structura.persistence import (
    AnalysisRunInput,
    AnalysisType,
    DatabaseSettings,
    PersistenceStore,
    ProjectInput,
)

settings = DatabaseSettings.from_environment()
with PersistenceStore(settings) as store:
    project = store.create_project(ProjectInput(name="Office renovation"))
    # revision = store.add_revision(project.id, revision_input)
    # run = store.create_analysis_run(
    #     revision.id,
    #     AnalysisRunInput(AnalysisType.MESH, "0.1.0", "1"),
    # )
```

`RevisionInput.from_analysis()` maps an existing immutable `BIMAnalysis` to revision-scoped
element metadata while preserving IFC `GlobalId`, STEP ID, type, name, and storey association.
The caller supplies a SHA-256 digest, byte size, and deployment-independent storage key; source
IFC and generated artifacts are intentionally stored outside PostgreSQL.
Repeated ingestion of an identical project-scoped source hash returns the existing revision;
conflicting metadata for that hash is rejected. List operations use bounded cursor pages, while
full revision reads intentionally load and verify all of that revision's element rows.

Analysis records progress through `pending`, `running`, and a terminal `succeeded`, `failed`, or
`cancelled` state. Successful runs may attach external artifact keys, SHA-256 hashes, media types,
and byte sizes without storing large binaries in PostgreSQL.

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
├── api/
    ├── app.py          # application factory, lifespan, and error boundary
    ├── config.py       # upload and artifact-storage configuration
    ├── dependencies.py # typed FastAPI dependencies
    ├── middleware.py   # request IDs and raw request-size enforcement
    ├── routes.py       # versioned REST endpoints and OpenAPI contracts
    ├── schemas.py      # strict Pydantic request/response models
    ├── services.py     # persistence and analysis orchestration
    └── storage.py      # bounded staging and content-addressed artifacts
├── bim/
    ├── engine.py       # analysis orchestration and statistics
    ├── exceptions.py   # stable domain error hierarchy
    ├── exporter.py     # JSON serialization and persistence
    ├── extractor.py    # IFC entity and storey extraction
    ├── loader.py       # file loading and validation
    └── models.py       # immutable result models
├── geometry/
    ├── engine.py          # extraction orchestration, units, and statistics
    ├── exceptions.py      # geometry and mesh domain errors
    ├── exporter.py        # extracted-geometry JSON serialization
    ├── extractor.py       # IfcOpenShell tessellation and transformations
    ├── glb_builder.py     # aligned glTF buffers, nodes, materials, and metadata
    ├── glb_engine.py      # IFC-to-GLB orchestration
    ├── glb_exporter.py    # validation and atomic binary persistence
    ├── glb_models.py      # immutable GLB artifact reports
    ├── mesh_analyzer.py   # vectorized metrics and topology algorithms
    ├── mesh_engine.py     # IFC mesh-report orchestration and aggregation
    ├── mesh_exporter.py   # mesh quality JSON serialization
    ├── mesh_models.py     # immutable quality reports and tolerance policy
    └── models.py          # extracted meshes, issues, and statistics
├── persistence/
    ├── config.py          # validated environment configuration and engine factory
    ├── errors.py          # persistence boundary errors
    ├── models.py          # SQLAlchemy relational mappings
    ├── schemas.py         # validated inputs and immutable snapshots
    └── store.py           # transaction and concurrency boundaries
└── vision/
    ├── classification.py  # NumPy features, logistic baseline, and binary metrics
    ├── classifier.py      # two-model training and sealed evaluation orchestration
    ├── cnn.py             # deterministic compact PyTorch model and safe checkpoints
    ├── exceptions.py      # dataset and classification failure hierarchy
    ├── models.py          # immutable catalog, sample, and report contracts
    ├── patches.py         # grouped patch derivation and deterministic image loading
    ├── pipeline.py        # pairing, decoding, hashing, manifests, and reports
    ├── security.py        # bounded download and safe ZIP/RAR extraction
    └── split.py           # deterministic content-group partitioning
config/datasets/          # versioned licensed-source catalogs
docs/datasets/            # provenance, verified reports, and limitations
migrations/               # immutable Alembic schema revisions
frontend/
├── public/models/         # reproducible buildingSMART-derived GLB and mesh evidence
├── src/app/               # Next.js shell and bounded API adapters
├── src/features/viewer/   # state, scene index, controls, navigator, and inspector
└── tests/e2e/             # real Chromium/WebGL desktop and mobile acceptance tests
tests/
├── conftest.py         # schema-valid IFC generation with IfcOpenShell
├── fixtures/external/  # attributed buildingSMART reference model
├── test_cli.py
├── test_engine.py
├── test_geometry_engine.py
├── test_glb_export.py
├── test_mesh_analyzer.py
├── test_mesh_engine.py
├── test_persistence_integration.py
├── test_persistence_schemas.py
├── test_dataset_pipeline.py
└── test_dataset_security.py
```

## Development

Run all quality gates locally:

```bash
ruff check .
ruff format --check .
pytest
cd frontend
npm ci
npm run lint
npm run typecheck
npm run test:coverage
npm run build
npx playwright install chromium
npm run test:e2e
```

Pytest enforces a minimum Python project coverage of 95%. Vitest enforces 95% statements, lines,
and functions plus 85% branches for its measured frontend modules; the WebGL scene is covered by
Chromium acceptance tests. GitHub Actions runs Ruff, Pytest, frontend quality/build, Playwright,
and Khronos GLB validation on pushes and pull requests. Persistence and REST API acceptance use
PostgreSQL rather than SQLite.

Start a disposable test database and run every gate with:

```bash
docker compose --profile test up -d postgres-test
export STRUCTURA_TEST_DATABASE_URL='postgresql+psycopg://structura:structura_test_only@127.0.0.1:55432/structura_test'
ruff check .
ruff format --check .
pytest
docker compose --profile test down
```

The test harness will only migrate a database whose name ends in `_test`. Production connection
URLs are supplied exclusively through `STRUCTURA_DATABASE_URL`. Migration commands, relational
constraints, deletion behavior, and operational assumptions are documented in
[`docs/architecture/persistence.md`](docs/architecture/persistence.md).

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

Run the end-to-end mesh benchmark against the same pinned input:

```bash
python scripts/benchmark_mesh.py \
  tests/fixtures/external/Building-Architecture.ifc \
  --warmup 2 \
  --iterations 10
```

It includes IFC loading, validation, tessellation, SI normalization, all per-element mesh metrics,
topology analysis, and global aggregation. It reports cold latency, warm minimum/median/p95/maximum
latency, and triangle throughput. The input, warm-up count, and measured iteration count make runs
reproducible; operating-system load and CPU power management can still affect timings.
The same command also analyzes 1,000 disconnected synthetic triangles by default to track topology
scaling; use `--fragment-count` to select another deterministic component count.

Run the end-to-end GLB benchmark against the pinned reference model:

```bash
python scripts/benchmark_glb.py \
  tests/fixtures/external/Building-Architecture.ifc \
  --warmup 2 \
  --iterations 10
```

This includes IFC validation, tessellation, coordinate conversion, flat-normal generation,
material partitioning, glTF validation, an in-memory parser round-trip, and atomic disk output.
It reports artifact size, cold and warm latency, and triangle throughput.

After migrating a non-production PostgreSQL database, benchmark committed revision ingestion and
complete metadata reads with:

```bash
export STRUCTURA_DATABASE_URL='postgresql+psycopg://.../structura_benchmark'
python scripts/benchmark_persistence.py \
  --element-count 1000 \
  --warmup 2 \
  --iterations 10 \
  --allow-database structura_benchmark
```

The deterministic workload stores one `IfcBuildingStorey` and the requested number of normalized
elements per revision, verifies every read, reports min/median/p95/max latency and element
throughput, then deletes only its own benchmark project. It measures SQLAlchemy mapping,
transactions, PostgreSQL constraints, inserts, commits, and complete metadata loading; it does not
include IFC parsing or external artifact I/O.

## GLB coordinate, identity, and material contract

The source geometry is extracted in SI metres in the IFC world frame, which is right-handed and
Z-up. The exporter recentres all positions at the model's world-axis-aligned bounding-box centre
`o`, then applies the proper rotation `(x, y, z) → (x, z, -y)` for glTF's right-handed Y-up frame.
Its determinant is `+1`, so triangle winding is preserved. The exact origin and 3×3 rotation matrix
are stored on the root node in `extras.structura`; an IFC point can be reconstructed from a glTF
position `q` with `p = Rᵀq + o`. Recentering limits float32 precision loss for georeferenced models.
If float32 conversion would collapse a triangle or create a non-finite coordinate, export fails
explicitly rather than emitting invalid normals or silently repairing the mesh.

Element nodes are sorted by IFC `GlobalId`; each stores the STEP entity ID, concrete IFC class,
name, predefined type, and storey reference. Elements without a storey are explicitly marked
unassigned rather than attached to a fabricated floor. Surface-style diffuse color and
transparency are converted to non-metallic PBR materials. An incomplete style falls back to an
explicitly marked unstyled renderer material while preserving a `materialIssue` diagnostic on the
element node. Textures, procedural styles, and full IFC specular semantics are not converted yet.
The complete contract is documented in
[`docs/architecture/coordinate-and-identity-contract.md`](docs/architecture/coordinate-and-identity-contract.md).

## Mesh mathematics and reliability policy

For a triangle with vertices `a`, `b`, and `c`, area is
`0.5 * ||(b - a) × (c - a)||`; its unit normal is the normalized cross product. For maximum edge
length `L`, the local degeneracy threshold is
`max(absolute_m², relative × L²)`. Using a per-triangle scale prevents distant disconnected
fragments from changing each other's classification.

Signed volume is evaluated with oriented tetrahedra:
`Σ dot(a - r, (b - r) × (c - r)) / 6`. The reference `r` is each connected component's vertex
centroid, which makes the calculation stable for meshes translated far from the world origin.
`vertex_centroid_m` is only the arithmetic mean of vertices; it is not a surface centroid or a
volume centroid. Surface and volume centroids are not calculated in this phase.

For component maximum extent `L`, signed volume is physically reportable only when its magnitude
is greater than `max(absolute_m³, relative × L³)`. Exactly zero and numerically negligible closed
shells therefore retain a diagnostic signed volume but have `volume_m3 = null`. Component reports
expose the applied threshold, an explicit reliability flag, and deterministic rejection reasons.

`signed_volume_m3` is always a diagnostic value. `volume_m3` is reported only for a single,
watertight, consistently wound component without degenerate faces, duplicate faces, or
non-manifold vertices/edges. Each disconnected component retains its own volume result, and
`component_volume_sum_m3` is supplied when every component is individually valid, but the aggregate
element volume remains unreliable because shell nesting is not classified.

Current development state, blockers, verified results, and exact next actions are tracked in
[`DEVELOPMENT_STATUS.md`](DEVELOPMENT_STATUS.md).

## Validation boundaries

Validation checks IFC syntax, schema attributes and inverse relationships through IfcOpenShell,
then requires exactly one `IfcProject`. Geometry extraction validates finite coordinates and face
indices. Mesh analysis detects index-based topology defects but does not weld coincident vertices,
repair geometry, or test triangle self-intersections. It also does not classify nested shells,
prove outward orientation, or calculate Boolean solid volume. Consequently, a topologically valid
result is not a substitute for a full solid-validity kernel. Building-code compliance, material
assignments, and semantic quantity validation remain outside the current scope. Tessellation is
currently single-process and returns complete in-memory arrays and JSON, so very large federated
models may require a future streaming pipeline.
Only uncompressed `.ifc` STEP files are accepted; IFCZIP, IFCXML, and IFCSQLITE are outside the
current scope. No computer-vision or AI model is trained yet. Dataset grouping cannot enforce
building- or session-disjoint evaluation because those identifiers are absent from the published
source, and perceptual near-duplicate detection is not implemented. GLB export is in-memory and uses
triangle-corner expansion for deterministic flat normals, so artifacts are larger than optimized
or compressed meshes. Draco/meshopt compression, texture export, instancing, levels of detail, and
geodetic CRS transformation are not implemented. Models whose global span is too large for their
smallest triangle at float32 precision are rejected and require future spatial tiling.
The viewer currently loads a complete GLB in browser memory and does not implement cut-surface
caps, texture rendering, face-level anomaly mapping, large-model streaming, occlusion culling,
levels of detail, or collaborative annotations. Its measurements are engineering diagnostics, not
certified structural-safety or regulatory-compliance results.
