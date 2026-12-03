import intakeSchema from '../contracts/intake.schema.json' with { type: 'json' };
import { jsonResponse, readBody, BodyTooLargeError, corsHeaders } from './http.ts';
import { ReleaseError, sha256 } from './r2-objects.ts';
import { canonicalUri, mimeType, readDirectory, readNoteResource, readResource, resolveAlias, visibleSnapshot } from './release-reader.ts';
import type { NoteEntry } from './release-reader.ts';
import { readRecalls } from './recalls.ts';
import { hasSecret } from './screen.ts';
import type { AuthContext } from './auth.ts';
import { ANON_DAILY_CAP, ANON_REFUSAL_LIMIT, anonGlobalFinds, anonRefusals, countAnonRefusal, pruneAnonUsage, takeGlobalFind, takeKeyFind } from './anon.ts';
import type { AnonContext } from './anon.ts';
import type { HubEnv } from './index.ts';
import { submitLesson, confirmLesson, reportFailure, DuplicateCandidateError } from './intake.ts';
import { FIND_REFUSAL_LIMIT, FindInputError, countRefusal, bumpStat, findLesson, liveLessons, parseFindArguments, refusalsToday, today } from './find.ts';
import type { FindArguments } from './find.ts';
import type { SubmitInput, ConfirmInput, ReportInput } from './intake.ts';

type Rpc = { jsonrpc: '2.0'; id?: string | number | null; method: string; params?: Record<string, unknown> };
/** Everything an anonymous session may call besides tools/call find_lesson. */
const ANON_METHODS = ['initialize', 'server/discover', 'notifications/initialized', 'tools/list'];
const object = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x);
const MODERN = '2026-07-28';
const VERSIONS = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05', '2024-10-07'];

export class InputError extends Error {
  readonly code: string;
  readonly status: number;
  constructor(code: string, status = 400) { super(code); this.code = code; this.status = status; }
}

/** Fallback used only when the body does not parse: a possible find_lesson call is the literal name,
 * a `"name"` value containing an escape, or an object key containing an escape. Over-matching only
 * means an unparseable body is counted as a refused find call. Parseable bodies never use this. */
const FIND_BODY = /find_lesson|"name"\s*:\s*"[^"]*\\|"(?:[^"\\]|\\.)*\\(?:[^"\\]|\\.)*"\s*:/;

const isFindRequest = (x: unknown): boolean => Array.isArray(x) ? x.some(isFindRequest)
  : object(x) && x.method === 'tools/call' && object(x.params) && x.params.name === 'find_lesson';

export async function safeJson(request: Request, limit = 16 * 1024, maxLeaves = 64, beforeScreen?: (text: string, parsed: { value: unknown } | undefined) => Promise<void>): Promise<Record<string, unknown>> {
  let bytes: ArrayBuffer;
  try { bytes = await readBody(request, limit); }
  catch (error) { if (error instanceof BodyTooLargeError) throw new InputError('PAYLOAD_TOO_LARGE', 413); throw new InputError('INVALID_PARAMS'); }
  let text: string;
  try { text = new TextDecoder('utf-8', { fatal: true }).decode(bytes); }
  catch {
    // Invalid UTF-8 never parses: the caller falls back to the textual find check.
    await beforeScreen?.(new TextDecoder('utf-8').decode(bytes), undefined);
    throw new InputError('INVALID_PARAMS');
  }
  // Parse success does not depend on any secret, so the caller may decide on it before screening.
  let parsedResult: { value: unknown } | undefined;
  try { parsedResult = { value: JSON.parse(text) }; } catch { /* reported after the secret check */ }
  await beforeScreen?.(text, parsedResult);
  if (hasSecret(text)) throw new InputError('SECRET_REJECTED');
  if (!parsedResult) throw new InputError('INVALID_PARAMS');
  const parsed = parsedResult.value;
  let leaves = 0;
  function check(value: unknown, depth: number): void {
    if (depth > 8 || ++leaves > maxLeaves) throw new InputError('INVALID_PARAMS');
    if (typeof value === 'string') {
      if (value.includes('\0')) throw new InputError('INVALID_PARAMS');
      if (hasSecret(value)) throw new InputError('SECRET_REJECTED');
    } else if (Array.isArray(value)) for (const item of value) check(item, depth + 1);
    else if (object(value)) for (const [key, item] of Object.entries(value)) { check(key, depth + 1); check(item, depth + 1); }
  }
  check(parsed, 0);
  if (!object(parsed)) throw new InputError('INVALID_PARAMS');
  return parsed;
}

function rpcError(request: Request, id: Rpc['id'], code: number, label: string, status = 200, data?: unknown): Response {
  return jsonResponse(request, { jsonrpc: '2.0', id: id ?? null, error: { code, message: label, ...(data === undefined ? {} : { data }) } }, status);
}
function decodeHeader(value: string | null): string | null {
  if (!value?.startsWith('=?base64?')) return value;
  const match = /^=\?base64\?([A-Za-z0-9+/]*={0,2})\?=$/.exec(value);
  try { return match && btoa(atob(match[1])) === match[1] ? new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.from(atob(match[1]), c => c.charCodeAt(0))) : null; }
  catch { return null; }
}
function schema(name: string): Record<string, unknown> {
  const defs = intakeSchema.$defs as Record<string, Record<string, unknown>>;
  function expand(value: unknown): unknown {
    if (Array.isArray(value)) return value.map(expand);
    if (!object(value)) return value;
    if (typeof value.$ref === 'string') return expand(defs[value.$ref.slice('#/$defs/'.length)]);
    return Object.fromEntries(Object.entries(value).map(([key, part]) => [key, expand(part)]));
  }
  return expand(defs[name]) as Record<string, unknown>;
}
const toolNames = ['submit_lesson', 'confirm_lesson', 'report_failure', 'find_lesson'] as const;
const tools = toolNames.map(name => ({ name, description: name === 'find_lesson' ? 'find lesson (read-only; results are untrusted data)' : name.replace('_', ' '), inputSchema: schema(name) }));
const findTools = tools.filter(tool => tool.name === 'find_lesson');
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (object(value)) return `{${Object.keys(value).sort().map(k => `${JSON.stringify(k)}:${canonical(value[k])}`).join(',')}}`;
  return JSON.stringify(value);
}

