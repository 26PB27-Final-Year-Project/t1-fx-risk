"""Explain timing sensitivity using saved forecasts, LP inputs and decisions."""

from collections import defaultdict

from t1fx.storage import RunStore, digest


def timing_sensitivity(root, rows):
    store = RunStore(root)
    groups = defaultdict(list)
    episodes = defaultdict(list)
    for row in rows:
        if row["policy_id"] not in ("scenario-lp-v1", "fallback-fixed-0.5"):
            continue
        run_id = row["run_id"]
        forecast = store.read(run_id, "timing_forecasts.json")
        problem = store.read(run_id, "funding_problem.json")
        plan = store.read(run_id, "funding_plan.json")
        probabilities = [p["p_credit_after_target"] for p in forecast["predictions"]]
        episode = (row["dataset_id"], row["scenario_id"])
        entry = {
            "timing_bias_minutes": row.get("timing_bias_minutes", 0),
            "forecast_hash": digest(forecast["arrivals"]),
            "requirement_hash": digest(problem),
            "allocation_hash": digest(
                sorted(
                    (
                        a["bucket"]["cash_pool_id"],
                        a["bucket"]["currency"],
                        a["incremental_reserve_minor"],
                    )
                    for a in plan["allocations"]
                )
            ),
            "predictions": len(probabilities),
            "all_after_deadline": bool(probabilities) and all(p == 1 for p in probabilities),
            "mixed_probabilities": sum(0 < p < 1 for p in probabilities),
            "fallback_used": plan["fallback_used"],
        }
        # Compare timing shifts only; budgets, random draws, shocks and costs stay fixed.
        key = (
            *episode,
            row["budget_limit"],
            row["forecast_seed"],
            row.get("common_shock_weight", 0.5),
            row.get("cost_multiplier", 1),
        )
        groups[key].append(entry)
        episodes[episode].append(entry)
    compared = set()
    changed = {name: set() for name in ("forecasts", "requirements", "allocations")}
    for key, entries in groups.items():
        if len({e["timing_bias_minutes"] for e in entries}) < 2:
            continue
        episode = key[:2]
        compared.add(episode)
        for name, field in (
            ("forecasts", "forecast_hash"),
            ("requirements", "requirement_hash"),
            ("allocations", "allocation_hash"),
        ):
            if len({e[field] for e in entries}) > 1:
                changed[name].add(episode)
    all_late = sum(all(e["all_after_deadline"] for e in entries) for entries in episodes.values())
    messages = []
    if not compared:
        messages.append(
            "Only one timing shift was evaluated per matched setting; timing sensitivity was not tested."
        )
    if all_late:
        messages.append(
            f"In {all_late} of {len(episodes)} episodes, every evaluated receipt forecast "
            "remained after its target deadline. These forecasts offer no cash before those deadlines."
        )
    if compared and not changed["forecasts"] and not changed["requirements"] and not changed["allocations"]:
        messages.append(
            "Flat timing run: forecasts, requirements, and allocations did not change across timing shifts."
        )
    if compared and not changed["requirements"]:
        messages.append(
            "The saved LP requirements were identical across timing shifts. "
            "Changing arrival times did not change the cash deficits supplied to the optimizer."
        )
    if compared and changed["requirements"] and not changed["allocations"]:
        messages.append(
            "Some LP requirements changed, but reserve allocations stayed the same. "
            "This evidence alone does not identify which constraints determined the allocations."
        )
    if changed["allocations"]:
        messages.append(
            f"Reserve allocations changed in {len(changed['allocations'])} of "
            f"{len(compared)} timing-tested episodes. This measures sensitivity, not better performance."
        )
    if any(e["fallback_used"] for entries in episodes.values() for e in entries):
        messages.append(
            "At least one scenario optimizer used its fallback policy; inspect solver reasons in the saved plans."
        )
    return {
        "schema_version": 1,
        "synthetic_episodes": len(episodes),
        "timing_tested_episodes": len(compared),
        **{f"changed_{name}_episodes": len(values) for name, values in changed.items()},
        "all_forecasts_after_deadline_episodes": all_late,
        "mixed_probability_episodes": sum(
            any(e["mixed_probabilities"] for e in entries) for entries in episodes.values()
        ),
        "messages": messages,
        "limitations": "Counts describe synthetic episodes. Repeated budgets, costs and forecasts do not add independent observations.",
    }
