"""Storage contracts shared by canonical JSON and the optional Arrow adapter."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path


@dataclass(frozen=True)
class Column:
    name: str
    kind: str
    nullable: bool = False


@dataclass(frozen=True)
class TableContract:
    name: str
    columns: tuple[Column, ...]
    key: tuple[str, ...]
    private: bool = False

    def normalize(self, rows: list[dict]) -> list[dict]:
        specs = tuple((c.name, c.kind, c.nullable) for c in self.columns)
        expected = {c[0] for c in specs}
        key_fields = self.key
        normalized, seen = [], set()
        ts_cache: dict[str, str] = {}
        dec_cache: set[str] = set()
        for row in rows:
            if row.keys() != expected:
                raise ValueError(f"{self.name}: columns do not match the explicit schema")
            converted = {}
            for name, kind, nullable in specs:
                value = row[name]
                if value is None:
                    if not nullable:
                        raise ValueError(f"{self.name}.{name} cannot be null")
                elif kind == "timestamp":
                    if isinstance(value, str):
                        cached = ts_cache.get(value)
                        if cached is None:
                            timestamp = datetime.fromisoformat(value)
                            if timestamp.tzinfo is None:
                                raise ValueError(f"{self.name}.{name} requires an aware timestamp")
                            cached = timestamp.astimezone(UTC).isoformat(timespec="microseconds")
                            if len(ts_cache) < 4096:
                                ts_cache[value] = cached
                        value = cached
                    else:
                        if not isinstance(value, datetime) or value.tzinfo is None:
                            raise ValueError(f"{self.name}.{name} requires an aware timestamp")
                        value = value.astimezone(UTC).isoformat(timespec="microseconds")
                elif kind == "int64":
                    if type(value) is not int or not -(2**63) <= value < 2**63:
                        raise ValueError(f"{self.name}.{name} requires a signed 64-bit integer")
                elif kind == "bool":
                    if type(value) is not bool:
                        raise ValueError(f"{self.name}.{name} requires a boolean")
                elif kind == "float64":
                    if type(value) not in (int, float) or not math.isfinite(value):
                        raise ValueError(f"{self.name}.{name} requires a finite number")
                    value = float(value)
                elif kind == "strings":
                    if not isinstance(value, (list, tuple)) or any(
                        not isinstance(v, str) for v in value
                    ):
                        raise ValueError(f"{self.name}.{name} requires a string list")
                    value = list(value)
                elif kind == "string":
                    if isinstance(value, Decimal):
                        value = str(value)
                    elif not isinstance(value, str):
                        raise ValueError(f"{self.name}.{name} requires a string")
                elif kind == "decimal_string":
                    if isinstance(value, Decimal):
                        value = str(value)
                    elif not isinstance(value, str):
                        raise ValueError(f"{self.name}.{name} requires a string")
                    if value not in dec_cache:
                        try:
                            finite = Decimal(value).is_finite()
                        except InvalidOperation:
                            finite = False
                        if not finite:
                            raise ValueError(f"{self.name}.{name} requires a finite decimal")
                        if len(dec_cache) < 4096:
                            dec_cache.add(value)
                else:
                    raise ValueError(f"Unknown storage type: {kind}")
                converted[name] = value
            if converted["schema_version"] != "1.0":
                raise ValueError("Unsupported table schema version")
            if converted["split"] not in {"train", "tuning", "calibration", "test"}:
                raise ValueError("Unknown dataset partition")
            identity = tuple(converted[key] for key in key_fields)
            if identity in seen:
                raise ValueError(f"{self.name}: duplicate primary key {identity}")
            seen.add(identity)
            normalized.append(converted)
        return sorted(normalized, key=lambda row: tuple(row[key] for key in key_fields))

    def description(self) -> dict:
        return {
            "name": self.name,
            "key": list(self.key),
            "private": self.private,
            "columns": [
                {"name": c.name, "kind": c.kind, "nullable": c.nullable} for c in self.columns
            ],
        }

    def same_normalized(self, left: list[dict], right: list[dict]) -> bool:
        """Exact normalized values, including JSON's distinction between ±0.0.

        The canonical JSON hash is checked separately. Comparing normalized Arrow
        values avoids serializing the entire second table solely to hash it.
        """
        if left != right:
            return False
        floating = [c.name for c in self.columns if c.kind == "float64"]
        return all(
            a[name] is None or a[name].hex() == b[name].hex()
            for a, b in zip(left, right, strict=True)
            for name in floating
        )


def columns(*definitions):
    return tuple(Column(*definition) for definition in definitions)


COMMON = columns(("schema_version", "string"), ("scenario_id", "string"), ("split", "string"))
BUCKET = columns(("cash_pool_id", "string"), ("currency", "string"))

TABLES = {
    "trades": TableContract(
        "trades",
        COMMON
        + BUCKET
        + columns(
            ("trade_id", "string"),
            ("counterparty_id", "string"),
            ("security_id", "string"),
            ("market_profile_id", "string"),
            ("settlement_amount_minor", "int64"),
            ("executed_at", "timestamp"),
            ("available_at", "timestamp"),
            ("affirmation_cutoff_at", "timestamp"),
            ("settlement_open_at", "timestamp"),
            ("contractual_deadline_at", "timestamp"),
        ),
        ("trade_id",),
    ),
    "fx_legs": TableContract(
        "fx_legs",
        COMMON
        + BUCKET
        + columns(
            ("fx_leg_id", "string"),
            ("buy_amount_minor", "int64"),
            ("sell_currency", "string"),
            ("sell_amount_minor", "int64"),
            ("funding_source_id", "string"),
            ("booked_at", "timestamp"),
            ("available_at", "timestamp"),
            ("expected_credit_at", "timestamp"),
        ),
        ("fx_leg_id",),
    ),
    "events": TableContract(
        "events",
        COMMON
        + columns(
            ("event_id", "string"),
            ("event_type", "string"),
            ("event_time", "timestamp"),
            ("available_at", "timestamp"),
            ("sequence", "int64"),
            ("trade_id", "string", True),
            ("fx_leg_id", "string", True),
        ),
        ("event_id",),
    ),
    "postings": TableContract(
        "postings",
        COMMON
        + BUCKET
        + columns(
            ("posting_id", "string"),
            ("amount_minor", "int64"),
            ("effective_at", "timestamp"),
            ("available_at", "timestamp"),
            ("kind", "string"),
            ("source_ref", "string"),
        ),
        ("scenario_id", "posting_id"),
    ),
    "cash_balances": TableContract(
        "cash_balances",
        COMMON
        + BUCKET
        + columns(
            ("opening_minor", "int64"),
            ("closing_minor", "int64"),
        ),
        ("scenario_id", "cash_pool_id", "currency"),
    ),
    "funding_sources": TableContract(
        "funding_sources",
        COMMON
        + columns(
            ("source_id", "string"),
            ("currency", "string"),
            ("capacity_minor", "int64"),
        ),
        ("scenario_id", "source_id"),
    ),
    "snapshots": TableContract(
        "snapshots",
        COMMON
        + BUCKET
        + columns(
            ("trade_id", "string"),
            ("as_of", "timestamp"),
            ("horizon_at", "timestamp"),
            ("remaining_obligation_minor", "int64"),
            ("instruction_state", "string"),
            ("ssi_status", "string"),
            ("observed_settled", "bool"),
            ("minutes_to_affirmation_cutoff", "float64"),
            ("minutes_to_settlement_deadline", "float64"),
            ("pool_usable_minor", "int64"),
            ("reference_policy_id", "string"),
        ),
        ("trade_id", "as_of"),
    ),
    "outcomes": TableContract(
        "outcomes",
        COMMON
        + columns(
            ("trade_id", "string"),
            ("missed_contractual_deadline", "bool"),
            ("settled_at", "timestamp", True),
            ("outcome_known_at", "timestamp"),
            ("failure_reasons", "strings"),
            ("recovered_late", "bool"),
            ("censored", "bool"),
            ("late_cost", "decimal_string"),
            ("route_fee", "decimal_string"),
            ("currency", "string"),
        ),
        ("trade_id",),
    ),
    "injections": TableContract(
        "injections",
        COMMON
        + columns(
            ("trade_id", "string"),
            ("late_confirmation", "bool"),
            ("missed_fx_cutoff", "bool"),
            ("ssi_mismatch", "bool"),
            ("funding_stress", "bool"),
        ),
        ("trade_id",),
        private=True,
    ),
    "counterparty_truth": TableContract(
        "counterparty_truth",
        COMMON
        + columns(
            ("counterparty_id", "string"),
            ("delay_multiplier", "float64"),
        ),
        ("scenario_id", "counterparty_id"),
        private=True,
    ),
}


def arrow_schema(contract: TableContract):
    try:
        import pyarrow as pa
    except ImportError as exc:
        raise RuntimeError(
            "Parquet export requires PyArrow; install the project's [parquet] extra"
        ) from exc
    types = {
        "string": pa.string(),
        "decimal_string": pa.string(),
        "int64": pa.int64(),
        "float64": pa.float64(),
        "bool": pa.bool_(),
        "timestamp": pa.timestamp("us", tz="UTC"),
        "strings": pa.list_(pa.field("element", pa.string())),
    }
    return pa.schema(
        [pa.field(c.name, types[c.kind], nullable=c.nullable) for c in contract.columns],
        metadata={b"t1fx.schema_version": b"1.0", b"t1fx.table": contract.name.encode()},
    )


def write_parquet(
    path: Path, contract: TableContract, rows: list[dict], *, normalized: bool = False
) -> None:
    schema = arrow_schema(contract)
    import pyarrow as pa
    import pyarrow.parquet as pq

    norm_rows = rows if normalized else contract.normalize(rows)
    timestamps = {column.name for column in contract.columns if column.kind == "timestamp"}
    ts_cache: dict[str, datetime] = {}
    converted = []
    for row in norm_rows:
        item = dict(row)
        for key in timestamps:
            val = item[key]
            if val is not None and isinstance(val, str):
                dt = ts_cache.get(val)
                if dt is None:
                    dt = datetime.fromisoformat(val)
                    if len(ts_cache) < 4096:
                        ts_cache[val] = dt
                item[key] = dt
        converted.append(item)
    table = pa.Table.from_pylist(converted, schema=schema)
    table.validate(full=True)
    pq.write_table(
        table,
        path,
        version="2.6",
        compression="zstd",
        row_group_size=65536,
        use_dictionary=True,
        write_statistics=True,
    )


def read_parquet(path: Path, contract: TableContract) -> list[dict]:
    schema = arrow_schema(contract)
    import pyarrow.parquet as pq

    table = pq.read_table(path)
    if not table.schema.equals(schema, check_metadata=True):
        raise ValueError(f"{contract.name}: Parquet schema mismatch")
    table.validate(full=True)
    # The verified schema fixes timestamps to UTC microseconds. Avoid Arrow's
    # per-scalar timezone lookup (including repeated optional-module imports).
    import pyarrow as pa

    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    ts_cache: dict[int, datetime] = {}
    col_names = [c.name for c in contract.columns]
    col_lists = []
    for column in contract.columns:
        values = table[column.name]
        if column.kind == "timestamp":
            py_ints = values.cast(pa.int64()).to_pylist()
            converted_ts = []
            for value in py_ints:
                if value is None:
                    converted_ts.append(None)
                else:
                    dt = ts_cache.get(value)
                    if dt is None:
                        dt = epoch + timedelta(microseconds=value)
                        if len(ts_cache) < 4096:
                            ts_cache[value] = dt
                    converted_ts.append(dt)
            col_lists.append(converted_ts)
        else:
            col_lists.append(values.to_pylist())
    return contract.normalize(
        [dict(zip(col_names, values, strict=False)) for values in zip(*col_lists, strict=False)]
    )
