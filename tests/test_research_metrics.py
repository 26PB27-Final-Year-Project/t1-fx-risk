from t1fx.research_metrics import pairwise_policy_comparisons, policy_uncertainty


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


def test_replay_cost_verdict_and_planning_objective_stay_distinct():
    # Negative or crossing-zero replay cost intervals must not be judged better, even with lower planning objective.
    mixed = [
        dict(
            currency="USD",
            budget_limit="15000.00",
            policy_id="scenario-lp-v1",
            dataset_id=seed,
            scenario_id=f"day-{day}",
            planning_objective="50.00",
            failures_avoided_vs_no_reserve=1,
            cost_saved_vs_no_reserve=val,
        )
        for seed, vals in (("s1", ("-6.00", "7.08")), ("s2", ("-2.10", "0.50")), ("s3", ("-1.20", "-0.35")))
        for day, val in enumerate(vals)
    ]
    summary = policy_uncertainty(mixed)
    assert len(summary) == 1
    assert summary[0]["planning_objective"]["mean"] == 50.0
    assert summary[0]["beats_no_reserve_on_replay_cost"] is False
    assert summary[0]["replay_cost_verdict"] in ("NEGATIVE_ON_REPLAY_COST", "INTERVAL_CROSSES_ZERO")
    positive = [row | {"cost_saved_vs_no_reserve": "12.00"} for row in mixed]
    better = policy_uncertainty(positive)
    assert better[0]["beats_no_reserve_on_replay_cost"] is True
    assert better[0]["replay_cost_verdict"] == "BETTER_ON_REPLAY_COST"


def test_study_protocol_checks_flag_small_cohorts_missing_hypothesis_and_mixed_stress(tmp_path):
    from t1fx.studies import StudyRequest, study_protocol_checks

    for suffix, seed, stress in (("a", 7, 0.1), ("b", 42, 0.3)):
        directory = tmp_path / "datasets" / f"dataset-{suffix * 20}"
        directory.mkdir(parents=True)
        (directory / "resolved_config.json").write_text(
            f'{{"seed": {seed}, "start_date": "2026-07-06", "trading_days": 10, "funding_stress_rate": {stress}}}'
        )
    req = StudyRequest(
        dataset_ids=["dataset-" + "a" * 20, "dataset-" + "b" * 20],
        budgets=[15000],
        hypothesis="",
    )
    checks = study_protocol_checks(tmp_path, req, 4)
    assert checks["independent_episodes"] == 4
    assert checks["same_dates"] is True
    assert checks["separate_stress_regimes"] is False
    assert checks["hypothesis_preregistered"] is False
    assert any("< 10" in flag for flag in checks["flags"])
    assert any("< 3" in flag for flag in checks["flags"])
    assert any("separate studies" in flag for flag in checks["flags"])
    assert any("hypothesis" in flag for flag in checks["flags"])


def test_pairwise_policy_comparisons_respects_episode_clustering_and_significance():
    rows_list = []
    for day in range(10):
        for repeat in range(3):
            rows_list.append(
                dict(
                    currency="USD",
                    budget_limit="100000.00",
                    policy_id="scenario-lp-v1",
                    dataset_id="s1",
                    scenario_id=f"day-{day}",
                    forecast_seed=repeat,
                    failed_count=5,
                    total_cost="140.00",
                )
            )
            rows_list.append(
                dict(
                    currency="USD",
                    budget_limit="100000.00",
                    policy_id="fixed-1",
                    dataset_id="s1",
                    scenario_id=f"day-{day}",
                    forecast_seed=repeat,
                    failed_count=7,
                    total_cost="155.00",
                )
            )
            rows_list.append(
                dict(
                    currency="USD",
                    budget_limit="100000.00",
                    policy_id="fixed-0.5",
                    dataset_id="s1",
                    scenario_id=f"day-{day}",
                    forecast_seed=repeat,
                    failed_count=5,
                    total_cost="140.00",
                )
            )
    pairwise = {r["comparator_policy"]: r for r in pairwise_policy_comparisons(rows_list)}
    assert pairwise["fixed-1"]["matched_episodes"] == 10
    assert pairwise["fixed-1"]["cost_saved"]["mean"] == 15.0
    assert pairwise["fixed-1"]["failures_avoided"]["mean"] == 2.0
    assert pairwise["fixed-1"]["win_episodes"] == 10
    assert pairwise["fixed-1"]["loss_episodes"] == 0
    assert pairwise["fixed-1"]["paired_permutation_p_value"] < 0.01
    assert pairwise["fixed-0.5"]["tie_episodes"] == 10
    assert pairwise["fixed-0.5"]["paired_permutation_p_value"] == 1.0
