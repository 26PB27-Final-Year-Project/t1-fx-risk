"""CLI entry points; importing the API never launches a training or simulation job."""

import argparse
import json
import os
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from t1fx.domain import Scenario
from t1fx.fixtures import demo_scenario, three_trade_scenario
from t1fx.pipeline import run_comparison
from t1fx.storage import RunStore, canonical_bytes


def usd_minor(value: str) -> int:
    try:
        amount = Decimal(value)
        if (
            not amount.is_finite()
            or amount < 0
            or amount * 100 != (amount * 100).to_integral_value()
        ):
            raise ValueError
    except (InvalidOperation, ValueError):
        raise argparse.ArgumentTypeError(
            "Use a nonnegative settlement-currency amount with at most two decimals"
        ) from None
    return int(amount * 100)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="t1fx", description="T+1 FX settlement research engine")
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=Path(os.environ.get("T1FX_ARTIFACT_ROOT", "artifacts")),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="Replay 50 synthetic trades with four funding policies")
    demo.add_argument(
        "--budget",
        type=usd_minor,
        default=3_000_000,
        help="Settlement-currency amount (USD for demo); default 30000",
    )
    demo.add_argument("--trades", type=int, default=50, help="Synthetic trades; 3–100 (default 50)")
    demo.add_argument("--seed", type=int, default=42, help="Reproducible demo seed (default 42)")
    bootstrap = sub.add_parser(
        "bootstrap", help="Prepare data, risk and timing models, and a 30-day USD five-policy demo"
    )
    bootstrap.add_argument("--budget", type=usd_minor, default=3_000_000)
    bootstrap.add_argument("--trades", type=int, default=50)
    bootstrap.add_argument("--seed", type=int, default=42)
    simulation = sub.add_parser("simulate", help="Compare policies on a validated scenario JSON")
    simulation.add_argument("--scenario", type=Path, required=True)
    simulation.add_argument("--budget", type=usd_minor, default=3_000_000)
    for command in (demo, simulation):
        command.add_argument(
            "--timing-model", help="Empirical FX timing model ID; enables five-policy replay"
        )
        command.add_argument("--scenario-seed", type=int, default=42)
        command.add_argument("--scenario-count", type=int, default=200)
        command.add_argument("--common-shock-weight", type=float, default=0.5)
    timing = sub.add_parser(
        "train-timing", help="Freeze training-only empirical FX timing forecasts"
    )
    timing.add_argument("--dataset", required=True)
    timing.add_argument(
        "--method",
        choices=(
            "empirical-route-survival-v1",
            "calibrated-route-timing-v1",
            "fitted-timing-dependence-v1",
        ),
        default="empirical-route-survival-v1",
    )
    timing_validate = sub.add_parser(
        "validate-timing", help="Verify a timing model and report test metrics"
    )
    timing_validate.add_argument("--model", required=True)
    fixture = sub.add_parser("write-fixture", help="Export the editable three-trade scenario")
    fixture.add_argument("--output", type=Path, required=True)
    validate = sub.add_parser("validate", help="Verify every artifact checksum for a run")
    validate.add_argument("--run", required=True)
    generate = sub.add_parser("generate", help="Build a seeded, partitioned research dataset")
    generate.add_argument("--config", type=Path, default=Path("configs/generation/smoke.json"))
    generate.add_argument(
        "--start-date",
        type=date.fromisoformat,
        help="First trading date (YYYY-MM-DD); leave time for all partitions and recovery gaps",
    )
    generate.add_argument("--seed", type=int)
    generate.add_argument("--trades", type=int)
    generate.add_argument("--format", choices=("auto", "json", "both"), default="auto")
    dataset_validate = sub.add_parser("validate-dataset", help="Validate a released dataset")
    dataset_validate.add_argument("--dataset", required=True)
    parquet = sub.add_parser("export-parquet", help="Publish a Parquet copy of a JSON dataset")
    parquet.add_argument("--dataset", required=True)
    train = sub.add_parser("train", help="Fit and evaluate a frozen settlement-risk model bundle")
    train.add_argument("--dataset", required=True)
    model_validate = sub.add_parser("validate-model", help="Verify and load a saved model bundle")
    model_validate.add_argument("--model", required=True)
    score = sub.add_parser(
        "score-model", help="Score reference-policy snapshots in a dataset partition"
    )
    score.add_argument("--model", required=True)
    score.add_argument("--dataset", required=True)
    score.add_argument(
        "--split", choices=("train", "tuning", "calibration", "test"), default="test"
    )
    experiment = sub.add_parser(
        "experiment", help="Compare held-out test days and export CSV/HTML research evidence"
    )
    experiment.add_argument("--dataset", nargs="+", required=True)
    experiment.add_argument(
        "--budgets", nargs="+", type=usd_minor, default=[0, 1_500_000, 3_000_000]
    )
    experiment.add_argument("--timing-model")
    experiment.add_argument(
        "--seeds", nargs="+", type=int, default=[42], help="Forecast seeds, not new trade datasets"
    )
    experiment.add_argument("--scenario-count", type=int, default=200)
    workspace = sub.add_parser(
        "workspace", help="Offline backup, restore and safe artifact archiving"
    )
    benchmark = sub.add_parser("benchmark", help="Measure dataset catalog and validation latency")
    benchmark.add_argument("--dataset", required=True)
    benchmark.add_argument("--repeats", type=int, default=3)
    benchmark.add_argument("--output", type=Path, required=True)
    benchmark.add_argument(
        "--profile-training",
        action="store_true",
        help="Also fit both models and measure duration/native process memory",
    )
    external_example = sub.add_parser(
        "write-external-example",
        help="Export a synthetic example of the external-observation contract",
    )
    external_example.add_argument("--dataset", required=True)
    external_example.add_argument("--output", type=Path, required=True)
    external = sub.add_parser(
        "evaluate-external", help="Evaluate declared observations using a frozen saved risk model"
    )
    external.add_argument("--input", type=Path, required=True)
    external.add_argument("--model", required=True)
    maintenance = workspace.add_subparsers(dest="operation", required=True)
    maintenance.add_parser("inventory")
    backup = maintenance.add_parser("backup")
    backup.add_argument("--output", type=Path, required=True)
    restore = maintenance.add_parser("restore")
    restore.add_argument("--archive", type=Path, required=True)
    restore.add_argument("--destination", type=Path, required=True)
    archive = maintenance.add_parser("archive")
    archive.add_argument(
        "--kind",
        choices=("dataset", "risk-model", "timing-model", "run", "experiment", "study"),
        required=True,
    )
    archive.add_argument("--id", required=True)
    archive.add_argument(
        "--apply",
        action="store_true",
        help="Move unreferenced artifact to .archive; default is dry-run",
    )
    worker = sub.add_parser("worker", help="Process durable funding jobs; run alongside the API")
    worker.add_argument("--once", action="store_true", help="Process at most one job then exit")
    start = sub.add_parser("start", help="Supervise the dashboard API and worker together")
    start.add_argument("--host", default=os.environ.get("T1FX_HOST", "127.0.0.1"))
    start.add_argument("--port", type=int, default=int(os.environ.get("T1FX_PORT", "8000")))
    start.add_argument(
        "--proxy-headers",
        action="store_true",
        default=os.environ.get("T1FX_PROXY_HEADERS") == "1",
    )
    serve = sub.add_parser("serve", help="Serve the local dashboard, API, and OpenAPI docs")
    serve.add_argument("--host", default=os.environ.get("T1FX_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("T1FX_PORT", "8000")))
    serve.add_argument(
        "--proxy-headers",
        action="store_true",
        default=os.environ.get("T1FX_PROXY_HEADERS") == "1",
    )
    args = parser.parse_args(argv)
    store = RunStore(args.artifacts)
    if args.command in ("write-external-example", "evaluate-external"):
        from t1fx.external_validation import (
            ExternalEvaluation,
            evaluate_external,
            example_from_dataset,
        )

        try:
            if args.command == "write-external-example":
                payload = example_from_dataset(args.artifacts, args.dataset)
                args.output.parent.mkdir(parents=True, exist_ok=True)
                with args.output.open("xb") as stream:
                    stream.write(canonical_bytes(payload.model_dump(mode="json")))
                result = {"example": str(args.output), "origin": "synthetic_example"}
            else:
                from datetime import datetime

                from t1fx.online_clock import online_time

                if args.input.stat().st_size > 100 * 1024 * 1024:
                    raise ValueError("External input exceeds 100 MiB")
                payload = ExternalEvaluation.model_validate_json(args.input.read_bytes())
                result = evaluate_external(
                    args.artifacts,
                    args.model,
                    payload,
                    evaluated_at=datetime.fromisoformat(online_time()["utc_now"]),
                )
        except (ValueError, OSError, RuntimeError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=2))
    elif args.command == "benchmark":
        from t1fx.benchmark import benchmark_dataset

        try:
            result = benchmark_dataset(
                args.artifacts, args.dataset, args.repeats, profile_training=args.profile_training
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_bytes(canonical_bytes(result))
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=2))
    elif args.command == "workspace":
        from t1fx import workspace as management

        try:
            if args.operation == "inventory":
                result = management.inventory(args.artifacts)
            elif args.operation == "backup":
                result = management.backup(args.artifacts, args.output)
            elif args.operation == "restore":
                result = management.restore(args.archive, args.destination)
            else:
                result = management.archive_artifact(
                    args.artifacts, args.kind, args.id, apply=args.apply
                )
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=2))
    elif args.command == "bootstrap":
        try:
            from t1fx.demo import bootstrap_demo

            print(
                json.dumps(
                    bootstrap_demo(args.artifacts, args.trades, args.seed, args.budget), indent=2
                )
            )
        except ImportError as exc:
            parser.error(
                f"Bootstrap requires the ML dependencies: {exc}. "
                "Run: uv sync --extra ml --extra parquet. "
                "On macOS, XGBoost also requires: brew install libomp"
            )
        except (ValueError, RuntimeError, FileNotFoundError) as exc:
            parser.error(str(exc))
    elif args.command in ("demo", "simulate"):
        try:
            scenario = (
                demo_scenario(args.trades, args.seed)
                if args.command == "demo"
                else Scenario.model_validate_json(
                    args.scenario.read_text(),
                )
            )
            report = run_comparison(
                scenario,
                args.budget,
                store,
                timing_model_id=args.timing_model,
                scenario_seed=args.scenario_seed,
                scenario_count=args.scenario_count,
                common_shock_weight=args.common_shock_weight,
            )
        except (ValueError, RuntimeError, FileNotFoundError) as exc:
            parser.error(str(exc))
        args.artifacts.mkdir(parents=True, exist_ok=True)
        (args.artifacts / "demo-summary.json").write_bytes(canonical_bytes(report))
        print(json.dumps(report, indent=2))
    elif args.command in ("train-timing", "validate-timing"):
        from t1fx.timing import load_model, train_timing

        try:
            if args.command == "train-timing":
                output = train_timing(args.artifacts, args.dataset, method=args.method)
            else:
                model, metrics = load_model(args.artifacts, args.model)
                output = {
                    "timing_model_id": args.model,
                    "status": "VALID",
                    "training_count": model.training_count,
                    "metrics": metrics,
                }
        except (ValueError, RuntimeError, FileNotFoundError) as exc:
            parser.error(str(exc))
        print(json.dumps(output, indent=2))
    elif args.command == "write-fixture":
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(canonical_bytes(three_trade_scenario().model_dump(mode="json")))
        print(args.output)
    elif args.command == "validate":
        manifest = store.validate(args.run)
        print(f"Validated {args.run}: {len(manifest['files'])} artifacts")
    elif args.command in ("generate", "validate-dataset", "export-parquet"):
        from t1fx.datasets import export_parquet, generate_release, validate_dataset
        from t1fx.generation import GenerationConfig, load_config

        try:
            if args.command == "generate":
                config_data = load_config(args.config).model_dump()
                if args.start_date is not None:
                    config_data["start_date"] = args.start_date
                if args.seed is not None:
                    config_data["seed"] = args.seed
                if args.trades is not None:
                    config_data["trade_count"] = args.trades
                config = GenerationConfig.model_validate(config_data)
                manifest = generate_release(config, args.artifacts, args.format)
            elif args.command == "validate-dataset":
                manifest = validate_dataset(args.artifacts, args.dataset)
            else:
                manifest = export_parquet(args.artifacts, args.dataset)
        except (ValueError, RuntimeError, FileNotFoundError) as exc:
            parser.error(str(exc))
        print(
            json.dumps(
                {
                    "dataset_id": manifest["dataset_id"],
                    "directory": str(args.artifacts / "datasets" / manifest["dataset_id"]),
                    "formats": manifest["identity"]["formats"],
                    "parquet_status": manifest["parquet_status"],
                    "summary": manifest["summary"],
                },
                indent=2,
            )
        )
    elif args.command in ("train", "validate-model", "score-model"):
        try:
            from t1fx.models import RiskModel

            if args.command == "train":
                from t1fx.training import train_model

                output = train_model(args.artifacts, args.dataset)
            elif args.command == "validate-model":
                model = RiskModel(args.artifacts, args.model)
                output = {
                    "model_id": args.model,
                    "status": "VALID",
                    "dataset_id": model.artifacts["training_manifest.json"]["dataset_id"],
                }
            else:
                from t1fx.datasets import validate_dataset

                manifest = validate_dataset(args.artifacts, args.dataset)
                directory = args.artifacts / "datasets" / args.dataset
                trades = {
                    row["trade_id"]: row
                    for row in json.loads(
                        (directory / manifest["tables"]["trades"]["json"]).read_text()
                    )
                }
                rows = json.loads((directory / manifest["tables"]["snapshots"]["json"]).read_text())
                model = RiskModel(args.artifacts, args.model)
                output = model.predict([row for row in rows if row["split"] == args.split], trades)
        except (ImportError, ValueError, RuntimeError, FileNotFoundError) as exc:
            parser.error(f"Risk model unavailable: {exc}")
        print(json.dumps(output, indent=2))
    elif args.command == "experiment":
        from t1fx.experiments import run_experiment

        try:
            output = run_experiment(
                args.artifacts,
                args.dataset,
                args.budgets,
                timing_model_id=args.timing_model,
                seeds=args.seeds,
                scenario_count=args.scenario_count,
            )
        except (ValueError, RuntimeError, FileNotFoundError) as exc:
            parser.error(str(exc))
        print(json.dumps(output, indent=2))
    elif args.command == "worker":
        from t1fx.jobs import run_worker

        try:
            run_worker(args.artifacts, once=args.once)
        except KeyboardInterrupt:
            pass
    elif args.command == "start":
        from t1fx.launcher import supervise

        try:
            supervise(
                args.artifacts,
                args.port,
                host=args.host,
                proxy_headers=args.proxy_headers,
            )
        except RuntimeError as exc:
            parser.error(str(exc))
    elif args.command == "serve":
        import uvicorn

        from t1fx.api import create_app

        uvicorn.run(
            create_app(args.artifacts),
            host=args.host,
            port=args.port,
            proxy_headers=args.proxy_headers,
            forwarded_allow_ips="*" if args.proxy_headers else "127.0.0.1",
        )


if __name__ == "__main__":
    main()
