"""Tests for licensed, reproducible construction-image dataset ingestion."""

import hashlib
import json
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image

from structura.vision import (
    DatasetCatalog,
    DatasetCatalogError,
    DatasetIntegrityError,
    DatasetPipeline,
    DatasetSecurityError,
    SplitPolicy,
    assign_splits,
)


def _write_image(path: Path, *, value: int, size: tuple[int, int] = (6, 4)) -> None:
    """Write a small deterministic grayscale image fixture."""
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("L", size, color=value).save(path)


def _build_archive(tmp_path: Path, *, sample_count: int = 12) -> Path:
    """Build a paired image/mask ZIP without relying on external test data."""
    source = tmp_path / "source"
    for index in range(sample_count):
        stem = f"crack_{index:03d}"
        _write_image(source / "images" / f"{stem}.png", value=index + 1)
        _write_image(source / "masks" / f"{stem}.png", value=255 if index % 2 else 0)

    archive_path = tmp_path / "fixtures.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob("*.png")):
            archive.write(path, path.relative_to(source).as_posix())
    return archive_path


def _catalog_payload(archive_path: Path, *, sample_count: int = 12) -> dict[str, object]:
    """Return a valid local test catalog with an HTTPS provenance URL."""
    payload = archive_path.read_bytes()
    return {
        "schema_version": 1,
        "dataset_id": "fixture-cracks",
        "snapshot": "v1",
        "title": "Fixture crack segmentation dataset",
        "version": 1,
        "doi": "10.0000/fixture.v1",
        "landing_page": "https://example.test/datasets/fixture-cracks/1",
        "license": {
            "name": "CC BY 4.0",
            "url": "https://creativecommons.org/licenses/by/4.0/",
        },
        "creators": ["STRUCTURA AI tests"],
        "archive": {
            "filename": archive_path.name,
            "url": "https://example.test/files/fixtures.zip",
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size_bytes": len(payload),
            "media_type": "application/zip",
            "format": "zip",
        },
        "layout": {
            "image_patterns": ["images/**/*.png"],
            "mask_patterns": ["masks/**/*.png"],
            "pairing": "stem",
        },
        "expected_sample_count": sample_count,
    }


def _write_catalog(
    tmp_path: Path,
    archive_path: Path,
    *,
    mutate: Callable[[dict[str, object]], None] | None = None,
    sample_count: int = 12,
) -> Path:
    """Persist one catalog fixture and optionally mutate it first."""
    catalog = _catalog_payload(archive_path, sample_count=sample_count)
    if mutate is not None:
        mutate(catalog)
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    return catalog_path


def test_catalog_loads_versioned_provenance(tmp_path: Path) -> None:
    """A catalog exposes immutable source, license, layout, and archive metadata."""
    archive_path = _build_archive(tmp_path)
    catalog = DatasetCatalog.load(_write_catalog(tmp_path, archive_path))

    assert catalog.qualified_id == "fixture-cracks@v1"
    assert catalog.archive.size_bytes == archive_path.stat().st_size
    assert catalog.license.name == "CC BY 4.0"
    assert catalog.layout.image_patterns == ("images/**/*.png",)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("landing_page", "http://example.test/data", "HTTPS"),
        ("dataset_id", "../escape", "dataset_id"),
        ("expected_sample_count", 0, "expected_sample_count"),
    ],
)
def test_catalog_rejects_unsafe_or_invalid_values(
    tmp_path: Path,
    field: str,
    value: object,
    message: str,
) -> None:
    """Invalid catalog values fail before any archive or network operation."""
    archive_path = _build_archive(tmp_path)

    def mutate(catalog: dict[str, object]) -> None:
        catalog[field] = value

    path = _write_catalog(tmp_path, archive_path, mutate=mutate)
    with pytest.raises(DatasetCatalogError, match=message):
        DatasetCatalog.load(path)


def test_catalog_rejects_invalid_json_and_archive_metadata(tmp_path: Path) -> None:
    """Malformed JSON and unverifiable archive declarations are explicit errors."""
    invalid_path = tmp_path / "invalid.json"
    invalid_path.write_text("{", encoding="utf-8")
    with pytest.raises(DatasetCatalogError, match="valid JSON"):
        DatasetCatalog.load(invalid_path)

    archive_path = _build_archive(tmp_path)

    def mutate(catalog: dict[str, object]) -> None:
        archive = catalog["archive"]
        assert isinstance(archive, dict)
        archive["sha256"] = "not-a-sha256"

    with pytest.raises(DatasetCatalogError, match="SHA-256"):
        DatasetCatalog.load(_write_catalog(tmp_path, archive_path, mutate=mutate))


