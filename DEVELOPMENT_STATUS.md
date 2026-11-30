# STRUCTURA AI Development Status

Last updated: 2026-11-30

## Completed issues

- Issue #1 — Project initialization and BIM engine
- Issue #2 — IFC geometry extraction
- Issue #3 — 3D mesh processing; PR
  [#27](https://github.com/erwan75019/structura-ai/pull/27) squash-merged as `0a29c93`
- Issue #4 — GLB export engine; PR
  [#28](https://github.com/erwan75019/structura-ai/pull/28) squash-merged as `e32d293`
- Issue #7 — PostgreSQL database and analysis history; PR
  [#29](https://github.com/erwan75019/structura-ai/pull/29) squash-merged as `1a7fb58`
- Issue #5 — FastAPI backend; PR
  [#30](https://github.com/erwan75019/structura-ai/pull/30) squash-merged as `866aecd`

## Current issue

- Issue #6 — Interactive 3D BIM viewer
- Branch: `feature/interactive-bim-viewer`
- State: implementation and local verification complete; pull request pending

## Verification

- Remote CI at final PR #27 head `554d5e1`: Ruff passed, Pytest passed
- Local baseline before reliability corrections: 37 tests passed, 96.66% coverage
- Mesh benchmark baseline: 41.73 ms warm median for the pinned 185-triangle buildingSMART model
- Local reliability-correction verification: 42 tests passed, 96.71% coverage; Ruff check and
  Ruff format check passed
- Geometry benchmark: 40.74 ms warm median, 171.83 extracted elements/s for the pinned
  185-triangle buildingSMART model (10 measured iterations after 2 warm-ups)
- Mesh benchmark: 43.30 ms warm median, 4,272.55 triangles/s for the same model
- Fragmented-topology benchmark: 34.34 ms warm median, 29,124.30 triangles/s for 1,000
  disconnected triangles; the report correctly found 1,000 connected components
- Issue #4 local verification: 54 tests passed, 96.03% coverage; Ruff check and Ruff format
  check passed
- GLB benchmark: 53.77 ms warm median and 3,440.63 triangles/s for the pinned buildingSMART
  reference model (10 measured iterations after 2 warm-ups)
- GLB reference artifact: 25,568 bytes, 7 exported elements, 185 triangles, 555 encoded
  triangle-corner vertices, and 4 PBR materials
- Official Khronos glTF Validator 2.0.0-dev.3.10: 0 errors, 0 warnings, 0 infos, and 0 hints
  for the buildingSMART reference artifact
- Issue #4 remote CI at PR #28: Ruff, Pytest, and Khronos GLB validation all passed on both
  push and pull-request workflows
- Issue #7 full verification: 119 tests passed against PostgreSQL 17.12 with 95.23% project
  coverage; migrations, constraints, BIM round-trip, idempotent ingestion, bounded queries,
  restricted deletion, analysis history/artifact lineage, concurrent revision allocation, and all
  previous engines passed
- Alembic upgrade/check/downgrade: no schema drift detected
- PostgreSQL 17.12 benchmark at 1,000 elements per revision: 85.92 ms median committed write
  (11,638.76 elements/s) and 8.27 ms median complete read (120,906.19 elements/s), using 10
  measured iterations after 2 warm-ups on macOS 15.7.3 arm64 with Python 3.11.6
- Issue #5 current verification: 147 tests passed against PostgreSQL 17.12 with 95.37% project
  coverage; upload limits, staging cleanup, idempotent ingestion, OpenAPI, structured errors,
  geometry, mesh, GLB, and analysis history passed
- Issue #6 frontend verification: 40 Vitest tests passed with 97.47% statements, 87.70%
  branches, 95.78% functions, and 98.94% lines; ESLint, strict TypeScript, production Next.js build,
  and dependency-tree validation passed
- Issue #6 browser verification: 5 Playwright tests passed in Chromium against the real
  buildingSMART-derived GLB at 1440x900 and 390x844, including selection, IFC evidence, quality
  visualization, storey isolation, responsive drawers, loading, and sanitized API errors
- Issue #6 visual evidence: desktop and mobile captures inspected; the local design-evidence
  contract checker passed
- Full backward-compatibility verification after issue #6: 147 Python tests passed against
  PostgreSQL 17.12 with 95.37% project coverage; Ruff lint and format checks passed

## Model metrics

- No machine-learning models have been implemented or evaluated.
- No training or inference metrics are currently claimed.

## Known limitations

- Mesh analysis does not detect triangle self-intersections or nested shells.
- IFC processing is single-process and in-memory.
- GLB export expands triangle corners for flat normals and does not yet implement texture export,
  mesh compression, instancing, levels of detail, or geodetic CRS transformations.
- API authentication, authorization, rate limiting, background jobs, and distributed object
  storage are not implemented; the development API must remain on a trusted loopback interface.
- Computer vision and scan-to-BIM are not implemented.
- IFC/GLB artifacts remain external to PostgreSQL; object-storage promotion and cleanup will be
  implemented with secure ingestion rather than inside database transactions.
- Persistence and IfcOpenShell processing use synchronous FastAPI worker threads; durable
  background jobs, cancellation across processes, and retry orchestration remain future work.
- The viewer loads complete GLB artifacts in browser memory and does not yet implement section-cap
  geometry, face-level anomaly mapping, texture rendering, tiling, LOD, or collaborative markup.
- The repository does not yet have a top-level open-source license.

## Blockers

- No licensed computer-vision, point-cloud, cost, or scheduling datasets have been acquired yet.

## Exact next steps

1. Commit and push issue #6.
2. Open the issue #6 pull request, verify all remote CI jobs, and squash-merge.
3. Start the next dependency-ready roadmap issue on a dedicated branch.
