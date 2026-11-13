# Repeatable research studies

See the [completed timing/cost campaign](timing-cost-evidence.md) for a reproducible
command, exact configuration, measured results and local export paths.
The [near-deadline follow-up](timing-sensitivity-followup.md) explains flat timing
results and records a separate synthetic cohort with mixed receipt probabilities.

The dashboard's **Experiments → Research study** runs all held-out days from up to
five saved datasets, with independent training for each dataset. Select datasets,
USD budgets, forecast seeds, common-shock weights and timing draws. Forecast-error grids shift the saved timing distribution by -1440 to +1440 minutes without changing actual receipts. Replay-cost multipliers (0–10) scale bridge/late rates and whole-minor-unit route fees; they do not retune the LP planning surrogate. Each setting receives separate uncertainty estimates. The worker
limits a study to 240 matched comparisons and checkpoints each completed one.
Refresh preserves the job; cancellation takes effect between stages. Retry keeps
successful models/comparisons. A changed code hash requires a new study.

Download Study JSON for model evaluation, manifests, configuration, provenance and
paired intervals. Study CSV contains exact per-policy outcomes and differences
from no reserve. Immutable run references retain FX quotes and timing draws.
New studies also save timing-sensitivity diagnostics, shown in the research view:
whether timing shifts changed forecasts, cash deficits and reserve allocations.
Other settings are held fixed for those checks. Identical results and solver
fallbacks are described from saved evidence, not treated as proof of robustness.

## What the intervals mean

For each policy, budget and common-shock setting, subtract the no-reserve outcome
on the same episode. Average forecast repeats within each dataset/test episode.
Resample these paired episode means 1,000 times using seed 42 and report the 2.5th
and 97.5th percentiles. Positive differences mean fewer failures or lower cost.
One episode has no interval; fewer than ten episodes are flagged as weak evidence.

This measures variation under the synthetic generator. Different dataset seeds
provide independent generated episodes, not additional observed market days.
Changing timing seeds alone does not increase the independent sample size. Keep
different stress families in separate studies if the target is a within-family
estimate. Do not interpret pooled estimates as real-bank efficacy.

## Suggested study protocol

1. Freeze a hypothesis and budgets before inspecting test outcomes.
2. Generate at least three seeds with identical dates and assumptions; increase
   held-out day coverage rather than only increasing trades on one day.
3. Compare no/half/full reserve, deterministic LP and scenario LP with the same
   trades, decision time, rates and scenario draws for each matched comparison.
4. Repeat with predeclared low/high liquidity and operational-stress assumptions.
5. Compare common-shock weights 0, 0.5 and 1 in separate reported strata.
6. Report failures, failed exposure, reserve usage, planning objective and replay
   costs separately. Include negative/identical results and confidence intervals.
7. Archive configuration, exports, code revision and software checks. Synthetic
   scores cannot validate a real-world deployment.

Optional feature-group ablations refit four variants: all features, without cash
coverage, without counterparty history, and without lifecycle state. Each variant
uses tuning-only candidate selection and separate calibration. Test outcomes never
select a variant for deployment. Timing-error and replay-cost grids are available; real-data validation still needs external observations.
