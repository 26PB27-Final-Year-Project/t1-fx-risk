# Timing forecast and replay-cost sensitivity

Completed locally on 13 November 2026. This is a synthetic research result, not
validation against observed bank settlements.

[Follow-up diagnosis and near-deadline cohort](timing-sensitivity-followup.md)
now explain the flat result using saved LP requirements and provide a separate
timing-sensitive experiment. The original study below remains unchanged.

## Frozen experiment

- Study: `run-285b8d83b4fd457c02d5`.
- Source study: `run-cff02938173619418543`; reuse its three datasets (seeds 7, 42,
  101), with 1,000 trades and 30 generated trading days per dataset.
- Evaluation: 15 held-out synthetic episodes, each evaluated under nine settings.
- Budget: USD 15,000; forecast seed 42; 50 timing draws; common-shock weight 0.5.
- Forecast shift: −120, 0, +120 minutes applied to the empirical timing model.
- Replay-cost multiplier: 0.5, 1, 2 applied to bridge/late rates and route fees.
- Five policies: no reserve, half reserve, full reserve, deterministic LP,
  scenario LP. Total: **135 matched comparisons, 675 policy rows, 45 intervals**.
- Backend code hash: `6633973cf3823a47fed91f09d29ea336b674d575c8150f7cc98eae397bde2ae8`.

Both model types were fitted for each dataset with the existing chronological
training, tuning and calibration partitions. No test result selected parameters.
The cost multipliers change realized replay charges, not the LP planning objective.
The forecast shifts change forecasts, not saved actual receipts or deadlines.

## Measured results

Scenario-LP differences against no reserve, averaged across the 15 episodes:

| Forecast shift (minutes) | Cost multiplier | Failures avoided | 95% interval | USD saved | 95% interval |
| --- | --- | --- | --- | --- | --- |
| −120 | 0.5 | 2.133 | 1.600–2.667 | 12.808 | 4.697–23.124 |
| −120 | 1 | 2.133 | 1.600–2.667 | 25.617 | 9.393–46.247 |
| −120 | 2 | 2.133 | 1.600–2.667 | 51.234 | 18.786–92.494 |
| 0 | 0.5 | 2.133 | 1.600–2.667 | 12.808 | 4.697–23.124 |
| 0 | 1 | 2.133 | 1.600–2.667 | 25.617 | 9.393–46.247 |
| 0 | 2 | 2.133 | 1.600–2.667 | 51.234 | 18.786–92.494 |
| +120 | 0.5 | 2.133 | 1.600–2.667 | 12.808 | 4.697–23.124 |
| +120 | 1 | 2.133 | 1.600–2.667 | 25.617 | 9.393–46.247 |
| +120 | 2 | 2.133 | 1.600–2.667 | 51.234 | 18.786–92.494 |

The saved forecast arrival draws changed in **15/15 episodes**, while the saved
scenario-LP reserve allocations changed in **0/15**. Identical failure results
therefore accompany unchanged reserve decisions on the same actual receipts.
The original study alone did not identify why those allocations were insensitive;
the linked follow-up now verifies that all receipt forecasts remained after their
deadlines and the LP inputs were unchanged. Neither study demonstrates superiority
over deterministic LP or establishes robustness on other data. Cost
savings scale with the replay charges in this cohort. All five policies remain
available in the exact CSV; the table selects one policy for readability only.

Intervals resample synthetic episode means 1,000 times with bootstrap seed 42.
These are 15 generated episodes over five shared held-out calendar dates, not 15
independent observed market dates. Each setting has its own interval; the nine
settings do not increase the sample size. Operational and out-of-distribution
stress cohorts and real-data validation remain separate outstanding work.

## Reproduce and inspect

From the repository after normal Python 3.11 setup:

```sh
uv run --no-sync python scripts/research_stress.py --artifacts artifacts/release-study --source-study run-cff02938173619418543
```

The source study and datasets must exist locally. This command never regenerates
datasets. It uses the durable queue, retains successful stage checkpoints and
keys the job by source study, resolved configuration and backend code hash.
Online time/FX validation needs connectivity. An initial sandboxed attempt here
failed the online time check; the successful retry retained that failure record.
For a failed/canceled job, add `--retry-job JOB_ID` using its printed ID. Reusing
the same successful request returns its stored result; changed backend code
creates a new job. The recorded successful retry job is
`job-b3f10e06605446b4a8e5c70c883eb504`.

To verify the completed result and regenerate its exports without network access
or retraining:

```sh
uv run --no-sync python scripts/research_stress.py --artifacts artifacts/release-study --verify-study run-285b8d83b4fd457c02d5
```

Verification passed for all **675 immutable run bundles**, full per-episode grids,
code provenance, consistent scenario inputs except costs, identical saved FX
rates, matched draws across cost/policy settings and unchanged no-reserve events.
The verifier rejects incomplete grids and conflicting pre-existing exports.

Validation: nine focused backend tests passed, including real fixture timing-model
training, grid/export verification, missing-setting rejection, unchanged receipts,
and episode-based intervals. No application UI code changed in this increment.

Exact outputs are stored locally at:

```text
artifacts/release-study/research_exports/run-285b8d83b4fd457c02d5/study.json
artifacts/release-study/research_exports/run-285b8d83b4fd457c02d5/study.csv
```

JSON includes model evaluations, manifests, intervals and run references. CSV
contains 675 per-policy rows. Large generated artifacts remain ignored by Git.
