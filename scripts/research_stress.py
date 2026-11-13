"""Run a timing-error/cost grid against the datasets of a saved research study.

This uses the existing durable worker queue; it never regenerates datasets.
"""
import argparse
import json
import time
from collections import defaultdict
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
    expected = set(product(request.timing_bias_minutes, request.cost_multipliers,
                           ('fixed-0', 'fixed-0.5', 'fixed-1',
                            'deterministic-lp-v1', 'scenario-lp-v1')))
    groups, inputs, forecasts, allocations = defaultdict(set), {}, {}, defaultdict(set)
    def same(key, value):
        checksum = digest(value)
        if key in inputs and inputs[key] != checksum:
            raise ValueError(f'Matched study inputs changed: {key}')
        inputs[key] = checksum
    for row in record['comparisons']:
        episode = (row['dataset_id'], row['scenario_id'])
        setting = (row['timing_bias_minutes'], row['cost_multiplier'], row['policy_id'])
        if setting in groups[episode]:
            raise ValueError('Duplicate policy setting in episode')
        groups[episode].add(setting)
        run_id = row['run_id']
        manifest = store.validate(run_id)
        if manifest['code_hash'] != record['code_hash']:
            raise ValueError('Run and study code provenance differ')
        scenario = store.read(run_id, 'scenario.json')
        scenario.pop('costs')  # Only this scenario field is intentionally stressed.
        same((episode, 'scenario'), scenario)
        same((episode, 'rates'), store.read(run_id, 'fx_rates.json'))
        same((episode, row['timing_bias_minutes'], 'draws'),
             store.read(run_id, 'timing_forecasts.json'))
        if row['policy_id'] == 'fixed-0':
            same((episode, 'baseline_events'), store.read(run_id, 'events.json'))
        if row['policy_id'] == 'scenario-lp-v1':
            plan = store.read(run_id, 'funding_plan.json')
            allocations[episode].add(digest([
                (a['bucket'], a['incremental_reserve_minor']) for a in plan['allocations']]))
            forecasts.setdefault(episode, set()).add(
                digest(store.read(run_id, 'timing_forecasts.json')['arrivals']))
    if not groups or any(settings != expected for settings in groups.values()):
        raise ValueError('Incomplete stress grid')
    if any(u['synthetic_episodes'] != len(groups) for u in record['uncertainty']):
        raise ValueError('Interval sample size differs from episode count')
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
            'episodes_with_changed_forecast_draws': sum(len(v) > 1 for v in forecasts.values()),
            'episodes_with_changed_scenario_lp_allocation': sum(len(v) > 1 for v in allocations.values()),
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
