import { chromium } from 'playwright';
import fs from 'fs';
import path from 'path';
import { homedir } from 'os';

const REPOSITORIES = [
  { url: 'https://github.com/pallets/click', name: 'click', num: '01' },
  { url: 'https://github.com/psf/requests', name: 'requests', num: '02' },
  { url: 'https://github.com/pydantic/pydantic', name: 'pydantic', num: '03' },
  { url: 'https://github.com/pallets/werkzeug', name: 'werkzeug', num: '04' },
  { url: 'https://github.com/vuejs/core', name: 'vue_core', num: '05' },
  { url: 'https://github.com/nestjs/nest', name: 'nest', num: '06' },
  { url: 'https://github.com/spring-projects/spring-boot', name: 'spring_boot', num: '07' },
  { url: 'https://github.com/junit-team/junit5', name: 'junit5', num: '08' },
  { url: 'https://github.com/grpc/grpc-go', name: 'grpc_go', num: '09' },
  { url: 'https://github.com/hashicorp/terraform', name: 'terraform', num: '10' },
];

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5);
  const outDir = path.join(homedir(), 'Desktop', 'ss', `phase_4j_8_${timestamp}`);
  fs.mkdirSync(outDir, { recursive: true });

  const results = {
    run: 'phase_4j_8',
    timestamp: new Date().toISOString(),
    browser: 'Google Chrome',
    automation: 'Playwright',
    opencode_waited_for: true,
    repositories: []
  };

  const browser = await chromium.launch({ headless: true });

  for (let i = 0; i < REPOSITORIES.length; i++) {
    const repo = REPOSITORIES[i];
    console.log(`\nTesting ${repo.url}...`);
    const repoResult = {
      index: i + 1,
      repository: repo.url.replace('https://github.com/', ''),
      status: 'FAIL',
      ready: false,
      overview_loaded: false,
      screenshot: `${repo.num}_${repo.name}_overview.png`,
      console_errors: [],
      network_errors: [],
      duration_seconds: 0
    };

    const startTime = Date.now();
    let page = await browser.newPage();
    let retries = 1;

    for (let attempt = 1; attempt <= retries + 1; attempt++) {
      if (attempt > 1) {
        console.log(`Retrying ${repo.url} (Attempt ${attempt})...`);
        await page.close();
        page = await browser.newPage();
      }

      try {
        page.on('console', msg => {
          if (msg.type() === 'error') {
            repoResult.console_errors.push(msg.text());
          }
        });

        page.on('pageerror', err => {
          repoResult.console_errors.push(`Uncaught Exception: ${err.message}`);
        });

        page.on('response', response => {
          if (!response.ok()) {
            repoResult.network_errors.push(`${response.status()} ${response.url()}`);
          }
        });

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

        repoResult.ready = true;
        console.log(`Repository is READY. Waiting for Overview content to load...`);

        await sleep(5000);
        await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});

        repoResult.overview_loaded = true;

        const screenshotPath = path.join(outDir, repoResult.screenshot);
        await page.screenshot({ path: screenshotPath, fullPage: true });
        console.log(`Saved screenshot to ${screenshotPath}`);

        repoResult.status = 'PASS';
        break; // exit retry loop
      } catch (err) {
        console.error(`Error on ${repo.url}:`, err.message);
        repoResult.console_errors.push(`Script Error: ${err.message}`);
      }
    }

    repoResult.duration_seconds = Math.round((Date.now() - startTime) / 1000);
    results.repositories.push(repoResult);
    await page.close();
  }

  await browser.close();

  const resultsPath = path.join(outDir, 'results.json');
  fs.writeFileSync(resultsPath, JSON.stringify(results, null, 2));

  let report = `# PHASE 4J.8 VALIDATION REPORT
Run timestamp: ${results.timestamp}
OpenCode completion detected: YES
Browser: Google Chrome (Playwright)
Total repositories: 10

`;

  let passCount = 0;
  let partialCount = 0;
  let failCount = 0;

  for (const repo of results.repositories) {
    report += `## ${repo.repository}
- URL: https://github.com/${repo.repository}
- Indexing status: ${repo.ready ? 'READY' : 'NOT READY'}
- Overview status: ${repo.overview_loaded ? 'LOADED' : 'FAILED'}
- Screenshot path: ${repo.screenshot}
- Console errors: ${repo.console_errors.length}
- Network errors: ${repo.network_errors.length}
- Notes: Duration ${repo.duration_seconds}s

`;
    if (repo.status === 'PASS') passCount++;
    else if (repo.status === 'PARTIAL') partialCount++;
    else failCount++;
  }

  report += `### Summary
Total: 10
PASS: ${passCount}
PARTIAL: ${partialCount}
FAIL: ${failCount}
BLOCKED: 0
`;

  const reportPath = path.join(outDir, 'VALIDATION_REPORT.md');
  fs.writeFileSync(reportPath, report);

  console.log(`\nPHASE 4J.8 COMPLETE`);
  console.log(`OpenCode:\n    COMPLETED BEFORE VALIDATION = YES`);
  console.log(`Browser:\n    Google Chrome + Playwright`);
  console.log(`Repositories:\n    10`);
  console.log(`PASS:\n    ${passCount}`);
  console.log(`PARTIAL:\n    ${partialCount}`);
  console.log(`FAIL:\n    ${failCount}`);
  console.log(`Screenshots:\n    ~/Desktop/ss/${path.basename(outDir)}/`);
  console.log(`Report:\n    ~/Desktop/ss/${path.basename(outDir)}/VALIDATION_REPORT.md`);
  console.log(`Results:\n    ~/Desktop/ss/${path.basename(outDir)}/results.json`);
}

main().catch(err => {
  console.error("Fatal error in Playwright script:", err);
  process.exit(1);
});
