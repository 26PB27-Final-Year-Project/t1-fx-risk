# Current implementation status

This page describes current code. Dated records in verification.md and review.md
are historical evidence and may refer to older settlement currencies or commands.

Implemented: USD guided experiments; typed generation/training/comparison/study
jobs; worker heartbeat, ownership and retry; chronological partitions; risk
training and calibration; empirical route timing; matched funding LP replays;
paired episode intervals; optional feature-group ablations; JSON/CSV exports;
backup/restore and conservative archiving; Linux/macOS/Windows backend CI and
Chromium/Firefox/WebKit browser configuration with locked dependencies.

The default calendar bundle is global-2026-2027. CAD/GBP/JPY have sourced closures;
INR is an explicitly assumed weekday route. Existing immutable datasets retain
old resolved calendars. [Calendar sources](calendars.md) describes the boundary.

The risk model predicts zero-extra-reserve failure and does not drive the LP.
Timing draws drive scenario requirements. The planning objective and realized
replay costs are different quantities. Synthetic scores and bootstrap intervals
cannot establish real-market accuracy.

Remaining extensions: verified INR FX calendar; later published calendar coverage;
separately calibrated timing classifier and fitted dependence; timing-error study;
rolling multi-day treasury; complete two-currency FX ledgers; securities inventory,
partial settlement and netting; real custodian/settlement validation; public
multi-user deployment, authentication and operations. These are not silently
substituted into the existing financial model.

See [delivery status](delivery-status.md) for checks on the current changes,
[research studies](research-studies.md) for reproducible experiments, and
[workspace maintenance](workspace.md) for safe local storage operations.
