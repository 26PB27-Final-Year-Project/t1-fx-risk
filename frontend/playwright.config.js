import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig } from '@playwright/test';
const localPython=resolve('..','.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
const browsers=['chromium','firefox','webkit'];
const python=process.env.T1FX_PYTHON || (existsSync(localPython)?localPython:'python');
export default defineConfig({
  projects: browsers.map((name,index)=>({name,use:{browserName:name,baseURL:`http://127.0.0.1:${8765+index}`}})),
  testDir: './e2e', timeout: 30000, workers: 1,
  use: { baseURL: 'http://127.0.0.1:8765', headless: true, screenshot: 'only-on-failure' },
  // Each browser mutates a different temporary workspace; fixture state cannot leak between projects.
  webServer: browsers.map((_,index)=>({command:`"${python}" e2e/server.py`,
    env:{T1FX_E2E_PORT:String(8765+index)},url:`http://127.0.0.1:${8765+index}/health/live`,
    reuseExistingServer:false,timeout:30000})),
});
