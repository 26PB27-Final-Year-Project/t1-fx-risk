# Evaluating externally supplied observations

The project can now score a labelled observation file with an existing frozen risk
model. This is a researcher CLI workflow. It does not train on the supplied labels,
recalibrate probabilities, select thresholds, move money, or establish that a data
source is authentic.

## What data is suitable

Use pseudonymous records with actual trade availability, contractual deadlines,
observable instruction/SSI state, remaining obligations and cash balances at each
decision time. Supply the eventual settlement timestamp (or null for no observed
settlement) and the time by which the deadline outcome was known.

The model's target is failure under **zero extra reserve**. A post-funding outcome
is a different target and must not be substituted. The file must explicitly
declare `reference_policy_id: "fixed-0"`, `zero_extra_reserve_confirmed: true`, and
`observation_timestamps_confirmed: true`. These are operator attestations, not
independent evidence. If the funding policy is unknown, do not use this evaluator
to claim reference-policy accuracy.

The JSON contains a source description, namespace, origin and trade records.
Each trade uses the existing `Trade` contract, a list of observations and its
outcome. Monetary amounts are integer minor units. Timestamp fields must include
a UTC offset. Deadline-distance features are calculated from timestamps; users
cannot submit their own precomputed time-to-deadline values.

Supported origin labels:

- `synthetic_example`: generated observations used to test the workflow.
- `operator_declared_observed`: the operator says the observations came from an
  external source. The report still records `independently_verified_source: false`.

## Create an example and evaluate it

Use an existing dataset and its compatible saved model. The commands below show
the local research artifacts created in this repository:

```sh
uv run --no-sync python -m t1fx.cli --artifacts artifacts/release-study write-external-example --dataset dataset-2c77db1977cc9c07eb77 --output artifacts/release-study/my-observations.json

uv run --no-sync python -m t1fx.cli --artifacts artifacts/release-study evaluate-external --input artifacts/release-study/my-observations.json --model model-cb2f2ba2c3856a316adb
```

The example writer refuses to overwrite an existing file. Replace the example
records with properly sourced observations before declaring observed origin.
Changing the origin field alone does not turn generated data into observed data.
The scoring command checks online UTC time to reject labels that have not matured.
The example IDs above are local artifacts, not files distributed in Git.

Results are immutable JSON bundles under
`artifacts/release-study/external_validations/runs/<validation_id>/`:

| File | Contents |
| --- | --- |
| `report.json` | Provenance, model/input hashes, Brier score, log loss, PR-AUC, ROC-AUC where defined, reliability, alert metrics, intervals and feature-shift descriptions |
| `predictions.json` | Probabilities, reference-policy status and Tree SHAP explanations |
| `input.json` | The exact validated input, including its declared source |
| `manifest.json` | Content identity and checksums |

## Guarantees and limits

- The existing model enforces feature schema, settlement currency and calibration
  label maturity. Observations from the fitting period are rejected.
- Duplicate trades/observation times, inconsistent failure labels, unknown fields,
  future outcomes, conflicting balances at the same pool/time and impossible
  remaining amounts are rejected. Provenance confirmations require actual JSON
  booleans, not numbers or strings.
- External trade and counterparty IDs are namespaced. They are treated as new
  counterparties relative to the synthetic training history, with its frozen
  cold-start prior. Real counterparty history is not invented.
- Each trade has total metric weight one across its observations. Uncertainty is
  grouped by the UTC contractual-deadline date; few dates are weak evidence.
- Feature-shift statistics compare values with training preprocessing. A value
  beyond three training scales is descriptive, not a calibrated drift test.
- Limits are 20,000 trades, 40,000 observations and 100 MiB of CLI input.
- Input records stay in the selected local artifact directory. Use only data you
  may process and pseudonymous identifiers; no external upload is required.

The checked local example is `run-59a56ca169f245f1c869`, with 165 synthetic trades.
No genuine bank records have been supplied or validated. This implementation
completes the evaluation tooling, not empirical validation of a real settlement
population.

## Validation status and readiness gate

Synthetic data is used only for internal verification: pipeline mechanics,
point-in-time feature joins, feature engineering, and model behaviour under
declared stress scenarios. Describe resulting outputs as **synthetic benchmarks**
or **simulation stress tests**. They are not empirical validation.

External, out-of-sample real-market performance is **deferred and unverified**
until an authorised custodian extract is evaluated with a written provenance
record. Before accepting an `operator_declared_observed` file, retain a note that
states who supplied it, how identifiers were pseudonymised, the extraction date,
and the frozen model ID and content hash created before that extract.

The future extract must contain the existing top-level source description,
namespace, origin, `reference_policy_id: "fixed-0"`, and the two boolean
confirmations. Each pseudonymous trade must provide the existing `Trade` fields,
decision-time observations, and one actual outcome. Amounts must be integer minor
units; timestamps must include UTC offsets; decision times must precede contractual
deadlines; cash, instruction, SSI and remaining-obligation values must be those
known at the observation time. Prefunded trades and post-funding outcomes do not
qualify as fixed-0 labels. These requirements let the existing evaluator run
immediately without retraining, recalibration, or threshold selection.
