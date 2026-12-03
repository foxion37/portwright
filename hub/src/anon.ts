import { today } from './find.ts';

/** Anonymous find_lesson on the public Hub: stable Lessons only, per-caller and global daily limits. */
export const ANON_FIND_LIMIT = 60;
export const ANON_DAILY_CAP = 20000;
/** Input refusals per anonymous key per day before every find_lesson call gets 429. */
export const ANON_REFUSAL_LIMIT = 20;
const SALT_MIN = 32;
const RETENTION_DAYS = 7;

/** `day` is fixed when the key is derived, so the key and its counters always share one day. */
export type AnonContext = { anonymous: true; key: string; day: number };

export type AnonEnv = { HUB_DB: D1Database; HUB_AUDIENCE: string; HUB_ANON_FIND?: string; HUB_ANON_SALT?: string };

function parseV4(text: string): number[] | null {
  const parts = text.split('.');
  if (parts.length !== 4 || parts.some(part => !/^(?:0|[1-9][0-9]{0,2})$/.test(part))) return null;
  const octets = parts.map(Number);
  return octets.every(octet => octet <= 255) ? octets : null;
}

function parseV6(text: string): number[] | null {
  let head = text;
  let tail: number[] = [];
  const dotted = /(?<=:)[0-9]+\.[0-9.]*$/.exec(head);
  if (dotted) {
    const v4 = parseV4(dotted[0]);
    if (!v4) return null;
    tail = [v4[0] * 256 + v4[1], v4[2] * 256 + v4[3]];
    head = head.slice(0, dotted.index) + '0:0';
  }
  const halves = head.split('::');
  if (halves.length > 2) return null;
  const groups = (part: string) => part === '' ? [] : part.split(':');
  const left = groups(halves[0]);
  const right = halves.length === 2 ? groups(halves[1]) : [];
  const fill = 8 - left.length - right.length;
  if (halves.length === 2 ? fill < 1 : fill !== 0) return null;
  const all = [...left, ...Array<string>(halves.length === 2 ? fill : 0).fill('0'), ...right];
  if (all.length !== 8 || all.some(group => !/^[0-9a-f]{1,4}$/.test(group))) return null;
  const numbers = all.map(group => parseInt(group, 16));
  if (tail.length) { numbers[6] = tail[0]; numbers[7] = tail[1]; }
  return numbers;
}

/** IPv4 as the dotted address; IPv6 as its first 64 bits; an IPv4-mapped IPv6 address counts as IPv4.
 * Null when the text is neither. */
export function ipNorm(raw: string): string | null {
  const text = raw.trim().toLowerCase();
  if (!text.includes(':')) { const v4 = parseV4(text); return v4 ? v4.join('.') : null; }
  const groups = parseV6(text);
  if (!groups) return null;
  if (groups.slice(0, 5).every(g => g === 0) && groups[5] === 0xffff) return [groups[6] >> 8, groups[6] & 255, groups[7] >> 8, groups[7] & 255].join('.');
  return groups.slice(0, 4).map(g => g.toString(16).padStart(4, '0')).join(':') + '::/64';
}

/** HMAC-SHA256(salt, "anon:<ipNorm>:<day>") in hex. The address itself is never kept. */
export async function anonymousKey(salt: string, ip: string, day: number): Promise<string | null> {
  const norm = ipNorm(ip);
  if (!norm) return null;
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(salt), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const mac = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(`anon:${norm}:${day}`));
  return [...new Uint8Array(mac)].map(b => b.toString(16).padStart(2, '0')).join('');
}

/** An anonymous session needs no Authorization header at all (an empty or blank value stays a 401),
 * the public audience, the explicit switch, a long enough salt and the edge-provided client address. */
export async function anonymousContext(request: Request, env: AnonEnv): Promise<AnonContext | null> {
  if (request.method !== 'POST' || request.headers.get('authorization') !== null) return null;
  if (env.HUB_AUDIENCE !== 'public' || env.HUB_ANON_FIND !== 'true' || typeof env.HUB_ANON_SALT !== 'string' || env.HUB_ANON_SALT.length < SALT_MIN) return null;
  const ip = request.headers.get('cf-connecting-ip');
  if (!ip) return null;
  const day = today();
  const key = await anonymousKey(env.HUB_ANON_SALT, ip, day);
  return key ? { anonymous: true, key, day } : null;
}

export async function anonRefusals(db: D1Database, key: string, day: number): Promise<number> {
  const row = await db.prepare('SELECT refusals FROM anon_usage WHERE key_hash = ?1 AND day = ?2').bind(key, day).first<{ refusals: number }>();
  return row?.refusals ?? 0;
}

export async function countAnonRefusal(db: D1Database, key: string, day: number): Promise<void> {
  await db.prepare('INSERT INTO anon_usage (key_hash, day, refusals) VALUES (?1, ?2, 1) ON CONFLICT(key_hash, day) DO UPDATE SET refusals = refusals + 1').bind(key, day).run();
}

/** Fast-reject lookup only; the cap itself is enforced by `takeGlobalFind`. */
export async function anonGlobalFinds(db: D1Database, day: number): Promise<number> {
  const row = await db.prepare('SELECT anon_finds FROM find_stats WHERE day = ?1').bind(day).first<{ anon_finds: number }>();
  return row?.anon_finds ?? 0;
}

/** One atomic statement: the key's count after this find, or null when its daily limit is already used up. */
export async function takeKeyFind(db: D1Database, key: string, day: number): Promise<number | null> {
  const row = await db.prepare('INSERT INTO anon_usage (key_hash, day, finds) VALUES (?1, ?2, 1) ON CONFLICT(key_hash, day) DO UPDATE SET finds = finds + 1 WHERE finds < ?3 RETURNING finds')
    .bind(key, day, ANON_FIND_LIMIT).first<{ finds: number }>();
  return row ? row.finds : null;
}

/** One atomic statement, run only after `takeKeyFind` succeeded: false when the global daily cap is reached. */
export async function takeGlobalFind(db: D1Database, day: number): Promise<boolean> {
  const row = await db.prepare('INSERT INTO find_stats (day, anon_finds) VALUES (?1, 1) ON CONFLICT(day) DO UPDATE SET anon_finds = anon_finds + 1 WHERE anon_finds < ?2 RETURNING anon_finds')
    .bind(day, ANON_DAILY_CAP).first<{ anon_finds: number }>();
  return row !== null;
}

/** Best effort: rows older than a week carry no value. */
export async function pruneAnonUsage(db: D1Database, day: number): Promise<void> {
  try { await db.prepare('DELETE FROM anon_usage WHERE day < ?1').bind(day - RETENTION_DAYS).run(); } catch { /* retention is housekeeping only */ }
}
