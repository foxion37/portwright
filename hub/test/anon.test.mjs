import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile, readdir } from 'node:fs/promises';
import { build } from 'esbuild';
import { Miniflare, Headers as MFHeaders } from 'miniflare';
import { putImmutableObject, sha256 } from '../src/r2-objects.ts';
import { anonymousContext, anonymousKey, ipNorm } from '../src/anon.ts';
import { today } from '../src/find.ts';

const root = new URL('./fixtures/release-v3/', import.meta.url);
const LINE = 'fatal: not a git repository (or any of the parent directories): .git';
const SALT = 'k'.repeat(48);
const SECRET = 'ghp_' + 'a'.repeat(36);
const MODERN = '2026-07-28';
const CANDIDATE_KEYS = ['error_line', 'fix', 'grade', 'match', 'note_id', 'revision', 'root_cause', 'score', 'service_version', 'truncated'];

/** The fixture's only Lesson is trial. A stable twin is derived by renaming its paths and re-digesting what changed. */
async function release(stable) {
  const files = new Map();
  const walk = async (dir, prefix = '') => {
    for (const entry of await readdir(new URL(dir, root), { withFileTypes: true })) {
      if (entry.isDirectory()) await walk(`${dir}${entry.name}/`, `${prefix}${entry.name}/`);
      else files.set(prefix + entry.name, Uint8Array.from(await readFile(new URL(dir + entry.name, root))));
    }
  };
  await walk('objects/');
  let inventory = JSON.parse(await readFile(new URL('inventory.json', root), 'utf8'));
  if (stable) {
    const rename = (text) => text.replaceAll('trial/github', 'stable/github').replaceAll('"grade":"trial"', '"grade":"stable"').replaceAll('"grade": "trial"', '"grade": "stable"');
    for (const path of ['note-index.json', 'lesson-index/github.json']) files.set(path, new TextEncoder().encode(rename(new TextDecoder().decode(files.get(path)))));
    for (const path of [...files.keys()].filter(p => p.startsWith('trial/'))) { files.set(path.replace('trial/', 'stable/'), files.get(path)); files.delete(path); }
    inventory = JSON.parse(rename(JSON.stringify(inventory)));
    const index = JSON.parse(new TextDecoder().decode(files.get('note-index.json')));
    for (const file of inventory.files) {
      const bytes = files.get(file.path);
      if (bytes) { file.digest = await sha256(bytes); file.size = bytes.byteLength; }
    }
    if (inventory.note_index) { const bytes = files.get(inventory.note_index.path); inventory.note_index.digest = await sha256(bytes); inventory.note_index.size = bytes.byteLength; }
    for (const note of index.notes) assert.ok(files.has(note.path));
  }
  const text = JSON.stringify(inventory);
  return { inventory, files, text, identity: { commit: inventory.commit, release: inventory.release, inventory_digest: await sha256(text) } };
}

