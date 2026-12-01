# STRUCTURA AI Development Status

Last updated: 2026-12-01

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
- Issue #6 — Interactive 3D BIM viewer; PR
  [#31](https://github.com/erwan75019/structura-ai/pull/31) squash-merged as `a102592`
- Issue #8 — Construction Dataset Pipeline; PR
  [#32](https://github.com/erwan75019/structura-ai/pull/32) squash-merged as `5f5c413`

## Current issue

- Issue #9 — Crack Detection Baseline
- Branch: `feature/crack-detection-baseline`
- State: implementation, real-dataset training, and all local quality gates complete; pull request
  and remote quality gates pending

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
- Issue #8 source verification: Mendeley Data DOI `10.17632/jwsn7tfbrp.1`, CC BY 4.0, archive
  745,914,150 bytes, and observed SHA-256 exactly matched the publisher value
  `1b8458ab6f84dc5086e9af8579e2cabccd3d209df97b46622096a4c105d5a6b2`
- Issue #8 dataset verification: 458 RGB images and 458 same-size masks decoded; 458 unique image
  groups, no exact duplicates, 338/65/55 train/validation/test samples, and manifest SHA-256
  `69dacdf357523e168076faa477ab3dcbcf886fb6d5613d72fba8b1a392f7d05e`
- Issue #8 preparation benchmark: 29.00 seconds from a clean workspace and 22.33 seconds for an
  immediate verified repeat on macOS 15.7.3 arm64, Apple M4, Python 3.11.6, and Pillow 12.3.0
- Issue #8 full Python verification: 195 tests passed against PostgreSQL 17.12 with 95.74% project
  coverage; the run also exposed and fixed a first-use API staging-directory concurrency race
- Issue #8 cross-stack regression: Ruff lint/format, frontend ESLint, strict TypeScript, 40 Vitest
  tests with existing coverage gates, production Next.js build, and 5 Chromium tests passed
- Issue #8 remote CI: every Python, frontend, browser, and GLB validation check passed; PR #32 was
  squash-merged as `5f5c413`
- Issue #9 real patch audit: 74,049 classifiable patches, 381 ambiguous patches excluded, 2,704
  balanced selected-training patches, 10,552 natural validation patches, and 8,916 sealed test
  patches; patch manifest SHA-256
  `dd40246f7534242cc8edcc654cff330c57a88228936b10182bd59077bd7d2c80`
- Issue #9 held-out results: handcrafted baseline F1 0.7517 and PR-AUC 0.8121; CNN F1 0.8644 and
  PR-AUC 0.8934; CNN-minus-handcrafted PR-AUC delta 0.0813 with parent-group bootstrap 95%
  interval [0.0567, 0.1037]
- Issue #9 reference performance: 23.93 seconds patch derivation, 10.01 seconds handcrafted fit
  and validation, 126.43 seconds CNN fit and validation, 9.60 seconds combined test inference,
  and 193.56 seconds full run on deterministic CPU (Apple M4, Python 3.11.6, PyTorch 2.15.0)
- Issue #9 full Python verification: 228 tests passed against PostgreSQL 17 with 95.67% project
  coverage; Ruff lint, Ruff format, and diff-integrity checks passed; the only warning is the
  pre-existing upstream Starlette/httpx deprecation

## Model metrics

- Issue #9 model metrics are real observations on the pinned, sealed patch test set and are
  documented in `docs/models/crack-classifier-baseline-v1.md` with the complete protocol.
- No segmentation, external-domain generalization, calibrated severity, or deployment-safety
  metrics are claimed.

## Known limitations

- Mesh analysis does not detect triangle self-intersections or nested shells.
- IFC processing is single-process and in-memory.
- GLB export expands triangle corners for flat normals and does not yet implement texture export,
  mesh compression, instancing, levels of detail, or geodetic CRS transformations.
- API authentication, authorization, rate limiting, background jobs, and distributed object
  storage are not implemented; the development API must remain on a trusted loopback interface.
- Crack segmentation, scan-to-BIM, and production image inference are not implemented.
- IFC/GLB artifacts remain external to PostgreSQL; object-storage promotion and cleanup will be
  implemented with secure ingestion rather than inside database transactions.
- Persistence and IfcOpenShell processing use synchronous FastAPI worker threads; durable
  background jobs, cancellation across processes, and retry orchestration remain future work.
- The viewer loads complete GLB artifacts in browser memory and does not yet implement section-cap
  geometry, face-level anomaly mapping, texture rendering, tiling, LOD, or collaborative markup.
- The crack dataset publisher does not provide building, site, capture-session, camera, or spatial
  neighborhood identifiers, so exact-file leakage is prevented but building-disjoint splitting
  cannot be guaranteed; perceptual near-duplicate detection is not implemented.
- Published masks use lossy JPEG encoding; ingestion records a fixed `>= 128` foreground threshold
  and preserves source bytes unchanged.
- The crack classifier is a patch-level in-domain benchmark. All source photos contain cracks, and
  the publisher provides no building/session IDs; source-photo binary accuracy and building-level
  generalization are therefore not claimed.
- The repository does not yet have a top-level open-source license.

## Blockers

- No licensed point-cloud, cost, or scheduling datasets have been acquired yet.

## Exact next steps

1. Commit, push, open the issue #9 pull request, wait for every remote check, and squash-merge.
2. Begin issue #10 segmentation only after the classifier protocol reaches `main`.
