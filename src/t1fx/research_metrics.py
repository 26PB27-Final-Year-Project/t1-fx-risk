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
        sample = np.asarray(
            [
                [
                    np.mean([float(r[field]) for r in values])
                    for field in ("failures_avoided_vs_no_reserve", "cost_saved_vs_no_reserve")
                ]
                for _, values in sorted(episodes.items())
            ]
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
        result.append(item)
    return result
