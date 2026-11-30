# REST API contract

STRUCTURA AI exposes its validated BIM, geometry, mesh, GLB, and PostgreSQL capabilities through a
versioned FastAPI service. The API is an experimental engineering interface, not a structural
safety certification system.

## Runtime configuration

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `STRUCTURA_DATABASE_URL` | required | PostgreSQL URL using `postgresql+psycopg` |
| `STRUCTURA_STORAGE_ROOT` | `artifacts` | Local root for source IFC and generated artifacts |
| `STRUCTURA_MAX_UPLOAD_BYTES` | `104857600` | Maximum decoded IFC file size |
| `STRUCTURA_MULTIPART_OVERHEAD_BYTES` | `1048576` | Additional bounded multipart framing allowance |

The application fails startup when database configuration is absent or invalid. Database schemas
are managed only through Alembic; the API never creates tables automatically. The synchronous
persistence and IfcOpenShell calls run in FastAPI worker threads because route handlers are normal
`def` functions, keeping the asynchronous event loop free.

## Endpoints

All public routes use the `/api/v1` prefix.

| Method | Path | Result |
| --- | --- | --- |
| `GET` | `/health` | Initialized-service liveness |
| `POST` | `/projects` | Create a project |
| `GET` | `/projects` | Bounded UUID-cursor project page |
| `GET` | `/projects/{project_id}` | Project metadata |
| `POST` | `/projects/{project_id}/revisions` | Validate and ingest one IFC-SPF upload |
| `GET` | `/projects/{project_id}/revisions` | Bounded revision-summary page |
| `GET` | `/revisions/{revision_id}` | Revision lineage and normalized IFC metadata |
| `POST` | `/revisions/{revision_id}/geometry` | Local- or world-coordinate triangular geometry |
| `POST` | `/revisions/{revision_id}/mesh-quality` | SI mesh-quality report with explicit tolerances |
| `POST` | `/revisions/{revision_id}/glb` | Deterministic `model/gltf-binary` artifact |
| `GET` | `/revisions/{revision_id}/analysis-runs` | Bounded chronological analysis history |
| `GET` | `/analysis-runs/{run_id}` | Analysis state, versions, summary, and artifacts |

Collection limits are restricted to 1–200 rows. Successful first ingestion returns `201`; a
project-scoped content-hash repeat returns the canonical existing revision and BIM analysis with
`200` and `created: false`. Revision creation and ingestion-run reuse are serialized in PostgreSQL,
so concurrent identical requests receive one `201`, one `200`, and the same durable identities.
Generated GLB responses expose the durable history UUID in
`X-Analysis-Run-ID`.

## Upload security and lifecycle

Only a plain `.ifc` basename with an allowed IFC/STEP media type is accepted. IFCZIP, IFCXML, paths,
empty files, and unsupported media types are rejected. Two independent limits are applied:

1. pure ASGI middleware rejects an oversized raw request before multipart parsing when possible and
   counts chunked bodies when `Content-Length` is absent or untrusted;
2. decoded file bytes are streamed in 1 MiB chunks to a request-unique staging file and checked
   against the exact IFC limit.

IfcOpenShell performs syntax and semantic validation before persistence. SHA-256 is calculated
during streaming. Valid content is promoted with a no-overwrite hard link to a project-scoped,
content-addressed key. The private storage and staging directories reject symbolic links and use
owner-only permissions. The request staging file is removed in a `finally` block on success and on
every expected failure. Large IFC, GLB, and JSON content is never stored in PostgreSQL.

Filesystem promotion and PostgreSQL cannot share one transaction. Promotion therefore occurs
before the revision transaction; an unexpected database outage can leave an unreferenced
content-addressed file, which is safe to retain and must later be removed by an audited garbage
collector. The API never silently deletes an existing artifact.

## Structured errors and request identity

Every response includes `X-Request-ID`. A caller-supplied identifier is retained only when it uses
1–128 ASCII letters, digits, dot, underscore, or hyphen; otherwise the service generates a UUID.
Expected errors use one envelope:

```json
{
  "error": {
    "code": "request_validation_failed",
    "message": "Request validation failed",
    "request_id": "4ae8f46d-753c-4f98-ad60-18754d7dc29a",
    "details": []
  }
}
```

Input/IFC errors return `422`, upload limits `413`, missing resources `404`, state or artifact
conflicts `409`, persistence outages `503`, and unexpected failures `500`. Internal paths,
tracebacks, database credentials, and raw exception messages are not returned. IFC semantic issues
are the only engine details exposed intentionally; they are path-redacted, capped at 20 entries,
and truncated to 300 characters per entry.

## Analysis execution

Analysis endpoints execute synchronously in a worker thread in this phase. Each invocation creates
a durable run with engine/output schema versions and exact parameters, then transitions it from
`pending` to `running` and finally to `succeeded` or `failed`. GLB files additionally create a
SHA-256 artifact-lineage row. CPU-heavy production workloads require the background job queue
planned for a later infrastructure phase; clients should not assume that long requests survive
process restarts.

## OpenAPI and testing

FastAPI publishes Swagger UI at `/docs`, ReDoc at `/redoc`, and OpenAPI JSON at `/openapi.json`.
Success models are explicit Pydantic schemas; standard error responses are attached to every
versioned route. Integration tests use generated IFC4 models, real IfcOpenShell processing, real
PostgreSQL constraints, isolated temporary artifact roots, and binary GLB round trips.

Authentication, authorization, rate limiting, TLS termination, distributed object storage,
asynchronous jobs, malware scanning, and multi-tenant isolation are not implemented yet. Until
those controls exist, bind the development server to loopback and do not expose it to untrusted
clients.
