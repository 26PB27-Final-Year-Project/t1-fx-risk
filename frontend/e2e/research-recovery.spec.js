import { test, expect } from '@playwright/test';

const ids = ['a', 'b', 'c', 'd', 'e', 'f'].map(c => 'dataset-' + c.repeat(20));
const studyA = 'run-' + 'a'.repeat(20), studyB = 'run-' + 'b'.repeat(20);
const section = page => page.locator('details').filter({has: page.locator('summary').filter({hasText: 'Research study · all held-out days'})});
async function catalog(page, count = 1) {
  const datasets = ids.slice(0, count).map((id, index) => ({dataset_id:id, name:'Research sample '+index,
    summary:{trade_count:200}, scenarios:[], configuration:{}, outcome_balance:{}}));
  await page.route('**/api/v1/workflow/catalog*', route => route.fulfill({json:{datasets,risk_models:[],timing_models:[],experiments:[],errors:[]}}));
  return datasets;
}
async function seed(page, values) {
  await page.addInitScript(values => {
    if(localStorage.getItem('recovery-test-seeded')) return;
    for(const [key,value] of Object.entries(values))localStorage.setItem(key, typeof value==='string'?value:JSON.stringify(value));
    localStorage.setItem('recovery-test-seeded','true');
  }, values);
}
async function expand(page) {
  const view = section(page);
  await view.locator('summary').click();
  await expect(view).toHaveAttribute('open', '');
  return view;
}
async function open(page) {
  await page.goto('/?tab=Experiments');
  return expand(page);
}

test('research recovery clears deleted jobs and datasets only after a successful catalog read', async({page}) => {
  await seed(page, {'research-study-job':'job-deleted','research-study-record':studyA,
    'research-study-draft':{datasets:[ids[0],ids[1]],budgets:'100'}});
  let release;
  const gate=new Promise(resolve=>{release=resolve;});
  await page.route('**/api/v1/workflow/catalog*',async route=>{
    await gate;
    await route.fulfill({json:{datasets:[{dataset_id:ids[0],name:'Available dataset',summary:{trade_count:200},scenarios:[],configuration:{},outcome_balance:{}}],risk_models:[],timing_models:[],experiments:[],errors:[]}});
  });
  await page.route('**/api/v1/jobs/job-deleted',route=>route.fulfill({status:404,json:{message:'Job not found'}}));
  await page.route('**/api/v1/studies/'+studyA,route=>route.fulfill({status:404,json:{message:'Study not found'}}));
  const view=await open(page);
  await expect(view.getByRole('button',{name:'Run research study',exact:true})).toBeDisabled();
  expect(JSON.parse(await page.evaluate(()=>localStorage.getItem('research-study-draft'))).datasets).toEqual([ids[0],ids[1]]);
  release();
  const studyPicker=view.getByRole('combobox',{name:'Study dataset selector',exact:true});
  await expect(studyPicker).toContainText('Available dataset · aaaaaa');
  await studyPicker.click();
  await expect(page.getByRole('option',{name:'Available dataset · aaaaaa',exact:true})).toHaveAttribute('data-selected','true');
  await page.keyboard.press('Escape');
  await expect(view.getByRole('button',{name:'Run research study',exact:true})).toBeEnabled();
  await expect.poll(async()=>JSON.parse(await page.evaluate(()=>localStorage.getItem('research-study-draft'))).datasets).toEqual([ids[0]]);
  await expect.poll(()=>page.evaluate(()=>localStorage.getItem('research-study-job'))).toBeNull();
  await expect.poll(()=>page.evaluate(()=>localStorage.getItem('research-study-record'))).toBeNull();
  await expect(view.getByRole('link',{name:'Study JSON',exact:true})).toHaveCount(0);
});

test('research submission recovery reuses the request and key after a lost response and refresh', async({page},testInfo) => {
  await catalog(page);
  await seed(page, {'research-study-draft':{datasets:[ids[0]],budgets:'100'}});
  const requests=[];
  await page.route('**/api/v1/studies/jobs',route=>{
    requests.push({key:route.request().headers()['idempotency-key'],body:route.request().postDataJSON()});
    return requests.length===1 ? route.fulfill({status:503,json:{message:'Temporary connection loss'}}) : route.fulfill({status:202,json:{job_id:'job-recovered',status:'QUEUED'}});
  });
  await page.route('**/api/v1/jobs/job-recovered',route=>route.fulfill({json:{job_id:'job-recovered',status:'RUNNING',result:{stage:'Training risk model'}}}));
  let view=await open(page);
  const failedSubmit=page.waitForResponse(r=>r.url().endsWith('/api/v1/studies/jobs')&&r.request().method()==='POST');
  await view.getByRole('button',{name:'Run research study',exact:true}).click();
  await failedSubmit;
  await expect(view).toHaveAttribute('open','');
  await expect(view.getByRole('button',{name:'Retry study submission',exact:true})).toBeEnabled();
  await expect(view.getByRole('button',{name:'Run research study',exact:true})).toBeDisabled();
  await page.reload();
  view=await expand(page);
  await page.setViewportSize({width:390,height:844});
  await view.getByRole('button',{name:'Retry study submission',exact:true}).scrollIntoViewIfNeeded();
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:testInfo.outputPath('recover-submission-mobile.png')});
  await view.getByRole('button',{name:'Retry study submission',exact:true}).click();
  await expect(view.getByRole('status')).toContainText('RUNNING');
  expect(requests).toHaveLength(2);
  expect(requests[1]).toEqual(requests[0]);
  await expect.poll(()=>page.evaluate(()=>localStorage.getItem('research-study-submission'))).toBeNull();
  expect(await page.evaluate(()=>localStorage.getItem('research-study-job'))).toBe('job-recovered');
});

