import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';
import { homedir } from 'os';

const REPOSITORIES = [
  { url: 'https://github.com/pallets/click', name: 'click', num: '01' },
  { url: 'https://github.com/psf/requests', name: 'requests', num: '02' },
  { url: 'https://github.com/pydantic/pydantic', name: 'pydantic', num: '03' },
  { url: 'https://github.com/pallets/werkzeug', name: 'werkzeug', num: '04' },
  { url: 'https://github.com/pallets/flask', name: 'flask', num: '05' },
  { url: 'https://github.com/encode/httpx', name: 'httpx', num: '06' },
  { url: 'https://github.com/pallets/itsdangerous', name: 'itsdangerous', num: '07' },
  { url: 'https://github.com/astral-sh/ruff', name: 'ruff', num: '08' },
  { url: 'https://github.com/psf/black', name: 'black', num: '09' },
  { url: 'https://github.com/encode/starlette', name: 'starlette', num: '10' },
];

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5);
  const outDir = path.join(homedir(), 'Desktop', 'ss', `phase_4j_9_final_${timestamp}`);
  fs.mkdirSync(outDir, { recursive: true });

  console.log(`OUT_DIR=${outDir}`);

  // Run headful to leave browser open at the end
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

        console.log(`Entering repository URL...`);
        await page.fill('input[placeholder="https://github.com/owner/repo"]', repo.url);
        await page.click('button:has-text("Add Repository")');
        
        console.log(`Waiting for navigation...`);
        await page.waitForURL(/\/repos\/.+/, { timeout: 30000 });
        
        console.log(`Navigated to ${page.url()}. Waiting for READY status...`);
        
        let isReady = false;
        const maxWaitTime = 300000;
        const checkInterval = 5000;
        const waitStartTime = Date.now();

        while (Date.now() - waitStartTime < maxWaitTime) {
          const pageText = await page.innerText('body');
          if (pageText.includes('READY') && !pageText.includes('ANALYZING') && !pageText.includes('CLONING') && !pageText.includes('SCANNING') && !pageText.includes('QUEUED')) {
            isReady = true;
            break;
          }
          await sleep(checkInterval);
        }

        if (!isReady) {
          throw new Error('Timeout waiting for READY status');
        }

        console.log(`Repository is READY. Waiting for Overview content to load...`);

        await sleep(5000);
        await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});

        const screenshotPath = path.join(outDir, `${repo.num}_${repo.name}_overview.png`);
        await page.screenshot({ path: screenshotPath, fullPage: true });
        console.log(`Saved screenshot to ${screenshotPath}`);

        const textContent = await page.innerText('body');
        const textPath = path.join(outDir, `${repo.num}_${repo.name}_text.txt`);
        fs.writeFileSync(textPath, textContent);
        
        success = true;
        break; 
      } catch (err) {
        console.error(`Error on ${repo.url}:`, err.message);
      }
    }
    
    // Close page if not the last repository
    if (i < REPOSITORIES.length - 1 || !success) {
      await page.close();
    }
  }

  console.log(`\nDONE_ALL`);
}

main().catch(err => {
  console.error("Fatal error:", err);
  process.exit(1);
});
