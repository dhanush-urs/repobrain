import fs from 'fs';
import path from 'path';

const outDir = '/Users/dhanushursmk/Desktop/ss/phase_4j_9_final_2026-10-03T04-32-02';
const files = fs.readdirSync(outDir).filter(f => f.endsWith('_text.txt') && !f.includes('timeout'));

const repos = [];

for (const file of files) {
  const text = fs.readFileSync(path.join(outDir, file), 'utf8');
  const lines = text.split('\n').map(l => l.trim()).filter(Boolean);
  
  const repo = {
    name: file.replace('_text.txt', ''),
    type: 'UNKNOWN',
    architecture: 'UNKNOWN',
    framework: 'UNKNOWN',
    stack: []
  };
  
  let captureStack = false;
  
  for (let i = 0; i < lines.length; i++) {
    if (lines[i] === 'FRAMEWORK' && i + 1 < lines.length) repo.framework = lines[i+1];
    if (lines[i] === 'REPOSITORY TYPE' && i + 1 < lines.length) repo.type = lines[i+1];
    if (lines[i] === 'ARCHITECTURE' && i + 1 < lines.length && repo.architecture === 'UNKNOWN') repo.architecture = lines[i+1];
    
    if (lines[i] === 'SMART STACK DETECTION') {
      captureStack = true;
      continue;
    }
    if (captureStack && lines[i] === 'CONTRIBUTION HISTORY') {
      captureStack = false;
    }
    
    if (captureStack) {
      if (['CONFIRMED', 'INFERRED', 'LOW SIGNAL'].includes(lines[i])) {
        repo.stack.push(`${lines[i-1]} (${lines[i]})`);
      }
    }
  }
  
  repos.push(repo);
}

console.log(JSON.stringify(repos, null, 2));
