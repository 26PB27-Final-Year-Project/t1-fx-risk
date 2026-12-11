# Current implementation status

This page describes current code. Dated records in verification.md and review.md
are historical evidence and may refer to older settlement currencies or commands.

Implemented: USD guided experiments; typed generation/training/comparison/study
jobs; worker heartbeat, ownership and retry; chronological partitions; risk
training and calibration; empirical route timing; matched funding LP replays;
paired episode intervals; optional feature-group ablations; JSON/CSV exports;
backup/restore and conservative archiving; Linux/macOS/Windows backend CI and
Chromium/Firefox/WebKit browser configuration with locked dependencies.
Dataset validation avoids duplicate normalization while retaining checksum and
financial checks. Dated counterparty history uses indexed lookups without including
future or own-trade outcomes. Both model types have been trained at the UI's
20,000-trade ceiling; see [performance evidence](performance-evidence.md).

The default calendar bundle is `global-2026-2027`. CAD/GBP/JPY have sourced
closures; INR remains an explicitly assumed weekday route there. The opt-in
`global-2026-2027-ccil` bundle adds a sourced CCIL INR list through 2026 only;
its USD/INR route rejects 2027 rather than assuming coverage. Existing immutable
datasets retain old resolved calendars. [Calendar sources](calendars.md)
describes the boundary.

The risk model predicts zero-extra-reserve failure and does not drive the LP.
Timing draws drive scenario requirements. The planning objective and realized
replay costs are different quantities. Synthetic scores and bootstrap intervals
cannot establish real-market accuracy.

Remaining extensions: later published INR/CAD/JPY calendar coverage; separately
calibrated timing classifier and fitted dependence; broader populations
beyond the completed operational/liquidity cohorts; rolling multi-day treasury; full FX receivable
accounting beyond the conserved source/target cash ledgers; securities inventory,
partial settlement and netting; real custodian/settlement validation; public
multi-user deployment, authentication and operations. These are not silently
substituted into the existing financial model.

The [timing-error and replay-cost study](timing-cost-evidence.md) is completed:
135 matched comparisons across 15 synthetic episodes, with verified JSON/CSV outputs.
Two [frozen-model mechanism-shift cohorts](operational-stress-evidence.md) are also
complete, with 30 comparisons and 150 policy runs. [External validation tooling](external-validation.md)
accepts explicitly declared observed records, enforces maturity and the reference
policy, and saves immutable reports. Only synthetic examples have been checked;
the tooling does not establish data authenticity or real-market accuracy.

See [delivery status](delivery-status.md) for checks on the current changes,
[research studies](research-studies.md) for reproducible experiments, and
[workspace maintenance](workspace.md) for safe local storage operations.
