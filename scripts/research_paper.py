"""Run the multi-seed, multi-budget research paper benchmark study.

Usage:
    uv run --no-sync python scripts/research_paper.py --artifacts artifacts/paper-study
"""

import argparse
import json
import time
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from research_stress import job_key, verify_results

from t1fx.datasets import generate_release
from t1fx.generation import load_config
from t1fx.jobs import JobStore, work_once
from t1fx.pipeline import _code_hash
from t1fx.storage import RunStore
from t1fx.studies import StudyRequest, validate_study

POLICY_ORDER = (
    "fixed-0",
    "fixed-0.5",
    "fixed-1",
    "deterministic-lp-v1",
    "scenario-lp-v1",
)

HYPOTHESIS = (
    "Under near-deadline T+1 FX settlement with on-settlement bridge repayment and "
    "cost-aligned LP coefficients, scenario-lp-v1 reduces total liquidity cost and "
    "missed deadlines relative to fixed-0, fixed-0.5, fixed-1, and deterministic-lp-v1 "
    "under constrained cash reserve budgets."
)


def build_study_request(dataset_ids: list[str], budgets: list[Decimal]) -> StudyRequest:
    return StudyRequest(
        dataset_ids=dataset_ids,
        budgets=budgets,
        forecast_seeds=[42],
        common_shock_weights=[0.5],
        scenario_count=100,
        timing_bias_minutes=[0],
        cost_multipliers=[1],
        train_risk=True,
        feature_ablations=True,
        timing_method="fitted-timing-dependence-v1",
        hypothesis=HYPOTHESIS,
    )


def summarize_comparisons(comparisons: list[dict]) -> str:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in comparisons:
        grouped[(row["budget_limit"], row["policy_id"])].append(row)
    budgets = sorted({row["budget_limit"] for row in comparisons}, key=Decimal)
    lines = [
        "| Budget (USD) | Policy | Episodes | Mean Used (USD) | Mean Failed | Mean Total Cost (USD) | Mean Saved (USD) |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    for budget in budgets:
        seen_policies = [p for p in POLICY_ORDER if (budget, p) in grouped]
        extra = sorted({p for b, p in grouped if b == budget and p not in POLICY_ORDER})
        for policy in (*seen_policies, *extra):
            rows = grouped[(budget, policy)]
            n = Decimal(len(rows))
            used = sum((Decimal(r["budget_used"]) for r in rows), Decimal(0)) / n
            failed = sum(r["failed_count"] for r in rows) / len(rows)
            cost = sum((Decimal(r["total_cost"]) for r in rows), Decimal(0)) / n
            saved = sum((Decimal(r["cost_saved_vs_no_reserve"]) for r in rows), Decimal(0)) / n
            lines.append(
                f"| {budget} | {policy} | {len(rows)} | {used:,.2f} | "
                f"{failed:.2f} | {cost:,.2f} | {saved:,.2f} |"
            )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/paper-study"))
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/generation/paper-study.json"),
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=[7, 42, 101])
    parser.add_argument(
        "--budgets",
        type=Decimal,
        nargs="+",
        default=[Decimal(0), Decimal(30000), Decimal(100000), Decimal(250000)],
    )
    parser.add_argument(
        "--plan",
        action="store_true",
        help="Print the resolved generation configs and study grid without generating data",
    )
    args = parser.parse_args()

    base = load_config(args.config)
    configs = [base.model_copy(update={"seed": seed}) for seed in args.seeds]
    if args.plan:
        print(
            json.dumps(
                {
                    "config_path": str(args.config),
                    "seeds": args.seeds,
                    "budgets": [str(b) for b in args.budgets],
                    "hypothesis": HYPOTHESIS,
                    "sample_config": configs[0].model_dump(mode="json"),
                },
                indent=2,
            )
        )
        return

    datasets = []
    for cfg in configs:
        dataset_id = generate_release(cfg, args.artifacts, "json")["dataset_id"]
        datasets.append(dataset_id)
        print(json.dumps({"dataset_id": dataset_id, "seed": cfg.seed}), flush=True)

    request = build_study_request(datasets, args.budgets)
    counts = validate_study(args.artifacts, request)
    print(json.dumps(counts), flush=True)

    jobs = JobStore(args.artifacts)
    key = job_key(base.config_id, request, _code_hash())
    job = jobs.submit(None, request, key)
    print(json.dumps({"job_id": job["job_id"]}), flush=True)
    while job["status"] not in ("SUCCEEDED", "FAILED", "CANCELED"):
        if not work_once(args.artifacts):
            time.sleep(1)
        job = jobs.get(job["job_id"])
    if job["status"] != "SUCCEEDED":
        raise RuntimeError(f"{job['job_id']} {job['status']}: {job.get('error')}")

    study_id = job["result"]["outputs"]["study_id"]
    verification = verify_results(args.artifacts, study_id)
    print(json.dumps(verification), flush=True)

    record = RunStore(args.artifacts / "studies").read(study_id, "study.json")
    print()
    print(summarize_comparisons(record["comparisons"]))


if __name__ == "__main__":
    main()
