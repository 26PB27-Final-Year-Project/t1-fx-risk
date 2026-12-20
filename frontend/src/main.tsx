import { WorkerStatus } from './WorkerStatus';
import { Evaluation, MonthlySchedule } from './Evaluation';
import { StrictMode, Suspense, lazy, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/ibm-plex-sans';
import '@fontsource/ibm-plex-mono/500.css';
import './style.css';
import './workspace.css';
import settlementLogo from './assets/settlement-flow-logo.png';
import { ChevronRight, RotateCw } from 'lucide-react';
import { Tooltip, TooltipTrigger, TooltipContent } from '@/components/ui/tooltip';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { Label } from '@/components/ui/label';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/table';
import { Bar, BarChart, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip as ChartRechartsTooltip, CartesianGrid, XAxis, YAxis } from 'recharts';
import { ChartContainer, ChartTooltip, ChartTooltipContent } from '@/components/ui/chart';
import { Breadcrumb, BreadcrumbItem, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from '@/components/ui/breadcrumb';
import { Separator } from '@/components/ui/separator';
import { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarInset, SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarSeparator, SidebarTrigger, useSidebar } from '@/components/ui/sidebar';
import { Icon, ThemeControl, Status, StatCard } from './components';

const Experiments=lazy(()=>import('./Experiments').then(module=>({default:module.Experiments})));

type Run = {run_id: string; scenario_id: string; policy_id: string; decision_at: string; result_as_of: string; reference_policy_id: string; timing_model_id?: string; scenario_count?:number; scenario_seed?:number; common_shock_weight?:number};
type Trade = {trade_label?: string; security_label?: string; counterparty_label?: string;observed_settled: boolean;fx_conversions: {sell_currency:string;sell_amount:string;buy_currency:string;buy_amount:string;pricing?:{rate_base?:string;rate_usd?:string;observed_date:string}}[];trade_id: string; counterparty_id: string; cash_pool_id: string; currency: string; settlement_amount: string; remaining_obligation: string; observed_pool_cash: string; instruction_state: string; ssi_status: string; minutes_to_deadline: number; deadline_at: string; executed_at: string; side?: 'BUY' | 'SELL'; security_quantity?: number; prediction: {score: number; status: string; factors: string[]; recommended_action: string}};
type Page = {model_predictions?:Prediction[];available_currencies?: string[];items: Trade[]; next_cursor: string | null};
type WorkspacePage = 'Home' | 'Experiments' | 'Trades' | 'Funding' | 'Scenarios' | 'Model health';
type Detail = {fx_receipts: {fx_leg_id: string; amount: string; currency: string; state: string; expected_credit_at: string}[]; trade: Trade; observed_events: {event_id: string; event_type: string; event_time: string}[]; outcome_as_of: string; outcome: {missed_contractual_deadline: boolean | null; recovered_late: boolean; failure_reasons: string[]}};
type Plan = {plan_id: string; status: string; policy_id: string; fallback_used: boolean; failure_reason: string | null; budget_used_base: string; expected_cost_base: string; base_currency: string; allocations: {bucket: {cash_pool_id: string; currency: string}; incremental_reserve: string; expected_shortfall: string; observed_pool_cash: string}[]};
type Metrics = {currency: string; failed_count: number; trade_count: number; failed_notional?: string; total_cost: string; bridge_cost: string; late_cost: string; route_cost: string; budget_limit: string; budget_used: string};
type FxRates = {base_currency: string; source: string; requested_date: string; observations: {currency: string; rate_base?: string; rate_usd?: string; observed_date: string}[]};
type Comparison = {run_id: string; policy_id: string; metrics: Metrics};
type Job = {job_id: string; status: string; attempts: number; error: string | null; result: {runs: {run_id: string; policy_id: string}[]} | null};
type Prediction = {trade_id: string; p_fail_any: number; explanation: {interpretation: string; top_three: {feature: string; value: number}[]}};
const stamp = (value: string) => new Date(value).toLocaleString('en-GB', {timeZone: 'UTC'}) + ' UTC';
const cash = (value: string | undefined, currency = 'USD') => {
  if (value === undefined) return '—';
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(value);
  if (!match) return `${currency} ${value}`;
  const places = currency === 'JPY' ? 0 : 2;
  const fraction = (match[3] || '').padEnd(places + 1, '0');
  let minor = BigInt(match[2]) * 10n ** BigInt(places) + BigInt(fraction.slice(0, places) || '0');
  if (Number(fraction[places]) >= 5) minor += 1n;
  const digits = minor.toString().padStart(places + 1, '0');
  const integer = places ? digits.slice(0, -places) : digits;
  const trimmedFraction = places ? digits.slice(-places).replace(/0+$/, '') : '';
  return `${currency} ${minor ? match[1] : ''}${integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}${trimmedFraction ? '.' + trimmedFraction : ''}`;
};
const deadlineDuration = (minutes: number) => {
  const hours = Math.max(minutes === 0 ? 0 : 0.1, Math.round(Math.abs(minutes) / 6) / 10);
  const days = Math.floor(hours / 24);
  const remainder = Math.round((hours - days * 24) * 10) / 10;
  const value = days ? `${days}d${remainder ? ` ${remainder}h` : ''}` : `${Math.round(hours * 10) / 10}h`;
  return minutes < 0 ? `${value} overdue` : value;
};
const policyName = (value: string) => ({'fixed-0': 'No additional funding', 'fixed-0.5': 'Half reserve', 'fixed-1': 'Full reserve', 'scenario-lp-v1': 'Scenario optimizer', 'deterministic-lp-v1': 'Deterministic optimizer'}[value] || value);
const subtitles: Record<WorkspacePage, string> = {Home: 'Your settlement-risk workspace at a glance.', Experiments: 'Start with sample trades, then explore risk and funding decisions.', Trades: 'Find trades that may miss their settlement deadline.', Funding: 'See where the available cash is allocated.', Scenarios: 'Compare what happened under different funding choices.', 'Model health': 'Check how well the prediction models performed.'};
async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch('/api/v1' + path, options);
  const contentType = response.headers.get('content-type') || '';
  const data: unknown = contentType.includes('application/json') ? await response.json() : await response.text();
  if (!response.ok) {
    const payload = data as {message?: string; detail?: string};
    throw Object.assign(new Error(payload?.message || payload?.detail || (typeof data === 'string' && data.trim()) || `Request failed (${response.status})`), {status:response.status});
  }
  return data as T;
}
function ErrorBox({message}: {message: string}) { return message ? <Alert variant="destructive" className="error"><Icon name="info"/><AlertDescription>{message}</AlertDescription></Alert> : null; }
function Empty({children}: {children: React.ReactNode}) { return <div className="empty"><div className="empty-icon"><Icon name="grid" size={26}/></div><div>{children}</div></div>; }
function App() {
  const [runs, setRuns] = useState<Run[]>([]), [runId, setRunId] = useState(() => new URLSearchParams(location.search).get('run') || '');
  const [tab, setTab] = useState<WorkspacePage>(() => {const value = new URLSearchParams(location.search).get('tab'); return value && ['Home', 'Trades', 'Funding', 'Scenarios', 'Model health', 'Experiments'].includes(value) ? value as WorkspacePage : 'Home';}), [error, setError] = useState(''), [loading, setLoading] = useState(true);
  const [wipeOpen, setWipeOpen] = useState(false);
  const run = runs.find(r => r.run_id === runId);
  const refreshSequence = useRef(0);
  const [refreshing,setRefreshing] = useState(false);
  async function refresh(preferred?: string) {
    const sequence=++refreshSequence.current;setRefreshing(true);
    try {
      const data = await api<{items: Run[]}>('/runs'); if(sequence!==refreshSequence.current)return; setRuns(data.items);
      const selected = preferred && data.items.some(r=>r.run_id===preferred) ? preferred : undefined;
      setRunId(current => selected || (data.items.some(r => r.run_id === current) ? current : data.items[0]?.run_id || ''));
      if (!data.items.length && tab !== 'Home') setTab('Experiments');
      setError('');
    } catch (e) { if(sequence===refreshSequence.current)setError(String(e)); } finally { if(sequence===refreshSequence.current){setLoading(false);setRefreshing(false);} }
  }
  useEffect(() => { void refresh(); }, []);
  useEffect(() => { const query=new URLSearchParams({tab}); if(runId)query.set('run',runId); history.replaceState(null,'','?'+query); }, [runId, tab]);
  return <SidebarProvider className="shell"><a className="skip-link" href="#workspace-main">Skip to workspace</a><WorkspaceSidebar tab={tab} onSelect={setTab} onRequestWipe={() => setWipeOpen(true)}/><WipeDialog open={wipeOpen} onOpenChange={setWipeOpen}/><SidebarInset data-page={tab}><div className="page-frame"><div className="topbar"><div className="topbar-start"><SidebarTrigger aria-label="Toggle Sidebar"/><Separator orientation="vertical" className="topbar-separator"/><Breadcrumb><BreadcrumbList><BreadcrumbItem><span className="topbar-brand"><img src={settlementLogo} alt=""/>FX Risk Terminal</span></BreadcrumbItem>{tab !== 'Home' && <><BreadcrumbSeparator/><BreadcrumbItem><BreadcrumbPage>{tab}</BreadcrumbPage></BreadcrumbItem></>}</BreadcrumbList></Breadcrumb></div><div className="topbar-end"><WorkerStatus/><ThemeControl/></div></div><div className="page-content" id="workspace-main" data-page={tab} tabIndex={-1}>{tab !== 'Home' && <header className="workspace-heading"><div><h1>{tab === 'Experiments' ? 'Create an experiment' : tab === 'Trades' ? 'Trade watchlist' : tab === 'Scenarios' ? 'Compare funding policies' : tab === 'Model health' ? 'Understand your models' : 'Plan your funding'}</h1><p>{subtitles[tab]}</p></div><div className="page-header-actions">{tab!=='Experiments' && <Button variant="outline" onClick={()=>setTab('Experiments')}><Icon name="flask"/>New experiment</Button>}</div></header>}
      {tab !== 'Home' && tab !== 'Experiments' && <ReadingGuide tab={tab}/>}

      <ErrorBox message={error}/>{error&&<Button variant="outline" disabled={refreshing} onClick={()=>void refresh()}>Retry loading saved runs</Button>}
      {tab==='Home' ? <Home runs={runs} loading={loading} onNavigate={setTab} onOpenRun={id=>{setRunId(id);setTab('Trades');}}/> : tab==='Experiments' ? <Suspense fallback={<p role="status">Loading experiments…</p>}><Experiments onOpen={(id,next)=>{setTab(next as WorkspacePage);void refresh(id);}}/></Suspense> : <><section className="run-bar" aria-label="Selected simulation"><div className="run-icon"><Icon name="grid" size={21}/></div><Label>Choose a simulation run<Select label="Run" value={runId} onValueChange={setRunId} disabled={!runs.length} options={[{value:'',label:'Select a run',disabled:true}, ...runs.map(r=>({value:r.run_id,label:`${new Date(r.decision_at).toLocaleDateString('en-GB',{timeZone:'UTC'})} · ${policyName(r.policy_id)} · ${r.run_id.slice(-6)}`}))]}/></Label><Tooltip><TooltipTrigger asChild><Button variant="outline" size="icon" className="icon-button secondary" aria-label="Refresh saved runs" disabled={refreshing} aria-busy={refreshing} onClick={() => void refresh()}><RotateCw size={20} aria-hidden="true"/></Button></TooltipTrigger><TooltipContent side="bottom">Refresh saved runs</TooltipContent></Tooltip></section>
      {run && tab === 'Trades' && <Evaluation key={`evaluation:${run.run_id}`} run={run} onResult={id => void refresh(id)}/>}
      {loading ? <Empty>Loading stored runs…</Empty> : !run ? <div className="first-run"><div className="first-run-index">Create your first experiment</div><div className="first-run-content"><div className="empty-icon"><Icon name="grid" size={28}/></div><div><h2>No runs yet</h2><p>A run is a saved simulation. Create one to explore example trades and compare funding decisions.</p><div className="first-run-steps"><span><b>1</b> Create a dataset in Experiments</span><span><b>2</b> Train models and compare funding</span><span><b>3</b> Open the resulting trades here</span></div></div><Button onClick={() => setTab("Experiments")}><Icon name="flask" size={16}/>Create an experiment</Button></div></div> : <div key={`results:${run.run_id}`}>
        {tab === 'Trades' && <Trades run={run}/>}
        {tab === 'Funding' && <Funding run={run} onResult={id => void refresh(id)}/>}
        {tab === 'Scenarios' && <Scenarios run={run} onSelect={setRunId}/>}
        {tab === 'Model health' && <ModelHealth run={run}/>}
        <section className="next-action" aria-label="Next step"><div><h2>{tab==='Trades'?'Explore a funding decision':tab==='Funding'?'Compare the outcomes':tab==='Scenarios'?'Check the model evidence':'Continue your research'}</h2><p>{tab==='Trades'?'See how reserves are allocated to cover cash gaps.':tab==='Funding'?'Review failures and replay costs for each policy.':tab==='Scenarios'?'Inspect the evidence behind the forecasts.':'Create another experiment or export your saved results.'}</p></div><Button variant="outline" onClick={()=>setTab(tab==='Trades'?'Funding':tab==='Funding'?'Scenarios':tab==='Scenarios'?'Model health':'Experiments')}>{tab==='Trades'?'Explore funding':tab==='Funding'?'Compare policies':tab==='Scenarios'?'Review models':'Return to Experiments'}<Icon name="arrow"/></Button></section>
      </div>}
      </>}<footer><span><Icon name="info" size={14}/>Synthetic data · Hypothetical funding only</span><span>All times UTC · Amounts rounded for display</span></footer></div></div><nav className="mobile-workspace-nav" aria-label="Dashboard pages">{([['Experiments','flask','Tests'],['Trades','trades','Trades'],['Funding','wallet','Funding'],['Scenarios','chart','Policy'],['Model health','pulse','Models']] as [Exclude<WorkspacePage,'Home'>,string,string][]).map(([page,icon,label])=><button key={page} type="button" aria-label={`Go to ${page}`} aria-current={tab===page?"page":undefined} onClick={()=>{setTab(page);window.scrollTo({top:0,behavior:"instant"});}}><Icon name={icon}/><span>{label}</span></button>)}</nav>
    </SidebarInset></SidebarProvider>;
}
type HomeSignalPoint = {run_id: string; policy: string; date: string; cost: number; failed: number; total: number; currency: string};
function Home({runs, loading, onNavigate, onOpenRun}: {runs: Run[]; loading: boolean; onNavigate: (page: WorkspacePage) => void; onOpenRun: (runId: string) => void}) {
  const [points, setPoints] = useState<HomeSignalPoint[]>([]);
  const [hovered, setHovered] = useState<HomeSignalPoint | null>(null);
  useEffect(() => {
    let live = true;
    const recent = runs.slice(0, 8).reverse();
    if (!recent.length) { setPoints([]); return; }
    Promise.all(recent.map(r => api<{metrics: Metrics}>(`/runs/${r.run_id}/metrics`).then(res => ({
      run_id: r.run_id,
      policy: policyName(r.policy_id),
      date: new Date(r.decision_at).toLocaleDateString('en-GB', {timeZone: 'UTC'}),
      cost: Number(res.metrics.total_cost),
      failed: res.metrics.failed_count,
      total: res.metrics.trade_count,
      currency: res.metrics.currency,
    })).catch(() => null))).then(items => {
      if (live) setPoints(items.filter((x): x is HomeSignalPoint => x !== null));
    });
    return () => { live = false; };
  }, [runs]);
  const activePoint = hovered || null;
  return <div className="home-page"><section className="home-hero"><div><h1>See funding risk before settlement day.</h1><p>Explore synthetic T+1 trades, assess shortfalls and test reserve strategies in one focused workspace.</p><div className="home-hero-actions"><Button onClick={()=>onNavigate('Experiments')}><Icon name="flask"/>Open dashboard</Button>{runs.length > 0 && <Button variant="outline" onClick={()=>onNavigate('Trades')}>Inspect trades<Icon name="arrow"/></Button>}</div></div><div className="home-signal"><div className="signal-heading"><span>{activePoint ? activePoint.policy : 'Saved simulations'}</span><Status value={loading ? 'LOADING' : runs.length ? 'READY' : 'EMPTY'}/></div><strong>{loading ? '—' : activePoint ? cash(String(activePoint.cost), activePoint.currency) : runs.length}</strong><p>{loading ? 'Checking saved workspace artifacts…' : activePoint ? `${activePoint.date} · ${activePoint.failed} / ${activePoint.total} missed deadlines · click to open` : runs.length ? `${runs.length} saved replay${runs.length === 1 ? '' : 's'} ready to inspect` : 'Create a first experiment to begin analysis'}</p>{points.length > 0 && <div className="home-signal-chart" aria-label="Replay cost across saved runs"><ResponsiveContainer width="100%" height={120}><LineChart data={points} margin={{top: 10, right: 8, bottom: 4, left: 8}} onMouseMove={(state: any) => { const idx = state?.activeTooltipIndex; if (typeof idx === 'number' && points[idx]) setHovered(points[idx]); }} onMouseLeave={() => setHovered(null)} onClick={(state: any) => { const idx = state?.activeTooltipIndex; const target = typeof idx === 'number' ? points[idx] : activePoint; if (target) onOpenRun(target.run_id); }}><XAxis dataKey="policy" hide/><YAxis hide domain={['dataMin', 'dataMax']}/><ChartRechartsTooltip contentStyle={{background: 'var(--popover)', color: 'var(--popover-foreground)', border: '1px solid var(--border)', borderRadius: 8, fontSize: 12}} formatter={(value: any, _name: any, item: any) => [cash(String(value), item?.payload?.currency), 'Replay cost']} labelFormatter={(_label: any, items: any) => items?.[0]?.payload ? `${items[0].payload.policy} (${items[0].payload.date})` : ''}/><Line type="monotone" dataKey="cost" stroke="var(--primary)" strokeWidth={2.5} dot={{r: 3, fill: 'var(--primary)'}} activeDot={{r: 5, cursor: 'pointer'}} isAnimationActive={false}/></LineChart></ResponsiveContainer></div>}</div></section><section className="home-quick-actions" aria-label="Open dashboard sections"><button onClick={()=>onNavigate('Experiments')}><Icon name="flask"/><span><strong>Experiments</strong><small>Generate data and train models</small></span><Icon name="arrow"/></button><button onClick={()=>onNavigate('Trades')}><Icon name="trades"/><span><strong>Trade watchlist</strong><small>Review deadlines and exposure</small></span><Icon name="arrow"/></button><button onClick={()=>onNavigate('Funding')}><Icon name="wallet"/><span><strong>Funding planner</strong><small>Test reserve allocation</small></span><Icon name="arrow"/></button></section></div>;
}
const readingGuides: Record<string, {title: string; text: string; terms: [string, string][]}> = {
  Trades: {title:'Review a trade at a saved decision time',text:'Choose a run, then use the date and timezone controls to select when to observe it. Apply evaluation creates a new replay and requires the worker.',terms:[['1. Read the summary','Trades, missed deadlines, failed exposure and cost describe the full saved replay. Failed exposure is the value of late trades, not money lost.'],['2. Filter the watchlist','Rows show information known at the decision time. Search covers the current page; currency matches settlement or FX funding currency.'],['3. Inspect a trade','Select its name to see instructions, shared pool cash, FX receipts and observed events. The outcome panel shows what happened later.'],['Interpret predictions','Failure probability assumes no extra reserve ("Chance of missing the deadline with no extra reserve"). Funded-policy runs hide that score so it is not read as risk after funding. A missing prediction is not zero risk.']]},
  Funding: {title:'Allocate a reserve budget',text:'Select a run, enter a liquidity limit and choose expected receipt times or a compatible timing model. Recompute funding queues a new comparison; open the completed plan to view it.',terms:[['1. Check the status','BASELINE is a fixed rule. OPTIMAL means the planning problem was solved. FALLBACK identifies a substitute plan and its reason.'],['2. Read the allocation','Observed cash belongs to the shared pool. Incremental reserve is extra cash assigned to it. Expected shortfall is the weighted cash gap remaining in the planning scenarios.'],['3. Read the totals','Reserve used is allocated principal; budget remaining is limit minus used. Planning objective combines assumed holding and shortfall costs.'],['Check the outcome','Use Scenarios for realized failures and costs. A small planning objective does not guarantee fewer failures; cash cannot repair every instruction problem.']]},
  Scenarios: {title:'Compare matched funding policies',text:'Each row replays the same saved scenario under the same budget limit. Select a policy name to inspect its run.',terms:[['1. Compare failures and exposure','Failures counts missed deadlines, including trades recovered late. Failed notional sums their obligations; it is not a loss amount.'],['2. Compare costs','Total cost is bridge interest plus late penalties plus fallback route fees, using synthetic cost assumptions. The chart plots this total.'],['Understand the policies','Half and Full reserve are fractions of pool capacity, scaled down when the budget binds. Deterministic uses expected receipt times; a timing-enabled scenario optimizer uses sampled arrivals.'],['Interpret equal results','Matching totals do not explain their cause. Check allocations and individual outcomes. These bars describe one comparison, not statistical proof of a better policy.']]},
  'Model health': {title:'Check whether predictions have supporting evidence',text:'Select a saved risk or timing model. These are frozen held-out test reports, not the results of the currently selected funding policy.',terms:[['1. Check the target and sample','Risk predicts zero-reserve settlement failure. Timing predicts late receipts. Observations can repeat the same trade; inspect unique trades, test days and class balance in the expanded metrics.'],['2. Read the scores','Lower Brier score and log loss mean smaller probability errors. Higher ROC-AUC and PR-AUC mean better ranking. A dash means unavailable, not zero.'],['3. Check reliability','Compare mean probability with observed frequency in each range, alongside its count. Empty or small bins offer little evidence.'],['Before claiming accuracy','A perfect score on only late receipts does not establish performance on on-time receipts. Inspect provenance and limitations; synthetic test scores do not establish real-world accuracy.']]},
};
function ReadingGuide({tab}: {tab: string}) {
  const guide = readingGuides[tab];
  return <section className="reading-guide" aria-label="Page guide"><details key={tab}><summary>How to read this page</summary><div className="guide-content"><h3>{guide.title}</h3><p>{guide.text}</p><dl>{guide.terms.map(([term, meaning]) => <div key={term}><dt>{term}</dt><dd>{meaning}</dd></div>)}</dl></div></details></section>;
}
const artifactStorage = /^(experiment-draft|experiment-job|experiment-record|experiment-applied-job|experiment-submission|preferred-risk-model|research-study-draft|research-study-job|research-study-record|research-study-applied|research-study-submission|evaluation-job:.+|t1fx-job:.+)$/;
function clearArtifactStorage() {
  try {
    for (const key of Object.keys(localStorage)) if (artifactStorage.test(key)) localStorage.removeItem(key);
  } catch { /* The server wipe still stands when storage is unavailable. */ }
}
function WipeData({onRequestWipe}: {onRequestWipe: () => void}) {
  const {isMobile, setOpenMobile} = useSidebar();
  return <div className="wipe-data"><Tooltip><TooltipTrigger asChild><Button variant="outline" className="wipe-trigger" aria-label="Wipe datasets and models" onClick={() => { if (isMobile) setOpenMobile(false); onRequestWipe(); }}><Icon name="trash"/><span className="wipe-copy"><span>Wipe data</span><small>Datasets and models</small></span></Button></TooltipTrigger><TooltipContent side="right">Wipe datasets and models</TooltipContent></Tooltip></div>;
}
function WipeDialog({open, onOpenChange}: {open: boolean; onOpenChange: (open: boolean) => void}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const pressedOutside = useRef(false);
  const [busy, setBusy] = useState(false), [message, setMessage] = useState('');
  const outsideDialog = (event: React.PointerEvent<HTMLDialogElement>, dialog: HTMLDialogElement) => {
    const r = dialog.getBoundingClientRect();
    return event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom;
  };
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setMessage('');
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    dialog.setAttribute('closedby', busy ? 'none' : 'any');
  }, [busy]);
  async function wipe() {
    setBusy(true); setMessage('');
    try {
      await api('/workspace/wipe', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({confirm: 'wipe'})});
      clearArtifactStorage();
      location.reload();
    } catch (e) { setBusy(false); setMessage(e instanceof Error ? e.message : String(e)); }
  }
  return <dialog ref={dialogRef} className="wipe-dialog" aria-labelledby="wipe-dialog-title" aria-describedby="wipe-dialog-description" onPointerDown={event => { if (!('closedBy' in HTMLDialogElement.prototype)) pressedOutside.current = outsideDialog(event, event.currentTarget); }} onPointerUp={event => { if (!('closedBy' in HTMLDialogElement.prototype) && !busy && pressedOutside.current && outsideDialog(event, event.currentTarget)) onOpenChange(false); pressedOutside.current = false; }} onCancel={event => { if (busy) event.preventDefault(); }} onClose={() => { if (dialogRef.current) dialogRef.current.returnValue = ''; if (!busy) { setMessage(''); onOpenChange(false); } }}>
    <div className="wipe-dialog-body">
      <h1 id="wipe-dialog-title">Wipe created datasets and models?</h1>
      <p id="wipe-dialog-description">This permanently deletes every created dataset, generated risk and timing model, saved simulation run, experiment, study, and job record in this workspace. This cannot be undone.</p>
      {message && <p className="wipe-error" role="alert">{message}</p>}
      <div className="wipe-dialog-actions">
        <Button type="button" variant="outline" autoFocus disabled={busy} onClick={() => !busy && onOpenChange(false)}>Cancel</Button>
        <Button type="button" variant="destructive" disabled={busy} onClick={() => void wipe()}><Icon name="trash"/><span>{busy ? 'Wiping…' : 'Wipe all data'}</span></Button>
      </div>
    </div>
  </dialog>;
}
function WorkspaceSidebar({tab, onSelect, onRequestWipe}: {tab: WorkspacePage; onSelect: (value: WorkspacePage) => void; onRequestWipe: () => void}) {
  const {isMobile, setOpenMobile} = useSidebar();
  const items: {label: Exclude<WorkspacePage, 'Home'>; icon: string; help: string}[] = [{label:'Experiments', icon:'flask',help:'Generate and train'}, {label:'Trades', icon:'trades',help:'Review settlement risk'}, {label:'Funding', icon:'wallet',help:'Plan cash reserves'}, {label:'Scenarios', icon:'chart',help:'Compare policy outcomes'}, {label:'Model health', icon:'pulse',help:'Validate model evidence'}];
  return <Sidebar collapsible="icon" className="workspace-sidebar"><div className="workspace-sidebar-body"><SidebarHeader><a className="brand" href="/"><img className="brand-mark" src={settlementLogo} alt="FX Risk Terminal icon" width="44" height="44"/><span className="brand-copy">FX RISK<span>Settlement terminal</span></span></a></SidebarHeader><SidebarContent><SidebarGroup><SidebarGroupLabel>Workspace</SidebarGroupLabel><SidebarGroupContent><SidebarMenu aria-label="Main navigation">{items.map(item=>{const selected=tab===item.label;return <SidebarMenuItem key={item.label}><SidebarMenuButton isActive={selected} tooltip={item.label} aria-label={item.label} aria-current={selected?'page':undefined} onClick={()=>{onSelect(item.label); if(isMobile) setOpenMobile(false);}}><Icon name={item.icon}/><span className="nav-copy"><span>{item.label}</span><small>{item.help}</small></span></SidebarMenuButton></SidebarMenuItem>;})}</SidebarMenu></SidebarGroupContent></SidebarGroup></SidebarContent><SidebarFooter><SidebarSeparator/><WipeData onRequestWipe={onRequestWipe}/><div className="workspace-avatar"><Icon name="monitor"/><div>Local terminal<small>Synthetic research data</small></div><span className="dot"/></div><a className="sidebar-docs" href="/docs">API documentation <Icon name="arrow" size={14}/></a></SidebarFooter></div></Sidebar>;
}
function Trades({run}: {run: Run}) {
  const isZeroReserveRun = run.policy_id === 'fixed-0';
  const [page, setPage] = useState<Page>({items: [], next_cursor: null}), [sort, setSort] = useState('deadline');
  const [currency, setCurrency] = useState('');
  const [state, setState] = useState(''), [error, setError] = useState('');
  const [detail, setDetail] = useState<Detail | null>(null), [busy, setBusy] = useState(false);
  const [models, setModels] = useState<{model_id: string}[]>([]), [model, setModel] = useState('');
  const [predictions, setPredictions] = useState<Record<string, Prediction>>({}), [modelError, setModelError] = useState('');
  const [search, setSearch] = useState('');
  const [predictionLoading, setPredictionLoading] = useState(false);
  const detailRef = useRef<HTMLElement>(null);
  useEffect(() => { if (detail) detailRef.current?.scrollIntoView({behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start'}); }, [detail]);
  const sequence = useRef(0), detailSequence = useRef(0);
  const visibleTrades = page.items.filter(t => `${t.trade_id} ${t.trade_label} ${t.security_label} ${t.counterparty_id} ${t.counterparty_label}`.toLowerCase().includes(search.toLowerCase()));
  async function load(cursor = '') {
    const effectiveSort = !isZeroReserveRun && sort === 'probability' ? 'deadline' : sort;
    const token = ++sequence.current; setBusy(true); if(effectiveSort==='probability'&&isZeroReserveRun)setPredictionLoading(!!model);
    try {
      const params = new URLSearchParams({ sort: effectiveSort });
      if (currency) params.set('currency', currency);
      if (isZeroReserveRun && model) params.set('model_id', model);
      if (state) params.set('state', state);
      if (cursor) params.set('cursor', cursor);
      const result = await api<Page>(`/runs/${run.run_id}/trades?${params.toString()}`);
      if (token === sequence.current) { setPage(result); if(effectiveSort==='probability'&&isZeroReserveRun)setPredictions(Object.fromEntries((result.model_predictions||[]).map(p=>[p.trade_id,p]))); setError(''); }
    } catch (e) { if (token === sequence.current) setError(String(e)); }
    finally { if (token === sequence.current) {setBusy(false);if(effectiveSort==='probability'&&isZeroReserveRun)setPredictionLoading(false);} }
  }
  useEffect(() => { void load(); return () => { sequence.current++; }; }, [run.run_id, sort, state, currency, model, isZeroReserveRun]);
  useEffect(() => { let live = true; api<{items: {model_id: string}[]}>(`/models?run_id=${run.run_id}`).then(r => { if (live) {setModels(r.items);setModel(r.items.find(m=>m.model_id===localStorage.getItem('preferred-risk-model'))?.model_id || r.items[0]?.model_id || '');setSort('deadline');} }).catch(e => { if (live) setModelError(String(e)); }); return () => { live = false; }; }, [run.run_id]);
  useEffect(() => {
    let live = true; setPredictions({}); setModelError(''); setPredictionLoading(isZeroReserveRun && !!model);
    if (isZeroReserveRun && model && sort!=='probability') api<{items: Prediction[]}>(`/runs/${run.run_id}/model-predictions?model_id=${model}`).then(r => { if (live) setPredictions(Object.fromEntries(r.items.map(p => [p.trade_id, p]))); }).catch(e => { if (live) setModelError(String(e)); }).finally(() => {if (live) setPredictionLoading(false);});
    return () => { live = false; };
  }, [run.run_id, model, sort, isZeroReserveRun]);
  async function openTrade(id: string) {
    const token = ++detailSequence.current; setDetail(null);
    try { const result = await api<Detail>(`/runs/${run.run_id}/trades/${encodeURIComponent(id)}`); if (token === detailSequence.current) setDetail(result); }
    catch (e) { if (token === detailSequence.current) setError(String(e)); }
  }
  return <>
    <RunOverview run={run}/>
    <MonthlySchedule runId={run.run_id}/>

    <div className="table-toolbar"><Label className="search-field"><Icon name="search"/><Input aria-label="Search this page" placeholder="Search trade, security or counterparty…" value={search} onChange={e => setSearch(e.target.value)}/></Label><span className="result-count">{visibleTrades.length} on this page</span><Button variant="outline" className="secondary" onClick={() => {setSearch(''); setState(''); setCurrency(''); setSort('deadline');}}>Reset filters</Button></div>
    <div className="filters"><Label>Sort<Select label="Sort" value={!isZeroReserveRun && sort === 'probability' ? 'deadline' : sort} onValueChange={setSort} options={[{value:'deadline',label:'Nearest deadline'},{value:'amount',label:'Exposure'},{value:'probability',label:'Chance of missing the deadline with no extra reserve',disabled:!model || !isZeroReserveRun}]}/></Label><Label>Currency<Select label="Currency" value={currency} onValueChange={setCurrency} options={[{value:'',label:'All currencies'}, ...(page.available_currencies || []).map(value=>({value,label:value}))]}/></Label><Label>Instruction state<Select label="Instruction state" value={state} onValueChange={setState} options={[{value:'',label:'All states'}, ...['EXECUTED','ALLOCATED','CONFIRMED','AFFIRMED','INSTRUCTED'].map(value=>({value,label:value}))]}/></Label><Label>Probability model<Select label="Probability model" value={model} onValueChange={value=>{setModel(value); setSort(value && isZeroReserveRun ? 'probability' : 'deadline');}} options={[{value:'',label:'No probability model'}, ...models.map(m=>({value:m.model_id,label:m.model_id}))]}/></Label></div>
    {!isZeroReserveRun && <p role="status" className="context">Viewing {policyName(run.policy_id)}. Zero-reserve failure probabilities are hidden so they are not read as post-funding risk. A real post-funding probability requires a separate model trained only on snapshots from that policy.</p>}
    {isZeroReserveRun && !models.length && <p className="context">Select a compatible trained model to view the chance of missing the deadline with no extra reserve. Trade status and deadlines remain available.</p>}
    <ErrorBox message={error || modelError}/>
    <div className="table-wrap" aria-busy={busy}><Table><TableHeader><TableRow><TableHead>Trade / security</TableHead><TableHead>Execution / deadline (UTC)</TableHead><TableHead>Obligation / FX conversion</TableHead><TableHead>Chance of missing the deadline with no extra reserve</TableHead><TableHead>Settlement readiness</TableHead><TableHead>To deadline</TableHead></TableRow></TableHeader><TableBody>{visibleTrades.map(t => <TableRow key={t.trade_id}><TableCell><Button variant="link" className="link" onClick={() => void openTrade(t.trade_id)} title={t.trade_id}>{t.trade_label || t.trade_id}</Button><small>{t.security_label}</small><small>{t.counterparty_label || t.counterparty_id}</small></TableCell><TableCell>{stamp(t.executed_at)}<small>Pay by {stamp(t.deadline_at)}</small></TableCell><TableCell>{cash(t.settlement_amount, t.currency)}<small>{t.observed_settled ? "Settled · nothing outstanding" : `Outstanding ${cash(t.remaining_obligation, t.currency)}`}</small>{t.fx_conversions?.map((fx,i)=><small key={i}>{cash(fx.sell_amount,fx.sell_currency)} → {cash(fx.buy_amount,fx.buy_currency)}<br/>{fx.pricing ? `Reference rate · ${fx.pricing.observed_date} · 1 ${fx.sell_currency} = ${Number(fx.pricing.rate_base ?? fx.pricing.rate_usd).toLocaleString('en-US',{maximumFractionDigits:3})} ${fx.buy_currency}` : 'Legacy conversion · no saved quote'}</small>)}</TableCell><TableCell>{!isZeroReserveRun ? (t.observed_settled ? 'Settled — prediction closed' : t.minutes_to_deadline <= 0 ? 'Deadline passed — inspect outcome' : 'Not modeled for funded plan') : predictions[t.trade_id] ? (predictions[t.trade_id].p_fail_any*100).toLocaleString('en-US',{maximumFractionDigits:1}) + '%' : t.observed_settled ? 'Settled — prediction closed' : t.minutes_to_deadline <= 0 ? 'Deadline passed — inspect outcome' : modelError ? 'Model unavailable' : model ? (predictionLoading ? 'Loading prediction…' : 'No eligible prediction') : 'Select a trained model'}</TableCell><TableCell><Status value={t.instruction_state}/><small>Settlement details: {t.ssi_status === "VALID" ? "verified" : t.ssi_status === "MISMATCH" ? "need correction" : "not verified"}</small></TableCell><TableCell><span className={!t.observed_settled && t.minutes_to_deadline <= 120 ? "deadline urgent" : "deadline"}><Icon name="clock" size={13}/>{t.observed_settled ? "Settled" : deadlineDuration(t.minutes_to_deadline)}</span></TableCell></TableRow>)}</TableBody></Table>{!visibleTrades.length && <Empty>{busy ? 'Loading trades…' : 'No trades match. Reset filters or choose another evaluation date within this run.'}</Empty>}</div>
    <div className="pagination"><span>Showing {visibleTrades.length} trades · Select a trade to inspect its lifecycle</span><Button variant="outline" className="secondary" disabled={busy} onClick={() => void load()}>First page</Button><Button variant="outline" className="secondary" disabled={!page.next_cursor || busy} onClick={() => void load(page.next_cursor!)}>Next page</Button></div>
    {detail && <section ref={detailRef} className="detail" aria-label="Trade detail"><div className="section-heading"><div><h2>{detail.trade.trade_label || detail.trade.trade_id}</h2><p>{detail.trade.security_label} · {detail.trade.counterparty_label || detail.trade.counterparty_id}</p></div><Button variant="outline" className="secondary" onClick={() => { detailSequence.current++; setDetail(null); }}>Close detail</Button></div><p>{detail.trade.side === 'SELL' ? 'Sell' : 'Buy'} {detail.trade.security_quantity ?? 100} units · {cash(detail.trade.settlement_amount, detail.trade.currency)}. Pay/settle by {stamp(detail.trade.deadline_at)}. At the selected evaluation time, {detail.trade.observed_settled ? "this trade has settled." : `${cash(detail.trade.remaining_obligation, detail.trade.currency)} remains unpaid.`}</p><details className="technical-details"><summary>Research identifiers</summary><p>Trade: <code>{detail.trade.trade_id}</code><br/>Counterparty: <code>{detail.trade.counterparty_id}</code><br/>Cash pool: <code>{detail.trade.cash_pool_id}</code></p></details><div className="cards"><Card title="Instruction" value={detail.trade.instruction_state}/><Card title="Settlement details (SSI)" value={detail.trade.ssi_status}/><Card title="Observed pool cash" value={cash(detail.trade.observed_pool_cash, detail.trade.currency)}/></div><h3>Observed risk factors</h3><ul>{detail.trade.prediction.factors.slice(0, 3).map(f => <li key={f}>{f}</li>)}</ul><p className="action">{detail.trade.prediction.recommended_action}</p><h3>Chance of missing the deadline with no extra reserve</h3>{!isZeroReserveRun ? <p>Not shown on funded-policy rows ({policyName(run.policy_id)}). A real post-funding probability is a separate model trained only on snapshots from that policy, and it must not reuse the zero-reserve score.</p> : predictions[detail.trade.trade_id] ? <><p><strong>{(predictions[detail.trade.trade_id].p_fail_any * 100).toLocaleString('en-US', {maximumFractionDigits: 1})}%</strong> · synthetic zero-reserve estimate</p><h4>Model explanation · raw log-odds</h4><ul>{predictions[detail.trade.trade_id].explanation.top_three.map(f => <li key={f.feature}>{f.feature}: {f.value.toLocaleString('en-US',{maximumFractionDigits:3})}</li>)}</ul><p>{predictions[detail.trade.trade_id].explanation.interpretation}</p></> : <p>{detail.trade.observed_settled ? 'Settled — prediction closed.' : detail.trade.minutes_to_deadline <= 0 ? 'Deadline passed — inspect outcome.' : 'Select a compatible zero-reserve risk model to view this estimate.'}</p>}<h3>FX receipts in this cash pool</h3><p>Several trades can share a cash pool. These receipts and the pool balance are shared funds, not cash reserved exclusively for this trade.</p>{detail.fx_receipts.length ? <ul>{detail.fx_receipts.map(f => <li key={f.fx_leg_id}>{f.fx_leg_id} · {cash(f.amount, f.currency)} · {f.state}<small>Expected {stamp(f.expected_credit_at)}</small></li>)}</ul> : <p>No observable FX receipts.</p>}<h3>Observed lifecycle</h3><p>Only events known by the evaluation time appear here. The replay outcome below describes what happened later.</p><ol>{detail.observed_events.map(e => <li key={e.event_id}>{e.event_type} <small>{stamp(e.event_time)}</small></li>)}</ol><p>Deadline: {stamp(detail.trade.deadline_at)}</p><div className="outcome"><strong>Replay outcome · {stamp(detail.outcome_as_of)}</strong><p>{detail.outcome.missed_contractual_deadline === null ? 'Censored outcome' : detail.outcome.missed_contractual_deadline ? 'Missed contractual deadline' : 'Met contractual deadline'}{detail.outcome.recovered_late ? ' · Recovered late' : ''}{detail.outcome.failure_reasons?.length ? ` · Reasons: ${detail.outcome.failure_reasons.join(', ')}` : ''}</p></div></section>}
  </>;
}
function Card({title, value}: {title: string; value: string}) { return <StatCard title={title} value={value}/>; }
function RunOverview({run}: {run: Run}) {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  useEffect(() => {let live = true; api<{metrics: Metrics}>(`/runs/${run.run_id}/metrics`).then(r => {if (live) setMetrics(r.metrics);}).catch(() => {}); return () => {live = false;};}, [run.run_id]);
  return <div className="cards overview-cards"><StatCard title="Trades in this run" value={metrics ? String(metrics.trade_count) : '—'} note="Includes the full saved schedule" icon="grid"/><StatCard title="Missed deadlines" value={metrics ? String(metrics.failed_count) : '—'} note="Outcome at the end of the replay" icon="clock"/><StatCard title="Failed exposure" value={cash(metrics?.failed_notional, metrics?.currency)} note="Value of trades that missed payment" icon="wallet"/><StatCard title="Total replay cost" value={cash(metrics?.total_cost, metrics?.currency)} note="Bridge, late and route costs" icon="chart"/></div>;
}
function Funding({run, onResult}: {run: Run; onResult: (id: string) => void}) {
  const [plan, setPlan] = useState<Plan | null>(null), [metrics, setMetrics] = useState<Metrics | null>(null);
  const [fxRates, setFxRates] = useState<FxRates | null>(null);
  const [sourceLedger,setSourceLedger]=useState<any>(null);
  const [timingModels,setTimingModels] = useState<{model_id:string;method?:string;fitted_common_shock_weight?:number|null;eligible:boolean;reasons:string[]}[]>([]), [timingModel,setTimingModel] = useState(run.timing_model_id || '');
  const [scenarioCount,setScenarioCount] = useState(String(run.scenario_count ?? 200)), [scenarioSeed,setScenarioSeed] = useState(String(run.scenario_seed ?? 42));
  useEffect(()=>{let live=true;api<{items:{model_id:string;method?:string;fitted_common_shock_weight?:number|null;eligible:boolean;reasons:string[]}[]}>(`/timing-models?run_id=${run.run_id}`).then(r=>{if(live)setTimingModels(r.items);}).catch(e=>{if(live)setError(String(e));});return()=>{live=false;};},[run.run_id]);
  const [commonShock,setCommonShock]=useState(String(run.common_shock_weight ?? .5));
  const [useFittedDependence,setUseFittedDependence]=useState(false);
  const selectedTiming=timingModels.find(m=>m.model_id===timingModel);
  const [remaining, setRemaining] = useState("0");
  const [budget, setBudget] = useState('30000.00'), [job, setJob] = useState<Job | null>(null), [error, setError] = useState(''), [submitting, setSubmitting] = useState(false);
  const [pendingId, setPendingId] = useState(() => localStorage.getItem('t1fx-job:' + run.run_id));
  const pollEpoch = useRef(0);
  const submission = useRef<{body: string; key: string} | null>(null);
  useEffect(() => { let live = true; Promise.all([api<{plan: Plan; remaining_budget: string; fx_source_ledger?:any}>(`/runs/${run.run_id}/funding`), api<{metrics: Metrics}>(`/runs/${run.run_id}/metrics`)]).then(([p, m]) => { if (live) {setSourceLedger(p.fx_source_ledger); setPlan(p.plan); setRemaining(p.remaining_budget); setMetrics(m.metrics); setBudget(m.metrics.budget_limit);} }).catch(e => { if (live) setError(String(e)); }); return () => { live = false; }; }, [run.run_id]);
  useEffect(() => { let live = true; api<{rates: FxRates}>(`/runs/${run.run_id}/fx-rates`).then(r => { if (live) setFxRates(r.rates); }).catch(() => {}); return () => { live = false; }; }, [run.run_id]);
  useEffect(() => {
    if (!pendingId) return;
    let live = true, timer: ReturnType<typeof setTimeout>;
    const epoch = ++pollEpoch.current;
    async function poll() {
      try { const result = await api<Job>('/jobs/' + pendingId); if (!live || epoch !== pollEpoch.current) return; setJob(result); setError(''); if (['FAILED', 'CANCELED'].includes(result.status)) submission.current = null; if (['QUEUED', 'RUNNING', 'CANCEL_REQUESTED'].includes(result.status)) timer = setTimeout(poll, 3000); }
      catch (e) { if (live) {if((e as {status?:number}).status===404){localStorage.removeItem('t1fx-job:'+run.run_id);setPendingId(null);setJob(null);submission.current=null;setError('The previous funding job is no longer available. You can recompute funding.');}else{setError(String(e));timer=setTimeout(poll,5000);}} }
    }
    void poll(); return () => { live = false; clearTimeout(timer); };
  }, [pendingId]);
  async function submit(event: React.FormEvent) {
    event.preventDefault(); if (submitting) return; setSubmitting(true); setError('');
    const body = JSON.stringify({liquidity_limit: budget, timing_model_id: timingModel || undefined, scenario_count:Number(scenarioCount), scenario_seed:Number(scenarioSeed),common_shock_weight:useFittedDependence && selectedTiming?.fitted_common_shock_weight != null ? null : Number(commonShock)});
    if (submission.current?.body !== body) submission.current = {body, key: crypto.randomUUID()};
    try { const result = await api<Job>(`/runs/${run.run_id}/funding/recompute`, {method: 'POST', headers: {'Content-Type': 'application/json', 'Idempotency-Key': submission.current.key}, body}); submission.current = null; setJob(result); setPendingId(result.job_id); localStorage.setItem('t1fx-job:' + run.run_id, result.job_id); }
    catch (e) { const code = (e as {status?: number}).status; if (code !== undefined && code >= 400 && code < 500) submission.current = null; setError(String(e)); } finally { setSubmitting(false); }
  }
  async function cancel() { try { const result = await api<Job>(`/jobs/${pendingId}/cancel`, {method: 'POST'}); setJob(result); if (result.status === 'CANCELED') submission.current = null; } catch (e) { setError(String(e)); } }
  const active = job && ['QUEUED', 'RUNNING', 'CANCEL_REQUESTED'].includes(job.status);
  return <><ErrorBox message={error}/>    <section className="panel budget-panel"><div className="panel-icon"><Icon name="wallet" size={23}/></div><h2>Explore a funding budget</h2><p>Choose a budget and timing assumptions.</p><form onSubmit={submit}><Label>Liquidity limit ({plan?.base_currency || "USD"})<Input disabled={!plan} aria-label={`Liquidity limit (${plan?.base_currency || "USD"})`} value={budget} onChange={e => setBudget(e.target.value)} inputMode="decimal" pattern="(0|[1-9][0-9]{0,11})(\.[0-9]{1,2})?" required/></Label><Label>FX timing model<Select label="FX timing model" value={timingModel} onValueChange={v=>{setTimingModel(v);setUseFittedDependence(false);}} options={[{value:'',label:'Expected receipt times'},...timingModels.map(m=>({value:m.model_id,label:m.model_id+(m.eligible?'':' · incompatible'),disabled:!m.eligible}))]}/></Label>{timingModel && <><Label>Arrival scenarios<Input aria-label="Arrival scenarios" type="number" min="1" max="500" value={scenarioCount} onChange={e=>setScenarioCount(e.target.value)} required/></Label>{!(useFittedDependence && selectedTiming?.fitted_common_shock_weight != null) && <Label>Shared-delay assumption (0–1)<Input aria-label="Shared-delay assumption" type="number" min="0" max="1" step=".05" value={commonShock} onChange={e=>setCommonShock(e.target.value)}/></Label>}{selectedTiming?.fitted_common_shock_weight != null && <Label className="checkbox-label"><input type="checkbox" checked={useFittedDependence} onChange={e=>setUseFittedDependence(e.target.checked)}/><span>Use fitted bundle dependence ({selectedTiming.fitted_common_shock_weight.toLocaleString('en-US',{maximumFractionDigits:3})})</span></Label>}<Label>Scenario seed<Input aria-label="Scenario seed" type="number" min="0" max="4294967295" value={scenarioSeed} onChange={e=>setScenarioSeed(e.target.value)} required/></Label></>}<Button disabled={!plan || submitting || !!active || (!!pendingId && !job) || (!!timingModel && !timingModels.some(m=>m.model_id===timingModel && m.eligible))} type="submit">{submitting ? 'Submitting…' : 'Recompute funding'}</Button></form>
      {timingModels.some(m=>!m.eligible) && <div className="unavailable-models">{timingModels.filter(m=>!m.eligible).map(m=><p key={m.model_id}>Unavailable timing model {m.model_id.slice(-6)}: {m.reasons.join('; ')}</p>)}</div>}{job && <div className="job" role="status"><div className="job-heading"><strong>Job {job.status}</strong><Status value={job.status}/></div><small>{job.job_id} · attempt {job.attempts}</small>{job.status === 'QUEUED' && <p>Waiting for the local worker. The one-command launcher starts it automatically; check Worker availability above.</p>}{job.error && <p>{job.error}</p>}{job.status === 'CANCEL_REQUESTED' && <p>Cancellation requested. Waiting for the active calculation to return; this job is still being tracked.</p>}{['QUEUED','RUNNING'].includes(job.status) && <Button variant="outline" className="secondary" onClick={() => void cancel()}>Cancel job</Button>}{job.status === 'SUCCEEDED' && job.result && <Button onClick={() => onResult((job.result!.runs.find(r => r.policy_id === 'scenario-lp-v1') || job.result!.runs.at(-1)!).run_id)}>Open recomputed plan</Button>}</div>}
    </section><div className="section-heading"><div><h2>Funding plan</h2><p>Extra cash assigned to each settlement account to help meet payment deadlines.</p></div><Status value={plan?.status || "LOADING"}/></div>
    {plan && <><div className="cards funding-metrics"><Card title="Reserve used" value={cash(plan.budget_used_base, plan.base_currency)}/><Card title="Budget remaining" value={cash(remaining, plan.base_currency)}/><Card title="Planning objective" value={cash(plan.expected_cost_base, plan.base_currency)}/></div>{plan.fallback_used && <ErrorBox message={'Solver fallback: ' + plan.failure_reason}/>}
    <div className="table-wrap"><Table className="allocation-table"><TableHeader><TableRow><TableHead>Cash pool</TableHead><TableHead>Currency</TableHead><TableHead>Observed cash</TableHead><TableHead>Incremental reserve</TableHead><TableHead>Expected shortfall</TableHead></TableRow></TableHeader><TableBody>{plan.allocations.map(a => <TableRow key={a.bucket.cash_pool_id + a.bucket.currency}><TableCell>{a.bucket.cash_pool_id}</TableCell><TableCell>{a.bucket.currency}</TableCell><TableCell>{cash(a.observed_pool_cash, a.bucket.currency).replace(a.bucket.currency + ' ', '')}</TableCell><TableCell>{cash(a.incremental_reserve, a.bucket.currency).replace(a.bucket.currency + ' ', '')}</TableCell><TableCell>{cash(a.expected_shortfall, a.bucket.currency).replace(a.bucket.currency + ' ', '')}</TableCell></TableRow>)}</TableBody></Table></div></>}
    {sourceLedger&&<details className="panel reference-details"><summary>FX source balances after replay</summary><p>{sourceLedger.assumption} These are realized end-of-replay balances, not the cash visible at the decision time.</p><div className="table-wrap"><Table><TableHeader><TableRow><TableHead>Source</TableHead><TableHead>Currency</TableHead><TableHead>Remaining balance</TableHead></TableRow></TableHeader><TableBody>{sourceLedger.balances.map((r:any)=><TableRow key={r.bucket.cash_pool_id + r.bucket.currency}><TableCell>{r.bucket.cash_pool_id}</TableCell><TableCell>{r.bucket.currency}</TableCell><TableCell>{cash(String(r.amount_minor/(r.bucket.currency==='JPY'?1:100)),r.bucket.currency)}</TableCell></TableRow>)}</TableBody></Table></div></details>}
    {fxRates && <details className="panel reference-details"><summary>Saved currency reference rates</summary><div className="section-heading"><div><h2>Currency reference rates</h2><p>Frankfurter daily reference values saved with this run. One unit of each currency is worth the shown amount in {fxRates.base_currency}.</p></div></div><div className="table-wrap"><Table><TableHeader><TableRow><TableHead>Currency</TableHead><TableHead>{fxRates.base_currency} value</TableHead><TableHead>Observed date</TableHead></TableRow></TableHeader><TableBody><TableRow><TableCell>{fxRates.base_currency}</TableCell><TableCell>1</TableCell><TableCell>Base currency</TableCell></TableRow>{fxRates.observations.map(rate => <TableRow key={rate.currency}><TableCell>{rate.currency}</TableCell><TableCell>{Number(rate.rate_base ?? rate.rate_usd).toLocaleString('en-US',{maximumFractionDigits:3})}</TableCell><TableCell>{rate.observed_date}</TableCell></TableRow>)}</TableBody></Table></div><p>Requested for {fxRates.requested_date}. These rates value the funding comparison. Trade conversions use the saved historical Frankfurter quote shown in the watchlist; valuation and conversion dates may differ.</p></details>}
</>;
}
function Scenarios({run, onSelect}: {run: Run; onSelect: (id: string) => void}) {
  const [rows, setRows] = useState<Comparison[]>([]), [error, setError] = useState('');
  useEffect(() => { let live = true; api<{items: Comparison[]}>(`/runs/${run.run_id}/scenarios`).then(r => { if (live) setRows(r.items); }).catch(e => {if (live) setError(String(e));}); return () => {live = false;}; }, [run.run_id]);
  return <><ErrorBox message={error}/><CostComparison rows={rows}/>{rows.length>0&&<section className="comparison-chart" aria-label="Missed deadlines by policy"><h3>Missed deadlines by policy</h3><ChartContainer config={{failures:{label:'Missed deadlines',color:'var(--chart-1)'}}} className="policy-cost-chart"><BarChart accessibilityLayer data={rows.map(r=>({policy:policyName(r.policy_id),failures:r.metrics.failed_count}))}><CartesianGrid vertical={false}/><XAxis dataKey="policy" tick={{fontSize:12,fill:"var(--muted-foreground)"}} interval={0}/><YAxis allowDecimals={false} tick={{fill:"var(--muted-foreground)"}}/><ChartTooltip content={<ChartTooltipContent/>}/><Bar isAnimationActive={false} dataKey="failures" fill="var(--color-failures)" maxBarSize={52} radius={[6,6,0,0]}/></BarChart></ChartContainer></section>}<div className="table-wrap"><Table className="numeric-table"><TableHeader><TableRow><TableHead>Policy</TableHead><TableHead>Failures</TableHead><TableHead>Failed notional</TableHead><TableHead>Bridge cost</TableHead><TableHead>Late cost</TableHead><TableHead>Route cost</TableHead><TableHead>Total cost</TableHead><TableHead>Reserve used / limit</TableHead></TableRow></TableHeader><TableBody>{rows.map(r => <TableRow key={r.run_id}><TableCell><Button variant="link" className="link" onClick={() => onSelect(r.run_id)}>{policyName(r.policy_id)}</Button></TableCell><TableCell>{r.metrics.failed_count} / {r.metrics.trade_count}</TableCell><TableCell>{cash(r.metrics.failed_notional, r.metrics.currency)}</TableCell><TableCell>{cash(r.metrics.bridge_cost,r.metrics.currency)}</TableCell><TableCell>{cash(r.metrics.late_cost,r.metrics.currency)}</TableCell><TableCell>{cash(r.metrics.route_cost,r.metrics.currency)}</TableCell><TableCell>{cash(r.metrics.total_cost, r.metrics.currency)}</TableCell><TableCell>{cash(r.metrics.budget_used, r.metrics.currency)} / {cash(r.metrics.budget_limit, r.metrics.currency)}</TableCell></TableRow>)}</TableBody></Table></div><p className="context">Replay results as of {stamp(run.result_as_of)}. Planning objectives are separate from realised costs. Older runs without a comparison identity appear alone.</p></>;
}

function CostComparison({rows}: {rows: Comparison[]}) {
  const data = rows.map(row=>({policy:policyName(row.policy_id), cost:Number(row.metrics.total_cost), run_id:row.run_id}));
  return rows.length ? <section className="comparison-chart" aria-label="Total cost by policy"><div className="section-heading"><div><h3>Realised cost by policy</h3></div><Badge variant="secondary" className="badge muted">Same scenario & budget</Badge></div><ChartContainer config={{cost:{label:'Total replay cost',color:'var(--chart-1)'}}} className="policy-cost-chart"><BarChart accessibilityLayer data={data} margin={{left:8,right:22,top:8,bottom:4}}><CartesianGrid vertical={false}/><XAxis dataKey="policy" tickLine={false} axisLine={false} tickMargin={10} interval={0} tick={{fontSize:12,fill:"var(--muted-foreground)"}}/><YAxis tick={{fill:"var(--muted-foreground)"}} tickLine={false} axisLine={false} tickMargin={8} width={76} tickFormatter={v=>(rows[0]?.metrics.currency === 'USD' ? '$' : '€')+Number(v).toLocaleString()}/><ChartTooltip cursor={false} content={<ChartTooltipContent formatter={(value)=>cash(String(value), rows[0]?.metrics.currency)}/>} /><Bar isAnimationActive={false} dataKey="cost" fill="var(--color-cost)" radius={[6,6,0,0]} maxBarSize={52}/></BarChart></ChartContainer></section> : null;
}

function ModelHealth({run}: {run: Run}) {
  const [models, setModels] = useState<{model_id: string}[]>([]), [id, setId] = useState(''), [health, setHealth] = useState<Record<string, unknown> | null>(null), [error, setError] = useState('');
  const [externalList, setExternalList] = useState<{validation_id: string; report: any}[]>([]);
  const [extJson, setExtJson] = useState(''), [extModel, setExtModel] = useState(''), [extResult, setExtResult] = useState<any>(null), [extError, setExtError] = useState(''), [extBusy, setExtBusy] = useState(false);
  const [datasets, setDatasets] = useState<{dataset_id: string; name: string}[]>([]), [exampleDataset, setExampleDataset] = useState('');
  useEffect(() => { let live = true; Promise.all([api<{items:{model_id:string}[]}>('/models'),api<{items:{model_id:string}[]}>('/timing-models')]).then(([risk,timing]) => {const items=[...risk.items,...timing.items];if(live){setModels(items);setId(items.find(m=>m.model_id===localStorage.getItem('preferred-risk-model'))?.model_id || run.timing_model_id || items[0]?.model_id || '');setExtModel(risk.items[0]?.model_id||'');}}).catch(e => { if (live) setError(String(e)); }); return () => { live = false; }; }, [run.run_id, run.timing_model_id]);
  useEffect(() => { let live = true; setHealth(null); if (id) api<Record<string, unknown>>(`/${id.startsWith('timing-') ? 'timing-models' : 'models'}/${id}/health`).then(r => { if (live) { setHealth(r); setError(''); } }).catch(e => { if (live) setError(String(e)); }); return () => { live = false; }; }, [id]);
  useEffect(() => { let live = true; api<{items:{validation_id:string;report:any}[]}>('/external-validations').then(r=>{if(live)setExternalList(r.items);}).catch(()=>{}); api<{datasets:{dataset_id:string;name:string}[]}>('/workflow/catalog?include_models=false').then(r=>{if(live){setDatasets(r.datasets||[]);setExampleDataset(r.datasets?.[0]?.dataset_id||'');}}).catch(()=>{}); return () => { live = false; }; }, [run.run_id]);
  const riskModels = models.filter(m => !m.model_id.startsWith('timing-'));
  async function evaluateExternal() {
    setExtError(''); setExtBusy(true);
    try {
      const parsed = JSON.parse(extJson);
      const res = await api<{validation_id: string; report: any}>('/external-validations', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({model_id: extModel, evaluation: parsed})});
      setExtResult(res);
      const list = await api<{items:{validation_id:string;report:any}[]}>('/external-validations');
      setExternalList(list.items);
    } catch (e) { setExtError(String(e)); } finally { setExtBusy(false); }
  }
  return <><div className="section-heading"><div><h2>Model evidence</h2><p>Frozen evaluation reports and provenance. Synthetic results do not establish real-world calibration.</p></div></div><Label>Model<Select label="Model" value={id} onValueChange={setId} options={[{value:'',label:'Select a model'}, ...Array.from(new Set([...(run.timing_model_id?[run.timing_model_id]:[]), ...models.map(m=>m.model_id)])).map(value=>({value,label:`${value.startsWith('timing-')?'FX timing':'Settlement risk'} · ${value.slice(-6)}`}))]}/></Label><ErrorBox message={error}/>{!id && <Empty>No model selected. Open Experiments to train your first risk or timing model, then return here to review its results.</Empty>}{health && <section className="panel"><HealthSummary health={health}/><details><summary>Full report and provenance</summary><pre>{JSON.stringify(health,null,2)}</pre></details></section>}
  <details className="workflow-card-disclosure"><summary><span className="disclosure-heading"><ChevronRight className="disclosure-chevron" size={18} aria-hidden="true"/><span className="disclosure-title">External settlement validation (observed or example JSON)</span></span><span className="disclosure-subtitle">Score anonymized extracts against frozen models</span></summary><div className="workflow-disclosure-body"><p className="study-panel-note">Score anonymized trades with deadlines, FX receipt known times, and zero-reserve outcomes against a frozen risk model without retraining. Until an operator-declared observed extract is scored, all accuracy statements remain synthetic.</p>
  <div className="study-block"><div className="study-grid-2"><Label>Frozen risk model<Select label="Frozen risk model" value={extModel} onValueChange={setExtModel} options={[{value:'',label:'Select a risk model'},...riskModels.map(m=>({value:m.model_id,label:m.model_id}))]}/></Label><Label>Load example schema from dataset<Select label="Example dataset" value={exampleDataset} onValueChange={setExampleDataset} options={[{value:'',label:'Select a dataset'},...datasets.map(d=>({value:d.dataset_id,label:`${d.name} · ${d.dataset_id.slice(-6)}`}))]}/></Label></div>
  <div className="study-actions"><Button variant="outline" disabled={!exampleDataset||extBusy} onClick={()=>{setExtError('');api<any>('/external-validations/example?dataset_id='+exampleDataset).then(d=>setExtJson(JSON.stringify(d,null,2))).catch(e=>setExtError(String(e)));}}>Load synthetic example JSON</Button><Label>Upload external JSON file<Input type="file" accept=".json,application/json" onChange={e=>{const file=e.target.files?.[0];if(file)void file.text().then(setExtJson);}}/></Label><Button disabled={!extModel||!extJson.trim()||extBusy} onClick={()=>void evaluateExternal()}>{extBusy?'Evaluating…':'Evaluate external observations'}</Button></div>
  <Label>External evaluation JSON<textarea className="external-json-input" aria-label="External evaluation JSON" rows={6} value={extJson} onChange={e=>{setExtJson(e.target.value);if(extError)setExtError('');}}/></Label>
  <ErrorBox message={extError}/>
  {extResult && <pre>{JSON.stringify(extResult.report,null,2)}</pre>}
  {externalList.length > 0 && <div className="table-wrap"><Table className="numeric-table"><TableHeader><TableRow><TableHead>Validation ID</TableHead><TableHead>Origin</TableHead><TableHead>Accuracy scope</TableHead><TableHead>Trades</TableHead><TableHead>Brier</TableHead></TableRow></TableHeader><TableBody>{externalList.map(item=><TableRow key={item.validation_id}><TableCell>{item.validation_id}</TableCell><TableCell>{item.report.origin}</TableCell><TableCell>{item.report.accuracy_scope||item.report.origin}</TableCell><TableCell>{item.report.trade_count}</TableCell><TableCell>{item.report.metrics?.brier==null?'—':Number(item.report.metrics.brier).toLocaleString('en-US',{maximumFractionDigits:3})}</TableCell></TableRow>)}</TableBody></Table></div>}
  </div></div></details></>;
}


function HealthSummary({health}: {health: Record<string, unknown>}) {
  type Bin = {lower: number; upper: number; count: number; mean_probability: number | null; failure_rate?: number | null; late_frequency?: number | null};
  type Evaluation = {rows?: number; count?: number; brier?: number; brier_score?: number; roc_auc?: number; pr_auc_average_precision?: number; reliability_bins?: Bin[]};
  const metrics = health.metrics as Record<string, unknown>;
  const timing = typeof health.timing_model_id === 'string';
  const evaluations: [string, Evaluation][] = timing ? [[String(health.method || 'Empirical FX timing'), metrics as Evaluation]] : ['rules', 'logistic', 'xgboost'].filter(key => metrics[key]).map(key => [key, metrics[key] as Evaluation]);
  const primary = timing ? metrics as Evaluation : metrics.xgboost as Evaluation | undefined;
  const number = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString('en-US',{maximumFractionDigits:3});
  const bins = (primary?.reliability_bins || []).filter(bin=>bin.count>0);
  const observed = bins.reduce((sum,bin)=>sum+bin.count*(bin.failure_rate??bin.late_frequency??0),0);
  const count = bins.reduce((sum,bin)=>sum+bin.count,0);
  const singleClass = count>0 && (observed===0 || observed===count);
  const points = bins.filter(bin=>bin.mean_probability!=null&&(bin.failure_rate??bin.late_frequency)!=null)
    .map(bin=>({predicted:bin.mean_probability!,observed:bin.failure_rate??bin.late_frequency,count:bin.count}));
  return <><p>{timing?'Receipt arriving after its target time':'Settlement failure with no extra reserve'} · Held-out synthetic observations (synthetic accuracy only; no external observed settlement file scored here)</p>
    {singleClass&&<p role="status" className="context">All {count} evaluated observations have the same outcome ({observed===0?'on time':'late'}). A perfect score here does not demonstrate performance on both outcomes.</p>}
    <div className="table-wrap"><Table className="numeric-table"><TableHeader><TableRow><TableHead>Model</TableHead><TableHead>Observations</TableHead><TableHead>Brier score ↓</TableHead>{!timing&&<><TableHead>ROC AUC ↑</TableHead><TableHead>PR AUC ↑</TableHead></>}</TableRow></TableHeader><TableBody>{evaluations.map(([name,result])=><TableRow key={name}><TableCell>{name}</TableCell><TableCell>{result.rows??result.count??'—'}</TableCell><TableCell>{number(result.brier??result.brier_score)}</TableCell>{!timing&&<><TableCell>{number(result.roc_auc)}</TableCell><TableCell>{number(result.pr_auc_average_precision)}</TableCell></>}</TableRow>)}</TableBody></Table></div>
    <h3>Predicted vs observed frequency</h3><p>Horizontal: predicted probability. Vertical: observed frequency. The diagonal shows perfect agreement.</p>
    {points.length?<><ChartContainer config={{observed:{label:'Observed frequency',color:'var(--chart-1)'}}} className="policy-cost-chart" aria-label="Model reliability line chart"><LineChart accessibilityLayer data={points} margin={{top:15,right:25,left:10,bottom:10}}><CartesianGrid/><XAxis type="number" dataKey="predicted" domain={[0,1]} tickFormatter={v=>`${Math.round(Number(v)*100)}%`} tick={{fill:'var(--muted-foreground)'}}/><YAxis domain={[0,1]} tickFormatter={v=>`${Math.round(Number(v)*100)}%`} tick={{fill:'var(--muted-foreground)'}}/><ReferenceLine segment={[{x:0,y:0},{x:1,y:1}]} stroke="var(--muted-foreground)" strokeDasharray="4 4"/><ChartTooltip content={<ChartTooltipContent/>}/><Line type="linear" dataKey="observed" stroke="var(--color-observed)" strokeWidth={2} dot={{r:5}} isAnimationActive={false}/></LineChart></ChartContainer>{points.length===1&&<p>Only one probability range contains observations; there is no multi-point calibration curve.</p>}<details><summary>Calibration data ({bins.length} populated ranges)</summary><div className="table-wrap"><Table className="numeric-table"><TableHeader><TableRow><TableHead>Range</TableHead><TableHead>Count</TableHead><TableHead>Mean probability</TableHead><TableHead>Observed frequency</TableHead></TableRow></TableHeader><TableBody>{bins.map(bin=><TableRow key={bin.lower}><TableCell>{bin.lower.toLocaleString('en-US',{maximumFractionDigits:1})}–{bin.upper.toLocaleString('en-US',{maximumFractionDigits:1})}</TableCell><TableCell>{bin.count}</TableCell><TableCell>{number(bin.mean_probability)}</TableCell><TableCell>{number(bin.failure_rate??bin.late_frequency)}</TableCell></TableRow>)}</TableBody></Table></div><p>Empty ranges are omitted; the full report retains all bins.</p></details></>:<p>No calibration observations are available for this model.</p>}
  </>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>);