def test_catalog_wraps_missing_file_error(tmp_path: Path) -> None:
    """Filesystem failures at the catalog boundary remain domain-specific."""
    with pytest.raises(DatasetCatalogError, match="Cannot read catalog"):
        DatasetCatalog.load(tmp_path / "missing.json")


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("schema_version",), 2, "schema_version"),
        (("title",), "", "non-empty string"),
        (("snapshot",), "../escape", "snapshot"),
        (("license",), None, "JSON object"),
        (("license", "url"), "https://user:pass@example.test/license", "credentials"),
        (("archive", "filename"), "../source.zip", "basename"),
        (("archive", "format"), "tar", "format"),
        (("archive", "url"), "ftp://example.test/source", "HTTPS"),
        (("creators",), [], "creators"),
        (("layout", "image_patterns"), [], "non-empty list"),
        (("layout", "mask_patterns"), [1], "contain strings"),
        (("layout", "image_patterns"), ["../images/*.png"], "unsafe path"),
        (("layout", "pairing"), "filename", "pairing"),
        (("version",), True, "positive integer"),
    ],
)
def test_catalog_rejects_malformed_contract_fields(
    tmp_path: Path,
    path: tuple[str, ...],
    value: object,
    message: str,
) -> None:
    """Every catalog section is validated before source bytes are touched."""
    archive_path = _build_archive(tmp_path)

    def mutate(catalog: dict[str, object]) -> None:
        target = catalog
        for key in path[:-1]:
            nested = target[key]
            assert isinstance(nested, dict)
            target = nested
        target[path[-1]] = value

    with pytest.raises(DatasetCatalogError, match=message):
        DatasetCatalog.load(_write_catalog(tmp_path, archive_path, mutate=mutate))


def test_split_policy_is_deterministic_and_group_safe() -> None:
    """Duplicate samples in one source group always receive the same split."""
    groups = ("source-a", "source-b", "source-a", "source-c", "source-d")
    policy = SplitPolicy(train=0.6, validation=0.2, test=0.2, seed=42)

    first = assign_splits(groups, policy)
    second = assign_splits(groups, policy)

    assert first == second
    assert first[0] == first[2]
    assert set(first) <= {"train", "validation", "test"}


@pytest.mark.parametrize(
    ("ratios", "message"),
    [
        ((0.8, 0.3, -0.1), "greater than zero"),
        ((0.8, 0.1, 0.05), "sum to 1"),
    ],
)
def test_split_policy_rejects_invalid_ratios(
    ratios: tuple[float, float, float],
    message: str,
) -> None:
    """Every named split must be positive and the ratios must form a probability."""
    with pytest.raises(ValueError, match=message):
        SplitPolicy(train=ratios[0], validation=ratios[1], test=ratios[2])


