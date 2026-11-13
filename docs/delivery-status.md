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

## Verification

- Full backend: **161 passed**, one existing Starlette/httpx deprecation warning.
- After final review guards: **5 targeted backend checks passed**.
- Chromium: **41 passed**; final changed study/keyboard checks passed again.
- WebKit: initial suite **40 passed / 1 failed**; fixed the keyboard-scroll defect,
  then that test and the final study workflow both passed. The entire suite was
  not repeated after this focused fix.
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
| Fully verified calendar coverage | Route-specific INR FX calendar and subsequently published CAD/JPY years; domestic RTGS/public holidays cannot substitute for these. |
| Complete research experiment suite | Timing-error and replay-cost grids are implemented and the 135-comparison campaign is complete; broader out-of-distribution cohorts and empirical validation remain. |
| Performance at all supported limits | Cold 10,000-trade full validation remains slower; maximum-size training/native solver RSS and large-catalog benchmarks remain. |
| Real settlement validation | Requires anonymized real deadlines, receipts and outcomes; none were supplied. |
| More advanced timing model | Separately calibrated predictive timing and fitted dependence remain extensions. |
| Treasury/accounting expansion | Source booking debits and target receipt credits now have separate conserved cash ledgers. Rolling balances, counterparty receivable accounting and richer repayment policies remain. |
| Securities delivery | Inventory shortages, partial settlement and contractual netting remain outside the model. |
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
