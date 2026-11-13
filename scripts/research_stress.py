"""Run a timing-error/cost grid against the datasets of a saved research study.

This uses the existing durable worker queue; it never regenerates datasets.
"""
import argparse
import json
import time
from collections import defaultdict
from decimal import Decimal
from itertools import product
from pathlib import Path

from t1fx.jobs import JobStore, work_once
from t1fx.pipeline import _code_hash
from t1fx.storage import RunStore, digest
from t1fx.studies import StudyRequest, export_study, validate_study


def stress_request(record):
    return StudyRequest(
        dataset_ids=record['configuration']['dataset_ids'],
        budgets=[15000], forecast_seeds=[42], common_shock_weights=[.5],
        scenario_count=50, timing_bias_minutes=[-120, 0, 120],
        cost_multipliers=[.5, 1, 2], feature_ablations=False,
    )


def job_key(source_study, request, code_hash):
    # A code change must not silently return a successful job from an older release.
    return 'stress-' + digest({'source_study': source_study, 'code_hash': code_hash,
                              'request': request.model_dump(mode='json')})


def verify_results(root, study_id):
    """Check immutable outputs and matched inputs, without contacting providers."""
    store = RunStore(root)
    studies = RunStore(root / 'studies')
    studies.validate(study_id)
    record = studies.read(study_id, 'study.json')
    request = StudyRequest.model_validate(record['configuration'])
    from t1fx.research_diagnostics import timing_sensitivity
    from t1fx.research_metrics import policy_uncertainty
    from t1fx.workflow import dataset_scenarios
    expected = set(product(request.budgets, request.forecast_seeds,
                           request.common_shock_weights, request.timing_bias_minutes,
                           request.cost_multipliers, ('fixed-0', 'fixed-0.5', 'fixed-1',
                                                     'deterministic-lp-v1', 'scenario-lp-v1')))
    original_scenarios = {
        (dataset_id, scenario.scenario_id): scenario.model_dump(mode='json')
        for dataset_id in request.dataset_ids
        for scenario in dataset_scenarios(root, dataset_id)[1]
    }
    def comparison_key(row):
        return (row['dataset_id'], row['scenario_id'], row['budget_limit'],
                row['forecast_seed'], row.get('common_shock_weight', .5),
                row.get('timing_bias_minutes', 0), row.get('cost_multiplier', 1))
    baselines = {comparison_key(row): row for row in record['comparisons']
                 if row['policy_id'] == 'fixed-0'}
    groups, inputs = defaultdict(set), {}
    def same(key, value):
        checksum = digest(value)
        if key in inputs and inputs[key] != checksum:
            raise ValueError(f'Matched study inputs changed: {key}')
        inputs[key] = checksum
    for row in record['comparisons']:
        episode = (row['dataset_id'], row['scenario_id'])
        if episode not in original_scenarios:
            raise ValueError('Study contains an unrequested or non-test episode')
        # Retain actual fallback identity in exports while checking requested policy coverage.
        family = {'fallback-fixed-0.5': 'scenario-lp-v1',
                  'deterministic-lp-v1-fallback-fixed-0.5': 'deterministic-lp-v1'}.get(
                      row['policy_id'], row['policy_id'])
        setting = (Decimal(row['budget_limit']), row['forecast_seed'],
                   row.get('common_shock_weight', .5), row.get('timing_bias_minutes', 0),
                   row.get('cost_multiplier', 1), family)
        if setting in groups[episode]:
            raise ValueError('Duplicate policy setting in episode')
        groups[episode].add(setting)
        run_id = row['run_id']
        manifest = store.validate(run_id)
        if manifest['code_hash'] != record['code_hash']:
            raise ValueError('Run and study code provenance differ')
        if (manifest['policy_id'] != row['policy_id']
                or manifest['scenario_id'] != row['scenario_id']
                or manifest.get('scenario_seed') != row['forecast_seed']
                or manifest['common_shock_weight'] != row.get('common_shock_weight', .5)
                or manifest.get('timing_bias_minutes', 0) != row.get('timing_bias_minutes', 0)
                or manifest['scenario_count'] != request.scenario_count):
            raise ValueError('Comparison row disagrees with run metadata')
        metrics = store.read(run_id, 'metrics.json')
        if any(row.get(k) != v for k, v in metrics.items()):
            raise ValueError('Comparison row disagrees with replay metrics')
        baseline = baselines.get(comparison_key(row))
        if baseline is None:
            raise ValueError('Incomplete stress grid: missing no-reserve baseline')
        if (row['failures_avoided_vs_no_reserve'] != baseline['failed_count'] - row['failed_count']
                or Decimal(row['cost_saved_vs_no_reserve']) !=
                Decimal(baseline['total_cost']) - Decimal(row['total_cost'])):
            raise ValueError('Policy differences do not match the no-reserve baseline')
        scenario = store.read(run_id, 'scenario.json')
        original = dict(original_scenarios[episode])
        costs = original.pop('costs')
        multiplier = Decimal(str(row.get('cost_multiplier', 1)))
        stressed = scenario.pop('costs')
        for key in ('annual_bridge_rate', 'daily_late_rate'):
            if Decimal(stressed[key]) != Decimal(costs[key]) * multiplier:
                raise ValueError('Replay cost multiplier disagrees with saved scenario')
        if stressed['fallback_fee_minor'] != int(Decimal(costs['fallback_fee_minor']) * multiplier):
            raise ValueError('Replay route fee disagrees with saved scenario')
        if scenario != original:
            raise ValueError('Study scenario differs from the saved held-out dataset')
        same((episode, 'scenario'), scenario)
        same((episode, 'rates'), store.read(run_id, 'fx_rates.json'))
        same((episode, row['forecast_seed'], row.get('common_shock_weight', .5),
              row.get('timing_bias_minutes', 0), 'draws'),
             store.read(run_id, 'timing_forecasts.json'))
        if row['policy_id'] == 'fixed-0':
            same((episode, 'baseline_events'), store.read(run_id, 'events.json'))
    if set(groups) != set(original_scenarios) or any(settings != expected for settings in groups.values()):
        raise ValueError('Incomplete stress grid')
    if sorted(record['reference_runs']) != sorted({r['run_id'] for r in record['comparisons']}):
        raise ValueError('Study run references do not match its comparison rows')
    if record['uncertainty'] != policy_uncertainty(record['comparisons']):
        raise ValueError('Study intervals do not match its comparison rows')
    diagnostics = timing_sensitivity(root, record['comparisons'])
    if 'timing_sensitivity' in record and record['timing_sensitivity'] != diagnostics:
        raise ValueError('Study timing diagnostics do not match the saved runs')
    # Exports sit beside, never inside, the immutable artifact bundles.
    directory = root / 'research_exports' / study_id
    directory.mkdir(parents=True, exist_ok=True)
    for format in ('json', 'csv'):
        data = export_study(root, study_id, format)
        target = directory / f'study.{format}'
        if target.exists() and target.read_bytes() != data:
            raise ValueError(f'Existing export differs: {target}')
        target.write_bytes(data)
    return {'study_id': study_id, 'episodes': len(groups),
            'policy_rows': len(record['comparisons']),
            'validated_runs': len(record['reference_runs']),
            'episodes_with_changed_forecast_draws': diagnostics['changed_forecasts_episodes'],
            'episodes_with_changed_scenario_lp_allocation': diagnostics['changed_allocations_episodes'],
            'timing_sensitivity': diagnostics,
            'exports': str(directory)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source-study')
    mode.add_argument('--verify-study', help='Verify and export a completed grid without rerunning it')
    parser.add_argument('--retry-job', help='Resume a failed/canceled job with this exact grid')
    args = parser.parse_args()
    if args.verify_study:
        if args.retry_job:
            parser.error('--retry-job requires --source-study')
        print(json.dumps(verify_results(args.artifacts, args.verify_study)), flush=True)
        return
    store = RunStore(args.artifacts / 'studies')
    source = store.read(args.source_study, 'study.json')
    request = stress_request(source)
    counts = validate_study(args.artifacts, request)
    print(json.dumps({'source_study': args.source_study, **counts}), flush=True)
    jobs = JobStore(args.artifacts)
    key = job_key(args.source_study, request, _code_hash())
    if args.retry_job:
        job = jobs.submit_payload(request.model_dump(mode='json'),
                                  key + '-retry-' + args.retry_job, retry_of=args.retry_job)
    else:
        job = jobs.submit(None, request, key)
    print(json.dumps({'job_id': job['job_id']}), flush=True)
    while job['status'] not in ('SUCCEEDED', 'FAILED', 'CANCELED'):
        if not work_once(args.artifacts):
            time.sleep(1)  # An existing worker may own this job.
        job = jobs.get(job['job_id'])
    if job['status'] != 'SUCCEEDED':
        raise RuntimeError(f"Study {job['job_id']} {job['status']}: {job.get('error')}")
    study_id = job['result']['outputs']['study_id']
    store.validate(study_id)
    record = store.read(study_id, 'study.json')
    print(json.dumps({'study_id': study_id, 'policy_rows': len(record['comparisons']),
                      'interval_rows': len(record['uncertainty']),
                      'code_hash': record['code_hash']}), flush=True)
    print(json.dumps(verify_results(args.artifacts, study_id)), flush=True)


if __name__ == '__main__':
    main()
