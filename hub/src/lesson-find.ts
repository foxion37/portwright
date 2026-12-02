// Lesson lookup rules. Mirrors lib/portwright/lesson_find.py; both are held to
// tests/fixtures/hub/error-signature-vectors.json. No model call, no budget.
import { sha256Hex } from './auth.ts';

export const MAX_ERROR_BYTES = 300;
export const MAX_REASON_BYTES = 200;
export const MAX_RESULTS = 5;
export const SCAN_CAP = 2000;
export const FLOOR = 0.6;
export const MIN_TOKENS = 3;

const W = '[\\p{L}\\p{N}_]';
const URL_RE = /[a-z][a-z0-9+.\-]*:\/\/[^\s<>"']*[^\s<>"'.,;:!?)\]}]/gu;
const UUID_RE = new RegExp(`(?<!${W})[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?!${W})`, 'gu');
const HOME_TILDE_RE = new RegExp(`(?<![\\p{L}\\p{N}_~])~(?![^\\s/\\\\])`, 'gu');
const HOME_POSIX_RE = /(?<![\p{L}\p{N}_.~/\\\-])\/(?:users|home)\/[^\s/\\'"`:;,)\]]+/gu;
const HOME_WINDOWS_RE = new RegExp(`(?<!${W})[a-z]:[\\\\/]users[\\\\/][^\\s/\\\\'"\`:;,)\\]]+`, 'gu');
const DIGITS_RE = new RegExp(`(?<!${W})[0-9]{4,}(?!${W})`, 'gu');
const HEX_RE = new RegExp(`(?<!${W})(?:0x[0-9a-f]+|(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{8,})(?!${W})`, 'gu');
const SPACE_RE = /[ \t\r\n\f\v]+/g;
const PLACEHOLDER_RE = /<(?:url|uuid|home|n|hex)>/g;
const WORD_RE = /[\p{L}\p{N}_]+/gu;
const HEADING_RE = /^#{1,6}[ \t]+(.*?)[ \t]*#*[ \t]*$/;
const FENCE_RE = /^[ \t]*(?:```|~~~)/;
const ERROR_HEADING_RE = /에러|error/i;
const ROOT_HEADING_RE = /진짜 원인|root cause/i;
const FIX_HEADING_RE = /고친 방법|fix|resolution|solution/i;
const encoder = new TextEncoder();
const decoder = new TextDecoder();

export function utf8Length(text: string): number { return encoder.encode(text).byteLength; }

/** Cut on a code-point boundary. */
export function truncateBytes(text: string, limit: number): { text: string; cut: boolean } {
  const data = encoder.encode(text);
  if (data.byteLength <= limit) return { text, cut: false };
  let end = limit;
  while (end > 0 && (data[end] & 0xc0) === 0x80) end--;
  return { text: decoder.decode(data.subarray(0, end)), cut: true };
}

export function normalize(line: string): string {
  let text = line.normalize('NFKC').toLowerCase().replaceAll('`', '');
  text = text.replace(URL_RE, '<url>').replace(UUID_RE, '<uuid>').replace(HOME_TILDE_RE, '<home>').replace(HOME_POSIX_RE, '<home>').replace(HOME_WINDOWS_RE, '<home>');
  text = text.replace(DIGITS_RE, '<n>').replace(HEX_RE, '<hex>');
  return text.replace(SPACE_RE, ' ').replace(/^ +| +$/g, '');
}

/** `sig1:` + 16 hex chars, or null when nothing but placeholders remains. */
export async function signature(line: string): Promise<string | null> {
  const normalized = normalize(line);
  if (!normalized.replace(PLACEHOLDER_RE, '').replace(/^ +| +$/g, '')) return null;
  return 'sig1:' + (await sha256Hex(normalized)).slice(0, 16);
}

export function tokens(line: string): string[] { return normalize(line).replace(PLACEHOLDER_RE, ' ').match(WORD_RE) ?? []; }

export function terms(line: string): string[] {
  const words = tokens(line);
  const set = new Set(words);
  for (let i = 0; i + 1 < words.length; i++) set.add(`${words[i]} ${words[i + 1]}`);
  return [...set].sort(codePointOrder);
}

export function codePointOrder(a: string, b: string): number {
  const x = [...a], y = [...b];
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i].codePointAt(0)! - y[i].codePointAt(0)!;
    if (d) return d;
  }
  return x.length - y.length;
}

