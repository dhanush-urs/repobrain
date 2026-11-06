import { chromium } from 'playwright';

const REPOSITORIES = [
  { id: '2155f38e-50b1-46cf-b19b-9d617c98bb14', name: 'click', type: 'CLI' },
  { id: 'e912bd86-b780-4e68-ac72-213aeaeed8e0', name: 'requests', type: 'LIBRARY' },
  { id: 'b345a8db-7fa0-4ac6-b8ce-244f5632a368', name: 'werkzeug', type: 'LIBRARY' },
  { id: '8d7dfe52-3bb9-4b43-8e27-385aa65aaef5', name: 'httpx', type: 'LIBRARY' },
  { id: '5b92ba60-7b33-44bb-88c1-b223410e76db', name: 'ruff', type: 'TOOL' },
  { id: '906ad9cd-1b1b-4bec-8935-634f1bd9c861', name: 'cpython', type: 'LANGUAGE_RUNTIME' },
  { id: 'c33d0d00-726a-4e39-961f-8580838b7c06', name: 'uvicorn', type: 'SERVER' }
];

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function main() {
  const browser = await chromium.launch({ headless: true });
  for (let i = 0; i < REPOSITORIES.length; i++) {
    const repo = REPOSITORIES[i];
    const page = await browser.newPage();
    try {
      await page.goto(`http://localhost:8000/api/v1/repos/${repo.id}/overview-insights`, { waitUntil: 'networkidle' });
      const text = await page.innerText('body');
      const data = JSON.parse(text);
      console.log(`${repo.name} -> RepoType: ${data.repoType}`);
    } catch (err) {
      console.error(`${repo.name} -> Error: ${err.message}`);
    }
    await page.close();
  }
  await browser.close();
}

main().catch(console.error);
