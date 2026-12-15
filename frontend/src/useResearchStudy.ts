import { useEffect, useRef, useState } from 'react';

type Dataset = { dataset_id: string; name: string };
type Draft = { datasets: string[]; budgets: string; seeds: string; shocks: string;
  count: string; bias: string; costs: string; ablations: boolean; timingMethod: string; hypothesis: string };
type Submission = { path: string; body: Record<string, unknown>; key: string };
const defaults: Draft = { datasets: [], budgets: '0,15000,30000', seeds: '7,42,101',
  shocks: '0.5', count: '100', bias: '0', costs: '1', ablations: false, timingMethod: 'empirical-route-survival-v1', hypothesis: '' };
const datasetId = /^dataset-[0-9a-f]{20}$/;
const studyId = /^run-[0-9a-f]{20}$/;
const jobIdPattern = /^job-[a-z0-9-]+$/;
const terminal = ['SUCCEEDED', 'FAILED', 'CANCELED'];
const statuses = [...terminal, 'QUEUED', 'RUNNING', 'CANCEL_REQUESTED'];

function read(key: string): string {
  try { return localStorage.getItem(key) || ''; } catch { return ''; }
}
function save(key: string, value: string): boolean {
  try { if (value) localStorage.setItem(key, value); else localStorage.removeItem(key); return true; }
  catch { return false; }
}
function json(key: string): any {
  try { return JSON.parse(read(key) || 'null'); } catch { return null; }
}
function savedDraft(): Draft {
  const old = json('research-study-draft');
  const draft = { ...defaults, datasets: [] as string[] };
  if (!old || typeof old !== 'object') return draft;
  for (const key of ['budgets', 'seeds', 'shocks', 'count', 'bias', 'costs', 'timingMethod', 'hypothesis'] as const) {
    if (typeof old[key] === 'string' || typeof old[key] === 'number') draft[key] = String(old[key]);
  }
  draft.ablations = old.ablations === true;
  if (Array.isArray(old.datasets)) draft.datasets = [...new Set<string>(old.datasets.filter(
    (id: unknown): id is string => typeof id === 'string' && datasetId.test(id)))].slice(0, 5);
  return draft;
}
function savedSubmission(): Submission | null {
  const item = json('research-study-submission');
  if (!item || typeof item.path !== 'string' || typeof item.key !== 'string' || !item.key
      || !item.body || typeof item.body !== 'object' || Array.isArray(item.body)) return null;
  if (item.path !== '/studies/jobs' && !/^\/workflow\/jobs\/job-[a-z0-9-]+\/retry$/.test(item.path)) return null;
  return item;
}
const message = (error: unknown) => error instanceof Error ? error.message : String(error);
const status = (error: unknown) => (error as { status?: number })?.status;
async function api(path: string, body?: unknown, key?: string, signal?: AbortSignal) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal?.addEventListener('abort', abort, { once: true });
  if (signal?.aborted) abort();
  const timeout = setTimeout(abort, 30000);
  try {
    const response = await fetch('/api/v1' + path, body === undefined ? { signal: controller.signal } : {
      method: 'POST', signal: controller.signal, headers: { 'Content-Type': 'application/json',
        ...(key ? { 'Idempotency-Key': key } : {}) }, body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const fields = data?.details?.fields || (Array.isArray(data?.detail) ? data.detail : []);
      const detail = fields.map((field: any) => field.message || field.msg).filter(Boolean).join('; ');
      throw Object.assign(Error(detail || data?.message || (typeof data?.detail === 'string' && data.detail)
        || `Study request failed (${response.status}).`), { status: response.status });
    }
    if (!data) throw Error('The server returned an incomplete response. Retry the request.');
    return data;
  } catch (error) {
    if (controller.signal.aborted && !signal?.aborted)
      throw Error('The study request timed out. Check the connection and retry.');
    throw error;
  } finally {
    clearTimeout(timeout); signal?.removeEventListener('abort', abort);
  }
}

function checkJob(data: any, expected?: string) {
  if (!jobIdPattern.test(data?.job_id || '') || (expected && data.job_id !== expected)
      || !statuses.includes(data.status)) throw Error('The server returned an incomplete job status. Check again.');
  return data;
}

