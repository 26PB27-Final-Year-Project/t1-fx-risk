"""Isolated application and worker for browser acceptance checks."""

import os
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

import uvicorn

import t1fx.api
import t1fx.fixtures
import t1fx.fx_rates
import t1fx.generation
import t1fx.online_clock
import t1fx.pipeline
import t1fx.workflow
from t1fx.api import create_app
from t1fx.fixtures import three_trade_scenario
from t1fx.jobs import JobStore, work_once
from t1fx.pipeline import run_comparison
from t1fx.storage import RunStore


# A deterministic test boundary; real deployments synchronize the clock online.
def _frozen_clock():
    return {
        "utc_now": datetime.now(UTC).isoformat(),
        "source": "test://online-clock",
        "stale": False,
    }


t1fx.online_clock.online_time = _frozen_clock
t1fx.api.online_time = _frozen_clock
t1fx.workflow.online_time = _frozen_clock
t1fx.fx_rates.online_time = _frozen_clock


def _frozen_utc():
    return datetime.now(UTC)


t1fx.fixtures.current_utc = _frozen_utc

with tempfile.TemporaryDirectory(prefix="t1fx-browser-") as directory:
    root = Path(directory)
    # Frozen reference quote for the hand-checkable fixture; browser checks need no internet.
    rates = {
        "source": "Frankfurter v2 blended reference rates",
        "base_currency": "USD",
        "requested_date": "2026-10-14",
        "observations": [
            {
                "currency": "EUR",
                "rate_base": "1.1",
                "observed_date": "2026-10-14",
                "url": "test://frozen-quote",
            }
        ],
    }
    run_comparison(three_trade_scenario(), 3_000_000, RunStore(root), fx_rate_snapshot=rates)

    # Deterministic provider boundary only; generation and training execute real code.
    def frozen(currencies, day, base_currency="USD"):
        return {
            "source": "Frankfurter v2 blended reference rates",
            "base_currency": base_currency,
            "requested_date": day.isoformat(),
            "observations": [
                {
                    "currency": c,
                    "rate_base": "0.01" if c == "JPY" else "1.1",
                    "observed_date": day.isoformat(),
                    "url": "test://frozen",
                }
                for c in sorted(set(currencies) - {base_currency})
            ],
        }

    t1fx.generation.reference_snapshot = frozen
    t1fx.pipeline.fetch_rates = frozen
    t1fx.fx_rates.fetch_rates = frozen
    JobStore(root)
    stop = threading.Event()

    def loop():
        queue = JobStore(root)
        while not stop.is_set():
            queue.worker_ping("browser-worker")
            if not work_once(root):
                stop.wait(0.1)

    worker = threading.Thread(target=loop, daemon=True)
    worker.start()
    try:
        uvicorn.run(
            create_app(root),
            host="127.0.0.1",
            port=int(os.environ.get("T1FX_E2E_PORT", "8765")),
            log_level="warning",
        )
    finally:
        stop.set()
        worker.join(timeout=30)
