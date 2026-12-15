import { useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select } from '@/components/ui/select';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/table';
import { useResearchStudy } from './useResearchStudy';

const number = (value: number | null | undefined, digits = 2) =>
  value == null ? 'Unavailable' : value.toLocaleString('en-US', { maximumFractionDigits: digits });

const decimal = (value: number | null | undefined, digits = 4) =>
  value == null ? 'n/a' : value.toFixed(digits);

const policyName = (id: string) =>
  ({
    'fixed-0': 'No additional funding (fixed-0)',
    'fixed-0.5': 'Half reserve (fixed-0.5)',
    'fixed-1': 'Full reserve (fixed-1)',
    'deterministic-lp-v1': 'Deterministic LP (deterministic-lp-v1)',
    'scenario-lp-v1': 'Scenario LP (scenario-lp-v1)',
  }[id] || id);

const ablationLabel = (group: string) =>
  ({
    all_features: 'All features',
    without_cash: 'Without cash coverage',
    without_counterparty_history: 'Without counterparty history',
    without_lifecycle: 'Without lifecycle & SSI state',
  }[group] || group);

const FIELD_META: readonly {
  key: 'budgets' | 'seeds' | 'shocks' | 'count' | 'bias' | 'costs';
  label: string;
  hint: string;
}[] = [
  { key: 'budgets', label: 'Study budgets (USD)', hint: 'Reserve caps tested per day (comma-separated)' },
  { key: 'seeds', label: 'Forecast seeds', hint: 'RNG seeds for Monte Carlo FX draws' },
  { key: 'shocks', label: 'Shared-delay weights', hint: '0 = independent routes, 1 = market-wide shock' },
  { key: 'count', label: 'Timing draws', hint: 'Scenario count sampled per episode (1–500)' },
  { key: 'bias', label: 'Forecast error (minutes)', hint: 'Shift predicted FX arrivals (e.g. -120, 0, 120)' },
  { key: 'costs', label: 'Replay cost multipliers', hint: 'Scale late/bridge rates (e.g. 0.5, 1, 2)' },
];

type Dataset = { dataset_id: string; name: string };
type StudyTab = 'outcomes' | 'significance' | 'models';

function TimingSensitivity({ report }: { report: any }) {
  if (!report) return null;
  const isFlat =
    report.timing_tested_episodes > 0 &&
    (report.changed_forecasts_episodes ?? 0) === 0 &&
    report.changed_requirements_episodes === 0 &&
    report.changed_allocations_episodes === 0;
  return (
    <section className="study-protocol-banner" aria-label="Timing sensitivity">
      <h3>Timing sensitivity</h3>
      <p>
        {report.timing_tested_episodes} episodes tested across timing shifts ·{' '}
        {report.changed_forecasts_episodes ?? 0} with changed forecasts ·{' '}
        {report.changed_requirements_episodes} with changed cash shortfalls ·{' '}
        {report.changed_allocations_episodes} with changed reserves
      </p>
      {isFlat && (
        <p>
          Diagnostic: forecasts, requirements, and allocations did not change across timing shifts.
        </p>
      )}
      {report.messages.map((message: string) => (
        <p key={message}>{message}</p>
      ))}
    </section>
  );
}

function replayVerdict(row: any): string {
  if (row.policy_id === 'fixed-0') return 'Reference baseline';
  const lower = row.cost_saved?.lower_95;
  if (lower == null) return 'Weak (< 2 episodes)';
  if (lower > 0) return 'Better (95% CI > 0)';
  if (row.cost_saved.mean < 0) return 'Negative / not better';
  return 'Not better (CI crosses 0)';
}

function meanMetric(items: Record<string, any>[], key: string): number | null {
  const values = items.map(item => item?.[key]).filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
  if (!values.length) return null;
  return values.reduce((acc, v) => acc + v, 0) / values.length;
}

