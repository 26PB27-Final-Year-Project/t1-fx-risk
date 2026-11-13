import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select } from '@/components/ui/select';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/table';

async function api(path:string, body?:unknown) {
  const response=await fetch('/api/v1'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()},body:JSON.stringify(body)});
  const data=await response.json(); if(!response.ok)throw Error(data.message||data.detail||'Study request failed');return data;
}
const number=(value:number|null)=>value===null?'Unavailable':value.toLocaleString('en-US',{maximumFractionDigits:2});
type Dataset={dataset_id:string;name:string};
function TimingSensitivity({report}:{report:any}) {
  if(!report)return null;
  return <section aria-label="Timing sensitivity">
    <h3>Timing sensitivity</h3>
    <p>{report.timing_tested_episodes} episodes tested across timing shifts · {report.changed_requirements_episodes} with changed cash shortfalls · {report.changed_allocations_episodes} with changed reserves</p>
    {report.messages.map((message:string)=><p key={message}>{message}</p>)}
  </section>;
}
export function ResearchStudy({datasets}:{datasets:Dataset[]}) {
  const [draft,setDraft]=useState(()=>{try{return JSON.parse(localStorage.getItem('research-study-draft')||'null')||{datasets:[],budgets:'0,15000,30000',seeds:'7,42,101',shocks:'0.5',count:100};}catch{return {datasets:[],budgets:'0,15000,30000',seeds:'7,42,101',shocks:'0.5',count:100};}});
  const [jobId,setJobId]=useState(()=>localStorage.getItem('research-study-job')||'');
  const [job,setJob]=useState<any>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[retry,setRetry]=useState(0);
  const [studies,setStudies]=useState<{study_id:string}[]>([]),[selected,setSelected]=useState(()=>localStorage.getItem('research-study-record')||'');
  const [record,setRecord]=useState<any>(null);
  const refresh=()=>api('/studies').then(data=>setStudies(data.studies)).catch(e=>setError(String(e)));
  useEffect(()=>{void refresh();},[]);
  useEffect(()=>{localStorage.setItem('research-study-draft',JSON.stringify(draft));},[draft]);
  useEffect(()=>{localStorage.setItem('research-study-job',jobId);},[jobId]);
  useEffect(()=>{localStorage.setItem('research-study-record',selected);setRecord(null);if(!selected)return;let live=true;api('/studies/'+selected).then(data=>{if(live)setRecord(data);}).catch(e=>{if(live)setError(String(e));});return()=>{live=false;};},[selected]);
  useEffect(()=>{if(!jobId)return;let live=true;let timer:ReturnType<typeof setTimeout>;const poll=async()=>{try{const data=await api('/jobs/'+jobId);if(!live)return;setJob(data);if(['SUCCEEDED','FAILED','CANCELED'].includes(data.status)){if(data.result?.outputs?.study_id&&localStorage.getItem('research-study-applied')!==data.job_id){setSelected(data.result.outputs.study_id);localStorage.setItem('research-study-applied',data.job_id);void refresh();}return;}timer=setTimeout(poll,1000);}catch(e){if(live)setError(String(e));}};void poll();return()=>{live=false;clearTimeout(timer);};},[jobId,retry]);
  const active=busy||!!jobId&&(!job||['QUEUED','RUNNING','CANCEL_REQUESTED'].includes(job.status));
  const submit=async()=>{setError('');setBusy(true);try{const list=(text:string)=>text.split(',').map(s=>{if(!s.trim()||!Number.isFinite(Number(s)))throw Error('Enter comma-separated numbers.');return Number(s);});const data=await api('/studies/jobs',{kind:'study',dataset_ids:draft.datasets,budgets:draft.budgets.split(',').map((s:string)=>s.trim()),forecast_seeds:list(draft.seeds),common_shock_weights:list(draft.shocks),scenario_count:Number(draft.count),feature_ablations:!!draft.ablations,timing_bias_minutes:list(draft.bias||'0'),cost_multipliers:list(draft.costs||'1')});setJob(data);setJobId(data.job_id);}catch(e){setError(String(e));}finally{setBusy(false);}};
  const act=async(action:'cancel'|'retry')=>{setError('');try{const data=await api(action==='cancel'?'/jobs/'+jobId+'/cancel':'/workflow/jobs/'+jobId+'/retry',{});setJob(data);setJobId(data.job_id);}catch(e){setError(String(e));}};
  return <details className="workflow-options"><summary>Research study · all held-out days</summary>
    <p>Train models for each dataset and compare all test episodes. Forecast repeats share trades; they are averaged before confidence intervals are calculated. Maximum 240 comparisons.</p>
    <fieldset><legend>Datasets (up to five)</legend>{datasets.map(d=><Label key={d.dataset_id} title={d.dataset_id}><input type="checkbox" checked={draft.datasets.includes(d.dataset_id)} onChange={e=>setDraft({...draft,datasets:e.target.checked?[...draft.datasets,d.dataset_id]:draft.datasets.filter((id:string)=>id!==d.dataset_id)})}/>{d.name} · {d.dataset_id.slice(-6)}</Label>)}</fieldset>
    <div className="experiment-fields">{[['budgets','Study budgets (USD)'],['seeds','Forecast seeds'],['shocks','Shared-delay weights'],['count','Timing draws'],['bias','Forecast error (minutes)'],['costs','Replay cost multipliers']].map(([key,label])=><Label key={key}>{label}<Input aria-label={label} value={draft[key]??(key==='bias'?'0':'1')} onChange={e=>setDraft({...draft,[key]:e.target.value})}/></Label>)}</div>
    <Label><input type="checkbox" checked={!!draft.ablations} onChange={e=>setDraft({...draft,ablations:e.target.checked})}/>Include feature-group ablations (four additional fits per dataset)</Label>
    <div className="experiment-actions"><Button disabled={active||!draft.datasets.length} onClick={()=>void submit()}>Run research study</Button>{active&&jobId&&<Button variant="outline" disabled={job?.status==='CANCEL_REQUESTED'} onClick={()=>void act('cancel')}>Request study cancellation</Button>}{['FAILED','CANCELED'].includes(job?.status)&&<Button onClick={()=>void act('retry')}>Retry study</Button>}</div>
    {job&&<p role="status">Study: {job.status} · {job.result?.stage}{job.result?.outputs?.study_progress&&` · ${job.result.outputs.study_progress.completed} of ${job.result.outputs.study_progress.total} comparisons`}</p>}
    {job?.error&&<p role="alert">{job.error}</p>}{error&&<div role="alert">{error}<Button variant="outline" onClick={()=>{setError('');setRetry(n=>n+1);void refresh();}}>Reload studies</Button></div>}
    <Label>Saved study<Select label="Saved study" value={selected} onValueChange={setSelected} options={[{value:'',label:'Select a study'},...studies.map((s,i)=>({value:s.study_id,label:`Study ${i+1} · ${s.study_id.slice(-6)}`}))]}/></Label>
    {record&&<><TimingSensitivity report={record.timing_sensitivity}/><div className="export-downloads"><Button asChild><a href={`/api/v1/studies/${selected}/export?format=json`} download>Study JSON</a></Button><Button asChild variant="outline"><a href={`/api/v1/studies/${selected}/export?format=csv`} download>Study CSV</a></Button></div><p>Positive differences mean fewer missed deadlines or lower replay cost than no reserve. Intervals apply to synthetic episodes only; fewer than ten episodes are weak evidence.</p><div className="table-wrap"><Table><TableHeader><TableRow>{['Policy','USD budget','Shared delays','Forecast error / cost multiplier','Episodes','Failures avoided (95% interval)','USD saved (95% interval)'].map(h=><TableHead key={h}>{h}</TableHead>)}</TableRow></TableHeader><TableBody>{record.uncertainty.map((r:any,i:number)=><TableRow key={i}><TableCell>{r.policy_id}</TableCell><TableCell>{number(Number(r.budget_limit))}</TableCell><TableCell>{r.common_shock_weight}</TableCell><TableCell>{r.timing_bias_minutes??0} min / {r.cost_multiplier??1}×</TableCell><TableCell>{r.synthetic_episodes}</TableCell>{['failures_avoided','cost_saved'].map(k=><TableCell key={k}>{number(r[k].mean)} ({number(r[k].lower_95)} to {number(r[k].upper_95)})</TableCell>)}</TableRow>)}</TableBody></Table></div><details><summary>Study configuration and frozen model reports</summary><pre>{JSON.stringify(record,null,2)}</pre></details></>}
  </details>;
}