async function worker(t, { stable = false, audience = 'public', anonFind = 'true', salt = SALT } = {}) {
  const bundled = await build({ entryPoints: [new URL('../src/index.ts', import.meta.url).pathname], bundle: true, format: 'esm', platform: 'browser', write: false, loader: { '.json': 'json' } });
  const env = { HUB_DB: { type: 'd1', name: 'HUB_DB' }, SKILLS_BUCKET: { type: 'r2', name: 'SKILLS_BUCKET' },
    HUB_AUDIENCE: { type: 'text', value: audience }, HUB_ORG: { type: 'text', value: 'public' },
    HUB_INTAKE_ENABLED: { type: 'text', value: 'true' }, HUB_MONTHLY_CAP_MICROUSD: { type: 'text', value: '10000000' } };
  if (anonFind !== null) env.HUB_ANON_FIND = { type: 'text', value: anonFind };
  if (salt !== null) env.HUB_ANON_SALT = { type: 'text', value: salt };
  const runtime = new Miniflare({ telemetry: { enabled: false }, workers: [{ config: {
    type: 'worker', name: 'hub-test', compatibilityDate: '2026-09-03',
    manifest: { mainModule: 'hub.mjs', modules: { 'hub.mjs': { type: 'esm', contents: bundled.outputFiles[0].text } } }, env, exports: {},
  } }] });
  t.after(() => runtime.dispose());
  const db = await runtime.getD1Database('HUB_DB');
  for (const migration of (await readdir(new URL('../migrations/', import.meta.url))).sort()) for (const statement of (await readFile(new URL(`../migrations/${migration}`, import.meta.url), 'utf8')).split(';').map(s => s.trim()).filter(Boolean)) await db.prepare(statement).run();
  const raw = await runtime.getR2Bucket('SKILLS_BUCKET');
  const bucket = { get: (...a) => raw.get(...a), put: (k, v, o) => raw.put(k, v, o?.onlyIf instanceof Headers ? { ...o, onlyIf: new MFHeaders(o.onlyIf) } : o) };
  const made = await release(stable);
  for (const [path, bytes] of made.files) await putImmutableObject(bucket, made.inventory.commit, path, bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
  await putImmutableObject(bucket, made.inventory.commit, 'inventory.json', new TextEncoder().encode(made.text).buffer);
  await putImmutableObject(bucket, made.inventory.commit, 'complete.json', new TextEncoder().encode(JSON.stringify(made.identity)).buffer);
  await bucket.put('current.json', JSON.stringify({ ...made.identity, revision: 1, sequence: 1, high_water: { commit: made.identity.commit, sequence: 1 }, previous: null, operation: 'promote', activated_at: '2026-12-02T00:00:00Z' }));
  await bucket.put('recalls/current.json', await readFile(new URL('recalls.json', root), 'utf8'));
  const fetcher = await runtime.getWorker('hub-test');
  // Anonymous request: no Authorization header, edge-provided client address.
  const send = (body, { ip = '203.0.113.7', headers = {}, method = 'POST', path = '/mcp' } = {}) => fetcher.fetch(`https://hub.example${path}`, {
    method, headers: { 'content-type': 'application/json', ...(ip === null ? {} : { 'cf-connecting-ip': ip }), ...headers }, ...(method === 'POST' ? { body: typeof body === 'string' ? body : JSON.stringify(body) } : {}),
  });
  const rpc = (method, params = {}, options) => send({ jsonrpc: '2.0', id: 1, method, params }, options);
  const find = (args = { service_id: 'github', error_text: LINE }, options) => rpc('tools/call', { name: 'find_lesson', arguments: args }, options);
  const usage = async () => (await db.prepare('SELECT * FROM anon_usage ORDER BY day, key_hash').all()).results;
  const anonFinds = async () => (await db.prepare('SELECT anon_finds FROM find_stats WHERE day = ?1').bind(today()).first())?.anon_finds ?? 0;
  const readToken = 'r'.repeat(43);
  await db.prepare('INSERT INTO tokens(hash,org,scope,expires,lineage_id,created) VALUES(?,?,?,?,?,?)').bind((await sha256(readToken)).slice(7), 'public', 'read', 4000000000, 'reader-lineage', 1).run();
  const tokenFind = () => fetcher.fetch('https://hub.example/mcp', { method: 'POST', headers: { authorization: `Bearer ${readToken}`, 'content-type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'find_lesson', arguments: { service_id: 'github', error_text: LINE } } }) });
  const stats = async () => (await db.prepare('SELECT * FROM find_stats WHERE day = ?1').bind(today()).first()) ?? {};
  return { send, rpc, find, tokenFind, stats, db, usage, anonFinds };
}

test('anonymous sessions may initialize, discover, list find_lesson and call it; everything else is 401', async t => {
  const { send, rpc, find } = await worker(t, { stable: true });
  assert.equal((await rpc('initialize', { protocolVersion: '2025-11-25' })).status, 200);
  assert.equal((await send({ jsonrpc: '2.0', method: 'notifications/initialized' })).status, 202);
  const modern = await send({ jsonrpc: '2.0', id: 1, method: 'server/discover', params: { _meta: { 'io.modelcontextprotocol/protocolVersion': MODERN, 'io.modelcontextprotocol/clientCapabilities': {} } } },
    { headers: { accept: 'application/json, text/event-stream', 'mcp-protocol-version': MODERN, 'mcp-method': 'server/discover' } });
  assert.equal(modern.status, 200);
  const listed = await (await rpc('tools/list')).json();
  assert.deepEqual(listed.result.tools.map(tool => tool.name), ['find_lesson']);
  const found = await find();
  assert.equal(found.status, 200);
  for (const [method, params] of [['ping', {}], ['resources/list', {}], ['skills/list', {}], ['resources/read', { uri: 'skill://portwright/x/y' }],
    ['tools/call', { name: 'submit_lesson', arguments: {} }], ['tools/call', { name: 'confirm_lesson', arguments: {} }], ['notifications/cancelled', {}]]) {
    const denied = await rpc(method, params);
    assert.equal(denied.status, 401, method);
    assert.deepEqual(await denied.json(), { code: 'UNAUTHORIZED' });
  }
  assert.equal((await send(null, { method: 'GET', path: '/sync' })).status, 401);
  assert.equal((await send(null, { method: 'GET' })).status, 401);
});

test('any Authorization header, even an empty or blank one, keeps the request out of the anonymous path', async t => {
  const { find, usage } = await worker(t, { stable: true });
  for (const value of ['Bearer ', 'Bearer nope']) assert.equal((await find(undefined, { headers: { authorization: value } })).status, 401, value);
  assert.deepEqual(await usage(), []);
  // The Miniflare transport drops empty header values, so those are checked against the session decision itself.
  const env = { HUB_AUDIENCE: 'public', HUB_ANON_FIND: 'true', HUB_ANON_SALT: SALT };
  const request = (headers) => new Request('https://hub.example/mcp', { method: 'POST', headers });
  assert.ok(await anonymousContext(request({ 'cf-connecting-ip': '203.0.113.7' }), env));
  for (const value of ['', ' ', 'Bearer x']) assert.equal(await anonymousContext(request({ 'cf-connecting-ip': '203.0.113.7', authorization: value }), env), null, JSON.stringify(value));
  assert.equal(await anonymousContext(new Request('https://hub.example/mcp', { method: 'GET', headers: { 'cf-connecting-ip': '203.0.113.7' } }), env), null);
});

test('every anonymous condition is required: public audience, switch, salt of 32+ characters, client address', async t => {
  for (const [label, options, ip] of [
    ['switch absent', { anonFind: null }],
    ['switch false', { anonFind: 'false' }],
    ['salt absent', { salt: null }],
    ['salt too short', { salt: 'k'.repeat(31) }],
    ['company audience', { audience: 'company' }],
    ['no client address', {}, null],
  ]) {
    const { find, usage } = await worker(t, { stable: true, ...options });
    const response = await find(undefined, ip === null ? { ip } : undefined);
    assert.equal(response.status, 401, label);
    assert.deepEqual(await response.json(), { code: 'UNAUTHORIZED' }, label);
    assert.deepEqual(await usage(), [], label);
  }
});

test('a stable Lesson is found with exactly the Candidate fields; a trial Lesson never is', async t => {
  const stable = await worker(t, { stable: true });
  const body = await (await stable.find()).json();
  const candidates = body.result.structuredContent.candidates;
  assert.equal(candidates.length, 1);
  assert.equal(candidates[0].match, 'exact');
  assert.equal(candidates[0].grade, 'stable');
  assert.deepEqual(Object.keys(candidates[0]).sort(), CANDIDATE_KEYS);
  assert.equal(body.result.structuredContent.untrusted, true);
  const trial = await worker(t, { stable: false });
  const none = await (await trial.find()).json();
  assert.deepEqual(none.result.structuredContent.candidates, []);
});

test('include_trial true is 403 and free; a non-boolean is a counted refusal', async t => {
  const { find, usage, anonFinds } = await worker(t, { stable: true });
  const forbidden = await find({ service_id: 'github', error_text: LINE, include_trial: true });
  assert.equal(forbidden.status, 403);
  assert.equal((await forbidden.json()).error.message, 'FORBIDDEN');
  assert.deepEqual(await usage(), []);
  assert.equal(await anonFinds(), 0);
  const invalid = await find({ service_id: 'github', error_text: LINE, include_trial: 'yes' });
  assert.equal(invalid.status, 400);
  assert.equal((await invalid.json()).error.message, 'INVALID_INPUT');
  const rows = await usage();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].refusals, 1);
  assert.equal(rows[0].finds, 0);
});

test('the 61st find from one key is 429 and neither it nor later ones raise the global count', async t => {
  const { find, usage, anonFinds, db } = await worker(t, { stable: true });
  for (let i = 0; i < 60; i++) assert.equal((await find()).status, 200, `find ${i + 1}`);
  assert.equal(await anonFinds(), 60);
  for (let i = 0; i < 3; i++) {
    const limited = await find();
    assert.equal(limited.status, 429);
    assert.equal((await limited.json()).error.message, 'DAILY_LIMIT');
  }
  assert.equal(await anonFinds(), 60);
  assert.equal((await usage())[0].finds, 60);
  // The token tables are untouched by anonymous traffic.
  assert.equal((await db.prepare('SELECT count(*) AS n FROM find_refusals').first()).n, 0);
});

test('70 parallel finds from one key succeed at most 60 times', async t => {
  const { find, usage, anonFinds } = await worker(t, { stable: true });
  const responses = await Promise.all(Array.from({ length: 70 }, () => find()));
  const statuses = responses.map(response => response.status);
  const ok = statuses.filter(status => status === 200).length;
  assert.ok(ok <= 60, `${ok} succeeded`);
  assert.equal(ok, 60);
  assert.ok(statuses.every(status => status === 200 || status === 429));
  assert.equal((await usage())[0].finds, 60);
  assert.equal(await anonFinds(), 60);
});

test('the global daily cap answers 429; its last grant leaves the other key one find short', async t => {
  const { find, usage, anonFinds, db } = await worker(t, { stable: true });
  await db.prepare('INSERT INTO find_stats (day, anon_finds) VALUES (?1, 19999)').bind(today()).run();
  assert.equal((await find(undefined, { ip: '198.51.100.1' })).status, 200);
  assert.equal(await anonFinds(), 20000);
  const capped = await find(undefined, { ip: '198.51.100.2' });
  assert.equal(capped.status, 429);
  assert.equal((await capped.json()).error.message, 'DAILY_LIMIT');
  assert.equal(await anonFinds(), 20000);
  // The fast pre-check refuses a find-shaped body without reading it.
  const early = await find({ service_id: 'github', error_text: SECRET }, { ip: '198.51.100.3' });
  assert.equal(early.status, 429);
  assert.ok(!(await early.text()).includes(SECRET));
  assert.equal((await usage()).length, 1);
  // Race: the per-key statement already ran when the global one refuses, so that key's find stays spent.
  await db.prepare('UPDATE find_stats SET anon_finds = 19999 WHERE day = ?1').bind(today()).run();
  const both = await Promise.all([find(undefined, { ip: '198.51.100.4' }), find(undefined, { ip: '198.51.100.5' })]);
  assert.deepEqual(both.map(response => response.status).sort(), [200, 429]);
  assert.equal(await anonFinds(), 20000);
});

test('input refusals count per key, stop at 20, and the 21st is 429 without screening the body', async t => {
  const { find, usage, db } = await worker(t, { stable: true });
  for (let i = 0; i < 20; i++) {
    const response = await find({ service_id: 'github', error_text: 'e'.repeat(301) });
    assert.equal(response.status, 400);
    const text = await response.text();
    assert.equal(JSON.parse(text).error.message, 'INVALID_INPUT');
  }
  const rows = await usage();
  assert.equal(rows[0].refusals, 20);
  assert.equal(rows[0].finds, 0);
  const limited = await find({ service_id: 'github', error_text: SECRET });
  assert.equal(limited.status, 429);
  const text = await limited.text();
  assert.equal(JSON.parse(text).error.message, 'DAILY_LIMIT');
  assert.ok(!text.includes(SECRET));
  assert.equal((await usage())[0].refusals, 20);
  // Another key is unaffected and a valid find still works for it.
  assert.equal((await find(undefined, { ip: '198.51.100.9' })).status, 200);
  assert.equal((await db.prepare('SELECT count(*) AS n FROM find_refusals').first()).n, 0);
});

test('a secret in the lookup text is a 400 that never echoes it and spends no find', async t => {
  const { find, usage, anonFinds } = await worker(t, { stable: true });
  const response = await find({ service_id: 'github', error_text: `failed with ${SECRET}` });
  assert.equal(response.status, 400);
  const text = await response.text();
  assert.equal(JSON.parse(text).error.message, 'INVALID_INPUT');
  assert.ok(!text.includes(SECRET) && !text.includes('ghp_'));
  const rows = await usage();
  assert.equal(rows[0].finds, 0);
  assert.equal(rows[0].refusals, 1);
  assert.equal(await anonFinds(), 0);
});

test('IPv6 addresses of one /64 share a key; another /64 and IPv4 have their own', async t => {
  const { find, usage } = await worker(t, { stable: true });
  await find(undefined, { ip: '2001:db8:1:2:aaaa:bbbb:cccc:dddd' });
  await find(undefined, { ip: '2001:0db8:0001:0002::1' });
  await find(undefined, { ip: '2001:db8:1:2:ffff:ffff:ffff:ffff' });
  let rows = await usage();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].finds, 3);
  await find(undefined, { ip: '2001:db8:1:3::1' });
  await find(undefined, { ip: '192.0.2.10' });
  rows = await usage();
  assert.equal(rows.length, 3);
  assert.deepEqual(rows.map(row => row.finds).sort(), [1, 1, 3]);
});

