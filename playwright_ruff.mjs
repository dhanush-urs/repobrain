import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';

const repo = { url: 'https://github.com/astral-sh/ruff', name: 'ruff', num: '08' };
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const outDir = '/Users/dhanushursmk/Desktop/ss/phase_4j_9_final_2026-10-03T04-32-02';
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();

  console.log(`Navigating to http://localhost:3000...`);
  await page.goto('http://localhost:3000', { waitUntil: 'networkidle', timeout: 30000 });
  await page.fill('input[placeholder="https://github.com/owner/repo"]', repo.url);
  await page.click('button:has-text("Add Repository")');
  await page.waitForURL(/\/repos\/.+/, { timeout: 30000 });
  
  let isReady = false;
  let lastProgressText = "";
  let lastProgressTime = Date.now();
  const waitStartTime = Date.now();
  const maxWaitTime = 900000; // 15 minutes absolute max

  while (Date.now() - waitStartTime < maxWaitTime) {
    if (Date.now() - lastProgressTime >= 300000) { // 5 mins since last progress
       break; 
    }
    const pageText = await page.innerText('body');
    
    if (pageText.includes('READY') && !pageText.includes('ANALYZING') && !pageText.includes('CLONING') && !pageText.includes('SCANNING') && !pageText.includes('QUEUED')) {
      isReady = true;
      break;
    }
    
    // We can filter out time components if needed, but let's just do a basic check
    // If it changes, we log it, but we might get spam if there's a timer.
    // If there is a timer, the hard timeout (15 mins) will catch it.
    if (pageText !== lastProgressText) {
      lastProgressText = pageText;
      lastProgressTime = Date.now();
    }
    await sleep(5000);
  }

  if (!isReady) {
    console.log(`Timeout waiting for READY status. No progress for 5 minutes (or hit 15m absolute).`);
    const screenshotPath = path.join(outDir, `${repo.num}_${repo.name}_timeout_diagnostic.png`);
    await page.screenshot({ path: screenshotPath, fullPage: true });
    fs.writeFileSync(path.join(outDir, `${repo.num}_${repo.name}_timeout_text.txt`), lastProgressText);
  } else {
    console.log(`Repository is READY. Waiting for Overview content to load...`);
    await sleep(5000);
    const screenshotPath = path.join(outDir, `${repo.num}_${repo.name}_overview.png`);
    await page.screenshot({ path: screenshotPath, fullPage: true });
    fs.writeFileSync(path.join(outDir, `${repo.num}_${repo.name}_text.txt`), await page.innerText('body'));
  }

  await browser.close();
}

main().catch(console.error);
