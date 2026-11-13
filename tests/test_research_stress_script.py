import csv
import json
import runpy
from pathlib import Path

import pytest

SCRIPT = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/research_stress.py'))


def test_stress_grid_reuses_source_datasets_and_separates_code_versions():
    source = {'configuration': {'dataset_ids': ['dataset-' + 'a' * 20]}}
    request = SCRIPT['stress_request'](source)
    assert request.dataset_ids == source['configuration']['dataset_ids']
    assert request.timing_bias_minutes == [-120, 0, 120]
    assert request.cost_multipliers == [.5, 1, 2]
    assert len(request.budgets) * len(request.timing_bias_minutes) * len(request.cost_multipliers) == 9
    key = SCRIPT['job_key']
    assert key('source', request, 'v1') == key('source', request, 'v1')
    assert key('source', request, 'v1') != key('source', request, 'v2')
    assert key('source', request, 'v1') != key('another', request, 'v1')


def test_verified_exports_and_missing_grid_rejection(tmp_path):
    from t1fx.datasets import generate_release
    from t1fx.experiments import run_experiment
    from t1fx.generation import load_config
    from t1fx.pipeline import _code_hash
    from t1fx.storage import RunStore
    from t1fx.studies import StudyRequest
    from t1fx.timing import train_timing

    config = load_config(Path('configs/generation/smoke.json')).model_copy(
        update={'trade_count': 80, 'trading_days': 4})
    dataset = generate_release(config, tmp_path, 'json')['dataset_id']
    timing = train_timing(tmp_path, dataset)['timing_model_id']
    request = StudyRequest(dataset_ids=[dataset], budgets=[15000], forecast_seeds=[42],
        timing_bias_minutes=[-120, 120], cost_multipliers=[1], scenario_count=5)
    result = run_experiment(tmp_path, [dataset], [1500000], timing_model_id=timing,
                            timing_bias_minutes=[-120, 120], scenario_count=5)
    report = json.loads((Path(result['directory']) / 'report.json').read_text())
    record = {'configuration': request.model_dump(mode='json'),
              'comparisons': report['comparisons'], 'uncertainty': report['uncertainty'],
              'reference_runs': [r['run_id'] for r in report['comparisons']],
              'code_hash': _code_hash()}
    store = RunStore(tmp_path / 'studies')
    study = store.publish({'study.json': record}, {})
    verified = SCRIPT['verify_results'](tmp_path, study)
    assert verified['policy_rows'] == 10
    exports = Path(verified['exports'])
    assert json.loads((exports / 'study.json').read_text()) == record
    with (exports / 'study.csv').open(encoding='utf-8-sig') as stream:
        assert len(list(csv.DictReader(stream))) == 10
    assert SCRIPT['verify_results'](tmp_path, study) == verified
    # A valid checksum does not prove the experiment grid is complete.
    record['comparisons'] = record['comparisons'][:-1]
    incomplete = store.publish({'study.json': record}, {})
    with pytest.raises(ValueError, match='Incomplete stress grid'):
        SCRIPT['verify_results'](tmp_path, incomplete)
