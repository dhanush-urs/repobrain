import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';
import { homedir } from 'os';

const REPOSITORIES = [
  { id: '2155f38e-50b1-46cf-b19b-9d617c98bb14', name: 'click', num: '01' },
  { id: 'e912bd86-b780-4e68-ac72-213aeaeed8e0', name: 'requests', num: '02' },
  { id: 'b345a8db-7fa0-4ac6-b8ce-244f5632a368', name: 'werkzeug', num: '03' },
  { id: '9475c06c-bf50-4cf7-b410-9b57e7d7883a', name: 'flask', num: '04' },
  { id: '8d7dfe52-3bb9-4b43-8e27-385aa65aaef5', name: 'httpx', num: '05' },
  { id: '5b92ba60-7b33-44bb-88c1-b223410e76db', name: 'ruff', num: '06' },
  { id: '37af9426-3a4d-437e-8748-c9e30440aa60', name: 'fastapi', num: '07' },
  { id: '0b8ed4e8-17d5-467d-bd5e-5e480828c603', name: 'django', num: '08' },
  { id: '906ad9cd-1b1b-4bec-8935-634f1bd9c861', name: 'cpython', num: '09' },
  { id: 'c33d0d00-726a-4e39-961f-8580838b7c06', name: 'uvicorn', num: '10' }
];

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5);
  const outDir = path.join(homedir(), 'Desktop', 'ss', `phase_4j_10c_${timestamp}`);
  fs.mkdirSync(outDir, { recursive: true });

  const results = { total: REPOSITORIES.length, passed: 0, failed: 0, repos: [] };
  
  console.log(`OUT_DIR=${outDir}`);
  const browser = await chromium.launch({ headless: true });

  for (let i = 0; i < REPOSITORIES.length; i++) {
    const repo = REPOSITORIES[i];
    console.log(`\nTesting ${repo.name}...`);
    const page = await browser.newPage();
    let success = false;
    let errorMsg = '';
    
    try {
      await page.goto(`http://localhost:3000/repos/${repo.id}`, { waitUntil: 'networkidle', timeout: 30000 });
      
      let isReady = false;
      const waitStartTime = Date.now();
      while (Date.now() - waitStartTime < 120000) { // wait up to 2 min
        const pageText = await page.innerText('body');
        if (pageText.includes('READY') && !pageText.includes('ANALYZING') && !pageText.includes('CLONING') && !pageText.includes('SCANNING') && !pageText.includes('QUEUED')) {
          isReady = true;
          break;
        }
        await sleep(2000);
      }
      
      if (!isReady) throw new Error("Timeout waiting for READY");
      
      await sleep(2000);
      const pageText = await page.innerText('body');
      
      if (pageText.includes('fastapi.routing') && repo.name === 'fastapi') throw new Error("Leakage: fastapi.routing found");
      
      // We expect UNKNOWN for some things, but NO leaks.
      const screenshotPath = path.join(outDir, `${repo.num}_${repo.name}_overview.png`);
      await page.screenshot({ path: screenshotPath, fullPage: true });
      success = true;
    } catch (err) {
      errorMsg = err.message;
      console.error(err);
      const screenshotPath = path.join(outDir, `${repo.num}_${repo.name}_error.png`);
      await page.screenshot({ path: screenshotPath, fullPage: true }).catch(() => {});
    }
    
    await page.close();
    
    results.repos.push({ name: repo.name, success, error: errorMsg });
    if (success) results.passed++;
    else results.failed++;
  }
  
  await browser.close();
  
  fs.writeFileSync(path.join(outDir, 'results.json'), JSON.stringify(results, null, 2));
  
  let md = `# Validation Report\n\nTotal: ${results.total}, Passed: ${results.passed}, Failed: ${results.failed}\n\n`;
  for (const r of results.repos) {
    md += `## ${r.name}\n- Status: ${r.success ? 'PASS' : 'FAIL'}\n- Error: ${r.error}\n\n`;
  }
  fs.writeFileSync(path.join(outDir, 'VALIDATION_REPORT.md'), md);
  
  console.log(`DONE. Report saved to ${outDir}`);
}

main().catch(console.error);
