import { readFile } from 'node:fs/promises';

const bundle = JSON.parse(await readFile(new URL('../soha-app-bundle.json', import.meta.url), 'utf8'));
const requiredTargets = ['macos', 'windows', 'linux'];
const missing = requiredTargets.filter((target) => !bundle.targets.includes(target));

if (missing.length > 0) throw new Error(`missing desktop targets: ${missing.join(', ')}`);
if (bundle.bundleMode !== 'packaged') throw new Error('expected a packaged desktop bundle');

if (process.argv.includes('--check')) {
  console.log(`Packaged desktop bundle ${bundle.pluginId}@${bundle.version} targets ${bundle.targets.join(', ')}.`);
} else {
  console.log(JSON.stringify({
    pluginId: bundle.pluginId,
    version: bundle.version,
    bundleMode: bundle.bundleMode,
    targets: bundle.targets,
    runtime: { platform: process.platform, arch: process.arch, node: process.versions.node },
  }, null, 2));
}
