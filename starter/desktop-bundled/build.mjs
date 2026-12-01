import { mkdir, writeFile } from 'node:fs/promises';

const output = new URL('./dist/', import.meta.url);
await mkdir(output, { recursive: true });
await writeFile(new URL('BYOB.md', output), [
  '# Bring your own native builder',
  '',
  'Replace this placeholder with the signed enterprise `soha-app` bundle build.',
  'Produce one artifact for each declared platform and keep release signing in CI.',
  '',
].join('\n'));
console.log('Created dist/BYOB.md. Configure the signed soha-app builder before publishing.');
