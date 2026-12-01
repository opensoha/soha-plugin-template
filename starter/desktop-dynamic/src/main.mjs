import { readFile } from 'node:fs/promises';

const bundle = JSON.parse(await readFile(new URL('../soha-bundle.json', import.meta.url), 'utf8'));

if (process.argv.includes('--check')) {
  if (bundle.bundleMode !== 'dynamic') throw new Error('expected a dynamic desktop bundle');
  if (!Array.isArray(bundle.targets) || bundle.targets.length === 0) throw new Error('targets are required');
  console.log(`Dynamic desktop bundle ${bundle.pluginId}@${bundle.version} is ready for hot mounting.`);
} else {
  console.log(JSON.stringify({
    pluginId: bundle.pluginId,
    version: bundle.version,
    bundleMode: bundle.bundleMode,
    webEntry: bundle.webEntry,
    targets: bundle.targets,
  }));
}
