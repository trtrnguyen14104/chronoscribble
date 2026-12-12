import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  sourceHref,
  parseSourceTarget,
  selectionOffsets,
  rememberReturnContext,
  readReturnContext,
  type ReturnContext,
} from '../apps/web/src/source-context.ts';

test('source links parse immutable UUIDs and code-point ranges, rejecting ambiguous or malformed locations', () => {
  const point = {
    sourceId: crypto.randomUUID(),
    sourceRevisionId: crypto.randomUUID(),
    chunkId: crypto.randomUUID(),
    start: 2,
    end: 6,
  };
  const link = sourceHref('/n/notebook', point);
  assert.deepEqual(parseSourceTarget(link.split('?')[1]), {
    sourceRevisionId: point.sourceRevisionId,
    chunkId: point.chunkId,
    start: 2,
    end: 6,
    contextId: undefined,
  });
  assert.deepEqual(parseSourceTarget(''), {});
  assert.deepEqual(parseSourceTarget(`revision=${point.sourceRevisionId}`), {
    sourceRevisionId: point.sourceRevisionId,
  });
  for (const bad of [
    `revision=bad`,
    `revision=${point.sourceRevisionId}&chunk=${point.chunkId}`,
    `revision=${point.sourceRevisionId}&chunk=${point.chunkId}&start=-1&end=4`,
    `revision=${point.sourceRevisionId}&chunk=${point.chunkId}&start=4&end=2`,
    `revision=${point.sourceRevisionId}&chunk=${point.chunkId}&start=2.5&end=4`,
    `revision=${point.sourceRevisionId}&chunk=${point.chunkId}&start=2&end=99999999999999999999`,
    `revision=${point.sourceRevisionId}&revision=${point.sourceRevisionId}`,
  ])
    assert.throws(() => parseSourceTarget(bad));
});

test('chunk-relative code points restore exact UTF-16 selection with emoji and reject wrong chunk context', () => {
  const text = '😀 x MQTT and Publish/Subscribe.';
  const chunk = { text: 'x MQTT and Publish/Subscribe.', sourceStart: 2 };
  const offsets = selectionOffsets(text, chunk, 2, 6);
  assert.equal(text.slice(offsets.start, offsets.end), 'MQTT');
  assert.deepEqual(offsets, { start: 5, end: 9 });
  assert.throws(() => selectionOffsets(text, chunk, 0, 999));
  assert.throws(() => selectionOffsets(text, { ...chunk, sourceStart: 0 }, 2, 6));
});

test('return context is bounded tab UI state, scoped to notebook, without quote text or external navigation', () => {
  const values = new Map<string, string>([['chronoscribble-csrf', 'keep']]);
  const storage = {
    get length() {
      return values.size;
    },
    key: (index: number) => [...values.keys()][index] ?? null,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => {
      values.set(key, value);
    },
    removeItem: (key: string) => {
      values.delete(key);
    },
  };
  const context: ReturnContext = {
    notebookId: crypto.randomUUID(),
    sourceId: crypto.randomUUID(),
    sourceRevisionId: crypto.randomUUID(),
    chunkId: crypto.randomUUID(),
    start: 1,
    end: 6,
    windowScrollY: 1234.5,
    readerScrollTop: 67,
    readerPageTop: 300,
  };
  const token = rememberReturnContext(context, storage);
  assert.deepEqual(readReturnContext(token, context.notebookId, storage), context);
  assert.equal(readReturnContext(token, crypto.randomUUID(), storage), undefined);
  assert.equal(
    readReturnContext('https://outside.invalid', context.notebookId, storage),
    undefined,
  );
  storage.setItem(
    `chronoscribble-return:${token}`,
    JSON.stringify({ ...context, windowScrollY: -1 }),
  );
  assert.equal(readReturnContext(token, context.notebookId, storage), undefined);
  storage.setItem(`chronoscribble-return:${token}`, '{bad');
  assert.equal(readReturnContext(token, context.notebookId, storage), undefined);
  for (let i = 0; i < 30; i++) rememberReturnContext(context, storage);
  assert.equal(
    [...values.keys()].filter((key) => key.startsWith('chronoscribble-return:')).length,
    20,
  );
  assert.equal(values.get('chronoscribble-csrf'), 'keep');
});
