from t1fx.research_metrics import policy_uncertainty


def rows(repeats=1):
    return [
        dict(
            currency="USD",
            budget_limit="10",
            policy_id="scenario-lp-v1",
            dataset_id="a",
            scenario_id=str(day),
            failures_avoided_vs_no_reserve=day,
            cost_saved_vs_no_reserve=str(day * 2),
        )
        for day in range(4)
        for _ in range(repeats)
    ]


def test_repeats_do_not_increase_independent_sample_size_or_narrow_intervals():
    baseline = policy_uncertainty(rows())
    assert baseline == policy_uncertainty(rows(20))
    assert baseline[0]["synthetic_episodes"] == 4
    assert baseline[0]["failures_avoided"]["mean"] == 1.5
    assert baseline[0]["status"] == "FEW_EPISODES"
    assert baseline[0]["cost_saved"]["lower_95"] < 3 < baseline[0]["cost_saved"]["upper_95"]


def test_one_episode_has_no_interval_and_assumptions_are_separate():
    evidence = rows()[:1]
    assert policy_uncertainty(evidence)[0]["cost_saved"]["lower_95"] is None
    assert len(policy_uncertainty(evidence + [evidence[0] | {"common_shock_weight": 1}])) == 2
