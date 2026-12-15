# Research release delivery — 13 November 2026

Changes after `1665840` are committed locally. No push, merge or deployment was
performed. Existing artifacts and the pre-existing untracked `output/` directory
were preserved. New live study artifacts are in `artifacts/release-study/`.

## Implemented and checked

- Versioned CAD/GBP/JPY closure calendars through 2027; immutable old bundles remain
  supported. INR is explicitly an assumption, not advertised as verified.
- Resumable multi-dataset research studies in the existing SQLite queue, with
  bounded work, model training, checkpoints, shared compatibility validation,
  progress, cancellation, retry, UI refresh recovery and JSON/CSV downloads.
- Paired funding bootstrap intervals that average forecast repeats before sampling
  synthetic episodes. Small cohorts are flagged rather than overclaimed.
- Optional refitted feature-group ablations with training-only preprocessing,
  tuning-only selection and separate calibration. No test-based deployment choice.
- Verified offline backups, restore into a new directory, inventory and conservative
  reference-aware archiving. No existing data was deleted.
- Lazy experiment loading and split chart/control/runtime bundles. Largest JS
  chunk approximately 373 kB; the oversized-chunk build warning is resolved.
- Chromium/Firefox/WebKit configuration and CI browser installation; explicit
  keyboard scrolling fixes WebKit's focused-table behavior.
- Reproducible dataset loading benchmark and live-provider three-seed research
  procedure. See [measured evidence](release-evidence.md).
- Updated README, calendar sources, research, workspace and implementation guides.
- Exact normalized-table comparison and indexed dated-history features reduce
  repeated dataset/training work while retaining financial and chronological checks.
- Both models trained on 20,000 trades, with recorded wall time and native process
  peak memory. See [performance evidence](performance-evidence.md).
- Frozen-model operational/liquidity cohorts completed 30 matched comparisons and
  150 policy runs. Negative cost results are retained in the
  [recorded evidence](operational-stress-evidence.md).
- A validated CLI for [external observations](external-validation.md), with source
  attestations, mature reference-policy labels, frozen-model scoring and immutable
  outputs. Only synthetic example data has been evaluated.
- Dataset selectors show a short artifact identifier alongside the readable name,
  so releases with the same date, trade count and seed can be distinguished.

## Verification

- Calendar bundle update, 11 December 2026: **174 passed, 1 skipped**; production
  frontend build passed. The focused INR sourced-calendar test covers a published
  closure, a substitute closure, an open weekday, unpublished-year rejection and
  preservation of the original assumption bundle.
- Public CI check, 11 December 2026: GitHub Actions `engine` run 46448355995 on
  `03e2006` succeeded for Ubuntu, Windows, macOS and dashboard browser jobs; see
  [CI verification](ci-verification-2026-12-11.md).
- 100,000-trade capacity check, 11 December 2026: a separate synthetic artifact
  completed the prescribed three-repeat benchmark and both model publications;
  see [performance evidence](performance-evidence.md). Peak RSS was unavailable
  on the measured host and is explicitly recorded as such.

- Full backend: **173 passed**, one existing Starlette/httpx deprecation warning.
- After final external-input and workspace guards: **8 targeted checks passed**.
- Browser acceptance uses separate workspaces per browser. The final full
  Chromium/WebKit run passed **82 checks**; two checks still expected the old
  dataset label. Their selectors were updated and **both focused reruns passed**.
  All 84 checks have therefore passed against the updated interface, though the
  whole suite was not repeated after that test-only selector correction.
  Coverage includes duplicate dataset names, selection across refresh, real model
  training, research studies, failure recovery, compatibility and exports.
- Firefox: browser installation succeeded, but launch failed with “Could not find
  profile folder” on this macOS environment, including a direct `/private/tmp`
  retry. No Firefox acceptance pass is claimed. CI execution remains unverified.
