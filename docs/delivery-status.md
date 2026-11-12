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
| Complete research experiment suite | Timing-error studies, broader stress/cost grids and out-of-distribution studies beyond the executed budget/shared-shock/feature comparisons. |
| Performance at all supported limits | Cold 10,000-trade full validation remains slower; maximum-size training/native solver RSS and large-catalog benchmarks remain. |
| Real settlement validation | Requires anonymized real deadlines, receipts and outcomes; none were supplied. |
| More advanced timing model | Separately calibrated predictive timing and fitted dependence remain extensions. |
| Treasury/accounting expansion | Rolling balances, full source/target FX ledgers and richer repayment policies require new financial contracts and invariants. |
| Securities delivery | Inventory shortages, partial settlement and contractual netting remain outside the model. |
| Public deployment | Authentication, user isolation, quotas, TLS deployment and operational monitoring are not implemented or deployed. |
| Cross-platform release acceptance | Remote OS CI and local Firefox launch need confirmation; this work ran on macOS. |

The application remains a single-operator synthetic research system. The remaining
extensions were not represented as completed fixes or silently approximated.
