"""Run a bounded live-provider study without changing existing workspace outputs.

uv run --no-sync python scripts/research_release.py --artifacts artifacts/release-study --start-date 2026-08-24
"""
import argparse
import json
from pathlib import Path

from t1fx.jobs import JobStore, work_once
from t1fx.studies import StudyRequest
from t1fx.workflow import WorkflowRequest
from t1fx.storage import digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path, required=True)
    parser.add_argument('--start-date', required=True, help='Explicit first trading date, YYYY-MM-DD')
    args = parser.parse_args()
    jobs = JobStore(args.artifacts)
    def execute(request):
        job = jobs.submit(None, request, 'release-'+digest(request.model_dump(mode='json')))
        while job['status'] not in ('SUCCEEDED', 'FAILED', 'CANCELED'):
            work_once(args.artifacts)
            job = jobs.get(job['job_id'])
        if job['status'] != 'SUCCEEDED':
            raise RuntimeError(job['error'])
        print(json.dumps(job['result']['outputs']), flush=True)
        return job['result']['outputs']
    datasets = [execute(WorkflowRequest(kind='generate', start_date=args.start_date,
                 trade_count=1000, trading_days=30, seed=seed))['dataset_id'] for seed in (7,42,101)]
    execute(StudyRequest(dataset_ids=datasets, budgets=[0,15000], forecast_seeds=[42],
                        common_shock_weights=[0,1], scenario_count=50, feature_ablations=True))


if __name__ == '__main__':
    main()
