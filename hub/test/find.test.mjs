import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { Miniflare } from 'miniflare';
import { createToken, hashToken } from '../src/auth.ts';
import { DuplicateCandidateError, submitLesson } from '../src/intake.ts';
import { directFetch, InputError, safeJson } from '../src/direct.ts';
import { today } from '../src/find.ts';
import { signature } from '../src/lesson-find.ts';

const MIGRATION = (await Promise.all(['0001_intake.sql', '0002_list_indexes.sql', '0003_find_lesson.sql']
  .map(name => readFile(new URL(`../migrations/${name}`, import.meta.url), 'utf8')))).join(';\n');
const NOW = Math.floor(Date.now() / 1000);
const SECRET = 'ghp_' + 'a'.repeat(36);

async function setup(t) {
  const runtime = new Miniflare({
    telemetry: { enabled: false },
    workers: [{ config: {
      type: 'worker', name: 'hub', compatibilityDate: '2026-09-03',
      manifest: { mainModule: 'fixture.mjs', modules: { 'fixture.mjs': { type: 'esm', contents: 'export default {async fetch(){return new Response("ok")}}' } } },
      env: { HUB_DB: { type: 'd1', name: 'HUB_DB' } }, exports: {},
    } }],
  });
  t.after(() => runtime.dispose());
  const db = await runtime.getD1Database('HUB_DB');
  await db.batch(MIGRATION.split(';').map(statement => statement.trim()).filter(Boolean).map(statement => db.prepare(statement)));
  const auth = await seed(db, 'submit');
  return { db, auth };
}

async function seed(db, scope = 'operator') {
  const hash = await hashToken(createToken());
  const lineage_id = crypto.randomUUID();
  await db.prepare('INSERT INTO tokens (hash, org, scope, expires, lineage_id, revoked, created) VALUES (?1,?2,?3,?4,?5,0,?6)')
    .bind(hash, 'public', scope, NOW + 3600, lineage_id, NOW).run();
  return { hash, org: 'public', scope, lineage_id, expires: NOW + 3600 };
}

const BODY = (version = '"1"') => version === null
  ? '---\nservice: github\n---\n## Root cause\nx\n'
  : `---\nservice: github\nservice_version: ${version}\n---\n## Root cause\nx\n`;

function submission(extra = {}) {
  return {
    request_id: crypto.randomUUID(), service_id: 'github', kind: 'lesson',
    body: BODY(), doc_url: 'https://docs.example.com/x',
    success_evidence: { action: 'ran it', outcome: 'worked' },
    ...extra,
  };
}

test('a live exact match refuses a new submission with its note ids and stores nothing', async (t) => {
  const { db, auth } = await setup(t);
  const sig = await signature('Error: boom 12345');
  const exactLessons = async () => [{ note_id: 'failure/old', service_version: '1' }];
  const receipts = [];
  const input = submission({ error_line: 'Error: boom 12345' });
  await assert.rejects(submitLesson(input, { db, auth, org: 'public', exactLessons }), error => {
    assert.ok(error instanceof DuplicateCandidateError);
    assert.deepEqual(error.note_ids, ['failure/old']);
    return true;
  });
  assert.equal((await db.prepare('SELECT count(*) AS n FROM intake').first()).n, 0);
  // A revision target bypasses the check even with a live exact match.
  await db.prepare(`INSERT INTO intake (id,token_hash,lineage_id,request_id,request_digest,kind,service_id,body,doc_url,success_evidence,state,created,updated,day)
    VALUES ('rev','${auth.hash}','${auth.lineage_id}','x','d','lesson','github','b','https://docs.example.com/x','{"action":"a","outcome":"o"}','pending',${NOW},${NOW},${Math.floor(NOW / 86400)})`).run();
  const revision = await submitLesson(submission({ error_line: 'Error: boom 12345', note_id: 'failure/old', expected_revision: 'sha256:' + 'a'.repeat(64) }), { db, auth, org: 'public', exactLessons });
  assert.equal(revision.state, 'pending');
  assert.equal(sig, await signature('Error: boom 12345'));
  receipts.push(revision);
});

