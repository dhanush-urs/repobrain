import { chromium } from 'playwright';

const REPOSITORIES = [
  { id: '2155f38e-50b1-46cf-b19b-9d617c98bb14', name: 'click', type: 'CLI' },
  { id: 'e912bd86-b780-4e68-ac72-213aeaeed8e0', name: 'requests', type: 'LIBRARY' },
  { id: 'b345a8db-7fa0-4ac6-b8ce-244f5632a368', name: 'werkzeug', type: 'LIBRARY' },
  { id: '9475c06c-bf50-4cf7-b410-9b57e7d7883a', name: 'flask', type: 'FRAMEWORK' },
  { id: '8d7dfe52-3bb9-4b43-8e27-385aa65aaef5', name: 'httpx', type: 'LIBRARY' },
  { id: '5b92ba60-7b33-44bb-88c1-b223410e76db', name: 'ruff', type: 'TOOL' },
  { id: '37af9426-3a4d-437e-8748-c9e30440aa60', name: 'fastapi', type: 'FRAMEWORK' },
  { id: '0b8ed4e8-17d5-467d-bd5e-5e480828c603', name: 'django', type: 'FRAMEWORK' },
  { id: '906ad9cd-1b1b-4bec-8935-634f1bd9c861', name: 'cpython', type: 'LANGUAGE_RUNTIME' },
  { id: 'c33d0d00-726a-4e39-961f-8580838b7c06', name: 'uvicorn', type: 'SERVER' }
];

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const browser = await chromium.launch({ headless: true });
  let allPassed = true;
  for (let i = 0; i < REPOSITORIES.length; i++) {
    const repo = REPOSITORIES[i];
    console.log(`\nTesting ${repo.name}...`);
    const page = await browser.newPage();
    try {
      await page.goto(`http://localhost:3000/repos/${repo.id}`, { waitUntil: 'networkidle' });
      await sleep(3000); // let UI render
      const text = await page.innerText('body');
      
      // 1. Assert exact expected repository type
      if (!text.includes(repo.type)) {
        throw new Error(`Expected Repo Type ${repo.type} not found!`);
      }
      
      // 2. Specific negative assertions
      if (repo.name === 'httpx' && text.includes('Httpx Platform')) throw new Error('Httpx Platform string found');
      
      if (repo.name === 'ruff' && text.includes('React')) throw new Error('React found in Ruff');
      
      if (repo.name === 'fastapi' && (text.includes('FastAPI.API_Key') || text.includes('FastAPI.BackgroundTasks'))) {
         throw new Error('Internal symbols found in FastAPI');
      }
      
      if (repo.name === 'django' && text.includes('Starlette')) throw new Error('Starlette found in Django');
      
      if (repo.name === 'cpython' && text.includes('Kernel / System')) throw new Error('Kernel / System found in CPython');
      
      console.log(`  PASS: ${repo.name}`);
    } catch (err) {
      console.error(`  FAIL: ${repo.name} - ${err.message}`);
      allPassed = false;
    }
    await page.close();
  }
  await browser.close();
  if (allPassed) {
    console.log('\nSEMANTIC PLAYWRIGHT: 10/10 PASSED');
  } else {
    console.log('\nSEMANTIC PLAYWRIGHT: FAILED');
  }
}

main().catch(console.error);
