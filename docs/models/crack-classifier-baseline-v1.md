# Crack Classification Baselines v1

## Scope and scientific interpretation

Issue #9 is implemented as **patch-image crack presence classification**. It is not a binary
classifier over complete source photographs: all 458 photographs in the pinned Concrete Crack
Segmentation Dataset contain annotated crack pixels, so a full-photo positive/negative task would
be trivial and scientifically invalid.

Each classified image is a deterministic 256 × 256 source-resolution patch. Every patch inherits
the parent photograph's `sample_id`, SHA-256 `group_id`, and pre-existing train, validation, or test
split. Patches are never repartitioned. This prevents a parent image and its derivatives from
crossing partitions.

The publisher does not provide building, site, camera, capture-session, or spatial-neighborhood
identifiers. The split therefore prevents exact-parent leakage but cannot establish independence
between buildings or collection sessions.

## Dataset and label contract

The source is the catalog-pinned Mendeley Data Concrete Crack Segmentation Dataset v1 documented in
[`../datasets/concrete-crack-segmentation-v1.md`](../datasets/concrete-crack-segmentation-v1.md).

- Source manifest SHA-256:
  `69dacdf357523e168076faa477ab3dcbcf886fb6d5613d72fba8b1a392f7d05e`
- Patch configuration SHA-256:
  `70db5616d4f7c3dfceb7fe7263e86dfffbb1f1abfd911082e0b903ddf4eb5d95`
- Patch manifest SHA-256:
  `dd40246f7534242cc8edcc654cff330c57a88228936b10182bd59077bd7d2c80`
- Grid: centered, non-overlapping 256 × 256 patches; symmetric edge remainders are excluded
- Mask decoding: grayscale `L`; source foreground is `pixel >= 128`
- Negative label: zero foreground pixels
- Positive label: at least 64 foreground pixels, or 0.0977% of a patch
- Ambiguous label: 1–63 foreground pixels; excluded from fitting and evaluation
- CNN input: deterministic bilinear resize to 96 × 96 RGB, then `(x / 255 - 0.5) / 0.25`
- Training sampler: at most four negatives and four positives per parent, selected deterministically
- Validation and test: all non-ambiguous grid patches, without balancing or augmentation

The 64-pixel threshold is a versioned annotation policy, not a physical crack-width or safety
threshold. The generated report records sensitivity at 1, 64, and 256 foreground pixels.

## Verified population

The real preparation run on 2026-11-30 produced:

| Population | Negative | Positive | Used | Parents |
|---|---:|---:|---:|---:|
| Selected train | 1,352 | 1,352 | 2,704 | 338 |
| Natural validation | 8,880 | 1,672 | 10,552 | 65 |
| Sealed natural test | 7,495 | 1,421 | 8,916 | 55 |

Across all source splits, 381 patches were ambiguous and excluded. The complete classifiable
manifest contains 74,049 records. Positive counts under the sensitivity thresholds are 12,411 at
one pixel, 12,030 at 64 pixels, and 11,512 at 256 pixels.

## Models

### Constant baseline

The sanity floor predicts the selected-training prevalence (0.5) for every patch. Its average
precision therefore equals the natural positive prevalence. It is not a candidate model.

### Handcrafted logistic baseline

The classical baseline extracts twelve fixed NumPy features: luminance moments and quantiles,
dark/bright pixel proportions, horizontal and vertical gradient energy, gradient quantile,
Laplacian energy, and local dark-residual statistics. Feature means and scales are fit on selected
training patches only. A deterministic NumPy logistic head is optimized for 500 full-batch steps.
Coefficients and preprocessing values are stored as non-executable JSON.

### CNN baseline

The CNN contains three `Conv2d → ReLU → MaxPool2d` blocks with 16, 32, and 64 channels, adaptive
average pooling, and a one-logit linear head: 23,649 trainable parameters. It uses
`BCEWithLogitsLoss`, AdamW, gradient clipping, no augmentation, and validation PR-AUC for checkpoint
selection. The reference run used 12 epochs, batch size 64, learning rate 0.001, weight decay
0.0001, and seed 20261130.

Python, NumPy, and PyTorch random generators are seeded, and deterministic PyTorch algorithms are
required. CPU is the reference reproducibility device. `auto` selects CUDA, then MPS, then CPU;
bitwise equality is not claimed across hardware backends. Checkpoints contain tensors and primitive
metadata and are loaded with `torch.load(..., weights_only=True, map_location="cpu")`.

## Metric definitions and test protocol

Precision, recall, and F1 use inclusive `score >= threshold` predictions. Each model's threshold is
selected exclusively on validation by maximum F1; a tie selects the higher, more conservative
threshold. The test population is evaluated once after model and threshold selection.

PR-AUC is non-interpolated average precision:

