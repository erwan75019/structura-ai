# Database migrations

Alembic migrations are immutable after deployment. Apply them with
`alembic upgrade head`; inspect pending revisions with `alembic current` and
`alembic history`. Production schema changes are forward-only. The downgrade
functions exist for local validation and pre-deployment rollback testing, not
as a substitute for a corrective forward migration after release.
