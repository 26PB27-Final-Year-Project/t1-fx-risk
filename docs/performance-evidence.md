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

## Current UI limit: 20,000 trades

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