test('research polling recovers automatically and cancellation remains pending until stopped', async({page}) => {
  await catalog(page);
  await seed(page, {'research-study-job':'job-running','research-study-draft':{datasets:[ids[0]]}});
  let calls=0, status='RUNNING';
  await page.route('**/api/v1/jobs/job-running',route=>++calls===1
    ?route.fulfill({status:503,json:{message:'Temporary disconnection'}})
    :route.fulfill({json:{job_id:'job-running',status,result:{stage:'Training risk model'}}}));
  await page.route('**/api/v1/jobs/job-running/cancel',route=>{status='CANCEL_REQUESTED';return route.fulfill({json:{job_id:'job-running',status}});});
  let view=await open(page);
  // The message is rendered immediately; WebKit can collapse the native disclosure
  // before its transition completes, so visibility is not a reliable state signal.
  await expect(view.getByText(/Could not check study progress/)).toBeAttached();
  await expect(view.getByRole('status')).toContainText('RUNNING',{timeout:15000});
  await expect(view.getByText(/Could not check study progress/)).toHaveCount(0);
  await view.getByRole('button',{name:'Request study cancellation',exact:true}).click();
  await expect(view.getByRole('status')).toContainText('CANCEL_REQUESTED');
  await expect(view.getByText(/active training or solver stage may still be running/)).toBeVisible();
  await page.reload();
  view=await expand(page);
  await expect(view.getByRole('status')).toContainText('CANCEL_REQUESTED');
  await expect(view.getByRole('button',{name:'Run research study',exact:true})).toBeDisabled();
  status='CANCELED';
  await expect(view.getByRole('button',{name:'Retry study',exact:true})).toBeEnabled({timeout:10000});
  await expect(view.getByRole('button',{name:'Run research study',exact:true})).toBeEnabled({timeout:10000});
});

test('research reports fail closed on selection changes and can be reloaded independently', async({page}) => {
  await catalog(page);
  await page.route('**/api/v1/studies',route=>route.fulfill({json:{studies:[{study_id:studyA},{study_id:studyB}],errors:[]}}));
  await page.route('**/api/v1/studies/'+studyA,route=>route.fulfill({json:{uncertainty:[],marker:'Report A'}}));
  let ready=false;
  await page.route('**/api/v1/studies/'+studyB,route=>ready
    ?route.fulfill({json:{uncertainty:[],marker:'Report B'}})
    :route.fulfill({status:503,json:{message:'Report temporarily unavailable'}}));
  const view=await open(page);
  const picker=view.getByRole('combobox',{name:'Saved study',exact:true});
  await picker.click();await page.getByRole('option',{name:'Study 1 · aaaaaa',exact:true}).click();
  await expect(view.getByRole('link',{name:'Study JSON',exact:true})).toHaveAttribute('href',`/api/v1/studies/${studyA}/export?format=json`);
  await picker.click();await page.getByRole('option',{name:'Study 2 · bbbbbb',exact:true}).click();
  await expect(view.getByRole('button',{name:'Reload study report',exact:true})).toBeVisible();
  await expect(view.getByRole('link',{name:'Study JSON',exact:true})).toHaveCount(0);
  ready=true;
  await view.getByRole('button',{name:'Reload study report',exact:true}).click();
  await expect(view.getByRole('link',{name:'Study JSON',exact:true})).toHaveAttribute('href',`/api/v1/studies/${studyB}/export?format=json`);
  await picker.click();await page.getByRole('option',{name:'Select a study',exact:true}).click();
  await expect(view.getByRole('link',{name:'Study JSON',exact:true})).toHaveCount(0);
});

test('research draft migration handles malformed fields and enforces the dataset limit', async({page}) => {
  await catalog(page,6);
  await seed(page, {'research-study-draft':{datasets:'wrong type',budgets:{bad:true},count:25,seeds:42,ablations:'false'}});
  const view=await open(page);
  await expect(view.getByLabel('Study budgets (USD)',{exact:true})).toHaveValue('0,15000,30000');
  await expect(view.getByLabel('Timing draws',{exact:true})).toHaveValue('25');
  await expect(view.getByLabel('Forecast seeds',{exact:true})).toHaveValue('42');
  const selector=view.getByRole('combobox',{name:'Study dataset selector',exact:true});
  for(let i=0;i<5;i++){
    await selector.click();
    await page.getByRole('option',{name:`Research sample ${i} · ${ids[i].slice(-6)}`,exact:true}).click();
  }
  await selector.click();
  await expect(page.getByRole('option',{name:'Research sample 5 · ffffff',exact:true})).toHaveAttribute('aria-disabled','true');
  await page.getByRole('option',{name:'Research sample 0 · aaaaaa',exact:true}).click();
  await selector.click();
  await expect(page.getByRole('option',{name:'Research sample 5 · ffffff',exact:true})).not.toHaveAttribute('aria-disabled','true');
  await page.keyboard.press('Escape');
});