```text
AP = Σₙ (recallₙ - recallₙ₋₁) × precisionₙ
```

The implementation groups equal scores before accumulating recall, making the result independent
of arbitrary ordering within score ties. The report includes full confusion matrices and up to 20
highest-confidence false positives and false negatives with patch ID, parent group, relative source
path, coordinates, foreground coverage, and score. It never embeds licensed image bytes or absolute
paths.

## Real held-out results

These are observed results from the pinned test population, not target values or synthetic metrics.

| Model | Threshold | Precision | Recall | F1 | PR-AUC |
|---|---:|---:|---:|---:|---:|
| Constant prevalence | 0.5000 | 0.1594 | 1.0000 | 0.2749 | 0.1594 |
| Handcrafted logistic | 0.4567 | 0.9016 | 0.6446 | 0.7517 | 0.8121 |
| CNN | 0.0858 | 0.9303 | 0.8072 | 0.8644 | 0.8934 |

Test confusion matrices:

| Model | TP | FP | TN | FN |
|---|---:|---:|---:|---:|
| Constant prevalence | 1,421 | 7,495 | 0 | 0 |
| Handcrafted logistic | 916 | 100 | 7,395 | 505 |
| CNN | 1,147 | 86 | 7,409 | 274 |

The CNN test PR-AUC exceeds the handcrafted baseline by 0.0813. A deterministic 200-resample
parent-group bootstrap gives a 95% percentile interval of [0.0567, 0.1037]. The bootstrap unit is
the parent `group_id`, never an individual correlated patch.

Validation PR-AUC by CNN epoch was:

| Epoch | Train loss | Validation PR-AUC |
|---:|---:|---:|
| 1 | 0.4402 | 0.6392 |
| 2 | 0.2660 | 0.7206 |
| 3 | 0.1975 | 0.7568 |
| 4 | 0.1135 | 0.8359 |
| 5 | 0.0689 | 0.8718 |
| 6 | 0.0517 | 0.8591 |
| 7 | 0.0493 | 0.8701 |
| 8 | 0.0461 | 0.8916 |
| 9 | 0.0506 | 0.8708 |
| 10 | 0.0372 | **0.9012** |
| 11 | 0.0377 | 0.8887 |
| 12 | 0.0340 | 0.8911 |

Epoch 10 was restored as the best validation checkpoint. The final validation F1/PR-AUC were
0.8509/0.9012 for the CNN and 0.7088/0.7873 for the handcrafted baseline.

## Performance

Reference environment: macOS 15.7.3 arm64, Apple M4, Python 3.11.6, NumPy 2.4.6, Pillow 12.3.0,
PyTorch 2.15.0, deterministic CPU execution.

| Stage | Wall time |
|---|---:|
| Patch derivation, decoding, hashing, and manifest | 23.93 s |
| Selected train + natural validation loading | 15.31 s |
| Handcrafted fit and validation | 10.01 s |
| CNN fit and 12 validation passes | 126.43 s |
| Natural test loading | 3.30 s |
| Combined handcrafted + CNN test inference | 9.60 s |

Combined test inference was 1.077 ms per patch, excluding source decoding and resizing. The full CLI
run took 193.56 seconds. Timing varies with storage cache, system load, PyTorch build, and hardware.

## Reproduction

Install the optional ML dependencies and prepare the pinned source dataset first:

```bash
python -m pip install -e ".[dev,ml]"
structura dataset prepare \
  config/datasets/concrete-crack-segmentation-v1.json \
  --workspace datasets/prepared/concrete-crack-segmentation-v1
```

Run the complete comparison:

```bash
structura vision classifier train \
  datasets/prepared/concrete-crack-segmentation-v1 \
  --output datasets/runs/crack-baseline \
  --epochs 12 \
  --batch-size 64 \
  --device cpu
```

The output directory contains `patches/patches.jsonl`, `patches/patch-report.json`,
`handcrafted-model.json`, `cnn-model.pt`, and `classifier-report.json`. Dataset bytes, generated
manifests, and model weights remain Git-ignored. The implementation and this documented observed
report are versioned; production deployments should store weight artifacts in a content-addressed
model registry.

## Limitations

- This is an in-domain patch benchmark, not evidence of performance on other sites, materials,
  cameras, lighting conditions, or crack morphologies.
- Building/session independence is unknown because the publisher supplies no grouping metadata.
- Neighboring patches and different patches from one parent remain statistically correlated.
- Centered tiling deliberately omits edge remainders; no padding or overlap is introduced.
- JPEG mask artifacts and the 128/64 threshold policy can affect borderline labels.
- High-confidence false positives and false negatives remain; the output is not calibrated as a
  structural-safety probability.
- Patch presence is not crack severity, width, propagation, or a safety conclusion.
- No frontend integration, inference API, segmentation, GLB linkage, or field deployment is part of
  issue #9.