- TypeScript and production build passed after the final frontend changes.
- Live providers: three new dataset seeds, both model types and feature ablations,
  15 held-out episodes, 60 comparisons and 300 policy rows completed.
- Task diff reviewed directly. A delegated independent review could not complete
  because that agent hit its usage limit; no independent review approval is claimed.

## Still incomplete

| Item | Remaining work / reason |
| --- | --- |
| Fully verified calendar coverage | CCIL-published INR closures are implemented through 2026 in the opt-in `global-2026-2027-ccil` bundle. Later INR/CAD/JPY years still need published primary-source coverage; domestic RTGS/public holidays cannot substitute. |
| Broader research populations | Timing/cost, near-deadline, liquidity and operational campaigns are complete. More populations, market periods and independent empirical validation remain. |
| Performance at all supported limits | UI-limit 20,000-trade and CLI-limit 100,000-trade training are measured. Cold full validation still costs substantially more than cached access; dashboard input remains capped at 20,000 trades. |
| Real settlement validation | Import/evaluation tooling is implemented. Authentic anonymized deadlines, observations and reference-policy outcomes have not been supplied; synthetic examples cannot establish empirical validity. |
| More advanced timing model | `calibrated-route-timing-v1` and `fitted-timing-dependence-v1` are implemented with out-of-sample calibration and shared route-shock dependence. Empirical fit against external non-synthetic settlement logs remains open. |
| Treasury/accounting expansion | Conserved source/target cash ledgers, rolling multi-day balances (`rolling_treasury`), `on-settlement-v1`/`above-buffer-v1` repayment policies and cost-aligned LP coefficients are implemented. Counterparty receivable accounting remains outside the model. |
| Securities delivery | Opt-in `inventory-v1` security balances, shortages, partial settlement (`partial_fill_allowed`) and pool-level netting (`netting_enabled`) are implemented with conserved security ledgers (`assumed-available` remains the default comparison mode). |
| Public deployment | Authentication, user isolation, quotas, TLS deployment and operational monitoring are not implemented or deployed. |
| Cross-platform release acceptance | Remote OS CI and local Firefox launch need confirmation; this work ran on macOS. |

The application remains a single-operator synthetic research system. The remaining
extensions were not represented as completed fixes or silently approximated.

## Follow-up implementation

Commit `8819c5f` adds bounded timing-error (-1440 to +1440 minute) and replay-cost
(0–10×) study grids. Saved timing bundles and actual receipt events are unchanged;
confidence intervals are stratified by setting. Costs remain distinct from the
LP planning surrogate. A new source ledger debits prefunded FX commitments at
booking; the existing target ledger credits receipts. Separate conservation checks
run on both. Funding exposes final source balances with explicit replay labeling.

Verification: **163 backend tests passed**, frontend typecheck/build passed, and
**six Chromium/WebKit acceptance checks passed**, including the new grids. The
multi-browser acceptance test now selects its fixture explicitly rather than
assuming another browser has not created research outputs on the shared server.

These additions do not complete the remaining advanced model, rolling treasury,
securities, real-data, deployment or external verification items in the table.

## Completed follow-up: timing-error and replay-cost evidence

The [recorded campaign](timing-cost-evidence.md) completed 135 matched comparisons,
675 policy rows and 45 interval estimates. All immutable runs and matched inputs
were verified, and JSON/CSV exports were saved locally. The reproducible runner
supports checkpoint retry and includes backend code identity in its job key.
This completes that bounded research item, not the entire experiment suite.

## Timing-study diagnosis and verification follow-up

[The follow-up](timing-sensitivity-followup.md) explains the original flat result
from saved forecasts and unchanged LP inputs. A separately labelled near-deadline
cohort completed another 135 comparisons / 675 policy rows; requirements and
reserves changed in all 15 episodes. Negative cost findings are retained.
Study verification now covers the full grid and all held-out episodes, metrics,
deltas, intervals and valid partial fallbacks. The research UI shows the recorded
diagnostics. Original default routes and immutable datasets were not rewritten.
