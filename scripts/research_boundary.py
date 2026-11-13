"""Predeclared synthetic near-deadline cohort; never change the default FX routes.

Creates new datasets from a saved study's resolved configs, then runs the existing
timing/cost grid. A next-joint-day 15:00 receipt is a research override, not a claim
about normal spot-FX settlement or a validated banking product.
"""
import argparse
import json
import time
from pathlib import Path

from research_stress import job_key, stress_request, verify_results

from t1fx.datasets import generate_release, validate_dataset
from t1fx.generation import GenerationConfig
from t1fx.jobs import JobStore, work_once
from t1fx.pipeline import _code_hash
from t1fx.storage import RunStore
from t1fx.studies import validate_study


def boundary_config(config):
    data = config.model_dump(mode='json')
    data['config_id'] = 'timing-boundary-v1'
    for route in data['fx_routes']:
        route.update(profile_id=f"{route['sell_currency'].lower()}-usd-boundary-v1",
                     value_lag=1, credit_time='15:00:00', timezone='America/New_York',
                     classification='scenario_override')
    return GenerationConfig.model_validate(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path, required=True)
    parser.add_argument('--source-study', required=True)
    parser.add_argument('--plan', action='store_true', help='Print the frozen design without generating data')
    parser.add_argument('--retry-job', help='Retry an unchanged failed/canceled study')
    args = parser.parse_args()
    source = RunStore(args.artifacts / 'studies').read(args.source_study, 'study.json')
    configs = []
    for dataset_id in source['configuration']['dataset_ids']:
        validate_dataset(args.artifacts, dataset_id, reuse_verified=True)
        config = GenerationConfig.model_validate_json(
            (args.artifacts / 'datasets' / dataset_id / 'resolved_config.json').read_text())
        configs.append(boundary_config(config))
    design = {
        'source_study': args.source_study, 'code_hash': _code_hash(),
        'purpose': 'Test timing sensitivity when forecast receipts can cross the T+1 payment deadline.',
        'hypothesis': 'Forecast shifts may change LP deficits and reserve decisions; no policy superiority is assumed.',
        'route_override': 'All routes: one joint business day, 15:00 America/New_York expected credit.',
        'held_fixed': 'Source seeds, trade counts, dates, cash fractions, operational assumptions and calendars.',
        'source_dataset_ids': source['configuration']['dataset_ids'],
        'study_grid': stress_request(source).model_dump(mode='json', exclude={'dataset_ids'}),
        'resolved_generation': [config.model_dump(mode='json') for config in configs],
        'limitations': 'Synthetic scenario override; not standard spot FX, not fitted to test outcomes.',
    }
    if args.plan:
        print(json.dumps(design, indent=2))
        return
    # Publish the design BEFORE seeing any generated outcomes.
    design_id = RunStore(args.artifacts / 'research_designs').publish({'design.json': design}, {})
    print(json.dumps({'design_id': design_id}), flush=True)
    datasets = []
    for config in configs:
        dataset_id = generate_release(config, args.artifacts, 'json')['dataset_id']
        datasets.append(dataset_id)
        print(json.dumps({'dataset_id': dataset_id, 'seed': config.seed}), flush=True)
    request = stress_request({'configuration': {'dataset_ids': datasets}})
    counts = validate_study(args.artifacts, request)
    print(json.dumps(counts), flush=True)
    jobs = JobStore(args.artifacts)
    key = job_key(design_id, request, _code_hash())
    if args.retry_job:
        job = jobs.submit_payload(request.model_dump(mode='json'),
                                  key + '-retry-' + args.retry_job, retry_of=args.retry_job)
    else:
        job = jobs.submit(None, request, key)
    print(json.dumps({'job_id': job['job_id']}), flush=True)
    while job['status'] not in ('SUCCEEDED', 'FAILED', 'CANCELED'):
        if not work_once(args.artifacts):
            time.sleep(1)
        job = jobs.get(job['job_id'])
    if job['status'] != 'SUCCEEDED':
        raise RuntimeError(f"{job['job_id']} {job['status']}: {job.get('error')}")
    study_id = job['result']['outputs']['study_id']
    # An immutable link connects the predeclared design to its finished study.
    link_id = RunStore(args.artifacts / 'research_designs').publish(
        {'completion.json': {'design_id': design_id, 'study_id': study_id,
                             'dataset_ids': datasets, 'job_id': job['job_id']}}, {})
    print(json.dumps({'completion_id': link_id, **verify_results(args.artifacts, study_id)}), flush=True)


if __name__ == '__main__':
    main()
