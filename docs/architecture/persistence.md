# PostgreSQL persistence contract

STRUCTURA AI stores project identity, immutable IFC revision lineage, queryable element metadata,
and versioned analysis history in PostgreSQL. IFC, GLB, JSON, images, and point clouds remain
external artifacts; the database stores a deployment-independent storage key and content hash
rather than a local path or binary blob.

## Relational model

```mermaid
erDiagram
    PROJECTS ||--o{ MODEL_REVISIONS : owns
    MODEL_REVISIONS ||--o{ ELEMENT_METADATA : contains
    MODEL_REVISIONS ||--o{ ANALYSIS_RUNS : analyzes
    ANALYSIS_RUNS ||--o{ ANALYSIS_ARTIFACTS : produces
    ELEMENT_METADATA o|--o{ ELEMENT_METADATA : "storey contains"

    PROJECTS {
        uuid id PK
        text name
        text description
        timestamptz created_at
        timestamptz updated_at
    }
    MODEL_REVISIONS {
        uuid id PK
        uuid project_id FK
        integer revision_number
        text source_filename
        text source_sha256
        text storage_key
        text ifc_schema
        bigint size_bytes
        integer element_count
        timestamptz created_at
    }
    ELEMENT_METADATA {
        bigint id PK
        uuid revision_id FK
        integer entity_id
        text global_id
        text ifc_class
        text name
        text predefined_type
        text storey_global_id FK
        text storey_name
        jsonb metadata
    }
    ANALYSIS_RUNS {
        uuid id PK
        uuid revision_id FK
        text analysis_type
        text status
        text engine_version
        text output_schema_version
        jsonb parameters
        jsonb summary
        text error_code
        text error_message
        timestamptz created_at
        timestamptz started_at
        timestamptz finished_at
    }
    ANALYSIS_ARTIFACTS {
        uuid id PK
        uuid analysis_run_id FK
        text kind
        text storage_key
        text media_type
        text sha256
        bigint size_bytes
        timestamptz created_at
    }
```

`GlobalId` and STEP entity ID uniqueness are revision-scoped. They are not cross-model database
identities. The composite storey foreign key guarantees that an element cannot reference a storey
from another revision; the input boundary also requires that the target class is
`IfcBuildingStorey`. Revision numbering is serialized by locking the owning project row with
`FOR UPDATE`, with a unique database constraint as the final concurrency guard.

`source_sha256`, `size_bytes`, and `storage_key` form the durable artifact-lineage contract. A
project cannot contain the same content hash twice, and a storage key cannot identify multiple
revisions. Staged artifact promotion and cleanup remain the responsibility of the future
ingestion service because PostgreSQL and object storage cannot share one atomic transaction.
An idempotent append returns the existing revision when its project-scoped hash and immutable
source facts agree. If the same hash is submitted with a different schema, size, or normalized
element count, the operation fails explicitly; the existing storage lineage remains authoritative.

Analysis history records the engine and output-schema versions, exact JSON parameters, lifecycle
timestamps, structured failures, and result summary. Terminal history is never overwritten.
Artifact rows identify externally stored outputs by key, media type, size, and SHA-256 digest.
State changes lock the run row so duplicate workers cannot apply competing terminal transitions.
The allowed flow is:

```text
pending -> running -> succeeded
                   -> failed
pending or running -> cancelled
```

Every list API is cursor-paginated and capped at 200 rows. Revision lists return summaries without
loading element collections; element queries use revision-scoped class/storey indexes. A full
revision read is intentionally unbounded within that single revision and verifies the persisted
`element_count` against the loaded row count.

## Lifecycle and deletion policy

Revisions, element rows, and terminal analysis history are immutable after ingestion. A changed IFC
file creates a new revision. The public persistence facade exposes no delete method. Foreign keys
use `RESTRICT`, so direct deletion of a project, revision, run, or artifact owner cannot silently
erase lineage. Any future retention workflow must be an explicit, authorized, audited operation
with coordinated object-store cleanup and recovery policy.

The composite storey foreign key enforces same-revision identity, but PostgreSQL does not encode
the IFC class of the referenced row. Supported application writes go through `RevisionInput`,
which additionally requires the target to be `IfcBuildingStorey`. `storey_name` is an ingestion
snapshot retained for efficient result display; the GlobalId remains the canonical association.

## Configuration and connections

The sole application setting is `STRUCTURA_DATABASE_URL`, using the explicit Psycopg 3 form:

```text
postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE
```

Credentials are never assigned defaults in application code. `DatabaseSettings.redacted_url()`
hides passwords for operational logs. The engine enables connection pre-ping, connection recycling,
bounded pooling, a 30-second statement timeout, a 5-second lock timeout, and a 30-second idle
transaction timeout by default. Each `PersistenceStore` operation owns a short transaction and
returns detached snapshots.

The repository is deliberately synchronous because Psycopg and SQLAlchemy sessions are synchronous
in this phase. A future asynchronous FastAPI route must call it through a synchronous dependency,
thread pool, or worker rather than block the event loop. CPU-intensive IfcOpenShell and geometry
engines remain independent of the database and must run in workers.

## Migration policy

Every schema change is an immutable Alembic migration. Apply pending changes with:

```bash
export STRUCTURA_DATABASE_URL='postgresql+psycopg://...'
alembic current
alembic upgrade head
```

Production changes are forward-only: a deployed revision is never edited. Downgrade functions
exist for local upgrade/downgrade validation before release. Later changes to populated tables
must use expand/backfill/validate/contract migrations; data backfills are separate from DDL, and
large indexes are created concurrently outside a transaction.

The application role needs DML privileges on the migrated schema. Production deployments should
use a separate, more privileged migration role. Back up PostgreSQL before migrations and test
restore procedures; object-store backups must be coordinated through stored hashes and keys.

## Local and CI validation

Start the persistent development database:

```bash
docker compose up -d postgres
```

Start the isolated, in-memory test service and run the complete suite:

```bash
docker compose --profile test up -d postgres-test
export STRUCTURA_TEST_DATABASE_URL='postgresql+psycopg://structura:structura_test_only@127.0.0.1:55432/structura_test'
pytest
docker compose --profile test down
```

The test harness refuses to migrate or truncate any database whose name does not end in `_test`.
It validates upgrade and downgrade execution, Alembic/model parity, PostgreSQL constraints and
indexes, BIM metadata round-trips, idempotent source hashes, restricted deletion, bounded queries,
analysis lifecycle transitions, artifact lineage, and concurrent revision allocation. GitHub
Actions runs the same suite against a PostgreSQL 17 service.