export function useResearchStudy(datasets: Dataset[], catalogReady: boolean) {
  const [draft, setDraft] = useState(savedDraft);
  const [jobId, setJobId] = useState(() => jobIdPattern.test(read('research-study-job')) ? read('research-study-job') : '');
  const [job, setJob] = useState<any>(null);
  const [pending, setPending] = useState(savedSubmission);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [jobError, setJobError] = useState('');
  const [jobEpoch, setJobEpoch] = useState(0);
  const [studies, setStudies] = useState<{ study_id: string }[]>([]);
  const [listError, setListError] = useState('');
  const [listEpoch, setListEpoch] = useState(0);
  const [selected, setSelected] = useState(() => studyId.test(read('research-study-record')) ? read('research-study-record') : '');
  const [response, setResponse] = useState<{ id: string; data: any } | null>(null);
  const [recordError, setRecordError] = useState('');
  const [recordEpoch, setRecordEpoch] = useState(0);
  const sending = useRef(false);
  const record = response?.id === selected ? response.data : null;
  const matchingJob = job?.job_id === jobId ? job : null;
  const active = !!jobId && (!matchingJob || !terminal.includes(matchingJob.status));
  const locked = busy || active || !!pending;

  useEffect(() => { save('research-study-draft', JSON.stringify(draft)); }, [draft]);
  useEffect(() => { save('research-study-job', jobId); }, [jobId]);
  useEffect(() => { save('research-study-record', selected); }, [selected]);
  useEffect(() => {
    if (!catalogReady) return;
    const valid = new Set(datasets.map(d => d.dataset_id));
    setDraft(old => {
      const kept = old.datasets.filter(id => valid.has(id));
      return kept.length === old.datasets.length ? old : { ...old, datasets: kept };
    });
  }, [datasets, catalogReady]);

  useEffect(() => {
    let live = true;
    const controller = new AbortController();
    api('/studies', undefined, undefined, controller.signal).then(data => {
      if (!live) return;
      if (!Array.isArray(data.studies) || data.studies.some((s: any) => !studyId.test(s.study_id)))
        throw Error('The saved-study list is incomplete. Reload studies.');
      setStudies(data.studies);
      setListError(data.errors?.length ? 'Some saved studies could not be verified. Their files may be missing or damaged.' : '');
    }).catch(e => { if (live) setListError(message(e)); });
    return () => { live = false; controller.abort(); };
  }, [listEpoch]);

  useEffect(() => {
    setResponse(null); setRecordError('');
    if (!selected) return;
    let live = true;
    const controller = new AbortController();
    api('/studies/' + selected, undefined, undefined, controller.signal).then(data => {
      if (!live) return;
      if (!Array.isArray(data.uncertainty)) throw Error('The saved study report is incomplete. Reload the report.');
      setResponse({ id: selected, data });
    }).catch(e => {
      if (!live) return;
      if (status(e) === 404) {
        setSelected(''); setNotice('The saved study is no longer available. Select another study or run a new one.');
        setListEpoch(n => n + 1);
      } else setRecordError(message(e));
    });
    return () => { live = false; controller.abort(); };
  }, [selected, recordEpoch]);

  useEffect(() => {
    setJobError('');
    if (!jobId) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    async function poll() {
      try {
        const next = checkJob(await api('/jobs/' + jobId, undefined, undefined, controller.signal), jobId);
        if (!live) return;
        setJob(next); setJobError('');
        if (!terminal.includes(next.status)) { timer = setTimeout(poll, 1000); return; }
        const output = next.result?.outputs?.study_id;
        if (next.status === 'SUCCEEDED' && studyId.test(output || '') && read('research-study-applied') !== jobId) {
          save('research-study-record', output); save('research-study-applied', jobId);
          setSelected(output); setListEpoch(n => n + 1);
        }
      } catch (e) {
        if (!live) return;
        if (status(e) === 404) {
          setJob(null); setJobId(''); save('research-study-applied', '');
          setNotice('The previous study job no longer exists. You can start a new study.');
        } else {
          setJobError('Could not check study progress. ' + message(e));
          timer = setTimeout(poll, 5000);
        }
      }
    }
    void poll();
    return () => { live = false; controller.abort(); clearTimeout(timer); };
  }, [jobId, jobEpoch]);

  async function send(submission: Submission) {
    if (sending.current) return;
    sending.current = true; setBusy(true); setError('');
    try {
      if (!save('research-study-submission', JSON.stringify(submission)))
        throw Error('Browser storage is unavailable. Enable site storage before starting a recoverable study.');
      setPending(submission);
      const next = checkJob(await api(submission.path, submission.body, submission.key));
      // Persist the accepted job before clearing the recoverable submission.
      if (!save('research-study-job', next.job_id)) throw Error('Could not save the accepted job. Retry submission to recover it.');
      save('research-study-submission', ''); setPending(null);
      setJob(next); setJobId(next.job_id); setJobEpoch(n => n + 1);
    } catch (e) {
      const code = status(e);
      if (code !== undefined && code >= 400 && code < 500) {
        save('research-study-submission', ''); setPending(null);
      }
      setError(message(e));
    } finally { sending.current = false; setBusy(false); }
  }
  async function submit() {
    if (locked || !catalogReady) return;
    try {
      const list = (value: string) => value.split(',').map(s => {
        if (!s.trim() || !Number.isFinite(Number(s))) throw Error('Enter comma-separated numbers in each study setting.');
        return Number(s);
      });
      if (!draft.datasets.length || draft.datasets.some(id => !datasets.some(d => d.dataset_id === id)))
        throw Error('Select at least one available dataset.');
      if (!draft.count.trim()) throw Error('Enter the number of timing draws.');
      await send({ path: '/studies/jobs', key: crypto.randomUUID(), body: {
        kind: 'study', dataset_ids: draft.datasets, budgets: draft.budgets.split(',').map(s => s.trim()),
        forecast_seeds: list(draft.seeds), common_shock_weights: list(draft.shocks), scenario_count: Number(draft.count),
        feature_ablations: draft.ablations, timing_bias_minutes: list(draft.bias), cost_multipliers: list(draft.costs),
        timing_method: draft.timingMethod, hypothesis: draft.hypothesis.trim(),
      } });
    } catch (e) { setError(message(e)); }
  }
  async function cancel() {
    if (busy || pending || !active) return;
    setBusy(true); setError('');
    try { setJob(checkJob(await api('/jobs/' + jobId + '/cancel', {}), jobId)); setJobEpoch(n => n + 1); }
    catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  return { draft, setDraft, job: matchingJob, jobId, active, locked, busy, pending,
    error, notice, jobError, listError, recordError, studies, selected, setSelected, record,
    submit, cancel, retrySubmission: () => pending && send(pending),
    retryStudy: () => !locked && send({ path: '/workflow/jobs/' + jobId + '/retry', body: {}, key: crypto.randomUUID() }),
    checkStatus: () => setJobEpoch(n => n + 1), reloadStudies: () => setListEpoch(n => n + 1),
    reloadRecord: () => setRecordEpoch(n => n + 1),
  };
}
