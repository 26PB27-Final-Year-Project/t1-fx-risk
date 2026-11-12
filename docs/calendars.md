# Payment calendars and FX conventions

New datasets use `global-2026-2027`. Existing resolved datasets are immutable and
keep their original calendars. The older `us-2026-2028` bundle remains supported.

| Component | Saved coverage | Source / classification |
| --- | --- | --- |
| US equity trading, USD payments, EUR TARGET | 2026–2028 | Existing sourced snapshots |
| CAD Lynx/ACSS closure days | 2026–2027 | [Payments Canada](https://www.payments.ca/system-closure-schedule) |
| GBP England/Wales closures | 2026–2027 | [GOV.UK](https://www.gov.uk/bank-holidays); [CHAPS operating days](https://www.bankofengland.co.uk/payment-and-settlement/chaps) |
| JPY Bank of Japan closures | 2026–2027 | [Bank of Japan](https://www.boj.or.jp/en/about/outline/holi.htm) |
| INR FX funding route | 2026–2027 | Explicit weekday-only assumption; not a verified CCIL calendar |

Sources checked 12 November 2026. Published CAD/JPY coverage does not yet justify a
2028 snapshot. The engine rejects dates beyond the common route coverage instead
of silently treating unknown days as open. Booking cutoffs, lag and credit times
remain scenario assumptions; a holiday calendar alone does not verify them.

The [RBI](https://www.rbi.org.in/scripts/FAQView.aspx?Id=65) describes domestic RTGS
as available every day. That is not the same as the [CCIL USD/INR FX settlement
calendar](https://www.ccilindia.com/faqmoduleforex-settlement). Do not substitute
national public holidays or domestic RTGS availability for a verified FX calendar.
INR market validation remains pending that route-specific source.

To update coverage, add a versioned bundle, retain old bundle behavior, record the
primary source and date, test closures/substitute holidays and cross-year recovery,
then generate new datasets. Never rewrite calendars inside a saved dataset.