/** Query-side containment |Q ∩ L| / |Q|, rounded half-up to four places. */
export function containment(query: Iterable<string>, entry: Iterable<string>): number {
  const q = new Set(query);
  if (!q.size) return 0;
  const l = new Set(entry);
  let hit = 0;
  for (const term of q) if (l.has(term)) hit++;
  return Math.floor((hit / q.size) * 10000 + 0.5) / 10000;
}

/** One-line input rule shared by error_text, error_line and reasons. */
export function lineIssue(value: unknown, limit = MAX_ERROR_BYTES): boolean {
  return typeof value !== 'string' || !value.trim() || /[\n\r\0\x0b\x0c\x1c-\x1e\x85\u2028\u2029]/.test(value) || utf8Length(value) > limit;
}

function splitNote(text: string): { meta: string[] | null; body: string } {
  const lines = text.replace(/\r\n?/g, '\n').split('\n');
  if (lines[0]?.trim() === '---') {
    for (let i = 1; i < lines.length; i++) if (lines[i].trim() === '---') return { meta: lines.slice(1, i), body: lines.slice(i + 1).join('\n') };
  }
  return { meta: null, body: lines.join('\n') };
}

function stripInlineComment(value: string): string {
  let single = false, double = false;
  for (let i = 0; i < value.length; i++) {
    const c = value[i];
    if (c === "'" && !double) single = !single;
    else if (c === '"' && !single) double = !double;
    else if (c === '#' && !single && !double) return value.slice(0, i);
  }
  return value;
}

function cleanScalar(raw: string): string {
  let value = stripInlineComment(raw).trim();
  if (value.length >= 2 && value[0] === value[value.length - 1] && (value[0] === "'" || value[0] === '"')) value = value.slice(1, -1);
  return value.trim();
}

export function frontmatterValue(meta: string[] | null, key: string): string | null {
  for (const raw of meta ?? []) {
    if (raw.startsWith(' ') || raw.startsWith('\t') || !raw.includes(':')) continue;
    const at = raw.indexOf(':');
    if (raw.slice(0, at).trim() !== key) continue;
    const value = raw.slice(at + 1).trim();
    if (value.startsWith('"')) {
      try { const decoded: unknown = JSON.parse(value); if (typeof decoded === 'string') return decoded; } catch { /* plain scalar below */ }
    }
    return cleanScalar(value);
  }
  return null;
}

function sections(body: string): Array<{ heading: string; lines: string[] }> {
  const result: Array<{ heading: string; lines: string[] }> = [];
  let fenced = false;
  for (const line of body.replace(/\r\n?/g, '\n').split('\n')) {
    if (FENCE_RE.test(line)) fenced = !fenced;
    const heading = fenced ? null : HEADING_RE.exec(line);
    if (heading) result.push({ heading: heading[1], lines: [] });
    else if (result.length) result[result.length - 1].lines.push(line);
  }
  return result;
}

function firstLine(lines: string[]): string {
  let fenced = false, inside = '';
  for (const line of lines) {
    if (FENCE_RE.test(line)) { fenced = !fenced; continue; }
    const text = line.trim();
    if (!text) continue;
    if (fenced) { if (!inside) inside = text; continue; }
    return text;
  }
  return inside;
}

/** Frontmatter `error_line`, else the error section's first line outside code fences, else the first line inside its first fence. */
export function extractErrorLine(text: string): string | null {
  const { meta, body } = splitNote(text);
  const declared = frontmatterValue(meta, 'error_line');
  if (declared?.trim()) return truncateBytes(declared.trim().split(/\r?\n|\r/)[0], MAX_ERROR_BYTES).text;
  for (const { heading, lines } of sections(body)) {
    if (ERROR_HEADING_RE.test(heading) && !ROOT_HEADING_RE.test(heading)) {
      const line = firstLine(lines);
      return line ? truncateBytes(line, MAX_ERROR_BYTES).text : null;
    }
  }
  return null;
}

export function noteServiceVersion(text: string): string | null {
  return frontmatterValue(splitNote(text).meta, 'service_version') || null;
}

export type LessonEntry = {
  note_id: string; revision: string; grade: 'trial' | 'stable'; service_version: string | null;
  error_signature: string; error_terms?: string[]; error_line: string; root_cause: string; fix: string;
  truncated: boolean; revision_date: string;
};
export type LessonIndex = { schema_version: 1; service_id: string; commit: string; by_signature: Record<string, LessonEntry[]>; entries: LessonEntry[] };
export type Candidate = {
  note_id: string; revision: string; grade: 'trial' | 'stable'; match: 'exact' | 'similar'; score: number;
  service_version: string | null; error_line: string; root_cause: string; fix: string; truncated: boolean;
};

