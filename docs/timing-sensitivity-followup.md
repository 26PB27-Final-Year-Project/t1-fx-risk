# Timing sensitivity: diagnosis and a separate near-deadline cohort

Recorded on 13 November 2026. This follow-up explains the original flat result,
adds a separate synthetic timing-sensitive cohort and fixes research-verification
gaps. It does not alter the default generator, existing datasets, saved models or
the LP's economic objective.

## Why the original allocations did not change

For study `run-285b8d83b4fd457c02d5`, saved artifacts establish that:

- All 15 episodes had receipt-after-target probabilities of 1 for every evaluated
  forecast under all three timing shifts.
- Arrival timestamps changed, but the saved LP requirement vectors did not.
- Reserve allocations consequently remained unchanged in the measured runs.

For example, an expected receipt was on 22 October at 13:00 UTC while payment was
due on 21 October at 20:00 UTC. A two-hour shift cannot bridge that gap. The
configured FX value lag and joint calendars are distinct from the securities T+1
deadline. An unchanged result here is valid; forcing different allocations would
misrepresent the simulation.

New study records include `timing_sensitivity`. The research UI displays the
recorded number of episodes with changed forecasts, requirements and allocations,
plus explanations supported by those artifacts. Comparisons hold budget, forecast
seed, shock weight and cost multiplier fixed before measuring timing changes.
Older immutable study JSON is preserved; the offline verifier can derive its
diagnostics without rewriting the record.

## Predeclared alternative cohort

The runner published its design before generation. For the same source seeds
(7, 42, 101), 1,000 trades and 30 trading days per seed, it created **new** datasets
with explicitly labelled route overrides:

- FX expected receipt on the next joint settlement business day at 15:00 in
  America/New_York.
- Existing calendar closures, start dates, opening-cash fractions and operational
  assumptions retained.
- USD 15,000 budget; forecast seed 42; 50 draws; shared-delay weight 0.5.
- Timing shifts −120 / 0 / +120 minutes; replay costs 0.5 / 1 / 2 times baseline.

This is a synthetic near-deadline experiment, **not** a replacement spot-FX market
convention. No test outcome was used to choose these values or tune a model.
The question was whether changing arrival forecasts can affect requirements and
reserves when arrivals are close enough to payment deadlines.

| Artifact | ID |
| --- | --- |
| Source study | `run-cff02938173619418543` |
| Frozen design | `run-cec8c0eedd8abe2ebfc7` |
| Completed study | `run-7d2e1aecd256afed2f85` |
| Design-to-result link | `run-78308883efcd978d6487` |
| Seed 7 dataset | `dataset-0d16f0f8ff4d642441a4` |
| Seed 42 dataset | `dataset-7b16532434ca1c1deccd` |
| Seed 101 dataset | `dataset-a8262e481ba28bb7fa5f` |

The frozen design stores source configurations; the completion link records the
new dataset IDs actually evaluated. Backend code hash:
`c7c63b9895316e6c4c7a4034c04fa10cb3574d1cc6fb818aee20776efebbd9dc`.

## Results, including the negative findings

All **135 comparisons / 675 policy rows** completed. Forecasts, cash-shortfall
requirements and reserve allocations each changed in **15 of 15 episodes**.
Every episode had some non-degenerate receipt probabilities. None had all forecast
receipts after the deadline across the entire grid.

At the baseline replay-cost multiplier of 1, scenario-LP results were:

| Forecast shift | Mean reserve used (USD) | Mean replay cost (USD) | Mean USD saved vs no reserve | 95% interval for USD saved |
| --- | --- | --- | --- | --- |
| −120 minutes | 861.191 | 73.099 | 0.119 | −0.341 to 0.766 |
| 0 minutes | 14,158.217 | 83.860 | −10.642 | −11.984 to −9.120 |
| +120 minutes | 15,000.000 | 84.593 | −11.375 | −12.483 to −10.096 |

No-reserve mean replay cost was USD 73.218. All three forecast settings avoided
0.067 failures per episode on average (95% interval 0 to 0.200). Changing reserves
did not change the failure count between those settings in this cohort.

The saved components explain the cost differences: mean bridge cost rose from
USD 0.715 to 11.476 to 12.209, while mean late cost stayed at USD 58.718 and route
fees at USD 13.667. The larger reserves therefore incurred additional financing
cost without further late-cost savings in these replays. The LP minimizes its
planning surrogate; it does not guarantee lower realized replay cost. Negative
savings remain in the UI, JSON and CSV.

Intervals resample 15 synthetic episodes across five shared held-out calendar
dates, not real-world market observations. This demonstrates model sensitivity,
not policy superiority or general real-market accuracy. All cost levels and all
five policies remain in the complete export.

## Verification fixes

The verifier now checks all configured datasets and held-out episodes, every
budget/seed/shock/timing/cost/policy combination, run provenance, replay metrics,
actual cost scaling, no-reserve deltas, reference IDs and recomputed intervals.
It also checks unchanged scenario inputs, shared FX rates and matched timing draws.

It accepts recorded optimizer fallbacks as the relevant requested policy family
while retaining their actual fallback identity and smaller sample size in reports.
Budget/seed-only variation cannot be reported as timing sensitivity. Missing
episodes, forged metrics and inconsistent deltas are rejected even if a report
has internally valid content checksums.

Both complete studies passed the strengthened verifier (675 run bundles each).
The full backend suite passed 166 tests before final verifier review; four focused
verifier tests passed after review, including real timing training, multi-setting
grids, mixed solver fallbacks, whole-episode omission and forged-result rejection.
TypeScript/production build and the research workflow in Chromium and WebKit passed.
Independent review confirmed the fixes and reran all four verifier tests successfully.

## Reproduce and inspect

From the repository with normal Python 3.11 setup and the source artifacts present:

```sh
# Inspect assumptions without generating anything.
uv run --no-sync python scripts/research_boundary.py --artifacts artifacts/release-study --source-study run-cff02938173619418543 --plan

# Explicitly generate the separate cohort and execute the bounded study.
uv run --no-sync python scripts/research_boundary.py --artifacts artifacts/release-study --source-study run-cff02938173619418543

# Verify and export the recorded completed study offline, without regenerating data.
uv run --no-sync python scripts/research_stress.py --artifacts artifacts/release-study --verify-study run-7d2e1aecd256afed2f85
```

Generation uses saved reference quotes where cached and otherwise requires the FX
provider; execution also checks online time. The queue preserves completed model
and comparison checkpoints; `--retry-job JOB_ID` retries an unchanged failed job.
Changed backend code/configuration creates a different research identity.

To inspect the saved study through the dashboard, start it with this artifact
directory, then open **Experiments → Research study → Saved study**:

```sh
uv run --no-sync python -m t1fx.cli --artifacts artifacts/release-study start
```

Choose the study ending `ed2f85`. Its timing diagnostics and JSON/CSV downloads
are available there. Stop an existing server using the same port before starting
this separate research workspace.

Exports are local and excluded from Git:

```text
artifacts/release-study/research_exports/run-7d2e1aecd256afed2f85/study.json
artifacts/release-study/research_exports/run-7d2e1aecd256afed2f85/study.csv
```

Broader operational and out-of-distribution cohorts, real-data validation and the
other extensions in [delivery status](delivery-status.md) remain separate work.
