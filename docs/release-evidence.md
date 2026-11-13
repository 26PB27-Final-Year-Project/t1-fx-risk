# Local research evidence — 13 November 2026

Follow-up: the [completed timing-error and replay-cost grid](timing-cost-evidence.md)
adds 135 comparisons and 675 verified policy results using the same datasets.
The [near-deadline follow-up](timing-sensitivity-followup.md) tests sensitivity
where timing changes can affect reserve decisions. The
[operational/liquidity cohorts](operational-stress-evidence.md) add 30 comparisons
with frozen source models. [Performance evidence](performance-evidence.md) records
the subsequent optimization and successful training at 20,000 trades.

Live historical reference FX was used for new, separately stored datasets.
The study contains 3,000 synthetic trades over 30 generated trading days per seed
(7, 42, 101), 15 held-out synthetic episodes, USD 0/15,000 budgets, shared-shock
weights 0/1, one forecast seed and 50 timing draws. Sixty matched comparisons
produced 300 policy rows. Both models and four risk feature variants were fitted
for each dataset. No test outcomes selected hyperparameters.

Study ID: `run-cff02938173619418543`. Local artifacts are under
`artifacts/release-study/`; they are intentionally not committed. JSON contains
resolved configurations, manifests, frozen evaluations, intervals and run references.

| Shared shock | Mean failures avoided | 95% interval | Mean USD saved | 95% interval |
| --- | --- | --- | --- | --- |
| 0.0 | 2.133 | 1.600 to 2.667 | 25.617 | 9.393 to 46.247 |
| 1.0 | 2.133 | 1.600 to 2.667 | 25.617 | 9.393 to 46.247 |

Differences are against no reserve on matched episodes. These are generator-specific
results, not evidence of bank deployment accuracy. Equal policy aggregates do not
identify a cause. Examine saved receipts, allocations and outcomes before explaining
why policies coincide. The study does not establish scenario-LP superiority over
deterministic LP or validate fitted dependence.

Reproduce with Python 3.11 after setup:

```sh
uv run --no-sync python scripts/research_release.py --artifacts artifacts/release-study --start-date 2026-08-24
```

The explicit dates are a frozen research configuration, not application defaults.
Changes to code/provider snapshots create new artifact identities. Keep the saved
rates and bundles when reproducing exact results.

## Loading measurements

Historical baseline before the validation optimization: existing 10,000-trade
dataset, macOS arm64, Python 3.11.16. Three instrumented reads:

| Operation | First read (s) | Subsequent reads (s) | Peak Python allocations (MiB) |
| --- | --- | --- | --- |
| dataset_catalog | 0.461 | 0.065, 0.063 | 46.1 |
| eligibility_dataset_read | 41.485 | 0.593, 0.554 | 400.2 |

Tracemalloc overhead is included. These are Python allocations, not native process RSS. OS caches were not flushed. Cold full validation remains a performance limitation; checksums and financial validation were not weakened.