test('distinct_from must equal the matched set and is stored whole', async (t) => {
  const { db, auth } = await setup(t);
  const exactLessons = async () => [{ note_id: 'failure/a', service_version: '1' }, { note_id: 'failure/b', service_version: '1' }];
  const context = { db, auth, org: 'public', exactLessons };
  for (const [distinct, code] of [
    [{ note_ids: ['failure/a'], reason: 'other cause' }, 'INVALID_PARAMS'],
    [{ note_ids: ['failure/a', 'failure/b', 'failure/c'], reason: 'other cause' }, 'INVALID_PARAMS'],
    [{ note_ids: ['not-a-note'], reason: 'other cause' }, 'INVALID_PARAMS'],
    [{ note_ids: ['failure/a', 'failure/b'], reason: `${SECRET}` }, 'SECRET_REJECTED'],
    [{ note_ids: ['failure/a', 'failure/b'], reason: `${'r'.repeat(201)}` }, 'INVALID_PARAMS'],
  ]) {
    await assert.rejects(submitLesson(submission({ error_line: 'Error: boom 12345', distinct_from: distinct }), context), error => error.code === code);
  }
  const ok = await submitLesson(submission({ error_line: 'Error: boom 12345', distinct_from: { note_ids: ['failure/b', 'failure/a'], reason: 'cache permissions' } }), context);
  const row = await db.prepare('SELECT distinct_from FROM intake WHERE id = ?1').bind(ok.intake_id).first();
  assert.deepEqual(JSON.parse(row.distinct_from), { note_ids: ['failure/a', 'failure/b'], reason: 'cache permissions' });
  assert.equal((await db.prepare("SELECT count(*) AS n FROM find_stats WHERE distinct_accepted = 1").first()).n, 1);
});

test('error_line and distinct_from are screened before anything is stored', async (t) => {
  const { db, auth } = await setup(t);
  const context = { db, auth, org: 'public', exactLessons: async () => [{ note_id: 'failure/a', service_version: '1' }] };
  await assert.rejects(submitLesson(submission({ error_line: `Error ${SECRET}` }), context), error => error.code === 'SECRET_REJECTED');
  await assert.rejects(submitLesson(submission({ error_line: 'Error: boom', distinct_from: { note_ids: ['failure/a'], reason: `r ${SECRET}` } }), context), error => error.code === 'SECRET_REJECTED');
  await assert.rejects(submitLesson(submission({ error_line: 'Error: boom', distinct_from: { note_ids: [`failure/${SECRET}`], reason: 'r' } }), context), error => error.code === 'INVALID_PARAMS');
  assert.equal((await db.prepare('SELECT count(*) AS n FROM intake').first()).n, 0);
});

test('find refusals stop at 20 per token per day, and the limit is checked before parsing or screening', async (t) => {
  const { db, auth } = await setup(t);
  const env = { HUB_DB: db, SKILLS_BUCKET: {}, HUB_AUDIENCE: 'public', HUB_ORG: 'public', HUB_INTAKE_ENABLED: 'true' };
  const call = (body) => directFetch(new Request('https://hub.example/mcp', {
    method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + 'a'.repeat(43) }, body,
  }), env, auth);
  const invalid = JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'find_lesson', arguments: { service_id: 'github', error_text: 'e'.repeat(301) } } });
  for (let i = 0; i < 20; i++) {
    const response = await call(invalid);
    assert.equal(response.status, 400);
    assert.equal((await response.json()).error.message, 'INVALID_INPUT');
  }
  const counted = await db.prepare('SELECT count FROM find_refusals WHERE token_hash = ?1').bind(auth.hash).first();
  assert.equal(counted.count, 20);
  // 21st: a body carrying a secret never reaches screening, so pass/refuse cannot be observed.
  const secretBody = JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 'find_lesson', arguments: { service_id: 'github', error_text: SECRET } } });
  const limited = await call(secretBody);
  assert.equal(limited.status, 429);
  const text = await limited.text();
  assert.equal(JSON.parse(text).error.message, 'DAILY_LIMIT');
  assert.ok(!text.includes(SECRET));
  // The counter tables hold numbers only.
  const stats = await db.prepare('SELECT * FROM find_stats').all();
  for (const row of stats.results) for (const value of Object.values(row)) assert.equal(typeof value, 'number');
});

