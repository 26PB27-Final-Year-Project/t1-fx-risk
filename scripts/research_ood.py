"""Predeclared liquidity and operational shifts evaluated with unchanged saved models."""
import argparse
import hashlib
import json
from pathlib import Path

from t1fx.cohort_evaluation import evaluate_cohort
from t1fx.datasets import generate_release, validate_dataset
from t1fx.experiments import csv_bytes, run_experiment
from t1fx.generation import GenerationConfig
from t1fx.models import RiskModel
from t1fx.pipeline import _code_hash
from t1fx.research_diagnostics import timing_sensitivity
from t1fx.research_metrics import policy_uncertainty
from t1fx.storage import RunStore, canonical_bytes
from t1fx.timing import load_model

FAMILIES = {
    'liquidity': {'opening_cash_fraction': '0.5', 'funding_stress_rate': .3},
    'operational': {'late_confirmation_rate': .25, 'ssi_mismatch_rate': .25,
                    'missed_fx_cutoff_rate': .3, 'fx_missing_rate': .15, 'fx_late_minutes': 480},
}


def run(root, source_id):
    source = RunStore(root/'studies').read(source_id, 'study.json')
    dataset_ids = source.get('configuration', {}).get('dataset_ids', [])
    if not dataset_ids or len(dataset_ids) > 5 or len(set(dataset_ids)) != len(dataset_ids):
        raise ValueError('Source study must contain one to five distinct datasets')
    for dataset_id in dataset_ids:
        fitted = source.get('model_evaluation', {}).get(dataset_id, {})
        if not fitted.get('risk_model_id') or not fitted.get('timing_model_id'):
            raise ValueError('Source study must have completed risk and timing models for every dataset')
        risk = RiskModel(root, fitted['risk_model_id'])
        timing, _ = load_model(root, fitted['timing_model_id'])
        if (risk.artifacts['training_manifest.json']['dataset_id'] != dataset_id
                or timing.dataset_id != dataset_id):
            raise ValueError('Source model training dataset does not match the declared source dataset')
    # Freeze all assumptions before generating or inspecting shifted outcomes.
    design = {'source_study': source_id, 'families': FAMILIES, 'budget_usd': 15000,
              'forecast_seed': 42, 'draws': 50, 'common_shock_weight': .5,
              'code_hash': _code_hash(), 'fit_on_shifted_data': False,
              'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'source_models': source['model_evaluation']}
    design_id = RunStore(root/'research_designs').publish({'design.json': design}, {})
    print(json.dumps({'design_id': design_id}), flush=True)
    completed = {}
    for family, overrides in FAMILIES.items():
        rows, metrics, dataset_ids = [], [], []
        for dataset_id in source['configuration']['dataset_ids']:
            validate_dataset(root, dataset_id, reuse_verified=True)
            config = json.loads((root/'datasets'/dataset_id/'resolved_config.json').read_text())
            # Retaining seeds isolates the declared mechanism changes; draws use named streams.
            config.update(overrides | {'config_id': f'ood-{family}-v1'})
            shifted = generate_release(GenerationConfig.model_validate(config), root, 'json')['dataset_id']
            dataset_ids.append(shifted)
            fitted = source['model_evaluation'][dataset_id]
            metrics.append(evaluate_cohort(root, shifted, fitted['risk_model_id']))
            report = run_experiment(root, [shifted], [1500000],
                timing_model_id=fitted['timing_model_id'], seeds=[42], scenario_count=50,
                common_shock_weights=[.5])
            rows.extend(json.loads((Path(report['directory'])/'report.json').read_text())['comparisons'])
            print(json.dumps({'family': family, 'dataset_id': shifted, 'source_dataset_id': dataset_id}), flush=True)
        record = {'kind': 'out-of-distribution-study', 'design_id': design_id,
            'source_study': source_id, 'family': family, 'overrides': overrides,
            'dataset_ids': dataset_ids, 'model_evaluation': metrics,
            'comparisons': rows, 'uncertainty': policy_uncertainty(rows),
            'timing_sensitivity': timing_sensitivity(root, rows),
            'reference_runs': sorted({r['run_id'] for r in rows}), 'code_hash': _code_hash(),
            'limitations': ['Synthetic mechanism shifts; not real-bank validation.',
                'Models, calibration and thresholds were frozen in the source study; no shifted-data fitting.',
                'Policy and classifier results answer different questions; risk scores do not drive the LP.']}
        store = RunStore(root/'ood_studies')
        study_id = store.publish({'study.json': record}, {'kind': 'ood-study', 'family': family})
        store.validate(study_id)
        for run_id in record['reference_runs']:
            RunStore(root).validate(run_id)
        directory = root/'research_exports'/study_id
        directory.mkdir(parents=True, exist_ok=True)
        for name, content in (('study.json', canonical_bytes(record)), ('study.csv', csv_bytes(rows))):
            path = directory/name
            if path.exists() and path.read_bytes() != content:
                raise ValueError(f'Existing export differs: {path}')
            path.write_bytes(content)
        completed[family] = study_id
        print(json.dumps({'family': family, 'study_id': study_id, 'policy_rows': len(rows)}), flush=True)
    return completed


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path, required=True)
    parser.add_argument('--source-study', required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.artifacts, args.source_study)), flush=True)