test('anon_usage holds hashes and counters only, and no response carries the address', async t => {
  const { find, usage, db } = await worker(t, { stable: true });
  const ip = '203.0.113.77';
  const response = await find(undefined, { ip });
  assert.ok(!(await response.text()).includes(ip));
  await find({ service_id: 'github', error_text: 'e'.repeat(301) }, { ip });
  const rows = await usage();
  assert.ok(rows.length >= 1);
  for (const row of rows) {
    assert.match(row.key_hash, /^[0-9a-f]{64}$/);
    assert.deepEqual(Object.keys(row).sort(), ['day', 'finds', 'key_hash', 'refusals']);
    assert.ok(!JSON.stringify(row).includes(ip));
    assert.equal(row.key_hash, await anonymousKey(SALT, ip, row.day));
  }
  const schema = (await db.prepare("SELECT sql FROM sqlite_schema WHERE name = 'anon_usage'").first()).sql;
  assert.ok(!/\bip\b/i.test(schema));
});

test('a key first used today clears rows older than seven days and keeps the rest', async t => {
  const { find, db } = await worker(t, { stable: true });
  const day = today();
  const hash = (digit) => digit.repeat(64);
  for (const [digit, age] of [['a', 8], ['b', 7], ['c', 30], ['d', 1]]) await db.prepare('INSERT INTO anon_usage (key_hash, day, finds, refusals) VALUES (?1, ?2, 5, 0)').bind(hash(digit), day - age).run();
  assert.equal((await find()).status, 200);
  const kept = (await db.prepare('SELECT key_hash FROM anon_usage ORDER BY day').all()).results.map(row => row.key_hash[0]);
  assert.ok(!kept.includes('a') && !kept.includes('c'));
  assert.ok(kept.includes('b') && kept.includes('d'));
});

