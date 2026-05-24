const fs = require('fs');
let code = fs.readFileSync('apps/web/lib/api.ts', 'utf8');

if (!code.includes('deepFreeze')) {
  const freezeCode = `
function deepFreeze<T>(obj: T): T {
  if (obj && typeof obj === 'object') {
    Object.freeze(obj);
    Object.getOwnPropertyNames(obj).forEach(prop => {
      const val = (obj as any)[prop];
      if (val !== null && (typeof val === 'object' || typeof val === 'function') && !Object.isFrozen(val)) {
        deepFreeze(val);
      }
    });
  }
  return obj;
}
`;
  code = code.replace('async function handleResponse', freezeCode + '\nasync function handleResponse');
  
  // Replace the return await withTimeout(...) with return deepFreeze(await withTimeout(...))
  code = code.replace(
    /return await withTimeout\(([\s\S]*?)`JSON parsing timed out for \$\{response\.url\}`\s*\);/,
    `const data = await withTimeout($1\`JSON parsing timed out for \${response.url}\`);\n    return deepFreeze(data);`
  );
  
  fs.writeFileSync('apps/web/lib/api.ts', code);
  console.log("Patched apps/web/lib/api.ts with deepFreeze");
} else {
  console.log("Already patched");
}