function PairedSignificancePanel({ rows }: { rows: any[] | undefined }) {
  if (!rows || !rows.length) {
    return (
      <p className="study-panel-note">
        Head-to-head significance comparisons are available for newly run multi-policy studies (this saved study pre-dates pairwise export).
      </p>
    );
  }
  return (
    <>
      <p className="study-panel-note">
        Matched episode-level comparison of Scenario LP against each baseline (forecast repeats averaged per episode before bootstrap and sign-flip tests).
      </p>
      <div className="table-wrap">
        <Table className="numeric-table">
          <TableHeader>
            <TableRow>
              <TableHead>Comparator</TableHead>
              <TableHead>USD budget</TableHead>
              <TableHead>Shift / mult</TableHead>
              <TableHead>Episodes</TableHead>
              <TableHead>Δ Cost saved (95% CI)</TableHead>
              <TableHead>Cost change</TableHead>
              <TableHead>Δ Failures (95% CI)</TableHead>
              <TableHead>W / T / L</TableHead>
              <TableHead>Sign-flip p</TableHead>
              <TableHead>Verdict</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r: any, i: number) => {
              const sig = typeof r.paired_permutation_p_value === 'number' && r.paired_permutation_p_value < 0.05;
              const rel = typeof r.relative_cost_change_pct === 'number' ? `${r.relative_cost_change_pct >= 0 ? '+' : ''}${r.relative_cost_change_pct.toFixed(1)}%` : 'n/a';
              return (
                <TableRow key={`${r.budget_limit}-${r.comparator_policy}-${r.timing_bias_minutes}-${r.cost_multiplier}-${i}`}>
                  <TableCell>{policyName(r.comparator_policy)}</TableCell>
                  <TableCell>{number(Number(r.budget_limit))}</TableCell>
                  <TableCell>{r.timing_bias_minutes ?? 0}m / {r.cost_multiplier ?? 1}×</TableCell>
                  <TableCell>{r.matched_episodes}</TableCell>
                  <TableCell>
                    {number(r.cost_saved?.mean)} ({number(r.cost_saved?.lower_95)} to {number(r.cost_saved?.upper_95)})
                  </TableCell>
                  <TableCell>{rel}</TableCell>
                  <TableCell>
                    {number(r.failures_avoided?.mean)} ({number(r.failures_avoided?.lower_95)} to {number(r.failures_avoided?.upper_95)})
                  </TableCell>
                  <TableCell>{`${r.win_episodes} / ${r.tie_episodes} / ${r.loss_episodes}`}</TableCell>
                  <TableCell>{decimal(r.paired_permutation_p_value)}</TableCell>
                  <TableCell>
                    <Badge variant="outline" className={`status ${sig ? 'good' : 'neutral'}`}>
                      <span aria-hidden="true" />
                      {sig ? 'p < 0.05' : 'Not significant'}
                    </Badge>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
    </>
  );
}

function ModelEvaluationPanel({ evaluations }: { evaluations: Record<string, any> | undefined }) {
  const entries = Object.values(evaluations || {});
  if (!entries.length) {
    return <p className="study-panel-note">No saved model or ablation evaluations in this study.</p>;
  }
  const modelNames = ['xgboost', 'logistic', 'rules'] as const;
  const riskRows = modelNames
    .map(name => {
      const metrics = entries.map(e => e.risk_metrics?.[name]).filter(Boolean);
      if (!metrics.length) return null;
      return {
        name: name === 'xgboost' ? 'XGBoost (calibrated)' : name === 'logistic' ? 'Logistic regression' : 'Rule baseline',
        seeds: metrics.length,
        roc: meanMetric(metrics, 'roc_auc'),
        pr: meanMetric(metrics, 'pr_auc_average_precision'),
        brier: meanMetric(metrics, 'brier'),
        logLoss: meanMetric(metrics, 'log_loss'),
      };
    })
    .filter((r): r is NonNullable<typeof r> => r !== null);

  const ablationKeys = ['all_features', 'without_cash', 'without_counterparty_history', 'without_lifecycle'] as const;
  const ablationRows = ablationKeys
    .map(group => {
      const metrics = entries.map(e => e.ablations?.groups?.[group]?.test_metrics).filter(Boolean);
      if (!metrics.length) return null;
      return {
        group: ablationLabel(group),
        seeds: metrics.length,
        roc: meanMetric(metrics, 'roc_auc'),
        pr: meanMetric(metrics, 'pr_auc_average_precision'),
        brier: meanMetric(metrics, 'brier'),
        logLoss: meanMetric(metrics, 'log_loss'),
      };
    })
    .filter((r): r is NonNullable<typeof r> => r !== null);

  const timingEntries = entries.map(e => e.timing_metrics).filter(Boolean);
  const timingBrier = meanMetric(timingEntries, 'brier_score');
  const timingObs = meanMetric(timingEntries, 'count');

  return (
    <div className="study-eval-stack">
      {timingEntries.length > 0 && (
        <div className="study-timing-strip" role="region" aria-label="FX timing evaluation summary">
          <div>
            <span>FX timing method</span>
            <strong>{timingEntries[0]?.classification || 'synthetic'}</strong>
          </div>
          <div>
            <span>Datasets</span>
            <strong>{timingEntries.length}</strong>
          </div>
          <div>
            <span>Mean test legs / seed</span>
            <strong>{number(timingObs, 1)}</strong>
          </div>
          <div>
            <span>Mean FX deadline Brier</span>
            <strong>{decimal(timingBrier)}</strong>
          </div>
        </div>
      )}

      {riskRows.length > 0 && (
        <div className="study-eval-block">
          <h4>Settlement-risk models (held-out test splits)</h4>
          <div className="table-wrap">
            <Table className="numeric-table">
              <TableHeader>
                <TableRow>
                  <TableHead>Model</TableHead>
                  <TableHead>Seeds</TableHead>
                  <TableHead>Mean ROC-AUC</TableHead>
                  <TableHead>Mean PR-AUC</TableHead>
                  <TableHead>Mean Brier</TableHead>
                  <TableHead>Mean Log loss</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {riskRows.map(row => (
                  <TableRow key={row.name}>
                    <TableCell>{row.name}</TableCell>
                    <TableCell>{row.seeds}</TableCell>
                    <TableCell>{decimal(row.roc)}</TableCell>
                    <TableCell>{decimal(row.pr)}</TableCell>
                    <TableCell>{decimal(row.brier)}</TableCell>
                    <TableCell>{decimal(row.logLoss)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </div>
      )}

      {ablationRows.length > 0 ? (
        <div className="study-eval-block">
          <h4>Feature-group ablations (refitted independently per group)</h4>
          <div className="table-wrap">
            <Table className="numeric-table">
              <TableHeader>
                <TableRow>
                  <TableHead>Feature set</TableHead>
                  <TableHead>Seeds</TableHead>
                  <TableHead>Mean ROC-AUC</TableHead>
                  <TableHead>Mean PR-AUC</TableHead>
                  <TableHead>Mean Brier</TableHead>
                  <TableHead>Mean Log loss</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {ablationRows.map(row => (
                  <TableRow key={row.group}>
                    <TableCell>{row.group}</TableCell>
                    <TableCell>{row.seeds}</TableCell>
                    <TableCell>{decimal(row.roc)}</TableCell>
                    <TableCell>{decimal(row.pr)}</TableCell>
                    <TableCell>{decimal(row.brier)}</TableCell>
                    <TableCell>{decimal(row.logLoss)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </div>
      ) : (
        <p className="study-panel-note">
          Enable “Include feature-group ablations” before running a study to populate ablation metrics here.
        </p>
      )}
    </div>
  );
}

export function ResearchStudy({ datasets, catalogReady = false }: { datasets: Dataset[]; catalogReady?: boolean }) {
  const study = useResearchStudy(datasets, catalogReady);
  const { draft, setDraft, job, jobId, active, locked, busy, pending } = study;
  const [viewTab, setViewTab] = useState<StudyTab>('outcomes');

  function toggleDataset(datasetId: string, checked: boolean) {
    setDraft(old => {
      const next = checked
        ? [...old.datasets.filter(id => id !== datasetId), datasetId].slice(0, 5)
        : old.datasets.filter(id => id !== datasetId);
      return { ...old, datasets: next };
    });
  }

  function applyStudyPreset(preset: string) {
    if (preset === 'standard') {
      setDraft(old => ({
        ...old,
        budgets: '0,15000,30000',
        seeds: '7,42,101',
        shocks: '0.5',
        count: '100',
        bias: '0',
        costs: '1',
        timingMethod: 'empirical-route-survival-v1',
        ablations: false,
      }));
    } else if (preset === 'paper') {
      setDraft(old => ({
        ...old,
        budgets: '0,30000,100000,250000',
        seeds: '42',
        shocks: '0.5',
        count: '100',
        bias: '0',
        costs: '1',
        timingMethod: 'fitted-timing-dependence-v1',
        ablations: true,
        hypothesis:
          old.hypothesis ||
          'Under near-deadline T+1 FX with on-settlement repayment, scenario-lp-v1 lowers replay cost and missed deadlines vs. fixed and deterministic baselines.',
      }));
    } else if (preset === 'stress') {
      setDraft(old => ({
        ...old,
        budgets: '100000',
        seeds: '42',
        shocks: '0.5',
        count: '100',
        bias: '-120,0,120',
        costs: '0.5,1,2',
        timingMethod: 'fitted-timing-dependence-v1',
      }));
    }
  }

  const normalizedShocks = draft.shocks.replace(/\s+/g, '');
  const shockPreset = ['0', '0.5', '1', '0,0.5,1'].includes(normalizedShocks) ? normalizedShocks : 'custom';

  const currentDesignPreset = (() => {
    const b = draft.budgets.replace(/\s+/g, '');
    const s = draft.seeds.replace(/\s+/g, '');
    const bi = draft.bias.replace(/\s+/g, '');
    const c = draft.costs.replace(/\s+/g, '');
    if (
      b === '0,15000,30000' &&
      s === '7,42,101' &&
      bi === '0' &&
      c === '1' &&
      draft.timingMethod === 'empirical-route-survival-v1' &&
      !draft.ablations
    ) {
      return 'standard';
    }
    if (
      b === '0,30000,100000,250000' &&
      s === '42' &&
      bi === '0' &&
      c === '1' &&
      draft.timingMethod === 'fitted-timing-dependence-v1' &&
      draft.ablations
    ) {
      return 'paper';
    }
    if (
      b === '100000' &&
      s === '42' &&
      bi === '-120,0,120' &&
      c === '0.5,1,2' &&
      draft.timingMethod === 'fitted-timing-dependence-v1'
    ) {
      return 'stress';
    }
    return 'custom';
  })();

  const tabs: { id: StudyTab; label: string }[] = [
    { id: 'outcomes', label: 'Outcomes vs. No Reserve' },
    { id: 'significance', label: 'Paired Significance' },
    { id: 'models', label: 'Models & Ablations' },
  ];

  function handleTabKeyDown(e: React.KeyboardEvent<HTMLButtonElement>, index: number) {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      const delta = e.key === 'ArrowRight' ? 1 : -1;
      const next = tabs[(index + delta + tabs.length) % tabs.length];
      setViewTab(next.id);
      document.getElementById(`study-tab-${next.id}`)?.focus();
    }
  }

  return (
    <details className="workflow-card-disclosure">
      <summary>
        <span className="disclosure-heading">
          <ChevronRight className="disclosure-chevron" size={18} aria-hidden="true" />
          <span className="disclosure-title">Research study · all held-out days</span>
        </span>
        <span className="disclosure-subtitle">Multi-seed evidence · paired CIs · significance &amp; ablations</span>
      </summary>
      <div className="workflow-disclosure-body">
        <p className="study-panel-note">
          Evaluate all held-out test episodes across up to five datasets (max 240 comparisons). Forecast repeats on the
          same scenario are averaged before bootstrap confidence intervals and significance tests are calculated.
        </p>

        <div className="study-block">
          <div className="study-block-header">
            <div>
              <h3>1. Select datasets</h3>
              <p>Choose up to five independent dataset seeds ({draft.datasets.length} selected)</p>
            </div>
          </div>
          {datasets.length === 0 ? (
            <p className="step-hint">Create or load at least one dataset in Step 1 above to run a study.</p>
          ) : (
            <div className="study-dataset-bar">
              <Label>
                Dataset
                <Select
                  label="Study dataset selector"
                  disabled={locked || datasets.length === 0}
                  value=""
                  hideCheck
                  displayValue={
                    draft.datasets.length === 0
                      ? 'Pick a dataset (0/5 selected)'
                      : draft.datasets.length === 1
                        ? (() => {
                            const only = datasets.find(d => d.dataset_id === draft.datasets[0]);
                            return only ? `${only.name} · ${only.dataset_id.slice(-6)}` : '1 dataset selected';
                          })()
                        : `${draft.datasets.length} datasets selected (${draft.datasets.map(id => id.slice(-6)).join(', ')})`
                  }
                  onValueChange={id => {
                    if (!id) return;
                    toggleDataset(id, !draft.datasets.includes(id));
                  }}
                  options={[
                    {
                      value: '',
                      label: `Pick a dataset (${draft.datasets.length}/5 selected)`,
                      disabled: true,
                    },
                    ...datasets.map(d => {
                      const isPicked = draft.datasets.includes(d.dataset_id);
                      return {
                        value: d.dataset_id,
                        label: `${d.name} · ${d.dataset_id.slice(-6)}`,
                        selected: isPicked,
                        disabled: !isPicked && draft.datasets.length >= 5,
                      };
                    }),
                  ]}
                />
              </Label>
              <div className="study-inline-actions">
                <Button
                  type="button"
                  variant="outline"
                  disabled={locked || datasets.length === 0}
                  onClick={() =>
                    setDraft(old => ({
                      ...old,
                      datasets: datasets.slice(0, 5).map(d => d.dataset_id),
                    }))
                  }
                >
                  Select up to 5
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={locked || draft.datasets.length === 0}
                  onClick={() => setDraft(old => ({ ...old, datasets: [] }))}
                >
                  Clear
                </Button>
              </div>
            </div>
          )}
        </div>

        <div className="study-block">
          <div className="study-block-header">
            <div>
              <h3>2. Study preset &amp; parameters</h3>
              <p>Pick a preset configuration or customize individual comparison grids below</p>
            </div>
          </div>
          <div className="study-grid-3">
            <Label>
              Study design preset
              <Select
                label="Study design preset"
                disabled={locked}
                value={currentDesignPreset}
                onValueChange={applyStudyPreset}
                options={[
                  { value: 'standard', label: 'Standard study ($0, $15k, $30k · 100 draws)' },
                  { value: 'paper', label: 'Paper benchmark ($0–$250k · fitted dependence + ablations)' },
                  { value: 'stress', label: 'Timing & cost sensitivity ($100k · ±120m bias · 0.5×/1×/2×)' },
                  { value: 'custom', label: 'Custom grid parameters', disabled: currentDesignPreset !== 'custom' },
                ]}
              />
            </Label>
            <Label>
              Shared FX delay assumption
              <Select
                label="Shared FX delay assumption"
                disabled={locked}
                value={shockPreset}
                onValueChange={value => {
                  if (value !== 'custom') setDraft(old => ({ ...old, shocks: value }));
                }}
                options={[
                  { value: '0', label: 'Independent route delays (0)' },
                  { value: '0.5', label: 'Balanced dependence mixture (0.5)' },
                  { value: '1', label: 'Synchronized FX shock (1)' },
                  { value: '0,0.5,1', label: 'Compare all weights (0, 0.5, 1)' },
                  { value: 'custom', label: 'Custom weights', disabled: shockPreset !== 'custom' },
                ]}
              />
            </Label>
            <Label>
              FX timing method
              <Select
                label="Study FX timing method"
                disabled={locked}
                value={draft.timingMethod}
                onValueChange={value => setDraft(old => ({ ...old, timingMethod: value }))}
                options={[
                  { value: 'empirical-route-survival-v1', label: 'Empirical route survival (default)' },
                  { value: 'calibrated-route-timing-v1', label: 'Calibrated route timing' },
                  { value: 'fitted-timing-dependence-v1', label: 'Fitted timing dependence (train + calibration)' },
                ]}
              />
            </Label>
          </div>
          <div className="study-grid-3">
            {FIELD_META.map(({ key, label, hint }) => (
              <Label key={key}>
                {label}
                <Input
                  aria-label={label}
                  disabled={locked}
                  value={draft[key]}
                  onChange={e => setDraft(old => ({ ...old, [key]: e.target.value }))}
                />
                <small className="field-hint">{hint}</small>
              </Label>
            ))}
          </div>
        </div>

        <div className="study-block">
          <div className="study-block-header">
            <div>
              <h3>3. Pre-registration &amp; execution</h3>
              <p>Record your expected hypothesis before running test comparisons</p>
            </div>
          </div>
          <Label>
            Pre-registered hypothesis (write with budgets before running)
            <Input
              aria-label="Pre-registered hypothesis"
              disabled={locked}
              placeholder="State expected replay-cost and failure effect before looking at test outcomes"
              value={draft.hypothesis}
              onChange={e => setDraft(old => ({ ...old, hypothesis: e.target.value }))}
            />
          </Label>
          <Label className="checkbox-label">
            <input
              type="checkbox"
              checked={draft.ablations}
              disabled={locked}
              onChange={e => setDraft(old => ({ ...old, ablations: e.target.checked }))}
            />
            <span>Include feature-group ablations (four additional fits per dataset)</span>
          </Label>
          <div className="study-actions">
            <Button disabled={!catalogReady || locked || !draft.datasets.length} onClick={() => void study.submit()}>
              Run research study
            </Button>
            {pending && (
              <Button disabled={busy} onClick={() => void study.retrySubmission()}>
                Retry study submission
              </Button>
            )}
            {active && jobId && (
              <Button
                variant="outline"
                disabled={busy || job?.status === 'CANCEL_REQUESTED'}
                onClick={() => void study.cancel()}
              >
                Request study cancellation
              </Button>
            )}
            {['FAILED', 'CANCELED'].includes(job?.status) && !locked && (
              <Button onClick={() => void study.retryStudy()}>Retry study</Button>
            )}
          </div>
          {job && (
            <p role="status">
              Study: {job.status} · {job.result?.stage || 'Waiting for worker'}
              {job.result?.outputs?.study_progress &&
                ` · ${job.result.outputs.study_progress.completed} of ${job.result.outputs.study_progress.total} comparisons`}
            </p>
          )}
          {job?.status === 'CANCEL_REQUESTED' && (
            <p className="field-hint">
              Cancellation requested. An active training or solver stage may still be running until the worker stops.
            </p>
          )}
          {study.notice && <p className="field-hint">{study.notice}</p>}
          {job?.error && <p role="alert" className="error">{job.error}</p>}
          {study.error && <p role="alert" className="error">{study.error}</p>}
          {study.jobError && (
            <div role="alert" className="experiment-actions">
              <p>{study.jobError}</p>
              <Button variant="outline" onClick={study.checkStatus}>
                Check status
              </Button>
            </div>
          )}
          {study.listError && (
            <div role="alert" className="experiment-actions">
              <p>{study.listError}</p>
              <Button variant="outline" onClick={study.reloadStudies}>
                Reload studies
              </Button>
            </div>
          )}
        </div>

        <div className="study-block">
          <div className="study-block-header">
            <div>
              <h3>4. Review saved study evidence</h3>
              <p>Inspect paired bootstrap intervals, head-to-head p-values, and frozen model metrics</p>
            </div>
          </div>
          <Label>
            Saved study
            <Select
              label="Saved study"
              value={study.selected}
              onValueChange={study.setSelected}
              options={[
                { value: '', label: study.studies.length ? 'Select a study' : 'No saved studies yet' },
                ...study.studies.map((s, i) => ({ value: s.study_id, label: `Study ${i + 1} · ${s.study_id.slice(-6)}` })),
              ]}
            />
          </Label>
          {study.recordError && (
            <div role="alert" className="experiment-actions">
              <p>{study.recordError}</p>
              <Button variant="outline" onClick={study.reloadRecord}>
                Reload study report
              </Button>
            </div>
          )}
          {study.record && (
            <>
              <section className="study-protocol-banner" aria-label="Study protocol">
                <h3>Study protocol and pre-registration</h3>
                <p>
                  Pre-registered budgets (USD):{' '}
                  {(study.record.configuration?.budgets || []).join(', ') || 'None'}
                  {study.record.configuration?.hypothesis
                    ? ` · Hypothesis: ${study.record.configuration.hypothesis}`
                    : ' · No pre-registered hypothesis recorded'}
                </p>
                {(study.record.protocol_checks?.flags?.length > 0 ||
                  study.record.uncertainty.some((r: any) => r.synthetic_episodes < 10)) && (
                  <ul aria-label="Protocol flags">
                    {(study.record.protocol_checks?.flags?.length
                      ? study.record.protocol_checks.flags
                      : ['Flag: fewer than 10 independent episodes; intervals provide weak evidence.']
                    ).map((flag: string) => (
                      <li key={flag}>{flag}</li>
                    ))}
                  </ul>
                )}
              </section>
              <TimingSensitivity report={study.record.timing_sensitivity} />
              <div className="study-results-toolbar">
                <div className="study-tabs" role="tablist" aria-label="Study evaluation views">
                  {tabs.map((tab, index) => (
                    <button
                      key={tab.id}
                      type="button"
                      role="tab"
                      id={`study-tab-${tab.id}`}
                      aria-selected={viewTab === tab.id}
                      aria-controls={`study-panel-${tab.id}`}
                      tabIndex={viewTab === tab.id ? 0 : -1}
                      className="study-tab"
                      onClick={() => setViewTab(tab.id)}
                      onKeyDown={e => handleTabKeyDown(e, index)}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>
                <div className="export-downloads">
                  <Button asChild>
                    <a href={`/api/v1/studies/${study.selected}/export?format=json`} download>
                      Study JSON
                    </a>
                  </Button>
                  <Button asChild variant="outline">
                    <a href={`/api/v1/studies/${study.selected}/export?format=csv`} download>
                      Study CSV
                    </a>
                  </Button>
                </div>
              </div>

              {viewTab === 'outcomes' && (
                <div role="tabpanel" id="study-panel-outcomes" aria-labelledby="study-tab-outcomes">
                  <p className="study-panel-note">
                    Judge policies on replay cost, not on the LP planning score. A policy is treated as better only when
                    the paired 95% interval on USD saved stays strictly above zero. Positive differences mean fewer missed
                    deadlines or lower replay cost than no reserve. Intervals apply to synthetic episodes only; fewer than
                    ten episodes are flagged as weak evidence.
                  </p>
                  <div className="table-wrap">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          {[
                            'Policy',
                            'USD budget',
                            'Shared delays',
                            'Forecast error / cost multiplier',
                            'Episodes',
                            'Planning objective (USD)',
                            'Failures avoided (95% interval)',
                            'USD saved (95% interval)',
                            'Replay cost verdict',
                          ].map(h => (
                            <TableHead key={h}>{h}</TableHead>
                          ))}
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {study.record.uncertainty.map((r: any, i: number) => (
                          <TableRow key={i}>
                            <TableCell>{r.policy_id}</TableCell>
                            <TableCell>{number(Number(r.budget_limit))}</TableCell>
                            <TableCell>{r.common_shock_weight}</TableCell>
                            <TableCell>
                              {r.timing_bias_minutes ?? 0} min / {r.cost_multiplier ?? 1}×
                            </TableCell>
                            <TableCell>
                              {r.synthetic_episodes}
                              {r.synthetic_episodes < 10 ? ' (Flag: < 10)' : ''}
                            </TableCell>
                            <TableCell>{number(r.planning_objective?.mean ?? null)}</TableCell>
                            {['failures_avoided', 'cost_saved'].map(k => (
                              <TableCell key={k}>
                                {number(r[k].mean)} ({number(r[k].lower_95)} to {number(r[k].upper_95)})
                              </TableCell>
                            ))}
                            <TableCell>{replayVerdict(r)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              )}

              {viewTab === 'significance' && (
                <div role="tabpanel" id="study-panel-significance" aria-labelledby="study-tab-significance">
                  <PairedSignificancePanel rows={study.record.pairwise_comparisons} />
                </div>
              )}

              {viewTab === 'models' && (
                <div role="tabpanel" id="study-panel-models" aria-labelledby="study-tab-models">
                  <ModelEvaluationPanel evaluations={study.record.model_evaluation} />
                </div>
              )}

              <details>
                <summary>Study configuration and frozen model reports</summary>
                <pre>{JSON.stringify(study.record, null, 2)}</pre>
              </details>
            </>
          )}
        </div>
      </div>
    </details>
  );
}
