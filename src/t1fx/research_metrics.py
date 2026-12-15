"""Paired, episode-clustered descriptive uncertainty for synthetic policy studies."""

from collections import defaultdict

import numpy as np


def policy_uncertainty(rows, *, seed=42, repetitions=1000):
    """Average forecast repeats first; never count them as independent evidence.

    Each input delta is paired against fixed-0 on the same replay. Resampling
    whole synthetic episodes preserves that pairing. These intervals describe
    generator uncertainty, not confidence about real-world effectiveness.
    """
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        key = (
            row["currency"],
            row["budget_limit"],
            row["policy_id"],
            row.get("common_shock_weight", 0.5),
            row.get("timing_bias_minutes", 0),
            row.get("cost_multiplier", 1),
        )
        groups[key][(row["dataset_id"], row["scenario_id"])].append(row)
    result = []
    for (currency, budget, policy, shock, bias, cost), episodes in sorted(groups.items()):
        episode_rows = sorted(episodes.items())
        sample = np.asarray(
            [
                [
                    np.mean([float(r[field]) for r in values])
                    for field in ("failures_avoided_vs_no_reserve", "cost_saved_vs_no_reserve")
                ]
                for _, values in episode_rows
            ]
        )
        has_planning = all(
            r.get("planning_objective") is not None
            for _, values in episode_rows
            for r in values
        )
        planning_mean = (
            float(
                np.mean(
                    [
                        np.mean([float(r["planning_objective"]) for r in values])
                        for _, values in episode_rows
                    ]
                )
            )
            if has_planning
            else None
        )
        count = len(sample)
        item = {
            "currency": currency,
            "budget_limit": budget,
            "policy_id": policy,
            "common_shock_weight": shock,
            "timing_bias_minutes": bias,
            "cost_multiplier": cost,
            "synthetic_episodes": count,
            "status": "INSUFFICIENT_EPISODES"
            if count < 2
            else ("FEW_EPISODES" if count < 10 else "OK"),
            "bootstrap_seed": seed,
            "repetitions": repetitions if count >= 2 else 0,
            "planning_objective": {"mean": planning_mean},
        }
        rng = np.random.default_rng(seed)
        means = (
            np.asarray(
                [sample[rng.integers(count, size=count)].mean(axis=0) for _ in range(repetitions)]
            )
            if count >= 2
            else None
        )
        for index, name in enumerate(("failures_avoided", "cost_saved")):
            item[name] = {
                "mean": float(sample[:, index].mean()),
                "lower_95": float(np.quantile(means[:, index], 0.025))
                if means is not None
                else None,
                "upper_95": float(np.quantile(means[:, index], 0.975))
                if means is not None
                else None,
            }
        lower_cost = item["cost_saved"]["lower_95"]
        mean_cost = item["cost_saved"]["mean"]
        item["beats_no_reserve_on_replay_cost"] = bool(
            policy != "fixed-0" and lower_cost is not None and lower_cost > 0
        )
        if policy == "fixed-0":
            item["replay_cost_verdict"] = "REFERENCE_BASELINE"
        elif lower_cost is None:
            item["replay_cost_verdict"] = "INSUFFICIENT_EPISODES"
        elif lower_cost > 0:
            item["replay_cost_verdict"] = "BETTER_ON_REPLAY_COST"
        elif mean_cost < 0:
            item["replay_cost_verdict"] = "NEGATIVE_ON_REPLAY_COST"
        else:
            item["replay_cost_verdict"] = "INTERVAL_CROSSES_ZERO"
        result.append(item)
    return result


def pairwise_policy_comparisons(
    rows,
    *,
    target_policy: str = "scenario-lp-v1",
    seed: int = 42,
    repetitions: int = 1000,
    permutation_draws: int = 10000,
):
    """Compare target_policy head-to-head against each baseline on matched episodes.

    Forecast repeats within an episode are averaged before episode-level pairing so
    stochastic draws never inflate effective sample size.
    """
    settings = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in rows:
        setting = (
            row["currency"],
            row["budget_limit"],
            row.get("common_shock_weight", 0.5),
            row.get("timing_bias_minutes", 0),
            row.get("cost_multiplier", 1),
        )
        episode = (row["dataset_id"], row["scenario_id"])
        settings[setting][row["policy_id"]][episode].append(row)

    results = []
    for (currency, budget, shock, bias, cost), by_policy in sorted(settings.items()):
        target_episodes = by_policy.get(target_policy)
        if not target_episodes:
            continue
        for comparator, comp_episodes in sorted(by_policy.items()):
            if comparator == target_policy:
                continue
            matched = sorted(set(target_episodes) & set(comp_episodes))
            if not matched:
                continue
            cost_deltas = []
            fail_deltas = []
            target_costs = []
            comp_costs = []
            for ep in matched:
                t_vals = target_episodes[ep]
                c_vals = comp_episodes[ep]
                t_cost = float(np.mean([float(r["total_cost"]) for r in t_vals]))
                c_cost = float(np.mean([float(r["total_cost"]) for r in c_vals]))
                t_fail = float(np.mean([float(r["failed_count"]) for r in t_vals]))
                c_fail = float(np.mean([float(r["failed_count"]) for r in c_vals]))
                target_costs.append(t_cost)
                comp_costs.append(c_cost)
                cost_deltas.append(c_cost - t_cost)
                fail_deltas.append(c_fail - t_fail)

            sample = np.column_stack([cost_deltas, fail_deltas])
            count = len(matched)
            rng = np.random.default_rng(seed)
            boot = (
                np.asarray(
                    [sample[rng.integers(count, size=count)].mean(axis=0) for _ in range(repetitions)]
                )
                if count >= 2
                else None
            )
            cost_arr = sample[:, 0]
            obs_mean = float(cost_arr.mean())
            nonzero = cost_arr[cost_arr != 0.0]
            if len(nonzero) == 0:
                p_value = 1.0
            else:
                signs = rng.choice((-1.0, 1.0), size=(permutation_draws, len(cost_arr)))
                perm_means = (signs * cost_arr).mean(axis=1)
                p_value = float((np.sum(np.abs(perm_means) >= abs(obs_mean) - 1e-12) + 1) / (permutation_draws + 1))

            mean_comp = float(np.mean(comp_costs))
            mean_target = float(np.mean(target_costs))
            rel_pct = ((mean_target - mean_comp) / mean_comp * 100.0) if mean_comp > 0 else None

            results.append(
                {
                    "currency": currency,
                    "budget_limit": budget,
                    "common_shock_weight": shock,
                    "timing_bias_minutes": bias,
                    "cost_multiplier": cost,
                    "target_policy": target_policy,
                    "comparator_policy": comparator,
                    "matched_episodes": count,
                    "cost_saved": {
                        "mean": obs_mean,
                        "lower_95": float(np.quantile(boot[:, 0], 0.025)) if boot is not None else None,
                        "upper_95": float(np.quantile(boot[:, 0], 0.975)) if boot is not None else None,
                    },
                    "failures_avoided": {
                        "mean": float(sample[:, 1].mean()),
                        "lower_95": float(np.quantile(boot[:, 1], 0.025)) if boot is not None else None,
                        "upper_95": float(np.quantile(boot[:, 1], 0.975)) if boot is not None else None,
                    },
                    "relative_cost_change_pct": rel_pct,
                    "win_episodes": int(np.sum(cost_arr > 1e-12)),
                    "tie_episodes": int(np.sum(np.abs(cost_arr) <= 1e-12)),
                    "loss_episodes": int(np.sum(cost_arr < -1e-12)),
                    "paired_permutation_p_value": p_value,
                }
            )
    return results
