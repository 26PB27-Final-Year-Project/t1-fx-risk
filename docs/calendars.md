# Payment calendars and FX conventions

New datasets use `global-2026-2027`. Existing resolved datasets are immutable and
keep their original calendars. The older `us-2026-2028` bundle remains supported.
`global-2026-2027-ccil` is an opt-in bundle: it preserves the sourced CAD/GBP/JPY
profiles and adds the CCIL-published INR closure list through 2026 only.

| Component | Saved coverage | Source / classification |
| --- | --- | --- |
| US equity trading, USD payments, EUR TARGET | 2026–2028 | Existing sourced snapshots |
| CAD Lynx/ACSS closure days | 2026–2027 | [Payments Canada](https://www.payments.ca/system-closure-schedule) |
| GBP England/Wales closures | 2026–2027 | [GOV.UK](https://www.gov.uk/bank-holidays); [CHAPS operating days](https://www.bankofengland.co.uk/payment-and-settlement/chaps) |
| JPY Bank of Japan closures | 2026–2027 | [Bank of Japan](https://www.boj.or.jp/en/about/outline/holi.htm) |
| INR FX funding route | 2026–2027 | Explicit weekday-only assumption; not a verified CCIL calendar |
| INR FX funding route (`global-2026-2027-ccil`) | 2026 only | [CCIL/Clearcorp/LEI Holiday List](https://www.ccilindia.com/documents/d/ccil/holiday-list-2026#page=1) |

Sources checked 12 November 2026. Published CAD/JPY coverage does not yet justify a
2028 snapshot. The engine rejects dates beyond the common route coverage instead
of silently treating unknown days as open. Booking cutoffs, lag and credit times
remain scenario assumptions; a holiday calendar alone does not verify them.

The [RBI](https://www.rbi.org.in/scripts/FAQView.aspx?Id=65) describes domestic RTGS
as available every day. That is not the same as the [CCIL USD/INR FX settlement
calendar](https://www.ccilindia.com/faqmoduleforex-settlement). Do not substitute
national public holidays or domestic RTGS availability for a verified FX calendar.
INR market validation remains pending that route-specific source.

The CCIL 2026 list was checked on 11 December 2026; it publishes no 2027 list.
The new INR profile therefore ends on 31 December 2026, so USD/INR generation
continues to fail instead of treating unpublished 2027 dates as open. See
[the check record](calendar-verification-2026-12-11.md).

To update coverage, add a versioned bundle, retain old bundle behavior, record the
primary source and date, test closures/substitute holidays and cross-year recovery,
then generate new datasets. Never rewrite calendars inside a saved dataset.