def test_pipeline_prepares_verified_reproducible_snapshot(tmp_path: Path) -> None:
    """Ingestion verifies, extracts, pairs, hashes, splits, and reports a snapshot."""
    archive_path = _build_archive(tmp_path)
    catalog_path = _write_catalog(tmp_path, archive_path)
    workspace = tmp_path / "workspace"
    pipeline = DatasetPipeline(split_policy=SplitPolicy(seed=20261130))

    first = pipeline.prepare(catalog_path, workspace, archive_path=archive_path)
    second = pipeline.prepare(catalog_path, workspace, archive_path=archive_path)

    assert first == second
    assert first.statistics.sample_count == 12
    assert first.statistics.paired_mask_count == 12
    assert sum(first.statistics.by_split.values()) == 12
    assert first.statistics.duplicate_image_count == 0
    assert first.archive.actual_sha256 == first.archive.expected_sha256
    assert (
        first.manifest_sha256
        == hashlib.sha256((workspace / "manifests" / "samples.jsonl").read_bytes()).hexdigest()
    )

    payload = json.loads((workspace / "dataset-report.json").read_text(encoding="utf-8"))
    records = [
        json.loads(line)
        for line in (workspace / "manifests" / "samples.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert payload["dataset"]["doi"] == "10.0000/fixture.v1"
    assert payload["split_policy"]["group_key"] == "image_sha256"
    assert {record["split"] for record in records} <= {"train", "validation", "test"}
    assert all(record["width"] == 6 and record["height"] == 4 for record in records)
    assert all(record["image_sha256"] == record["group_id"] for record in records)
    assert not any(path.is_symlink() for path in (workspace / "source").rglob("*"))

    (workspace / "source" / "images" / "crack_000.png").write_bytes(b"changed")
    with pytest.raises(DatasetIntegrityError, match="content has changed"):
        pipeline.prepare(catalog_path, workspace, archive_path=archive_path)


def test_pipeline_keeps_exact_duplicate_images_in_one_split(tmp_path: Path) -> None:
    """Exact image duplicates cannot leak across partitions even under different names."""
    archive_path = _build_archive(tmp_path, sample_count=4)
    source = tmp_path / "duplicate-source"
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(source)
    duplicate_image = source / "images" / "crack_003.png"
    duplicate_image.write_bytes((source / "images" / "crack_000.png").read_bytes())
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob("*.png")):
            archive.write(path, path.relative_to(source).as_posix())

    catalog_path = _write_catalog(tmp_path, archive_path, sample_count=4)
    workspace = tmp_path / "workspace-duplicates"
    report = DatasetPipeline().prepare(catalog_path, workspace, archive_path=archive_path)
    records = [
        json.loads(line)
        for line in (workspace / "manifests" / "samples.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    duplicate_records = [
        record for record in records if record["group_id"] == records[0]["group_id"]
    ]

    assert report.statistics.duplicate_image_count == 1
    assert len(duplicate_records) == 2
    assert len({record["split"] for record in duplicate_records}) == 1


def test_pipeline_rejects_checksum_and_size_mismatch(tmp_path: Path) -> None:
    """The pipeline never ingests bytes that differ from the pinned catalog."""
    archive_path = _build_archive(tmp_path)
    catalog_path = _write_catalog(tmp_path, archive_path)
    archive_path.write_bytes(archive_path.read_bytes() + b"tampered")

    with pytest.raises(DatasetIntegrityError, match="size"):
        DatasetPipeline().prepare(catalog_path, tmp_path / "workspace", archive_path=archive_path)


def test_pipeline_rejects_archive_path_traversal(tmp_path: Path) -> None:
    """Archive members cannot escape the isolated extraction destination."""
    archive_path = tmp_path / "malicious.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../escaped.png", b"not-an-image")
    catalog_path = _write_catalog(tmp_path, archive_path, sample_count=1)

    with pytest.raises(DatasetSecurityError, match="unsafe archive member"):
        DatasetPipeline().prepare(catalog_path, tmp_path / "workspace", archive_path=archive_path)
    assert not (tmp_path / "escaped.png").exists()


def test_pipeline_rejects_missing_masks_and_dimension_mismatch(tmp_path: Path) -> None:
    """Every source image must have one same-sized pixel annotation."""
    archive_path = _build_archive(tmp_path, sample_count=2)
    extracted = tmp_path / "broken"
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(extracted)
    (extracted / "masks" / "crack_000.png").unlink()
    _write_image(extracted / "masks" / "crack_001.png", value=255, size=(2, 2))
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(extracted.rglob("*.png")):
            archive.write(path, path.relative_to(extracted).as_posix())
    catalog_path = _write_catalog(tmp_path, archive_path, sample_count=2)

    with pytest.raises(DatasetIntegrityError, match="mask pair"):
        DatasetPipeline().prepare(
            catalog_path,
            tmp_path / "missing-workspace",
            archive_path=archive_path,
        )

    _write_image(extracted / "masks" / "crack_000.png", value=255)
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(extracted.rglob("*.png")):
            archive.write(path, path.relative_to(extracted).as_posix())
    catalog_path = _write_catalog(tmp_path, archive_path, sample_count=2)
    with pytest.raises(DatasetIntegrityError, match="dimensions"):
        DatasetPipeline().prepare(
            catalog_path,
            tmp_path / "dimension-workspace",
            archive_path=archive_path,
        )


def test_pipeline_applies_exif_orientation_for_mask_alignment(tmp_path: Path) -> None:
    """Display orientation is normalized when validating image/mask dimensions."""
    source = tmp_path / "oriented-source"
    image_path = source / "images" / "oriented.jpg"
    image_path.parent.mkdir(parents=True)
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (4, 2), (80, 90, 100)).save(image_path, exif=exif)
    _write_image(source / "masks" / "oriented.png", value=255, size=(2, 4))
    archive_path = tmp_path / "oriented.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.write(image_path, "images/oriented.jpg")
        archive.write(source / "masks" / "oriented.png", "masks/oriented.png")
    catalog = _catalog_payload(archive_path, sample_count=1)
    layout = catalog["layout"]
    assert isinstance(layout, dict)
    layout["image_patterns"] = ["images/*.jpg"]
    catalog_path = tmp_path / "oriented-catalog.json"
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")

    report = DatasetPipeline().prepare(
        catalog_path,
        tmp_path / "oriented-workspace",
        archive_path=archive_path,
    )

    assert report.statistics.total_pixels == 8
    payload = report.to_dict()
    assert payload["decoding_contract"]["image_orientation"] == "apply_exif_transpose"


