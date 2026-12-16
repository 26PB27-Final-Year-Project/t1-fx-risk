# T+1 Settlement and FX Funding Risk Engine

[![CI](https://github.com/26PB27-Final-Year-Project/t1-fx-risk/actions/workflows/ci.yml/badge.svg)](https://github.com/26PB27-Final-Year-Project/t1-fx-risk/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A local research application that explains why securities trades miss payment deadlines and compares ways to allocate extra cash. Generate synthetic trades, train risk and timing models, compare funding policies, and export reproducible results through a React dashboard or CLI.

**T+1** means settlement is due on the next eligible business day after a trade. For example, a firm may need USD to pay for securities while its incoming funds are in EUR. If the currency conversion receipt arrives late, the payment can miss its deadline. This project lets students and researchers explore whether reserving extra cash reduces those simulated failures and what that reserve costs.

> **Research simulation only:** This application does not trade or move real money. Trades, operational delays, and costs are synthetic. FX reference prices come from Frankfurter and represent daily reference values, not live executable quotes.

## Key features

- **Chronologically separated synthetic datasets:** Generates `train`, `tuning`, `calibration`, and `test` partitions (up to **50,000 trades** in the interactive dashboard and **100,000 trades** via the CLI) with maturity recovery gaps, SHA-256 content checksums, JSON tables, and optional Parquet exports.
- **Multi-currency calendars and FX routes:** Settles in USD with EUR, CAD, GBP, JPY, and INR funding routes, versioned 2026–2028 holiday snapshots, and selectable timing/calendar presets (`standard` vs. `near-deadline` vs. `paper-study`, `global-2026-2027` vs. `global-2026-2027-ccil`).
- **Frozen risk and FX timing models:** Trains rule, logistic, and XGBoost settlement-risk models (with reliability calibration and SHAP raw log-odds explanations) alongside binary-search indexed FX receipt timing models (`empirical-route-survival-v1`, `calibrated-route-timing-v1`, and `fitted-timing-dependence-v1`).
- **Funding optimizer and replay:** Compares fixed-reserve baselines (`fixed-0`, `fixed-0.5`, `fixed-1`), `deterministic-lp-v1`, and `scenario-lp-v1`, with selectable bridge repayment policies, opt-in `inventory-v1` securities settlement (shortages, partial fills, netting), and opt-in rolling multi-day treasury replay.
- **Interactive React dashboard and research tooling:** Includes paired multi-seed/multi-budget research studies with pre-registered hypotheses and 95% confidence intervals, external observation validation, GZip-compressed API responses, durable SQLite job execution, workspace backup/restore, and JSON/CSV exports.

## Quick start

Use **Python 3.11** on Windows, macOS, and Linux. Install Git, [uv](https://docs.astral.sh/uv/getting-started/installation/), and Node.js 22.12+ with npm before continuing. The repository pins Python 3.11 for local use and CI; `uv` can download that interpreter during setup if it is missing. On macOS, install the XGBoost runtime with `brew install libomp` (requires Homebrew).

Run these commands from a terminal to clone the repository, install locked Python and frontend dependencies, and build the dashboard:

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

Open **http://127.0.0.1:8000/** and press **Ctrl+C** to stop both services. The launcher verifies dependencies, dashboard build assets, and port availability; it never installs packages or creates data automatically. After frontend source changes, rebuild with `npm run build --prefix frontend` and refresh your browser.

If you downloaded a ZIP archive instead of cloning, first `cd` into the inner `t1-fx-risk-main` folder (containing `pyproject.toml`) before running the commands above. Frontend commands must be run from the repository root with `--prefix frontend`, or directly inside `frontend/`.

On subsequent runs, only the startup command is needed. An empty workspace is expected on the first launch; create a dataset from **Experiments** or run `uv run --no-sync t1fx bootstrap` for a quick CLI demo.

Use `--port` for a custom port or `--artifacts` for an isolated workspace:

```sh
uv run --no-sync python -m t1fx.cli --artifacts ./research-artifacts start --port 8001
```

## Dashboard guide

| Page | Purpose |
| --- | --- |
| Home | Overview, interactive saved-replay cost curve (hover for details, click to inspect), and quick links |
| Experiments | Create datasets, train models, compare budgets, run studies, and export JSON/CSV |
| Trades | Inspect observable trade risk, FX conversions, lifecycle events, and replay outcomes |
| Funding | Allocate a USD reserve budget, inspect solver status, and compare pool allocations |
| Scenarios | Compare realized costs and missed deadlines across policies on the same scenario |
| Model health | Inspect frozen held-out metrics, calibration curves, and run external validation |

### Running your first experiment

1. Open **Experiments**. A mature historical start date is synchronized automatically from the online UTC clock and updates whenever **Trading days** changes. Expand **Dataset assumptions** to adjust synthetic failure/stress frequencies, choose **FX timing assumption** (`standard` T+2 value lag or `near-deadline` override), choose **Calendar bundle** (`global-2026-2027` or `global-2026-2027-ccil`), or switch **Securities settlement** to `inventory-v1` (shortage rate, sell trade rate, partial fills, and netting).
2. Click **Prepare complete experiment** to generate a dataset, train both models, compare funding policies, and save the experiment record. When a saved dataset is selected, preparation reuses it; **Create dataset** always generates a new release from the current settings.
3. Monitor **Preparation status** near the top of the page. Jobs are backed by SQLite, survive page refreshes, and can be canceled or retried from completed stages. Worker availability appears in the top bar.
4. For step-by-step control, choose the **FX timing method** (`empirical-route-survival-v1`, `calibrated-route-timing-v1`, or `fitted-timing-dependence-v1`), train risk and timing models separately, select a held-out test day and compatible models, and enter a **Funding budget (USD)**. Expand **Timing assumptions** to set arrival draws, seeds, and stress weights (`0`, `0.5`, `1`, or the fitted bundle dependence weight). Compare a single budget or comma-separated sensitivity budgets.
5. Open the resulting **Trades**, **Funding**, **Scenarios**, or **Model health** views, or download **JSON** / **CSV** exports from **Review and export**.

Each results page ends with a suggested next step, and reference tables (such as execution schedules, FX source balances, and saved currency reference rates) expand on demand. Displayed monetary amounts are rounded for readability; JSON and CSV exports retain full precision.

The **Evaluation controls** calendar on **Trades** shifts the observation timestamp within a saved simulation across 38 timezones (requiring online time synchronization) without altering the underlying scenario. On **Trades**, the probability column and detail panel display **"Chance of missing the deadline with no extra reserve"** and intentionally hide zero-reserve scores on funded-policy runs so they are not misread as post-funding risk.

## What the results mean

An **experiment** links a dataset, trained models, an evaluation scenario, and funding-policy results. A **scenario** is one saved set of trades and events to replay. A **policy** is a rule for assigning extra cash. A **seed** makes randomized generation repeatable with the same inputs. A **held-out** scenario comes from the test partition reserved for evaluation rather than model fitting.

- **Risk prediction:** Estimated settlement failure probability under zero extra reserve (*"Chance of missing the deadline with no extra reserve"*). It does not drive the funding optimizer or represent post-funding risk.
- **Timing forecast:** Estimated probability that an FX receipt becomes observable after a target time. Shared receipt delays use an explicit stress stratum (`0`, `0.5`, `1`) unless an opt-in `fitted-timing-dependence-v1` bundle is selected.
- **Funding plan:** Recommended pool reserves under the selected USD budget. Its planning objective is separate from realized replay cost; policies are treated as better only when the paired 95% replay-cost savings interval stays strictly above zero.
- **Replay outcome:** Simulated settlement failures and costs after applying each policy. Identical totals can have different causes—inspect failure reasons and trade lifecycles before drawing conclusions. Single-day runs are isolated by default; expand **Rolling multi-day treasury replay (opt-in)** in **Experiments** to carry closing cash, unpaid bridge draws, and cost accrual across consecutive held-out days.

Training uses strict chronological `train`, `tuning`, `calibration`, and `test` partitions separated by outcome-maturity gaps. Preprocessing fits on `train` only, test metrics never select hyperparameters, and SHAP explains raw model log-odds rather than causal effects.

## Data and reproducibility

The guided workflow settles in USD with EUR, CAD, GBP, JPY, and INR funding routes and dated Frankfurter FX references (without a fixed-price fallback). US/EUR payment calendars have sourced 2026–2028 snapshots; CAD/GBP/JPY closures cover 2026–2027. INR remains an assumed weekday calendar unless using `global-2026-2027-ccil` (2026 only). See [calendar sources](docs/calendars.md). Unsupported dates fail validation.

All generated state lives in the artifact directory (default `artifacts/`):

| Directory / file | Contents |
| --- | --- |
| `datasets/` | JSON tables, optional Parquet copies, resolved configurations, and scenarios |
| `models/` | Risk models, preprocessing pipelines, calibrators, and held-out evaluations |
| `timing_models/` | FX timing distributions and frozen metrics |
| `runs/` | Funding plans, saved FX rates, observed events, outcomes, and metrics |
| `experiments/` | Immutable experiment records linking datasets, models, and runs |
| `studies/`, `ood_studies/`, `research_designs/` | Multi-dataset study results, OOD stress cohorts, and declared designs |
| `external_validations/` | Externally supplied observation payloads, predictions, and evaluation reports |
| `jobs.sqlite3` | Durable job queue, attempts, stage outputs, and cancellation state |

Timestamps are timezone-aware UTC. Monetary calculations use integer minor currency units internally, while API JSON fields use decimal strings where defined. Checksums protect immutable artifacts—do not hand-edit published bundles.

Internet access is needed for uncached FX reference prices and online time synchronization. Synthetic accuracy does not establish real-world calibration, and repeated timing draws over the same test days are not independent episodes.

## Research studies, external validation, and workspace tools

Expand **Research study · all held-out days** in **Experiments** to select up to five datasets (hovering a dataset checkbox shows its full `dataset-...` ID), record a **Pre-registered hypothesis** and budgets, pick an FX timing method, and evaluate all test episodes across budgets, forecast seeds, and shared-delay strata (with optional feature-group ablations). Study reports surface **Planning objective (USD)** alongside **Failures avoided**, **USD saved**, **Replay cost verdict** (`lower_95 > 0`), timing-sensitivity diagnostics (including flat-run detection), and protocol flags for weak evidence (`< 10` episodes, `< 3` seeds, mismatched dates, mixed stress assumptions, or missing hypotheses). See the [research protocol](docs/research-studies.md) and [timing-sensitivity follow-up](docs/timing-sensitivity-followup.md).

You can also score externally supplied trade/receipt extracts against a frozen risk model without retraining via **Model health → External settlement validation** or the CLI (`evaluate-external`). See [external validation](docs/external-validation.md) and [operational stress evidence](docs/operational-stress-evidence.md).

Use [workspace tools](docs/workspace.md) (`t1fx workspace inventory|backup|restore|archive`) for verified backups, non-destructive restores into a new directory, storage inventories, and reference-aware archiving. Stop services before maintenance.

Benchmark dataset loading and optional training memory/duration (retrieve `DATASET_ID` from `artifacts/datasets/`, the `Research study` tooltip, or `GET /api/v1/workflow/catalog`):

```sh
uv run --no-sync python -m t1fx.cli benchmark --dataset DATASET_ID --output benchmark.json --profile-training
```

See [20,000–50,000-trade capacity measurements](docs/performance-evidence.md) and [release status](docs/delivery-status.md).

## CLI, configuration, and Makefile

The package exposes `python -m t1fx.cli` (and the `t1fx` console script) with `--artifacts PATH` (default `artifacts`):

| Command | Purpose |
| --- | --- |
| `start` / `serve` / `worker` | Supervise API + worker together, or run API and worker separately |
| `bootstrap` / `demo` | Generate a synthetic demo scenario (or full model + 30-day bootstrap) |
| `generate` / `validate-dataset` / `export-parquet` | Build, verify, or export datasets (`configs/generation/smoke.json`, `near-deadline.json`) |
| `train` / `train-timing` / `score-model` | Train and score frozen settlement-risk or FX timing models |
| `simulate` / `experiment` | Replay a scenario or run multi-budget held-out studies from the CLI |
| `write-external-example` / `evaluate-external` | Export an example observation payload or score external observations |
| `benchmark` / `workspace` | Measure read/training latency or manage backups and archives |

Environment variables for `start` and `serve`: `T1FX_HOST` (default `127.0.0.1`), `T1FX_PORT` (default `8000`), `T1FX_PROXY_HEADERS=1` (trust reverse-proxy headers), `T1FX_ALLOWED_HOSTS` (comma-separated `Host` allowlist, default `localhost,127.0.0.1,[::1],testserver`), and `T1FX_ARTIFACT_ROOT` (default `artifacts`).

Convenience [Makefile](Makefile) targets (`PYTHON ?= .venv/bin/python`): `setup`, `test`, `demo`, `smoke`, `train`, `serve`, `worker`, `dashboard`, `browser-test`, `fixture`, `check`.

API OpenAPI docs: **http://127.0.0.1:8000/docs** · Worker health: `GET /api/v1/workflow/health` · Full CLI flags: `uv run --no-sync python -m t1fx.cli --help`.

## Project structure

| Path | Responsibility |
| --- | --- |
| `src/t1fx/` | FastAPI server, SQLite job worker, data generation, ML/timing models, simulator, and LP optimizer |
| `frontend/src/` | React + TypeScript dashboard, shadcn/Radix UI primitives, and Recharts visualizations |
| `deploy/` | Oracle Cloud Ubuntu ARM64 setup script, systemd service, Caddy/Nginx configs, and env template |
| `configs/` | Generation presets (`smoke.json`, `near-deadline.json`, `paper-study.json`) and fixtures |
| `scripts/` | Reproducible boundary, OOD, stress, and release verification scripts |
| `tests/` | Python unit and integration test suite (`pytest`) |
| `frontend/e2e/` | Playwright end-to-end browser tests (`chromium`, `firefox`, `webkit`) |
| `docs/` | Architecture, methodology, calendar verification, and workflow documentation |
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

Tests use frozen provider responses while exercising real generation, training, and replay. Playwright launches separate temporary workspaces and servers for Chromium, Firefox, and WebKit so browser tests remain isolated. Always run `npm run build --prefix frontend` before running browser tests.

Standalone services can be run in separate terminals:

```sh
uv run --no-sync python -m t1fx.cli serve
uv run --no-sync python -m t1fx.cli worker
```

## Troubleshooting

- **Worker unavailable:** Start both processes together with `uv run --no-sync python -m t1fx.cli start` (or run `worker` alongside `serve`). Queued jobs wait until a worker starts.
- **Dates rejected:** Change **Trading days** to auto-resolve the latest mature historical start date, or pick an earlier **First trading date** so all partitions and recovery gaps finish before today.
- **Training fails on a small sample:** Increase the trade count (1,000+ across 10 trading days is recommended) or change the seed so each training partition contains both outcome classes.
- **FX or time provider unavailable:** Verify internet access (or inspect `GET /api/v1/workflow/diagnostics` / `GET /api/v1/time`) and retry when reachable; generation never substitutes hardcoded FX quotes.
- **UI changes do not appear:** Run `npm run build --prefix frontend`, restart `t1fx.cli start` if backend code changed, and refresh the browser.
- **Missing `sklearn` or XGBoost:** Run `uv sync --frozen --python 3.11 --extra ml --extra parquet` from the project root (and `brew install libomp` on macOS).
- **Port 8000 is busy:** Pass `--port 8001` to `t1fx.cli start` and open `http://127.0.0.1:8001/`.

## Detailed guides

- [Frontend design system and component map](frontend/DESIGN.md)
- [UI workflow, recovery and limitations](docs/ui-workflow.md)
- [Architecture](docs/architecture.md)
- [Application and API](docs/application.md)
- [Models and evaluation](docs/models.md)
- [Funding optimization](docs/funding.md)
- [Verification](docs/verification.md)

## Deploying on Oracle Cloud Free Tier (ARM64 Ubuntu)

The stack supports Linux `aarch64` (`arm64`) natively and is tuned for an **Oracle Cloud Always Free Ampere A1 VM (2 OCPU, 12 GB RAM, Ubuntu 22.04/24.04)**. Running one API process alongside one sequential SQLite job worker keeps peak memory around ~3.1 GiB at the 50,000-trade UI limit, leaving comfortable headroom inside 12 GB RAM.

### Option A: Native systemd setup on Ubuntu

On the VM (inside the cloned repository):

```sh
PUBLIC_HOST="your-domain.example.com" ./deploy/oracle-ubuntu-setup.sh
```

The script installs OpenMP (`libgomp1`), Node.js 22, `uv`, creates a 4 GiB swap safety file if missing, syncs the locked Python 3.11 environment (`--extra ml --extra parquet`), builds the frontend into `src/t1fx/dashboard/`, writes `/etc/t1fx/t1fx.env` (with `OMP_NUM_THREADS=1` / `OPENBLAS_NUM_THREADS=1` and `MemoryMax=10G`), and starts the [systemd service](deploy/t1fx.service).

Put [Caddy](deploy/Caddyfile) (recommended, automatic HTTPS) or [Nginx](deploy/nginx.conf) in front of `127.0.0.1:8000` with 300s proxy timeouts, and update `T1FX_ALLOWED_HOSTS` in `/etc/t1fx/t1fx.env` (see [deploy/t1fx.env.example](deploy/t1fx.env.example)):

```sh
sudo systemctl restart t1fx
```

> **Oracle Cloud firewall note:** Open TCP ports `80` and `443` both in your **OCI VCN Security List / Network Security Group** and inside the Ubuntu instance firewall (`ufw` / default Oracle `iptables` `REJECT` rules) so external HTTPS/HTTP traffic reaches Caddy or Nginx.

### Option B: Multi-arch Docker Compose

```sh
T1FX_ALLOWED_HOSTS="your-domain.example.com,localhost,127.0.0.1" docker compose up -d --build
```

The [Dockerfile](Dockerfile) builds on `linux/arm64` and `linux/amd64`, compiles the React dashboard, installs locked Python dependencies, and persists state in `./artifacts` with a `10g` container memory cap. Point Caddy or Nginx at `127.0.0.1:8000`.

## Scope and limitations

This is a single-operator research tool. Job cancellation waits for the active training or solver stage to finish. Multi-user authentication, distributed execution, and live trading/real-bank validation are outside its current scope.

## License

This project is licensed under the [MIT License](LICENSE).
