import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select } from '@/components/ui/select';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/table';
import { useResearchStudy } from './useResearchStudy';

const number = (value: number | null) =>
  value === null ? 'Unavailable' : value.toLocaleString('en-US', { maximumFractionDigits: 2 });
type Dataset = { dataset_id: string; name: string };

function TimingSensitivity({ report }: { report: any }) {
  if (!report) return null;
  const isFlat =
    report.timing_tested_episodes > 0 &&
    (report.changed_forecasts_episodes ?? 0) === 0 &&
    report.changed_requirements_episodes === 0 &&
    report.changed_allocations_episodes === 0;
  return (
    <section aria-label="Timing sensitivity">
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

export function ResearchStudy({ datasets, catalogReady = false }: { datasets: Dataset[]; catalogReady?: boolean }) {
  const study = useResearchStudy(datasets, catalogReady);
  const { draft, setDraft, job, jobId, active, locked, busy, pending } = study;

  function toggleDataset(datasetId: string, checked: boolean) {
    setDraft(old => {
      const next = checked
        ? [...old.datasets.filter(id => id !== datasetId), datasetId].slice(0, 5)
        : old.datasets.filter(id => id !== datasetId);
      return { ...old, datasets: next };
    });
  }

  return (
    <details className="workflow-options">
      <summary>Research study · all held-out days</summary>
      <p>
        Train models for each dataset and compare all test episodes. Forecast repeats share trades; they are averaged
        before confidence intervals are calculated. Maximum 240 comparisons.
      </p>
      <fieldset>
        <legend>Datasets (up to five)</legend>
        <div className="checkbox-group">
          {datasets.map(d => {
            const checked = draft.datasets.includes(d.dataset_id);
            return (
              <Label key={d.dataset_id} className="checkbox-label" title={d.dataset_id}>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={locked || (!checked && draft.datasets.length >= 5)}
                  onChange={() => {}}
                  onClick={e => toggleDataset(d.dataset_id, e.currentTarget.checked)}
                />
                <span>{d.name} · {d.dataset_id.slice(-6)}</span>
              </Label>
            );
          })}
        </div>
      </fieldset>
      <div className="experiment-fields">
        {(
          [
            ['budgets', 'Study budgets (USD)'],
            ['seeds', 'Forecast seeds'],
            ['shocks', 'Shared-delay weights'],
            ['count', 'Timing draws'],
            ['bias', 'Forecast error (minutes)'],
            ['costs', 'Replay cost multipliers'],
          ] as const
        ).map(([key, label]) => (
          <Label key={key}>
            {label}
            <Input
              aria-label={label}
              disabled={locked}
              value={draft[key]}
              onChange={e => setDraft(old => ({ ...old, [key]: e.target.value }))}
            />
          </Label>
        ))}
      </div>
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
      <div className="experiment-actions">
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
        <p>Cancellation requested. An active training or solver stage may still be running until the worker stops.</p>
      )}
      {study.notice && <p>{study.notice}</p>}
      {job?.error && <p role="alert">{job.error}</p>}
      {study.error && <p role="alert">{study.error}</p>}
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
      <Label>
        Saved study
        <Select
          label="Saved study"
          value={study.selected}
          onValueChange={study.setSelected}
          options={[
            { value: '', label: 'Select a study' },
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
          <section aria-label="Study protocol">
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
          <p>
            Judge policies on replay cost, not on the LP planning score. A policy is treated as better only when the
            paired 95% interval on USD saved stays strictly above zero. Positive differences mean fewer missed
            deadlines or lower replay cost than no reserve. Intervals apply to synthetic episodes only; fewer than ten
            episodes are flagged as weak evidence.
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
          <details>
            <summary>Study configuration and frozen model reports</summary>
            <pre>{JSON.stringify(study.record, null, 2)}</pre>
          </details>
        </>
      )}
    </details>
  );
}
