# T+1 Settlement and FX Funding Risk Engine

[![CI](https://github.com/26PB27-Final-Year-Project/t1-fx-risk/actions/workflows/ci.yml/badge.svg)](https://github.com/26PB27-Final-Year-Project/t1-fx-risk/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A local research application that simulates T+1 securities settlement failures caused by late FX receipts and compares extra-cash funding policies. It generates synthetic trades, trains risk and FX timing models, optimizes reserve allocations, and exports reproducible results through a React dashboard or CLI.

> **Research simulation only:** This application does not trade or move real money. Trades, delays, and costs are synthetic. FX reference prices come from Frankfurter and are daily reference values, not live executable quotes.

## Key features

- **Synthetic datasets:** Chronological `train` / `tuning` / `calibration` / `test` splits (up to **50,000 trades** in the dashboard, **100,000** via CLI), maturity recovery gaps, SHA-256 checksums, JSON tables, and optional Parquet exports.
- **FX and calendars:** USD settlement with EUR, CAD, GBP, JPY, and INR funding routes; versioned 2026–2028 holiday snapshots; selectable timing and calendar presets.
- **Models:** Rule, logistic, and XGBoost settlement-risk models with calibration and SHAP log-odds explanations; FX receipt timing models (`empirical-route-survival-v1`, `calibrated-route-timing-v1`, `fitted-timing-dependence-v1`).
- **Funding policies:** `fixed-0`, `fixed-0.5`, `fixed-1`, `deterministic-lp-v1`, and `scenario-lp-v1`, with bridge repayment options, opt-in `inventory-v1` securities settlement, and opt-in rolling multi-day treasury replay.
- **Dashboard and tooling:** Paired multi-seed/multi-budget research studies with pre-registered hypotheses and 95% confidence intervals, external validation, GZip API responses, durable SQLite job queue, workspace backup/restore/wipe, and JSON/CSV exports.

## Quick start

Requirements: **Python 3.11** (Windows, macOS, Linux), **Git**, **[uv](https://docs.astral.sh/uv/getting-started/installation/)**, **Node.js 22.12+** with npm. On macOS, install XGBoost's OpenMP runtime with `brew install libomp`.

```sh
git clone https://github.com/26PB27-Final-Year-Project/t1-fx-risk.git
cd t1-fx-risk
uv sync --frozen --python 3.11 --extra ml --extra parquet
npm ci --prefix frontend
npm run build --prefix frontend
```

Start the API server and background worker together:

```sh
uv run --no-sync python -m t1fx.cli start
```

Open **http://127.0.0.1:8000/** and press **Ctrl+C** to stop. On later runs, only the start command is needed. An empty workspace is expected on first launch; create a dataset from **Experiments** or run `uv run --no-sync t1fx bootstrap` for a CLI demo.

Run the API and worker separately when needed:

```sh
uv run --no-sync python -m t1fx.cli serve
uv run --no-sync python -m t1fx.cli worker
```

Useful flags: `--port` for a custom port, `--artifacts` for an isolated workspace, and `T1FX_HOST`, `T1FX_PORT`, `T1FX_ARTIFACT_ROOT`, `T1FX_PROXY_HEADERS=1`, `T1FX_ALLOWED_HOSTS` environment variables (host defaults to `127.0.0.1`, port to `8000`, artifacts to `artifacts`).

```sh
uv run --no-sync python -m t1fx.cli --artifacts ./research-artifacts start --port 8001
```

If you downloaded a ZIP instead of cloning, `cd` into `t1-fx-risk-main` (the folder containing `pyproject.toml`) first. After frontend source changes, rebuild with `npm run build --prefix frontend` and refresh the browser.

## Dashboard

| Page | Purpose |
| --- | --- |
| Home | Overview, saved-replay cost curve, quick links |
| Experiments | Create datasets, train models, compare budgets, run studies, export JSON/CSV |
| Trades | Inspect trade risk, FX conversions, lifecycle events, replay outcomes |
| Funding | Allocate a USD reserve budget, inspect solver status and pool allocations |
| Scenarios | Compare realized costs and missed deadlines across policies |
| Model health | Inspect held-out metrics, calibration curves, run external validation |

**First experiment:** open **Experiments** → adjust **Dataset assumptions**, **FX timing assumption**, **Calendar bundle**, or **Securities settlement** → click **Prepare complete experiment** (or train risk/timing models and choose a budget manually under the step-by-step controls). Jobs survive page refreshes and can be canceled or retried; worker status appears in the top bar.

**Wipe data:** the sidebar button above **Local terminal** permanently deletes created datasets, models, saved runs, experiments, studies, and job records after confirmation. It requires `POST /api/v1/workspace/wipe` with `{"confirm": "wipe"}`, cancels queued jobs, and refuses while a worker still has a live job lease (retry after it stops). Browser workspace storage is cleared; the selected theme is preserved. Files outside generated directories (such as `fx_cache/`) are kept.

### Reading results

- **Risk prediction** — estimated settlement failure probability with no extra reserve; it does not drive the funding optimizer.
- **Timing forecast** — probability an FX receipt arrives after a target time, using a shared-delay stress stratum (`0`, `0.5`, `1`) or the opt-in `fitted-timing-dependence-v1` bundle.
- **Funding plan** — recommended pool reserves under the selected budget; separate from realized replay cost.
- **Replay outcome** — simulated failures and costs after applying policies. Policies are better only when the paired 95% replay-cost savings interval is strictly above zero.

Training uses strictly chronological partitions with maturity gaps. Preprocessing fits on `train` only; test data never selects hyperparameters; SHAP explains raw log-odds, not causality.

## Research, external validation, and workspace tools

- **Research studies** (**Experiments → Research study · all held-out days**): up to five datasets, pre-registered hypothesis, budgets, timing method, seed/stress sweeps, optional ablations. Reports include **Planning objective (USD)**, **Failures avoided**, **USD saved**, **Replay cost verdict** (`lower_95 > 0`), timing diagnostics, and weak-evidence flags. See [research protocol](docs/research-studies.md).
- **External validation** (**Model health → External settlement validation** or CLI `evaluate-external`): score externally supplied trade/receipt extracts against a frozen risk model without retraining. See [external validation](docs/external-validation.md).
- **Workspace tools:** CLI `t1fx workspace inventory|backup|restore|archive` handles verified backups, non-destructive restores, inventory, and reference-aware archiving (stop services first). Wiping is dashboard/API-only, not a CLI subcommand — use the sidebar **Wipe data** button or `POST /api/v1/workspace/wipe`. See [workspace tools](docs/workspace.md).

## Data and reproducibility

All generated state lives in the artifact directory (default `artifacts/`):

| Path | Contents |
| --- | --- |
| `datasets/` | JSON tables, optional Parquet copies, configs, scenarios |
| `models/` | Risk models, preprocessing, calibrators, held-out evaluations |
| `timing_models/` | FX timing distributions and frozen metrics |
| `runs/` | Funding plans, saved FX rates, events, outcomes, metrics |
| `experiments/` | Immutable experiment records |
| `studies/`, `ood_studies/`, `research_designs/` | Study results, OOD cohorts, declared designs |
| `external_validations/` | External payloads, predictions, evaluation reports |
| `jobs.sqlite3` | Job queue, attempts, stage outputs, cancellation state |

Timestamps are timezone-aware UTC; money uses integer minor units internally and decimal strings in defined API JSON fields. Do not hand-edit published bundles. Calendars: [docs/calendars.md](docs/calendars.md). FX prices and online time sync require internet access.

## CLI reference

Invoke as `python -m t1fx.cli` or `t1fx`, with global `--artifacts PATH`:

| Command | Purpose |
| --- | --- |
| `start` / `serve` / `worker` | Supervise API + worker, or run each separately |
| `bootstrap` / `demo` | Quick synthetic demo scenario or full model + 30-day bootstrap |
| `generate` / `validate-dataset` / `export-parquet` | Build, verify, or export datasets |
| `train` / `train-timing` / `score-model` | Train and score risk or timing models |
| `simulate` / `experiment` | Replay a scenario or run multi-budget studies |
| `write-external-example` / `evaluate-external` | Export example payload or score external observations |
| `benchmark` / `workspace` | Measure latency or manage backups/archives |

API docs: **http://127.0.0.1:8000/docs** · Worker health: `GET /api/v1/workflow/health` · Full CLI flags: `uv run --no-sync python -m t1fx.cli --help`. Makefile targets: `setup`, `test`, `demo`, `smoke`, `train`, `serve`, `worker`, `dashboard`, `browser-test`, `fixture`, `check`.

Benchmark dataset loading and training latency (`DATASET_ID` from `artifacts/datasets/` or `GET /api/v1/workflow/catalog`):

```sh
uv run --no-sync python -m t1fx.cli benchmark --dataset DATASET_ID --output benchmark.json --profile-training
```

## Project structure

| Path | Responsibility |
| --- | --- |
| `src/t1fx/` | FastAPI server, SQLite job worker, generation, ML/timing models, simulator, LP optimizer |
| `frontend/src/` | React + TypeScript dashboard (shadcn/Radix UI, Recharts) |
| `configs/` | Generation presets and fixtures |
| `scripts/` | Reproducible boundary, OOD, stress, release verification scripts |
| `tests/` | Python unit and integration tests (`pytest`) |
| `frontend/e2e/` | Playwright browser tests (Chromium, Firefox, WebKit) |
| `docs/` | Architecture, methodology, calendar, workflow documentation |
| `artifacts/` | Local generated datasets, models, runs, studies, and job state (git-ignored) |

## Development and checks

```sh
uv run --no-sync python -m pytest
uv run --no-sync ruff check src tests
uv run --no-sync python -m compileall -q src
npm run build --prefix frontend
npm run test:install --prefix frontend
npm run test:e2e --prefix frontend
```

CI runs on Ubuntu, Windows, and macOS (pytest + compileall) and on Ubuntu for the dashboard (build + Playwright Chromium/Firefox/WebKit). Always run `npm run build --prefix frontend` before browser tests. Browser tests use isolated temporary workspaces and servers per browser.

## Troubleshooting

- **Worker unavailable:** start both processes with `t1fx.cli start`, or run `worker` alongside `serve`.
- **Dates rejected:** change **Trading days** to auto-resolve the latest mature historical start date, or pick an earlier **First trading date**.
- **Training fails on a small sample:** use 1,000+ trades across 10+ trading days, or change the seed so train partitions contain both outcome classes.
- **FX/time provider unavailable:** check internet access, `POST /api/v1/workflow/diagnostics`, and `GET /api/v1/time`; no hardcoded FX fallback is used.
- **UI changes missing:** rebuild the frontend, restart `t1fx.cli start` after backend changes, and refresh.
- **Missing `sklearn`/XGBoost:** rerun `uv sync --frozen --python 3.11 --extra ml --extra parquet` (and `brew install libomp` on macOS).
- **Port 8000 busy:** pass `--port 8001`.

## Scope and limitations

Single-operator research tool. Job cancellation waits for the active training or solver stage to finish. Multi-user authentication, distributed execution, and live trading/real-bank validation are out of scope. Synthetic accuracy does not establish real-world calibration; repeated timing draws over the same test days are not independent episodes.

## More documentation

[Frontend design system](frontend/DESIGN.md) · [UI workflow and limitations](docs/ui-workflow.md) · [Architecture](docs/architecture.md) · [Application and API](docs/application.md) · [Models and evaluation](docs/models.md) · [Funding optimization](docs/funding.md) · [Verification](docs/verification.md) · [Performance evidence](docs/performance-evidence.md) · [Release status](docs/delivery-status.md)

## License

[MIT License](LICENSE)
