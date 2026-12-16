# Measured validation and training performance

Recorded locally on macOS arm64 with Python 3.11.16. Numbers describe this machine
and these artifacts, not a service-level guarantee.

## Improvements

Dataset validation previously normalized table rows twice and serialized the
Parquet representation again solely to compare hashes. It now normalizes each
representation once, checks the JSON canonical identity and compares the normalized
Parquet values exactly. Floating-point signed zero remains distinct, as it is in
the canonical JSON hash. File checksums, schemas, cash conservation, references and
partition embargo checks are retained.

Feature construction previously scanned all dated history for each observation.
It now builds sorted prefix counts once per feature matrix and uses indexed
lookups. Tests compare results against the original scan across duplicate IDs,
boundary timestamps and timezone offsets. Outcomes at or after an observation,
and the observed trade's own outcomes, remain excluded.

## Existing 10,000-trade artifact

Dataset `dataset-3cd932e75e209fe863ca`, same benchmark with tracemalloc enabled:

| Operation | Previous first read | New first read | New subsequent reads |
| --- | --- | --- | --- |
| Catalog entry | 0.461 s | 0.467 s | 0.064, 0.063 s |
| Full eligibility validation | 41.485 s | 28.485 s | 0.516, 0.511 s |

Cold instrumented validation improved by about 31%. These runs did not flush OS
disk caches. Tracemalloc adds substantial overhead; these are not uninstrumented
page-load timings. Peak Python allocations remained about 400 MiB.

## Historical UI limit: 20,000 trades

New separate dataset `dataset-c890a4d7013b88aa70a7` contains 20,000 trades across
30 generated trading days, with JSON and Parquet. Existing data was preserved.

| Operation | Measured result |
| --- | --- |
| First catalog entry | 0.909 s |
| Subsequent catalog entries | 0.125, 0.121 s |
| First full validation, instrumented | 54.916 s |
| Subsequent eligibility reads | 1.145, 1.114 s |
| Timing-model training, no tracemalloc | 8.254 s |
| Risk-model training, no tracemalloc | 14.216 s |
| Process-lifetime peak resident memory | 1,893,138,432 bytes (about 1.76 GiB) |

The resident-memory figure includes native allocations and all earlier generation,
validation and training in the process. It is **not** incremental risk-model memory.
The saved models are `timing-3de8832cf565ad2d7021` and
`model-0219fdd74860c70fbb7f`.

## Reproduce the measurement

```sh
uv run --no-sync python -m t1fx.cli --artifacts artifacts/release-study benchmark --dataset dataset-c890a4d7013b88aa70a7 --repeats 3 --profile-training --output artifacts/release-study/benchmark-capacity-rerun.json
```

`--profile-training` explicitly fits and publishes both model bundles. Omit it for
read-only catalog/validation measurements. The benchmark records code hash,
dependencies and platform. Kernel peak RSS is available on macOS/Linux; other
platforms return an explicit unavailable value. Training stress evaluation can
require dated FX data. Use a fresh CLI process when comparing application caches.

This covers the UI's 20,000-trade ceiling. The lower-level generator's 100,000-trade
ceiling and very large artifact catalogs have not been capacity-tested, and cold
full validation remains materially slower than cached access.

## 100,000-trade CLI capacity run — 11 December 2026

Synthetic dataset `dataset-78a05de5197ea57178ba` was generated in the separate
`capacity-artifacts-v2/` directory, then benchmarked three times per read operation
on Windows 10 (build 26300), Python 3.11.18, NumPy 2.4.6, SciPy 1.17.1 and Pydantic
2.14.1. Both models published successfully: `timing-c4d0a90326b4cd3f6d74` and
`model-ae9b247b81c8501d5c36`.

| Operation | First run | Later runs | Median |
| --- | ---: | ---: | ---: |
| Metadata-only catalogue | 0.0013 s | 0.0007, 0.0005 s | 0.0007 s |
| Full eligibility read | 69.206 s | 3.010, 2.957 s | 3.010 s |
| Timing training | 363.508 s | — | — |
| Risk training | 361.638 s | — | — |

The immutable evidence is `capacity-artifacts-v2/benchmark-100k.json`; its code
hash is `148d7f7ca8944663cc5eefe1aaf8ccd8967c01228d094ec3b78be92433206ad4`.
This host did not expose peak RSS to the benchmark process, so memory is recorded
as unavailable rather than estimated. The result verifies the 100,000-trade CLI
limit.

## Post-optimization 20,000- and 50,000-trade measurements (UI limit raised to 50,000)

After optimizing:
- `TimingModel` (`bisect` numeric delay lookups instead of per-leg `datetime` sorting, exact $O(M \log M)$ pair covariance instead of $O(M^2)$, and removal of duplicate `support()` scoring),
- `funding.py` (`Bucket` grouping without repeated Pydantic equality checks, invariant scenario trade-movement reuse across arrival draws, and direct `coo_matrix` construction),
- `table_contracts.py` & `datasets.py` (cached timestamp normalization, single-pass canonical JSON hashing, Parquet round-trip comparison without triple JSON serialization, and verified release registration),
- `features.py` & `generation.py` (cached feature/snapshot timestamp checks and `struct.unpack` RNG seeding), and
- `api.py` (bounded LRU indexing of run trades + `GZipMiddleware`),

the same macOS arm64 Python 3.11.16 machine (using frozen reference FX quotes) measured:

| Operation | 20k baseline | 20k optimized | 50k optimized |
| --- | ---: | ---: | ---: |
| Dataset generation (`generate_release`) | 20.741 s | 15.089 s | 39.901 s |
| Warm validation (`reuse_verified=True`) | — | 0.102 s | 0.245 s |
| FX timing training (`fitted-timing-dependence-v1`) | 14.723 s | 0.636 s | 1.912 s |
| Risk model training (`train_model`) | 13.842 s | 12.792 s | 34.744 s |
| Single-day comparison (`run_comparison`, 200 draws) | 9.135 s | 3.569 s | 9.741 s |
| Trades API (`/trades`, cached repeat) | — | 0.003 s | 0.004 s |
| Process peak RSS | 1,903.7 MiB | 1,911.2 MiB | 3,129.8 MiB |

Based on the ~3.06 GiB peak RSS and ~40 s generation / ~10 s replay latency at 50,000 trades, the interactive dashboard & workflow ceiling (`WorkflowRequest` and frontend form bounds) is set to **50,000 trades** to fit safely within a 2 OCPU / 12 GB RAM Oracle Cloud Ampere A1 server while the CLI generator retains its 100,000-trade ceiling.
