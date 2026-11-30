# Concrete Crack Segmentation Dataset v1

## Provenance and license

STRUCTURA AI pins version 1 of the
[Concrete Crack Segmentation Dataset](https://data.mendeley.com/datasets/jwsn7tfbrp/1), published
by Çağlar Fırat Özgenel through Mendeley Data on 2019-04-03. Its persistent identifier is
[`10.17632/jwsn7tfbrp.1`](https://doi.org/10.17632/jwsn7tfbrp.1). The publisher describes 458
high-resolution photographs and binary pixel masks captured in multiple buildings at Middle East
Technical University.

Mendeley distributes this version under
[Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).
Users who redistribute the data or derivatives must preserve attribution, link the license, and
identify changes. The dataset itself is not committed to this repository.

The source archive declaration is version controlled at
[`config/datasets/concrete-crack-segmentation-v1.json`](../../config/datasets/concrete-crack-segmentation-v1.json).
It pins the official download URL, byte size `745914150`, and publisher-supplied SHA-256
`1b8458ab6f84dc5086e9af8579e2cabccd3d209df97b46622096a4c105d5a6b2`.

## Reproducible preparation

`bsdtar` from libarchive is required because the publisher supplies a RAR archive. It is included
with macOS and is available through the `libarchive-tools` package on Debian/Ubuntu.

```bash
structura dataset prepare \
  config/datasets/concrete-crack-segmentation-v1.json \
  --workspace datasets/concrete-crack-segmentation-v1
```

The command downloads only when the pinned archive is absent. A previously downloaded archive can
be supplied explicitly:

```bash
structura dataset prepare \
  config/datasets/concrete-crack-segmentation-v1.json \
  --workspace datasets/concrete-crack-segmentation-v1 \
  --archive path/to/concreteCrackSegmentationDataset.rar
```

The pipeline verifies the archive before extraction, rejects unsafe member paths and symlinks,
decodes every image and mask, applies EXIF orientation to image dimensions, requires exactly one
same-sized mask per image, and hashes every pair. It writes:

- `dataset-report.json`, containing source, license, decoding, split, and aggregate evidence;
- `manifests/samples.jsonl`, containing relative paths, dimensions, hashes, group IDs, and splits;
- one JSONL manifest for each of `train`, `validation`, and `test`.

Outputs contain no absolute paths and are deterministic for the same catalog, source bytes, split
policy, and Pillow decoding contract. The verified report produced for this repository is committed
as [`concrete-crack-segmentation-v1-report.json`](concrete-crack-segmentation-v1-report.json).

## Leakage policy

The split seed is `20261130`, with 70/15/15 SHA-256 probability intervals. The group key is the
exact image-content SHA-256. Consequently, byte-identical images always remain in one partition,
and the assignment remains stable when unrelated samples are added. This prepared source snapshot
contains 458 unique image hashes and no exact duplicates; its split counts are 338 training, 65
validation, and 55 test images.

Future crops, tiles, or augmentations must inherit the parent source-image group ID before model
training. They must not be repartitioned by derived-file hash. Model selection may use only the
training and validation partitions; the test partition remains untouched until final evaluation.

## Verified dataset observations

- 458 RGB images and 458 paired masks were decoded.
- The decoded images contain 5,500,237,824 pixels.
- With the documented binary threshold `mask >= 128`, 75,027,496 pixels are foreground
  (`1.364077%`).
- The complete sample manifest SHA-256 is
  `69dacdf357523e168076faa477ab3dcbcf886fb6d5613d72fba8b1a392f7d05e`.
- A clean preparation took 29.00 seconds and an immediate idempotent repeat took 22.33 seconds on
  macOS 15.7.3, Apple Silicon M4, Python 3.11.6, and Pillow 12.3.0. The repeat includes full source
  tree integrity verification. These are local engineering measurements, not cross-platform
  performance guarantees.

## Limitations

The publisher states that photographs come from multiple university buildings but does not publish
building, site, capture-session, camera, or spatial-neighborhood identifiers. STRUCTURA AI can
therefore prevent exact-file and source-image derivative leakage, but it cannot guarantee a
building-disjoint or session-disjoint split. Perceptual near-duplicate detection is also outside
this ingestion phase. These constraints must be considered when interpreting later classifier or
segmentation metrics.

The masks are JPEG files rather than lossless binary rasters. The fixed `>= 128` threshold avoids
counting low-valued JPEG ringing as crack foreground. Raw source bytes remain unchanged; downstream
preprocessing must use the same documented orientation and threshold rules.