test('escaped spellings of a find call stay counted and uniformly refused, with or without a secret', async (t) => {
  const { db, auth } = await setup(t);
  const env = { HUB_DB: db, SKILLS_BUCKET: {}, HUB_AUDIENCE: 'public', HUB_ORG: 'public', HUB_INTAKE_ENABLED: 'true' };
  const call = (body) => directFetch(new Request('https://hub.example/mcp', {
    method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + 'a'.repeat(43) }, body,
  }), env, auth);
  const count = async () => (await db.prepare('SELECT count FROM find_refusals WHERE token_hash = ?1').bind(auth.hash).first())?.count ?? 0;
  const forms = (errorText) => [
    // escaped key
    `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"n\\u0061me":"find_lesson","arguments":{"service_id":"github","error_text":${JSON.stringify(errorText)}}}}`,
    // several escapes in the value
    `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"find_\\u006c\\u0065sson","arguments":{"service_id":"github","error_text":${JSON.stringify(errorText)}}}}`,
    // escaped key inside arguments with an escaped name key
    `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"\\u006eame":"find_\\u006cesson","arguments":{"service_id":"github","error_text":${JSON.stringify(errorText)}}}}`,
  ];
  let expected = 0;
  for (const text of ['e'.repeat(301), SECRET.replace('ghp_', 'ghp_')]) {
    for (const body of forms(text)) {
      const response = await call(body);
      const parsed = await response.json();
      assert.equal(response.status, 400, body);
      assert.equal(parsed.error.message, 'INVALID_INPUT', body);
      assert.equal(await count(), ++expected, body);
    }
  }
  // At the limit the escaped forms get the same 429 as the plain one, secret or not.
  await db.prepare('UPDATE find_refusals SET count = 20 WHERE token_hash = ?1').bind(auth.hash).run();
  for (const body of forms(SECRET)) {
    const response = await call(body);
    assert.equal(response.status, 429, body);
    const text = await response.text();
    assert.equal(JSON.parse(text).error.message, 'DAILY_LIMIT');
    assert.ok(!text.includes(SECRET));
  }
  // Invalid UTF-8 in a body that names find_lesson is counted and answered with INVALID_INPUT.
  await db.prepare('UPDATE find_refusals SET count = 0 WHERE token_hash = ?1').bind(auth.hash).run();
  const bytes = new Uint8Array([...new TextEncoder().encode('{"params":{"name":"find_lesson","x":"'), 0xff, ...new TextEncoder().encode('"}}')]);
  const response = await call(bytes);
  assert.equal(response.status, 400);
  assert.equal((await response.json()).error.message, 'INVALID_INPUT');
  assert.equal(await count(), 1);
});

test('non-find requests that merely look like find calls keep their own behaviour and never touch find counters', async (t) => {
  const { db, auth } = await setup(t);
  const env = { HUB_DB: db, SKILLS_BUCKET: {}, HUB_AUDIENCE: 'public', HUB_ORG: 'public', HUB_INTAKE_ENABLED: 'true' };
  const call = (body) => directFetch(new Request('https://hub.example/mcp', {
    method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + 'a'.repeat(43) }, body: JSON.stringify(body),
  }), env, auth);
  const count = async () => (await db.prepare('SELECT count FROM find_refusals WHERE token_hash = ?1').bind(auth.hash).first())?.count;
  await db.prepare('INSERT INTO find_refusals (token_hash, day, count) VALUES (?1, ?2, 20)').bind(auth.hash, today()).run();
  const quoted = 'api said {"message": "Bad credentials"} while calling find_lesson';
  const submit = (text) => ({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'submit_lesson', arguments: { note: text } } });
  // Clean submit quoting JSON: never the find limit.
  const clean = await call(submit(quoted));
  assert.notEqual(clean.status, 429);
  assert.notEqual((await clean.json()).error?.message, 'DAILY_LIMIT');
  // Secret submit quoting JSON: its own refusal code.
  const secret = await call(submit(`${quoted} ${SECRET}`));
  assert.equal((await secret.json()).error.message, 'SECRET_REJECTED');
  // Ping whose id is the word find_lesson.
  const ping = await call({ jsonrpc: '2.0', id: 'find_lesson', method: 'ping' });
  assert.equal(ping.status, 200);
  assert.equal(await count(), 20);
});
