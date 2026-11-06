import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';
import { homedir } from 'os';

const REPOSITORIES = [
  { url: 'https://github.com/pallets/jinja', name: 'jinja', num: '01' },
  { url: 'https://github.com/pallets/markupsafe', name: 'markupsafe', num: '02' },
  { url: 'https://github.com/python/cpython', name: 'cpython', num: '03' },
  { url: 'https://github.com/django/django', name: 'django', num: '04' },
  { url: 'https://github.com/encode/uvicorn', name: 'uvicorn', num: '05' },
  { url: 'https://github.com/tiangolo/fastapi', name: 'fastapi', num: '06' },
  { url: 'https://github.com/python/typing_extensions', name: 'typing_extensions', num: '07' },
  { url: 'https://github.com/pytest-dev/pytest', name: 'pytest', num: '08' },
  { url: 'https://github.com/python-poetry/poetry', name: 'poetry', num: '09' },
  { url: 'https://github.com/celery/celery', name: 'celery', num: '10' }
];

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5);
  const outDir = path.join(homedir(), 'Desktop', 'ss', `phase_4j_9_new10_${timestamp}`);
  fs.mkdirSync(outDir, { recursive: true });

  console.log(`OUT_DIR=${outDir}`);
  const browser = await chromium.launch({ headless: false });

  for (let i = 0; i < REPOSITORIES.length; i++) {
    const repo = REPOSITORIES[i];
    console.log(`\nTesting ${repo.url}...`);
    let page = await browser.newPage();
    let success = false;

    for (let attempt = 1; attempt <= 2; attempt++) {
      if (attempt > 1) {
        console.log(`Retrying ${repo.url} (Attempt ${attempt})...`);
        await page.close();
        page = await browser.newPage();
      }

      try {
        console.log(`Navigating to http://localhost:3000...`);
        await page.goto('http://localhost:3000', { waitUntil: 'networkidle', timeout: 30000 });
        await page.fill('input[placeholder="https://github.com/owner/repo"]', repo.url);
        await page.click('button:has-text("Add Repository")');
        await page.waitForURL(/\/repos\/.+/, { timeout: 30000 });
        
        let isReady = false;
        let lastProgressText = "";
        let lastProgressTime = Date.now();
        const waitStartTime = Date.now();
        const maxWaitTime = 900000; // 15 mins total
        
        while (Date.now() - waitStartTime < maxWaitTime) {
          if (Date.now() - lastProgressTime >= 300000) { // 5 mins no progress
            break;
          }
          const pageText = await page.innerText('body');
          if (pageText.includes('READY') && !pageText.includes('ANALYZING') && !pageText.includes('CLONING') && !pageText.includes('SCANNING') && !pageText.includes('QUEUED')) {
            isReady = true;
            break;
          }
          if (pageText !== lastProgressText) {
            lastProgressText = pageText;
            lastProgressTime = Date.now();
          }
          await sleep(5000);
        }

        if (!isReady) {
          console.log(`Timeout waiting for READY status. Saving diagnostic screenshot...`);
          const screenshotPath = path.join(outDir, `${repo.num}_${repo.name}_timeout_diagnostic.png`);
          await page.screenshot({ path: screenshotPath, fullPage: true });
          fs.writeFileSync(path.join(outDir, `${repo.num}_${repo.name}_timeout_text.txt`), lastProgressText);
        } else {
          console.log(`Repository is READY. Waiting for Overview content to load...`);
          await sleep(5000);
          await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});
          const screenshotPath = path.join(outDir, `${repo.num}_${repo.name}_overview.png`);
          await page.screenshot({ path: screenshotPath, fullPage: true });
          fs.writeFileSync(path.join(outDir, `${repo.num}_${repo.name}_text.txt`), await page.innerText('body'));
          console.log(`Saved screenshot to ${screenshotPath}`);
        }
        
        success = true;
        break; 
      } catch (err) {
        console.error(`Error on ${repo.url}:`, err.message);
      }
    }
    if (i < REPOSITORIES.length - 1 || !success) {
      await page.close();
    }
  }
  
  console.log(`DONE_ALL`);
}

main().catch(console.error);