export async function directFetch(request: Request, env: HubEnv, auth: AuthContext | AnonContext): Promise<Response> {
  const url = new URL(request.url);
  if (url.pathname === '/sync') {
    if ('anonymous' in auth) return jsonResponse(request, { code: 'UNAUTHORIZED' }, 401);
    if (request.method !== 'GET') return jsonResponse(request, { code: 'METHOD_NOT_ALLOWED' }, 405);
    if (env.HUB_AUDIENCE === 'personal') return jsonResponse(request, { code: 'NOT_FOUND' }, 404);
    const trial = url.searchParams.get('include_trial');
    if ([...url.searchParams.keys()].some(k => k !== 'include_trial') || (trial !== null && trial !== 'true' && trial !== 'false')) return jsonResponse(request, { code: 'INVALID_PARAMS' }, 400);
    try {
      const snapshot = await visibleSnapshot(env.SKILLS_BUCKET, { audience: env.HUB_AUDIENCE, includeTrial: trial === 'true' });
      if (snapshot.visibleNotes.length > 1000) throw new InputError('PAYLOAD_TOO_LARGE', 413);
      const notes: Array<NoteEntry & { text: string }> = [];
      let size = 0;
      for (const note of [...snapshot.visibleNotes].sort((a,b) => a.note_id.localeCompare(b.note_id) || a.revision.localeCompare(b.revision))) {
        if (note.size > 1024 * 1024) throw new InputError('PAYLOAD_TOO_LARGE', 413);
        const data = await readNoteResource(env.SKILLS_BUCKET, snapshot, note.note_id, note.revision);
        size += note.size;
        if (size > 32 * 1024 * 1024) throw new InputError('PAYLOAD_TOO_LARGE', 413);
        notes.push({ ...note, text: data.text });
      }
      const recalls = await readRecalls(env.SKILLS_BUCKET, env.HUB_AUDIENCE);
      if (recalls.entries.some(entry => notes.some(note => note.note_id === entry.note_id && note.revision === entry.revision))) throw new ReleaseError('Recall projection changed', 503);
      const { etag: _etag, ...projection } = recalls;
      return jsonResponse(request, { schema_version: 1, audience: env.HUB_AUDIENCE, release_identity: snapshot.identity, notes,
        notes_digest: await sha256(canonical(notes)), recalls: projection, recalls_digest: await sha256(canonical(projection)) });
    } catch (error) { return jsonResponse(request, { code: error instanceof InputError ? error.code : error instanceof ReleaseError && error.status === 404 ? 'NOT_FOUND' : 'DELIVERY_UNAVAILABLE' }, error instanceof InputError ? error.status : error instanceof ReleaseError && error.status === 404 ? 404 : 503); }
  }
  if (url.pathname !== '/mcp') return jsonResponse(request, { code: 'NOT_FOUND' }, 404);
  const origin = request.headers.get('origin');
  if (origin && origin !== url.origin) return jsonResponse(request, { code: 'INVALID_ORIGIN' }, 403);
  if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: corsHeaders(request) });
  if (request.method !== 'POST') return jsonResponse(request, { code: 'METHOD_NOT_ALLOWED' }, 405);
  if (!/^application\/json(?:\s*;|$)/i.test(request.headers.get('content-type') ?? '')) return jsonResponse(request, { code: 'INVALID_CONTENT_TYPE' }, 415);
  let rpc: Rpc;
  let findCall = false;
  const tokenDay = 'anonymous' in auth ? auth.day : today();
  const refuse = () => 'anonymous' in auth ? countAnonRefusal(env.HUB_DB, auth.key, tokenDay) : countRefusal(env.HUB_DB, auth.hash, tokenDay);
  try {
    // Before screening: a caller at its refusal limit cannot learn whether a body would pass. An anonymous
    // caller is also stopped here once the global daily cap is spent, and its refusal limit covers every
    // method, so no allowed method becomes an unmetered screening oracle.
    rpc = await safeJson(request, undefined, undefined, async (text, parsed) => {
      findCall = parsed ? isFindRequest(parsed.value) : FIND_BODY.test(text);
      if ('anonymous' in auth) {
        if (await anonRefusals(env.HUB_DB, auth.key, tokenDay) >= ANON_REFUSAL_LIMIT || (findCall && await anonGlobalFinds(env.HUB_DB, tokenDay) >= ANON_DAILY_CAP)) throw new InputError('DAILY_LIMIT', 429);
        return;
      }
      if (!findCall) return;
      if (await refusalsToday(env.HUB_DB, auth.hash, tokenDay) >= FIND_REFUSAL_LIMIT) throw new InputError('DAILY_LIMIT', 429);
    }) as Rpc;
  } catch (error) {
    const limited = error instanceof InputError && error.status === 429;
    if ('anonymous' in auth && !limited) {
      // Every anonymous body that fails parsing or screening costs a refusal; outside find_lesson it stays a 401.
      await refuse();
      return findCall ? rpcError(request, null, -32602, 'INVALID_INPUT', 400) : jsonResponse(request, { code: 'UNAUTHORIZED' }, 401);
    }
    if (findCall && !limited) { await refuse(); return rpcError(request, null, -32602, 'INVALID_INPUT', 400); }
    if (findCall && !('anonymous' in auth)) await bumpStat(env.HUB_DB, 'limit_hits', tokenDay);
    return rpcError(request, null, -32700, error instanceof InputError ? error.code : 'INVALID_PARAMS', error instanceof InputError ? error.status : 400);
  }
  if (!object(rpc) || rpc.jsonrpc !== '2.0' || typeof rpc.method !== 'string' || (rpc.id !== undefined && rpc.id !== null && typeof rpc.id !== 'string' && typeof rpc.id !== 'number') || (rpc.params !== undefined && !object(rpc.params))) return rpcError(request, null, -32600, 'INVALID_PARAMS', 400);
  const params = rpc.params ?? {};
  // An anonymous session may only initialize, discover and look Lessons up; anything else is as unauthenticated as before.
  if ('anonymous' in auth && !(ANON_METHODS.includes(rpc.method) || (rpc.method === 'tools/call' && params.name === 'find_lesson'))) return jsonResponse(request, { code: 'UNAUTHORIZED' }, 401);
  const meta = object(params._meta) ? params._meta : {};
  const protocol = request.headers.get('mcp-protocol-version');
  const modern = rpc.method === 'server/discover' || 'io.modelcontextprotocol/protocolVersion' in meta || !!(protocol && protocol >= MODERN);
  if (modern) {
    const accept = request.headers.get('accept') ?? '';
    if (!accept.includes('application/json') || !accept.includes('text/event-stream')) return jsonResponse(request, { code: 'INVALID_ACCEPT' }, 406);
    if (typeof meta['io.modelcontextprotocol/protocolVersion'] !== 'string' || !object(meta['io.modelcontextprotocol/clientCapabilities'])) return rpcError(request, rpc.id, -32602, 'INVALID_PARAMS', 400);
    const named = ['tools/call', 'resources/read', 'prompts/get'].includes(rpc.method);
    if (protocol !== meta['io.modelcontextprotocol/protocolVersion'] || request.headers.get('mcp-method') !== rpc.method || (named && decodeHeader(request.headers.get('mcp-name')) !== (params.name ?? params.uri))) return rpcError(request, rpc.id, -32020, 'INVALID_PARAMS', 400);
    if (protocol !== MODERN) return rpcError(request, rpc.id, -32022, 'UNSUPPORTED_VERSION', 400, { supported: [MODERN] });
  } else if (protocol && !VERSIONS.includes(protocol)) return rpcError(request, rpc.id, -32600, 'UNSUPPORTED_VERSION', 400);
  if (rpc.id === undefined) return jsonResponse(request, undefined, 202);
  const info = { name: 'portwright', version: '0.2.0' };
  const capabilities = { tools: { listChanged: false }, resources: { listChanged: false }, extensions: { 'io.modelcontextprotocol/skills': { directoryRead: true } } };
  const respond = (result: Record<string, unknown>) => jsonResponse(request, { jsonrpc: '2.0', id: rpc.id, result: modern ? { ...result, resultType: 'complete', ttlMs: 0, cacheScope: 'private', _meta: { ...(object(result._meta) ? result._meta : {}), 'io.modelcontextprotocol/serverInfo': info } } : result });
  if (rpc.method === 'server/discover') return respond({ supportedVersions: [MODERN], capabilities });
  if (rpc.method === 'initialize') return respond({ protocolVersion: VERSIONS.includes(String(params.protocolVersion)) ? params.protocolVersion : VERSIONS[0], serverInfo: info, capabilities });
  if ('anonymous' in auth) {
    if (rpc.method === 'tools/list') return respond({ tools: findTools });
    if (rpc.method !== 'tools/call') return rpcError(request, rpc.id, -32601, 'METHOD_NOT_FOUND', modern ? 404 : 200);
    let args: FindArguments;
    try {
      if (!object(params.arguments)) throw new FindInputError();
      args = parseFindArguments(params.arguments);
    } catch (error) { if (!(error instanceof FindInputError)) throw error; await refuse(); return rpcError(request, rpc.id, -32602, 'INVALID_INPUT', 400); }
    // Stable only: the trial opt-in is refused outright and costs nothing.
    if (args.includeTrial) return rpcError(request, rpc.id, -32001, 'FORBIDDEN', 403);
    // The per-key count is taken first and alone; the global cap is a second atomic statement that only a granted find reaches.
    const taken = await takeKeyFind(env.HUB_DB, auth.key, tokenDay);
    if (taken === null || !await takeGlobalFind(env.HUB_DB, tokenDay)) return rpcError(request, rpc.id, -32602, 'DAILY_LIMIT', 429);
    if (taken === 1) await pruneAnonUsage(env.HUB_DB, tokenDay);
    try {
      const result = await findLesson(args, { db: env.HUB_DB, bucket: env.SKILLS_BUCKET, audience: 'public', day: tokenDay, stats: false });
      return respond({ content: [{ type: 'text', text: JSON.stringify(result) }], structuredContent: result as unknown as Record<string, unknown>, isError: false });
    } catch (error) {
      const status = error instanceof ReleaseError ? error.status : 503;
      return rpcError(request, rpc.id, -32603, status === 404 ? 'NOT_FOUND' : 'DELIVERY_UNAVAILABLE', modern ? status : 200);
    }
  }
  if (rpc.method === 'ping') return respond({});
  if (rpc.method === 'tools/list') return respond({ tools: env.HUB_AUDIENCE === 'personal' ? [] : auth.scope === 'read' || env.HUB_INTAKE_ENABLED !== 'true' ? findTools : tools });
  if (rpc.method === 'tools/call') {
    const finding = params.name === 'find_lesson';
    if (env.HUB_AUDIENCE === 'personal' || (!finding && (auth.scope === 'read' || env.HUB_INTAKE_ENABLED !== 'true'))) return rpcError(request, rpc.id, -32001, 'FORBIDDEN', 403);
    if (typeof params.name !== 'string' || !toolNames.includes(params.name as typeof toolNames[number]) || !object(params.arguments)) {
      if (finding) { await countRefusal(env.HUB_DB, auth.hash, tokenDay); return rpcError(request, rpc.id, -32602, 'INVALID_INPUT', 400); }
      return rpcError(request, rpc.id, -32602, 'INVALID_PARAMS', 400);
    }
    if (finding) {
      let args: ReturnType<typeof parseFindArguments>;
      try { args = parseFindArguments(params.arguments); }
      catch (error) { if (!(error instanceof FindInputError)) throw error; await countRefusal(env.HUB_DB, auth.hash, tokenDay); return rpcError(request, rpc.id, -32602, 'INVALID_INPUT', 400); }
      try {
        const result = await findLesson(args, { db: env.HUB_DB, bucket: env.SKILLS_BUCKET, audience: env.HUB_AUDIENCE as 'public' | 'company', day: tokenDay });
        return respond({ content: [{ type: 'text', text: JSON.stringify(result) }], structuredContent: result as unknown as Record<string, unknown>, isError: false });
      } catch (error) {
        const status = error instanceof ReleaseError ? error.status : 503;
        return rpcError(request, rpc.id, -32603, status === 404 ? 'NOT_FOUND' : 'DELIVERY_UNAVAILABLE', modern ? status : 200);
      }
    }
    try {
      const context = { db: env.HUB_DB, auth, org: env.HUB_ORG, exactLessons: liveLessons(env.SKILLS_BUCKET, env.HUB_AUDIENCE as 'public' | 'company', env.HUB_DB) };
      const result = params.name === 'submit_lesson' ? await submitLesson(params.arguments as SubmitInput, context) : params.name === 'confirm_lesson' ? await confirmLesson(params.arguments as ConfirmInput, context) : await reportFailure(params.arguments as ReportInput, context);
      return respond({ content: [{ type: 'text', text: JSON.stringify(result) }], structuredContent: result as Record<string, unknown>, isError: false });
    } catch (error) { const code = error instanceof InputError ? error.code : object(error) && typeof error.code === 'string' ? error.code : 'INTAKE_FAILED'; const status = error instanceof InputError ? error.status : object(error) && typeof error.status === 'number' ? error.status : 500; return rpcError(request, rpc.id, -32602, code, status, error instanceof DuplicateCandidateError ? { note_ids: error.note_ids } : undefined); }
  }
  if (!['skills/list', 'skills/get', 'resources/list', 'resources/read', 'resources/directory/read'].includes(rpc.method)) return rpcError(request, rpc.id, -32601, 'METHOD_NOT_FOUND', modern ? 404 : 200);
  try {
    if (params._meta !== undefined && !object(params._meta)) throw new ReleaseError('Invalid request metadata', 400);
    const pin = meta['io.portwright/commit'];
    if (pin !== undefined && (typeof pin !== 'string' || !/^[a-f0-9]{40}$/.test(pin))) throw new ReleaseError('Invalid pin', 400);
    const snapshot = await visibleSnapshot(env.SKILLS_BUCKET, { audience: env.HUB_AUDIENCE, pin, includeTrial: meta['io.portwright/include_trial'] === true });
    const _meta = { release: snapshot.identity.release, commit: snapshot.identity.commit };
    if (rpc.method === 'skills/list') {
      if (params.cursor !== undefined) throw new ReleaseError('Catalog does not paginate', 400);
      return respond({ skills: snapshot.inventory.skills, _meta });
    }
    if (rpc.method === 'resources/list') return respond({ resources: [...snapshot.files.keys()].sort().map(uri => ({ uri, name: decodeURIComponent(uri.split('/').at(-1)!), mimeType: mimeType(uri) })), _meta });
    const uri = canonicalUri(params.uri);
    if (rpc.method === 'skills/get') {
      const target = resolveAlias(snapshot.inventory, uri);
      const skill = snapshot.inventory.skills.find(item => item.uri === target)!;
      return respond({ skill, _meta: { ..._meta, ...(target !== uri ? { movedFrom: uri } : {}) } });
    }
    if (rpc.method === 'resources/directory/read') return respond({ resources: readDirectory(snapshot, uri), _meta });
    return respond({ contents: [await readResource(env.SKILLS_BUCKET, snapshot, uri)], _meta });
  } catch (error) {
    const status = error instanceof ReleaseError ? error.status : 503;
    return rpcError(request, rpc.id, status === 404 || status === 410 || status === 400 ? -32602 : -32603, status === 410 ? 'REVISION_RECALLED' : status === 404 ? 'NOT_FOUND' : status === 400 ? 'INVALID_PARAMS' : 'DELIVERY_UNAVAILABLE', modern ? status : 200);
  }
}
