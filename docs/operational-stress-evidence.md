# Frozen-model operational and liquidity studies

Two predeclared synthetic cohort families were run on 13 November 2026, reusing
the original risk and timing models from `run-cff02938173619418543`. Neither model
type was retrained, recalibrated or selected using shifted outcomes.

Each family has three dataset seeds (7, 42, 101), 1,000 trades per seed, 30
generated trading days and 15 held-out episodes across five shared calendar dates.
Funding uses USD 15,000, forecast seed 42, 50 draws and shared-delay weight 0.5.
Each family produced 15 comparisons and 75 policy rows. Both together have 150
validated run bundles.

| Family | Changes from source configuration | Study ID |
| --- | --- | --- |
| Liquidity | Opening-cash fraction 0.5; funding-stress rate 0.3 | `run-87e35610f8a839170ddf` |
| Operational | Late-confirmation and SSI-mismatch rates 0.25; missed FX cutoff 0.3; missing FX receipts 0.15; late-credit maximum 480 minutes | `run-94376ce40e32fc6475b3` |

The frozen design is `run-cdc258d0087486324ca5`. Seeds, dates and other assumptions
stay fixed; named random streams isolate declared mechanism changes. The source
and shifted datasets remain separate immutable artifacts.

## Funding outcomes

Scenario-LP differences from the matched no-reserve replay:

| Family | Mean failures avoided | 95% interval | Mean USD saved | 95% interval |
| --- | --- | --- | --- | --- |
| Liquidity | 0.533 | 0.267–0.867 | −0.349 | −6.000–7.082 |
| Operational | 1.200 | 0.733–1.733 | 22.993 | 3.894–46.984 |

Negative savings remain in the output. Intervals resample synthetic episode means;
they do not establish real-bank effectiveness. The liquidity cohort provides no
clear cost saving in this sample. These comparisons do not select a policy or
model for deployment.

## Frozen risk-model evaluation

Each source model was scored on its corresponding shifted test partition only:

| Family | Source model suffix | Test trades | Brier | ROC-AUC | PR-AUC |
| --- | --- | --- | --- | --- | --- |
| Liquidity | `16adb` | 165 | 0.181 | 0.820 | 0.852 |
| Liquidity | `ba087` | 165 | 0.217 | 0.822 | 0.830 |
| Liquidity | `32851` | 165 | 0.250 | 0.752 | 0.791 |
| Operational | `16adb` | 165 | 0.092 | 0.928 | 0.928 |
| Operational | `ba087` | 165 | 0.121 | 0.919 | 0.910 |
| Operational | `32851` | 165 | 0.062 | 0.963 | 0.960 |

The JSON includes complete model IDs, frozen-bundle hashes, dataset identities,
logistic baseline metrics, calibration bins, intervals and exact policy results.
Risk scores predict zero-extra-reserve failures; they do not drive the funding LP.

## Reproduce

With the source study present locally:

```sh
uv run --no-sync python scripts/research_ood.py --artifacts artifacts/release-study --source-study run-cff02938173619418543
```

The script publishes the design before generation, creates separate datasets,
loads existing models, checks compatibility, runs comparisons, validates output
checksums and exports JSON/CSV under `artifacts/release-study/research_exports/`.
It does not install dependencies or change original data. Historical FX/time
providers may be required. The generated artifacts are ignored by Git.

This completes these two bounded mechanism-shift cohorts. More counterparties,
markets, date ranges and genuine settlement observations remain additional
validation populations, not conclusions that can be inferred from this run.
