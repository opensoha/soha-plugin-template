import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import Ajv2020 from 'ajv/dist/2020.js';
import addFormats from 'ajv-formats';

const schema = async (name) => JSON.parse(await readFile(
  new URL(`./schemas/${name}.schema.json`, import.meta.url),
));
const validator = new Ajv2020({ allErrors: true, strict: false });
addFormats(validator);
validator.addSchema(await schema('companion-pack'));
const validate = validator.compile(await schema('plugin-manifest'));
const bytes = await readFile(new URL('./plugin.manifest.json', import.meta.url));
const manifest = JSON.parse(bytes);
assert.ok(validate(manifest), validator.errorsText(validate.errors));
assert.equal(manifest.runtime?.mode, 'manifest-only');
assert.ok(!Object.hasOwn(manifest, 'companionPack'), 'Repository plugins must be declarative');
console.log(`${manifest.id}@${manifest.version} sha256:${createHash('sha256').update(bytes).digest('hex')}`);

const variants = ['manifest-only', 'backend-only', 'web-only', 'fullstack', 'app-dynamic', 'app-bundled'];
const slots = [
  'storage.driver',
  'ai.auth-provider',
  'observe.signal-provider',
  'identity.credential-broker',
  'network.proxy-engine',
];
const slotProtocols = [
  'object-storage/v1',
  'ai.auth-provider/v1',
  'observe.signal-provider/v1',
  'identity.credential-broker/v1',
  'network.proxy-engine/v1',
];
const pluginPath = fileURLToPath(new URL('./plugin.py', import.meta.url));
const temporary = await mkdtemp(join(tmpdir(), 'soha-plugin-template-'));

async function initManifest(directory, variant, slot) {
  const args = [
    pluginPath, 'init', directory, '--variant', variant,
    '--id', 'example.validate', '--name', 'Validate', '--publisher', 'Example',
  ];
  if (slot) args.push('--slot', slot);
  execFileSync(process.env.PYTHON ?? 'python3', args, { stdio: 'pipe' });
  return JSON.parse(await readFile(join(directory, 'plugin.manifest.json')));
}

function assertCanonical(candidate, label) {
  assert.ok(validate(candidate), `${label}: ${validator.errorsText(validate.errors)}`);
}

try {
  for (const variant of variants) {
    const directory = join(temporary, variant);
    assertCanonical(await initManifest(directory, variant), variant);
  }
  for (const [index, slot] of slots.entries()) {
    const directory = join(temporary, `slot-${index}`);
    const candidate = await initManifest(directory, 'backend-only', slot);
    assert.deepEqual(candidate.capabilities?.slots, [slot], `${slot}: slot declaration`);
    assertCanonical(candidate, slot);
    candidate.runtime = { mode: 'executable-package-v1' };
    candidate.components = { backend: {
      driverId: candidate.id,
      protocol: slotProtocols[index],
      platforms: { 'linux/amd64': { name: 'backend-linux-amd64', byteLength: 1, sha256: '0'.repeat(64) } },
    } };
    assertCanonical(candidate, `${slot} executable`);
  }
  console.log(`validated ${variants.length} variants and ${slots.length} capability slots`);
} finally {
  await rm(temporary, { recursive: true, force: true });
}
