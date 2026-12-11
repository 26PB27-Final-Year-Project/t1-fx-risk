"""Versioned official calendar snapshots. Cutoffs remain explicit scenario assumptions."""

from datetime import date, time

NYSE_SOURCE = "https://www.nyse.com/trade/hours-calendars"
USD_SOURCE = "https://www.frbservices.org/about/holiday-schedules/"
EUR_SOURCE = "https://www.ecb.europa.eu/ecb/contacts/working-hours/html/index.en.html"
CAD_SOURCE = "https://www.payments.ca/system-closure-schedule"
GBP_SOURCE = "https://www.gov.uk/bank-holidays"
JPY_SOURCE = "https://www.boj.or.jp/en/about/outline/holi.htm"
CCIL_SOURCE = "https://www.ccilindia.com/documents/d/ccil/holiday-list-2026#page=1"
CAD = {
    2026: "01-01 04-03 05-18 07-01 09-07 09-30 10-12 11-11 12-25 12-28",
    2027: "01-01 03-26 05-24 07-01 09-06 09-30 10-11 11-11 12-27 12-28",
}
GBP = {
    2026: "01-01 04-03 04-06 05-04 05-25 08-31 12-25 12-28",
    2027: "01-01 03-26 03-29 05-03 05-31 08-30 12-27 12-28",
}
JPY = {
    2026: "01-01 01-02 01-03 01-12 02-11 02-23 03-20 04-29 05-03 05-04 05-05 05-06 07-20 08-11 09-21 09-22 09-23 10-12 11-03 11-23 12-31",
    2027: "01-01 01-02 01-03 01-11 02-11 02-23 03-21 03-22 04-29 05-03 05-04 05-05 07-19 08-11 09-20 09-23 10-11 11-03 11-23 12-31",
}
INR_CCIL = {
    2026: "01-26 02-19 03-03 03-19 03-26 03-31 04-03 04-14 05-01 05-28 06-26 08-26 09-14 10-02 10-20 11-10 11-24 12-25",
}
NYSE = {
    2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25",
    2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24",
    2028: "01-17 02-21 04-14 05-29 06-19 07-04 09-04 11-23 12-25",
}
USD = {
    2026: "01-01 01-19 02-16 05-25 06-19 07-04 09-07 10-12 11-11 11-26 12-25",
    2027: "01-01 01-18 02-15 05-31 06-19 07-05 09-06 10-11 11-11 11-25 12-25",
    2028: "01-01 01-17 02-21 05-29 06-19 07-04 09-04 10-09 11-11 11-23 12-25",
}
EUR = {
    2026: "01-01 04-03 04-06 05-01 12-25 12-26",
    2027: "01-01 03-26 03-29 05-01 12-25 12-26",
    2028: "01-01 04-14 04-17 05-01 12-25 12-26",
}
EARLY = {2026: "11-27 12-24", 2027: "11-26", 2028: "07-03 11-24"}


def dates(table):
    return frozenset(
        date.fromisoformat(f"{year}-{day}")
        for year, values in table.items()
        for day in values.split()
    )


def apply_calendar_bundle(config):
    """Pinned 2026–2028 scope; no national-holiday API masquerades as a payment calendar."""
    if config.calendar_bundle not in (
        "us-2026-2028",
        "global-2026-2027",
        "global-2026-2027-ccil",
    ):
        return config
    coverage = {"valid_from": date(2026, 1, 1), "valid_to": date(2028, 12, 31)}
    market = config.market.model_copy(
        update={
            **coverage,
            "profile_id": "us-equity-calendar-2026-2028",
            "holidays": dates(NYSE),
            "settlement_holidays": dates(USD),
            "source_url": NYSE_SOURCE,
            "settlement_source_url": USD_SOURCE,
            "trading_early_closes": {d: time(13) for d in dates(EARLY)},
        }
    )
    routes = []
    for route in config.fx_routes:
        calendars = {}
        for side, currency in [("sell", route.sell_currency), ("buy", route.buy_currency)]:
            calendar = getattr(route, side + "_calendar")
            if currency in ("USD", "EUR"):
                calendar = calendar.model_copy(
                    update={
                        **coverage,
                        "profile_id": currency.lower() + "-payment-official-2026-2028",
                        "holidays": dates(USD if currency == "USD" else EUR),
                        "classification": "sourced",
                        "source_url": USD_SOURCE if currency == "USD" else EUR_SOURCE,
                    }
                )
            elif config.calendar_bundle in ("global-2026-2027", "global-2026-2027-ccil"):
                table, source = {
                    "CAD": (CAD, CAD_SOURCE),
                    "GBP": (GBP, GBP_SOURCE),
                    "JPY": (JPY, JPY_SOURCE),
                }.get(currency, (None, None))
                if config.calendar_bundle == "global-2026-2027-ccil" and currency == "INR":
                    table, source = INR_CCIL, CCIL_SOURCE
                valid_to = date(2026, 12, 31) if currency == "INR" and table else date(2027, 12, 31)
                profile_id = (
                    "inr-fx-ccil-2026-v1"
                    if config.calendar_bundle == "global-2026-2027-ccil" and currency == "INR"
                    else currency.lower()
                    + ("-payment-2026-2027-v1" if table else "-weekday-assumption-2026-2027-v1")
                )
                # Do not label a generic INR weekday convention as a payment-system feed.
                # Domestic RTGS availability does not establish USD/INR FX value dates.
                calendar = calendar.model_copy(
                    update={
                        "valid_from": date(2026, 1, 1),
                        "valid_to": valid_to,
                        "profile_id": profile_id,
                        "holidays": dates(table) if table else calendar.holidays,
                        "classification": "sourced" if table else "assumption",
                        "source_url": source,
                    }
                )
            calendars[side + "_calendar"] = calendar
        routes.append(route.model_copy(update=calendars))
    return type(config).model_validate(
        config.model_dump()
        | {"market": market.model_dump(), "fx_routes": [route.model_dump() for route in routes]}
    )


def coverage_report(config):
    return {
        "bundle": config.calendar_bundle,
        "trading_source": config.market.source_url,
        "settlement_source": config.market.settlement_source_url,
        "routes": [
            {
                "pair": f"{r.sell_currency}/{r.buy_currency}",
                "sell_calendar": r.sell_calendar.classification,
                "buy_calendar": r.buy_calendar.classification,
                "valid_from": max(
                    r.sell_calendar.valid_from, r.buy_calendar.valid_from
                ).isoformat(),
                "valid_to": min(r.sell_calendar.valid_to, r.buy_calendar.valid_to).isoformat(),
                "sell_source": r.sell_calendar.source_url,
                "buy_source": r.buy_calendar.source_url,
                "cutoff": "scenario assumption",
            }
            for r in config.fx_routes
        ],
    }
