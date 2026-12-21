import { defineConfig } from '@playwright/test';
const browsers=['chromium','firefox','webkit'];
// `uv run` remains valid even if a local virtual environment was created with a
// Python installation that was later removed or moved.
const python=process.env.T1FX_PYTHON ? `"${process.env.T1FX_PYTHON}"` : 'uv run --no-sync python';
export default defineConfig({
  projects: browsers.map((name,index)=>({name,use:{browserName:name,baseURL:`http://127.0.0.1:${8765+index}`}})),
  testDir: './e2e', timeout: 60000, workers: 1,
  use: { baseURL: 'http://127.0.0.1:8765', headless: true, screenshot: 'only-on-failure' },
  // Each browser mutates a different temporary workspace; fixture state cannot leak between projects.
  webServer: browsers.map((_,index)=>({command:`${python} e2e/server.py`,
    env:{T1FX_E2E_PORT:String(8765+index)},url:`http://127.0.0.1:${8765+index}/health/live`,
    reuseExistingServer:false,timeout:60000})),
});