const isString = (x: unknown): x is string => typeof x === 'string';
function validEntry(entry: unknown, lite: boolean): entry is LessonEntry {
  if (!entry || typeof entry !== 'object') return false;
  const e = entry as Record<string, unknown>;
  return isString(e.note_id) && /^failure\/[a-z0-9][a-z0-9._-]*$/.test(e.note_id) && isString(e.revision) && /^sha256:[a-f0-9]{64}$/.test(e.revision)
    && (e.grade === 'stable' || e.grade === 'trial') && (e.service_version === null || isString(e.service_version))
    && isString(e.error_signature) && /^sig1:[0-9a-f]{16}$/.test(e.error_signature) && isString(e.error_line) && isString(e.root_cause) && isString(e.fix)
    && typeof e.truncated === 'boolean' && isString(e.revision_date)
    && (lite || (Array.isArray(e.error_terms) && e.error_terms.every(isString)));
}

/** Structure check of one per-service file; membership in the note index is checked by the reader. */
export function parseLessonIndex(value: unknown, serviceId: string, commit: string): LessonIndex {
  const v = value as Partial<LessonIndex> | null;
  if (!v || typeof v !== 'object' || v.schema_version !== 1 || v.service_id !== serviceId || v.commit !== commit
    || !v.by_signature || typeof v.by_signature !== 'object' || Array.isArray(v.by_signature) || !Array.isArray(v.entries)) throw new Error('Invalid lesson index');
  for (const [sig, list] of Object.entries(v.by_signature)) {
    if (!/^sig1:[0-9a-f]{16}$/.test(sig) || !Array.isArray(list) || !list.every(entry => validEntry(entry, true) && entry.error_signature === sig)) throw new Error('Invalid lesson index');
  }
  if (!v.entries.every(entry => validEntry(entry, false))) throw new Error('Invalid lesson index');
  return v as LessonIndex;
}

function dateDesc(a: string, b: string): number {
  if (a === b) return 0;
  if (!a) return 1;
  if (!b) return -1;
  return a < b ? 1 : -1;
}
function rank(a: LessonEntry, b: LessonEntry, version: string | null, versionFirst: boolean): number {
  const grade = Number(a.grade !== 'stable') - Number(b.grade !== 'stable');
  const same = Number(a.service_version !== version) - Number(b.service_version !== version);
  const [x, y] = versionFirst ? [same, grade] : [grade, same];
  return x || y || dateDesc(a.revision_date, b.revision_date) || codePointOrder(a.note_id, b.note_id) || codePointOrder(a.revision, b.revision);
}

function view(entry: LessonEntry, match: 'exact' | 'similar', score: number): Candidate {
  return { note_id: entry.note_id, revision: entry.revision, grade: entry.grade, match, score, service_version: entry.service_version,
    error_line: entry.error_line, root_cause: entry.root_cause, fix: entry.fix, truncated: entry.truncated };
}

/** At most five candidates, exact first. `recalled` holds `${note_id}\0${revision}`; trial only with opt-in. */
export async function searchLessons(index: LessonIndex | null, errorLine: string, serviceVersion: string | null, includeTrial: boolean, recalled: ReadonlySet<string>): Promise<Candidate[]> {
  const sig = await signature(errorLine);
  if (!index || sig === null) return [];
  const visible = (e: LessonEntry) => (includeTrial || e.grade === 'stable') && !recalled.has(`${e.note_id}\0${e.revision}`);
  const exact = (Object.hasOwn(index.by_signature, sig) ? index.by_signature[sig] : []).filter(visible).sort((a, b) => rank(a, b, serviceVersion, true));
  const result = exact.map(e => view(e, 'exact', 1));
  if (tokens(errorLine).length >= MIN_TOKENS && result.length < MAX_RESULTS) {
    const taken = new Set(exact.map(e => `${e.note_id}\0${e.revision}`));
    const query = terms(errorLine);
    const scored: Array<{ entry: LessonEntry; score: number }> = [];
    for (const entry of index.entries.slice(0, SCAN_CAP)) {
      if (taken.has(`${entry.note_id}\0${entry.revision}`) || !visible(entry)) continue;
      const score = containment(query, entry.error_terms ?? []);
      if (score >= FLOOR) scored.push({ entry, score });
    }
    scored.sort((a, b) => b.score - a.score || rank(a.entry, b.entry, serviceVersion, false));
    result.push(...scored.map(({ entry, score }) => view(entry, 'similar', score)));
  }
  return result.slice(0, MAX_RESULTS);
}
