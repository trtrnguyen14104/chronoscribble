import { test } from 'node:test';
import assert from 'node:assert/strict';
import { normalizeText, splitText, searchKey, hash } from './helpers/prototype-text.ts';

test('normalization preserves Vietnamese, negation and code point chunk offsets', () => {
  const text = normalizeText('Không dùng MQTT.\r\n😀 C++\u0000');
  assert.equal(text, 'Không dùng MQTT.\n😀 C++');
  const chunks = splitText(text, 12, 2),
    points = Array.from(text);
  for (const c of chunks) assert.equal(c.text, points.slice(c.start, c.end).join(''));
  assert.equal(chunks.at(-1)!.end, points.length);
  const reconstructed = chunks
    .map((c, i) =>
      Array.from(c.text)
        .slice(i ? chunks[i - 1].end - c.start : 0)
        .join(''),
    )
    .join('');
  assert.equal(reconstructed, text);
  assert.notEqual(hash(text), hash(text + ' '));
});

test('search folding is independent of canonical identity and retains punctuation', () => {
  assert.equal(searchKey('Đăng ký'), 'dang ky');
  assert.notEqual(searchKey('C++'), searchKey('C'));
  assert.notEqual(searchKey('.NET'), searchKey('NET'));
});