test('ipNorm folds IPv6 to its /64, treats IPv4-mapped addresses as IPv4 and rejects garbage', () => {
  assert.equal(ipNorm('203.0.113.7'), '203.0.113.7');
  assert.equal(ipNorm('2001:db8:1:2:aaaa:bbbb:cccc:dddd'), ipNorm('2001:DB8:1:2::9'));
  assert.equal(ipNorm('2001:db8:1:2::'), '2001:0db8:0001:0002::/64');
  assert.equal(ipNorm('::1'), '0000:0000:0000:0000::/64');
  assert.equal(ipNorm('::ffff:203.0.113.7'), '203.0.113.7');
  assert.equal(ipNorm('::ffff:cb00:7107'), '203.0.113.7');
  for (const bad of ['', 'not-an-ip', '1.2.3', '1.2.3.256', '2001:db8::1::2', '1:2:3:4:5:6:7:8:9', 'g::1']) assert.equal(ipNorm(bad), null, bad);
});

test('an anonymous body that fails screening costs a refusal on any method and stays 401, never echoing the value', async t => {
  const { rpc, usage } = await worker(t, { stable: true });
  const response = await rpc('initialize', { protocolVersion: '2025-11-25', clientInfo: { name: SECRET } });
  assert.equal(response.status, 401);
  const text = await response.text();
  assert.deepEqual(JSON.parse(text), { code: 'UNAUTHORIZED' });
  assert.ok(!text.includes(SECRET));
  let rows = await usage();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].refusals, 1);
  assert.equal(rows[0].finds, 0);
  const again = await rpc('tools/list', { cursor: SECRET });
  assert.equal(again.status, 401);
  rows = await usage();
  assert.equal(rows[0].refusals, 2);
});

