import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { containment, extractErrorLine, normalize, signature, terms, tokens, utf8Length } from '../src/lesson-find.ts';

// The same file is consumed by tests/test_lesson_find.py: Python and the Worker must agree.
const vectors = JSON.parse(await readFile(new URL('../../tests/fixtures/hub/error-signature-vectors.json', import.meta.url), 'utf8'));

test('sig1 signatures and normalization match the shared vectors', async () => {
  for (const v of vectors.signatures) {
    assert.equal(normalize(v.input), v.normalized, v.name);
    assert.equal(await signature(v.input), v.signature, v.name);
  }
});

test('error-line extraction matches the shared vectors and stays within 300 bytes', () => {
  for (const v of vectors.extraction) {
    const line = extractErrorLine(v.note);
    assert.equal(line, v.error_line, v.name);
    if (line !== null) assert.ok(utf8Length(line) <= 300, v.name);
  }
});

test('similarity terms and scores match the shared vectors', () => {
  for (const v of vectors.similarity) {
    assert.deepEqual(terms(v.query), v.query_terms, v.name);
    assert.deepEqual(terms(v.entry), v.entry_terms, v.name);
    assert.equal(tokens(v.query).length, v.tokens, v.name);
    assert.equal(containment(terms(v.query), terms(v.entry)), v.score, v.name);
  }
});
