"""Run the multi-seed, multi-budget research paper benchmark and export reviewer tables.

Usage:
    uv run --no-sync python scripts/research_paper.py --artifacts artifacts/paper-study
    uv run --no-sync python scripts/research_paper.py --artifacts artifacts/paper-study --with-stress --with-timing-ablation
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
from t1fx.research_metrics import pairwise_policy_comparisons
from t1fx.storage import RunStore, canonical_bytes
from t1fx.studies import StudyRequest, validate_study

POLICY_ORDER = (
    "fixed-0",
    "fixed-0.5",
    "fixed-1",
    "deterministic-lp-v1",
    "scenario-lp-v1",
)

TIMING_ABLATION_METHODS = (
    "empirical-route-survival-v1",
    "calibrated-route-timing-v1",
    "fitted-timing-dependence-v1",
)

HYPOTHESIS = (
    "Under near-deadline T+1 FX settlement with on-settlement bridge repayment and "
    "cost-aligned LP coefficients, scenario-lp-v1 reduces total liquidity cost and "
    "missed deadlines relative to fixed-0, fixed-0.5, fixed-1, and deterministic-lp-v1 "
    "under constrained cash reserve budgets."
)


def build_study_request(
    dataset_ids: list[str],
    budgets: list[Decimal],
    *,
    timing_method: str = "fitted-timing-dependence-v1",
    timing_bias_minutes: list[int] | None = None,
    cost_multipliers: list[float] | None = None,
    train_risk: bool = True,
    feature_ablations: bool = True,
) -> StudyRequest:
    return StudyRequest(
        dataset_ids=dataset_ids,
        budgets=budgets,
        forecast_seeds=[42],
        common_shock_weights=[0.5],
        scenario_count=100,
        timing_bias_minutes=timing_bias_minutes or [0],
        cost_multipliers=cost_multipliers or [1],
        train_risk=train_risk,
        feature_ablations=feature_ablations,
        timing_method=timing_method,
        hypothesis=HYPOTHESIS,
    )


def _fmt_ci(stat: dict, digits: int = 2) -> str:
    if stat["lower_95"] is None or stat["upper_95"] is None:
        return f"{stat['mean']:,.{digits}f} [n/a]"
    return (
        f"{stat['mean']:,.{digits}f} "
        f"[{stat['lower_95']:,.{digits}f}, {stat['upper_95']:,.{digits}f}]"
    )


def summarize_comparisons(comparisons: list[dict], uncertainty: list[dict] | None = None) -> str:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in comparisons:
        grouped[(row["budget_limit"], row["policy_id"])].append(row)
    unc_map = {
        (u["budget_limit"], u["policy_id"]): u
        for u in (uncertainty or ())
        if u.get("timing_bias_minutes", 0) == 0 and u.get("cost_multiplier", 1) == 1
    }
    budgets = sorted({row["budget_limit"] for row in comparisons}, key=Decimal)
    lines = [
        "| Budget (USD) | Policy | Episodes | Mean Used (USD) | Mean Failed | Mean Total Cost (USD) | Cost Reduction vs `fixed-0` | Cost Saved [95% Paired CI] (USD) |",
        "|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for budget in budgets:
        base_rows = grouped.get((budget, "fixed-0"), [])
        base_cost = (
            sum((Decimal(r["total_cost"]) for r in base_rows), Decimal(0)) / Decimal(len(base_rows))
            if base_rows
            else Decimal(0)
        )
        seen_policies = [p for p in POLICY_ORDER if (budget, p) in grouped]
        extra = sorted({p for b, p in grouped if b == budget and p not in POLICY_ORDER})
        for policy in (*seen_policies, *extra):
            rows = grouped[(budget, policy)]
            n = Decimal(len(rows))
            used = sum((Decimal(r["budget_used"]) for r in rows), Decimal(0)) / n
            failed = sum(r["failed_count"] for r in rows) / len(rows)
            cost = sum((Decimal(r["total_cost"]) for r in rows), Decimal(0)) / n
            saved = sum((Decimal(r["cost_saved_vs_no_reserve"]) for r in rows), Decimal(0)) / n
            pct = (saved / base_cost * Decimal(100)) if base_cost > 0 else Decimal(0)
            unc = unc_map.get((budget, policy))
            saved_cell = _fmt_ci(unc["cost_saved"]) if unc else f"{saved:,.2f}"
            lines.append(
                f"| {budget} | {policy} | {len(rows)} | {used:,.2f} | "
                f"{failed:.2f} | {cost:,.2f} | {pct:+.1f}% | {saved_cell} |"
            )
    return "\n".join(lines)


def summarize_pairwise(pairwise_rows: list[dict]) -> str:
    lines = [
        "| Budget (USD) | Comparator | Matched Episodes | Δ Cost Saved [95% CI] (USD) | Δ Failed [95% CI] | W / T / L | Sign-Flip p |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    budgets = sorted({row["budget_limit"] for row in pairwise_rows}, key=Decimal)
    order_index = {p: i for i, p in enumerate(POLICY_ORDER)}
    for budget in budgets:
        rows = sorted(
            (r for r in pairwise_rows if r["budget_limit"] == budget),
            key=lambda r: (order_index.get(r["comparator_policy"], 99), r["comparator_policy"]),
        )
        for row in rows:
            wtl = f"{row['win_episodes']} / {row['tie_episodes']} / {row['loss_episodes']}"
            lines.append(
                f"| {budget} | {row['comparator_policy']} | {row['matched_episodes']} | "
                f"{_fmt_ci(row['cost_saved'])} | {_fmt_ci(row['failures_avoided'])} | "
                f"{wtl} | {row['paired_permutation_p_value']:.4f} |"
            )
    return "\n".join(lines)


def summarize_model_evaluations(evaluations: dict) -> str:
    lines = ["### Predictive Risk & Timing Evaluation (Held-Out Test Splits)"]
    model_names = ("xgboost", "logistic", "rules")
    lines.extend(
        [
            "",
            "| Model | Seeds | Mean ROC-AUC | Mean PR-AUC | Mean Brier | Mean Log-Loss |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for model_name in model_names:
        vals = [
            ev["risk_metrics"][model_name]
            for ev in evaluations.values()
            if "risk_metrics" in ev and model_name in ev["risk_metrics"]
        ]
        if not vals:
            continue
        roc = sum(v["roc_auc"] for v in vals if v.get("roc_auc") is not None) / len(vals)
        pr = sum(
            v["pr_auc_average_precision"]
            for v in vals
            if v.get("pr_auc_average_precision") is not None
        ) / len(vals)
        briers = [v["brier"] for v in vals if "brier" in v]
        losses = [v["log_loss"] for v in vals if "log_loss" in v]
        brier_s = f"{sum(briers) / len(briers):.4f}" if briers else "n/a"
        loss_s = f"{sum(losses) / len(losses):.4f}" if losses else "n/a"
        lines.append(
            f"| {model_name} | {len(vals)} | {roc:.4f} | {pr:.4f} | {brier_s} | {loss_s} |"
        )

    ablation_groups = ("all_features", "without_cash", "without_counterparty_history", "without_lifecycle")
    has_ablations = any("ablations" in ev for ev in evaluations.values())
    if has_ablations:
        lines.extend(
            [
                "",
                "| Feature Ablation Group | Seeds | Mean ROC-AUC | Mean PR-AUC | Mean Brier | Mean Log-Loss |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for group in ablation_groups:
            vals = [
                ev["ablations"]["groups"][group]["test_metrics"]
                for ev in evaluations.values()
                if "ablations" in ev and group in ev["ablations"].get("groups", {})
            ]
            if not vals:
                continue
            n = len(vals)
            lines.append(
                f"| {group} | {n} | "
                f"{sum(v['roc_auc'] for v in vals) / n:.4f} | "
                f"{sum(v['pr_auc_average_precision'] for v in vals) / n:.4f} | "
                f"{sum(v['brier'] for v in vals) / n:.4f} | "
                f"{sum(v['log_loss'] for v in vals) / n:.4f} |"
            )

    timing_vals = [ev["timing_metrics"] for ev in evaluations.values() if "timing_metrics" in ev]
    if timing_vals:
        briers = [t["brier_score"] for t in timing_vals if t.get("brier_score") is not None]
        mean_brier = f"{sum(briers) / len(briers):.4f}" if briers else "n/a"
        counts = [t.get("count", 0) for t in timing_vals]
        lines.extend(
            [
                "",
                f"- **FX timing evaluation:** `{timing_vals[0].get('classification')}` across {len(timing_vals)} datasets "
                f"(mean test legs/seed: {sum(counts) / len(counts):.1f}, mean FX deadline-miss Brier score: {mean_brier}).",
            ]
        )
    return "\n".join(lines)


def summarize_stress_grid(comparisons: list[dict], stress_budget: str) -> str:
    grouped: dict[tuple[int, float, str], list[dict]] = defaultdict(list)
    for row in comparisons:
        grouped[
            (
                row.get("timing_bias_minutes", 0),
                row.get("cost_multiplier", 1),
                row["policy_id"],
            )
        ].append(row)
    lines = [
        "| Timing Bias (min) | Cost Multiplier | Policy | Mean Failed | Mean Cost (USD) | Mean Saved vs `fixed-0` (USD) |",
        "|---:|---:|---|---:|---:|---:|",
    ]
    combos = sorted({(k[0], k[1]) for k in grouped})
    for bias, mult in combos:
        for policy in POLICY_ORDER:
            rows = grouped.get((bias, mult, policy))
            if not rows:
                continue
            n = Decimal(len(rows))
            failed = sum(r["failed_count"] for r in rows) / len(rows)
            cost = sum((Decimal(r["total_cost"]) for r in rows), Decimal(0)) / n
            saved = sum((Decimal(r["cost_saved_vs_no_reserve"]) for r in rows), Decimal(0)) / n
            lines.append(
                f"| {bias:+d} | {mult:.1f}x | {policy} | {failed:.2f} | {cost:,.2f} | {saved:,.2f} |"
            )
    return "\n".join(lines)


def summarize_timing_ablation(method_records: list[tuple[str, dict]]) -> str:
    lines = [
        "| Timing Method | Mean Timing Brier | Budget (USD) | `scenario-lp-v1` Failed | `scenario-lp-v1` Cost (USD) | `scenario-lp-v1` Saved vs `fixed-0` (USD) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for method, record in method_records:
        briers = [
            ev["timing_metrics"]["brier_score"]
            for ev in record["model_evaluation"].values()
            if ev.get("timing_metrics", {}).get("brier_score") is not None
        ]
        brier_s = f"{sum(briers) / len(briers):.4f}" if briers else "n/a"
        by_budget: dict[str, list[dict]] = defaultdict(list)
        for row in record["comparisons"]:
            if row["policy_id"] == "scenario-lp-v1":
                by_budget[row["budget_limit"]].append(row)
        for budget in sorted(by_budget, key=Decimal):
            rows = by_budget[budget]
            n = Decimal(len(rows))
            failed = sum(r["failed_count"] for r in rows) / len(rows)
            cost = sum((Decimal(r["total_cost"]) for r in rows), Decimal(0)) / n
            saved = sum((Decimal(r["cost_saved_vs_no_reserve"]) for r in rows), Decimal(0)) / n
            lines.append(
                f"| `{method}` | {brier_s} | {budget} | {failed:.2f} | {cost:,.2f} | {saved:,.2f} |"
            )
    return "\n".join(lines)


def _run_study_job(artifacts: Path, tag: str, request: StudyRequest) -> tuple[str, dict, dict]:
    counts = validate_study(artifacts, request)
    print(json.dumps({"tag": tag, **counts}), flush=True)
    jobs = JobStore(artifacts)
    key = job_key(tag, request, _code_hash())
    job = jobs.submit(None, request, key)
    print(json.dumps({"tag": tag, "job_id": job["job_id"]}), flush=True)
    while job["status"] not in ("SUCCEEDED", "FAILED", "CANCELED"):
        if not work_once(artifacts):
            time.sleep(1)
        job = jobs.get(job["job_id"])
    if job["status"] != "SUCCEEDED":
        raise RuntimeError(f"{job['job_id']} {job['status']}: {job.get('error')}")
    study_id = job["result"]["outputs"]["study_id"]
    verification = verify_results(artifacts, study_id)
    record = RunStore(artifacts / "studies").read(study_id, "study.json")
    return study_id, verification, record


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
        "--stress-budget",
        type=Decimal,
        default=Decimal(100000),
        help="Budget used when --with-stress evaluates timing_bias_minutes x cost_multipliers",
    )
    parser.add_argument(
        "--with-stress",
        action="store_true",
        help="Also run timing misspecification (-120/0/+120 min) and cost multiplier (0.5x/1x/2x) grid",
    )
    parser.add_argument(
        "--with-timing-ablation",
        action="store_true",
        help="Also compare empirical-route-survival-v1 and calibrated-route-timing-v1 against fitted-timing-dependence-v1",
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
                    "with_stress": args.with_stress,
                    "with_timing_ablation": args.with_timing_ablation,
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

    primary_req = build_study_request(datasets, args.budgets)
    study_id, verification, record = _run_study_job(args.artifacts, base.config_id, primary_req)
    print(json.dumps(verification), flush=True)

    pairwise = pairwise_policy_comparisons(record["comparisons"])
    sections = [
        f"# Research Paper Benchmark Report (`{study_id}`)",
        "",
        f"**Pre-registered hypothesis:** {HYPOTHESIS}",
        "",
        "## 1. Policy Outcomes & Paired Bootstrap Intervals vs. `fixed-0`",
        "",
        summarize_comparisons(record["comparisons"], record.get("uncertainty")),
        "",
        "## 2. Paired Head-to-Head Significance (`scenario-lp-v1` vs. Baselines)",
        "",
        summarize_pairwise(pairwise),
        "",
        "## 3. ML Predictive Risk, Ablations & FX Timing Fit",
        "",
        summarize_model_evaluations(record["model_evaluation"]),
    ]

    extra_exports = {"primary_study_id": study_id, "pairwise_comparisons": pairwise}

    if args.with_stress:
        stress_req = build_study_request(
            datasets,
            [args.stress_budget],
            timing_bias_minutes=[-120, 0, 120],
            cost_multipliers=[0.5, 1.0, 2.0],
            train_risk=False,
            feature_ablations=False,
        )
        stress_id, _, stress_record = _run_study_job(
            args.artifacts, f"{base.config_id}-stress", stress_req
        )
        sections.extend(
            [
                "",
                f"## 4. Timing Misspecification & Cost Sensitivity (`{stress_id}`, Budget `${args.stress_budget}`)",
                "",
                summarize_stress_grid(stress_record["comparisons"], str(args.stress_budget)),
            ]
        )
        extra_exports["stress_study_id"] = stress_id

    if args.with_timing_ablation:
        ablation_records = []
        ablation_ids = {}
        for method in TIMING_ABLATION_METHODS:
            if method == primary_req.timing_method:
                ablation_records.append((method, record))
                ablation_ids[method] = study_id
                continue
            ab_req = build_study_request(
                datasets,
                args.budgets,
                timing_method=method,
                train_risk=False,
                feature_ablations=False,
            )
            ab_id, _, ab_record = _run_study_job(
                args.artifacts, f"{base.config_id}-{method}", ab_req
            )
            ablation_records.append((method, ab_record))
            ablation_ids[method] = ab_id
        sections.extend(
            [
                "",
                "## 5. FX Timing Method Ablation",
                "",
                summarize_timing_ablation(ablation_records),
            ]
        )
        extra_exports["timing_ablation_study_ids"] = ablation_ids

    report_md = "\n".join(sections) + "\n"
    export_dir = args.artifacts / "research_exports" / study_id
    export_dir.mkdir(parents=True, exist_ok=True)
    (export_dir / "paper_report.md").write_text(report_md, encoding="utf-8")
    (export_dir / "paper_metrics.json").write_bytes(canonical_bytes(extra_exports))
    print()
    print(report_md)


if __name__ == "__main__":
    main()