test('after 20 refusals even tools/list and a clean find from that key are 429, while another key is served', async t => {
  const { rpc, find, usage } = await worker(t, { stable: true });
  for (let i = 0; i < 20; i++) assert.equal((await rpc('initialize', { clientInfo: { name: SECRET } })).status, 401, `refusal ${i + 1}`);
  assert.equal((await usage())[0].refusals, 20);
  for (const response of [await rpc('tools/list'), await rpc('initialize', { protocolVersion: '2025-11-25' }), await find()]) {
    assert.equal(response.status, 429);
    assert.equal((await response.json()).error.message, 'DAILY_LIMIT');
  }
  assert.equal((await usage())[0].refusals, 20);
  assert.equal((await rpc('tools/list', {}, { ip: '198.51.100.20' })).status, 200);
});

test('anonymous finds raise anon_finds but leave the token statistics alone; a token find still counts', async t => {
  const { find, tokenFind, stats, anonFinds } = await worker(t, { stable: true });
  for (let i = 0; i < 3; i++) assert.equal((await find()).status, 200);
  assert.equal(await anonFinds(), 3);
  const afterAnon = await stats();
  for (const column of ['finds', 'exact_hits', 'similar_hits', 'empty_results', 'trial_opt_ins']) assert.equal(afterAnon[column], 0, column);
  assert.equal((await tokenFind()).status, 200);
  const afterToken = await stats();
  assert.equal(afterToken.finds, 1);
  assert.equal(afterToken.exact_hits, 1);
  assert.equal(afterToken.anon_finds, 3);
});
