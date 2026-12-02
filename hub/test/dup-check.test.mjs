import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile, readdir } from 'node:fs/promises';
import { build } from 'esbuild';
import { Miniflare, Headers as MFHeaders } from 'miniflare';
import { putImmutableObject, sha256 } from '../src/r2-objects.ts';

const root = new URL('./fixtures/release-v3/', import.meta.url);
const inventoryText = await readFile(new URL('inventory.json', root), 'utf8');
const inventory = JSON.parse(inventoryText);
const recall = JSON.parse(await readFile(new URL('recalls.json', root), 'utf8'));
const identity = { commit: inventory.commit, release: inventory.release, inventory_digest: await sha256(inventoryText) };
const LINE = 'fatal: not a git repository (or any of the parent directories): .git';
const NOTE_ID = 'failure/2026-12-02-github-33333333-3333-4333-8333-333333333333';
const readToken = 'r'.repeat(43);
const submitToken = 's'.repeat(43);

async function worker(t) {
  const bundled = await build({ entryPoints: [new URL('../src/index.ts', import.meta.url).pathname], bundle: true, format: 'esm', platform: 'browser', write: false, loader: { '.json': 'json' } });
  const runtime = new Miniflare({ telemetry: { enabled: false }, workers: [{ config: {
    type: 'worker', name: 'hub-test', compatibilityDate: '2026-09-03',
    manifest: { mainModule: 'hub.mjs', modules: { 'hub.mjs': { type: 'esm', contents: bundled.outputFiles[0].text } } },
    env: { HUB_DB: { type: 'd1', name: 'HUB_DB' }, SKILLS_BUCKET: { type: 'r2', name: 'SKILLS_BUCKET' },
      HUB_AUDIENCE: { type: 'text', value: 'public' }, HUB_ORG: { type: 'text', value: 'public' },
      HUB_INTAKE_ENABLED: { type: 'text', value: 'true' }, HUB_MONTHLY_CAP_MICROUSD: { type: 'text', value: '10000000' } }, exports: {},
  } }] });
  t.after(() => runtime.dispose());
  const db = await runtime.getD1Database('HUB_DB');
  for (const migration of (await readdir(new URL('../migrations/', import.meta.url))).sort()) for (const statement of (await readFile(new URL(`../migrations/${migration}`, import.meta.url), 'utf8')).split(';').map(s => s.trim()).filter(Boolean)) await db.prepare(statement).run();
  for (const [token, scope] of [[readToken, 'read'], [submitToken, 'submit']]) {
    await db.prepare('INSERT INTO tokens(hash,org,scope,expires,lineage_id,created) VALUES(?,?,?,?,?,?)').bind((await sha256(token)).slice(7), 'public', scope, 4000000000, `${scope}-lineage`, 1).run();
  }
  const raw = await runtime.getR2Bucket('SKILLS_BUCKET');
  const bucket = { get: (...a) => raw.get(...a), put: (k, v, o) => raw.put(k, v, o?.onlyIf instanceof Headers ? { ...o, onlyIf: new MFHeaders(o.onlyIf) } : o) };
  const walk = async (dir, prefix = '') => { for (const e of await readdir(new URL(dir, root), { withFileTypes: true })) { if (e.isDirectory()) await walk(`${dir}${e.name}/`, `${prefix}${e.name}/`); else await putImmutableObject(bucket, inventory.commit, prefix + e.name, Uint8Array.from(await readFile(new URL(dir + e.name, root))).buffer); } };
  await walk('objects/');
  await putImmutableObject(bucket, inventory.commit, 'inventory.json', new TextEncoder().encode(inventoryText).buffer);
  await putImmutableObject(bucket, inventory.commit, 'complete.json', new TextEncoder().encode(JSON.stringify(identity)).buffer);
  await bucket.put('current.json', JSON.stringify({ ...identity, revision: 1, sequence: 1, high_water: { commit: identity.commit, sequence: 1 }, previous: null, operation: 'promote', activated_at: '2026-12-02T00:00:00Z' }));
  await bucket.put('recalls/current.json', JSON.stringify(recall));
  const fetcher = await runtime.getWorker('hub-test');
  const call = async (token, name, args) => {
    const response = await fetcher.fetch('https://hub.example/mcp', { method: 'POST', headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } }) });
    return { status: response.status, body: await response.json() };
  };
  return { call, db, raw };
}

const submission = (extra = {}) => ({
  request_id: crypto.randomUUID(), service_id: 'github', kind: 'lesson',
  body: `---\nservice: github\nservice_version: "1"\nerror_line: "${LINE}"\n---\n## Root cause\nx\n`,
  doc_url: 'https://docs.example.com/x', success_evidence: { action: 'ran it', outcome: 'worked' }, ...extra,
});

test('through the Worker, find_lesson and the submit duplicate check agree on a live trial Lesson', async t => {
  const { call, db } = await worker(t);
  const found = await call(readToken, 'find_lesson', { service_id: 'github', error_text: LINE, service_version: '1', include_trial: true });
  const candidates = found.body.result.structuredContent.candidates;
  assert.equal(candidates[0].match, 'exact');
  assert.equal(candidates[0].note_id, NOTE_ID);
  const refused = await call(submitToken, 'submit_lesson', submission({ error_line: LINE }));
  assert.equal(refused.status, 409, JSON.stringify(refused.body));
  assert.equal(refused.body.error.message, 'DUPLICATE_CANDIDATE');
  assert.deepEqual(refused.body.error.data.note_ids, [NOTE_ID]);
  const stored = await call(submitToken, 'submit_lesson', submission());
  assert.equal(stored.status, 409, 'error_line read from the body frontmatter');
  assert.equal((await db.prepare('SELECT count(*) AS n FROM intake').first()).n, 0);
  assert.equal((await db.prepare('SELECT count(*) AS n FROM find_stats WHERE lookup_failures > 0').first()).n, 0);
});

test('a failed duplicate lookup never blocks the submission but is counted as a number', async t => {
  const { call, db, raw } = await worker(t);
  await raw.delete('current.json');
  const accepted = await call(submitToken, 'submit_lesson', submission({ error_line: LINE }));
  assert.equal(accepted.status, 200, JSON.stringify(accepted.body));
  assert.equal(accepted.body.result.structuredContent.state, 'pending');
  const stats = await db.prepare('SELECT * FROM find_stats').all();
  assert.equal(stats.results.reduce((sum, row) => sum + row.lookup_failures, 0), 1);
  for (const row of stats.results) for (const value of Object.values(row)) assert.equal(typeof value, 'number');
});
