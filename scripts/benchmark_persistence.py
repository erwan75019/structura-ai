"""Benchmark PostgreSQL revision ingestion and metadata reads reproducibly."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from hashlib import sha256
from math import ceil
from statistics import median
from time import perf_counter

from sqlalchemy import delete, select, text
from sqlalchemy.engine import make_url

from structura.persistence import (
    DatabaseSettings,
    ElementMetadataInput,
    PersistenceStore,
    ProjectInput,
    RevisionInput,
    create_database_engine,
)
from structura.persistence.models import ElementMetadataRecord, ModelRevisionRecord, ProjectRecord

_IFC_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def _ifc_identifier(index: int) -> str:
    """Encode a deterministic unique identifier in the IFC GlobalId character set."""
    digits: list[str] = []
    remainder = index
    while remainder:
        remainder, digit = divmod(remainder, len(_IFC_ALPHABET))
        digits.append(_IFC_ALPHABET[digit])
    encoded = "".join(reversed(digits or ["0"]))
    return encoded.rjust(22, "0")


def _elements(count: int) -> tuple[ElementMetadataInput, ...]:
    """Build deterministic benchmark metadata with one containing storey."""
    storey_id = _ifc_identifier(0)
    return (
        ElementMetadataInput(
            entity_id=1,
            global_id=storey_id,
            ifc_class="IfcBuildingStorey",
            name="Benchmark Storey",
        ),
        *(
            ElementMetadataInput(
                entity_id=index + 1,
                global_id=_ifc_identifier(index),
                ifc_class="IfcWall",
                name=f"Wall {index}",
                predefined_type="SOLIDWALL",
                storey_global_id=storey_id,
                storey_name="Benchmark Storey",
            )
            for index in range(1, count)
        ),
    )


def _percentile_95(values: list[float]) -> float:
    """Return the deterministic nearest-rank p95 value."""
    return sorted(values)[ceil(0.95 * len(values)) - 1]


def run(
    element_count: int,
    warmup: int,
    iterations: int,
    *,
    allowed_database: str,
) -> dict[str, object]:
    """Measure committed revision writes and complete metadata reads."""
    settings = DatabaseSettings.from_environment()
    database_name = make_url(settings.url).database
    if database_name != allowed_database:
        raise RuntimeError(
            f"Refusing benchmark: connected database {database_name!r} does not match "
            f"--allow-database {allowed_database!r}"
        )
    engine = create_database_engine(settings)
    with engine.connect() as connection:
        server_version = connection.scalar(text("SHOW server_version"))
    store = PersistenceStore(engine=engine)
    project = store.create_project(ProjectInput("Persistence benchmark"))
    elements = _elements(element_count)
    write_timings: list[float] = []
    read_timings: list[float] = []

    try:
        for index in range(warmup + iterations):
            source_digest = sha256(f"revision-{index}".encode()).hexdigest()
            revision = RevisionInput(
                source_filename=f"benchmark-{index}.ifc",
                source_sha256=source_digest,
                storage_key=f"benchmarks/{project.id}/{index}.ifc",
                ifc_schema="IFC4",
                size_bytes=element_count * 256,
                elements=elements,
            )
            started = perf_counter()
            stored = store.add_revision(project.id, revision)
            write_seconds = perf_counter() - started

            started = perf_counter()
            loaded = store.get_revision(stored.id)
            read_seconds = perf_counter() - started
            if loaded.element_count != element_count:
                raise RuntimeError("Persistence benchmark read an incomplete revision")
            if index >= warmup:
                write_timings.append(write_seconds)
                read_timings.append(read_seconds)
    finally:
        with engine.begin() as connection:
            revision_ids = select(ModelRevisionRecord.id).where(
                ModelRevisionRecord.project_id == project.id
            )
            connection.execute(
                delete(ElementMetadataRecord).where(
                    ElementMetadataRecord.revision_id.in_(revision_ids)
                )
            )
            connection.execute(
                delete(ModelRevisionRecord).where(ModelRevisionRecord.project_id == project.id)
            )
            connection.execute(delete(ProjectRecord).where(ProjectRecord.id == project.id))
        engine.dispose()

    write_median = median(write_timings)
    read_median = median(read_timings)
    return {
        "element_count": element_count,
        "database": database_name,
        "postgresql_version": server_version,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "warmup_iterations": warmup,
        "measured_iterations": iterations,
        "write_seconds": {
            "minimum": min(write_timings),
            "median": write_median,
            "p95": _percentile_95(write_timings),
            "maximum": max(write_timings),
        },
        "read_seconds": {
            "minimum": min(read_timings),
            "median": read_median,
            "p95": _percentile_95(read_timings),
            "maximum": max(read_timings),
        },
        "write_elements_per_second": element_count / write_median,
        "read_elements_per_second": element_count / read_median,
    }


def main() -> None:
    """Parse benchmark parameters and print one JSON report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--element-count", type=int, default=1_000)
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument(
        "--allow-database",
        required=True,
        help="exact connected database name authorized for benchmark writes",
    )
    args = parser.parse_args()
    if args.element_count < 1 or args.warmup < 0 or args.iterations < 1:
        parser.error("element-count and iterations must be positive; warmup cannot be negative")
    try:
        result = run(
            args.element_count,
            args.warmup,
            args.iterations,
            allowed_database=args.allow_database,
        )
    except RuntimeError as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1) from error
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