def test_pipeline_rejects_unexpected_sample_count(tmp_path: Path) -> None:
    """Published source counts are treated as immutable integrity constraints."""
    archive_path = _build_archive(tmp_path, sample_count=3)
    catalog_path = _write_catalog(tmp_path, archive_path, sample_count=4)

    with pytest.raises(DatasetIntegrityError, match="Expected 4 paired samples, found 3"):
        DatasetPipeline().prepare(catalog_path, tmp_path / "workspace", archive_path=archive_path)


def test_pipeline_rejects_ambiguous_stems_and_invalid_images(tmp_path: Path) -> None:
    """Pair keys and both decoded media types must remain unambiguous and readable."""
    archive_path = _build_archive(tmp_path, sample_count=2)
    source = tmp_path / "ambiguous-source"
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(source)
    nested = source / "images" / "nested" / "crack_000.png"
    nested.parent.mkdir()
    nested.write_bytes((source / "images" / "crack_000.png").read_bytes())
    with zipfile.ZipFile(archive_path, "w") as archive:
        for image in sorted(source.rglob("*.png")):
            archive.write(image, image.relative_to(source).as_posix())
    catalog = _catalog_payload(archive_path, sample_count=2)
    layout = catalog["layout"]
    assert isinstance(layout, dict)
    layout["image_patterns"] = ["images/**/*.png"]
    catalog_path = tmp_path / "ambiguous.json"
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    with pytest.raises(DatasetIntegrityError, match="Ambiguous image pairing stem"):
        DatasetPipeline().prepare(
            catalog_path,
            tmp_path / "ambiguous-workspace",
            archive_path=archive_path,
        )

    nested.unlink()
    (source / "images" / "crack_000.png").write_bytes(b"not an image")
    with zipfile.ZipFile(archive_path, "w") as archive:
        for image in sorted(source.rglob("*.png")):
            archive.write(image, image.relative_to(source).as_posix())
    catalog_path = _write_catalog(tmp_path, archive_path, sample_count=2)
    with pytest.raises(DatasetIntegrityError, match="Cannot decode image"):
        DatasetPipeline().prepare(
            catalog_path,
            tmp_path / "bad-image-workspace",
            archive_path=archive_path,
        )

    _write_image(source / "images" / "crack_000.png", value=20)
    (source / "masks" / "crack_000.png").write_bytes(b"not a mask")
    with zipfile.ZipFile(archive_path, "w") as archive:
        for image in sorted(source.rglob("*.png")):
            archive.write(image, image.relative_to(source).as_posix())
    catalog_path = _write_catalog(tmp_path, archive_path, sample_count=2)
    with pytest.raises(DatasetIntegrityError, match="Cannot decode mask"):
        DatasetPipeline().prepare(
            catalog_path,
            tmp_path / "bad-mask-workspace",
            archive_path=archive_path,
        )


def test_pipeline_rejects_workspace_symlink_and_supports_catalog_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Workspace indirection is rejected while catalog-driven acquisition is supported."""
    archive_path = _build_archive(tmp_path, sample_count=2)
    catalog_path = _write_catalog(tmp_path, archive_path, sample_count=2)
    target = tmp_path / "target"
    target.mkdir()
    workspace_link = tmp_path / "workspace-link"
    workspace_link.symlink_to(target, target_is_directory=True)
    with pytest.raises(DatasetIntegrityError, match="workspace cannot be a symlink"):
        DatasetPipeline().prepare(catalog_path, workspace_link, archive_path=archive_path)

    monkeypatch.setattr(
        "structura.vision.pipeline.download_archive",
        lambda _spec, _destination: archive_path,
    )
    report = DatasetPipeline().prepare(catalog_path, tmp_path / "download-workspace")
    assert report.statistics.sample_count == 2


def test_pinned_mendeley_catalog_and_report_are_consistent() -> None:
    """Version-controlled provenance and observed evidence describe one snapshot."""
    repository = Path(__file__).parents[1]
    catalog = DatasetCatalog.load(
        repository / "config" / "datasets" / "concrete-crack-segmentation-v1.json"
    )
    report = json.loads(
        (repository / "docs" / "datasets" / "concrete-crack-segmentation-v1-report.json").read_text(
            encoding="utf-8"
        )
    )

    assert catalog.doi == "10.17632/jwsn7tfbrp.1"
    assert catalog.license.name == "Creative Commons Attribution 4.0 International"
    assert report["archive"]["actual_sha256"] == catalog.archive.sha256
    assert report["archive"]["size_bytes"] == catalog.archive.size_bytes
    assert report["statistics"]["sample_count"] == catalog.expected_sample_count
    assert sum(report["statistics"]["by_split"].values()) == catalog.expected_sample_count
