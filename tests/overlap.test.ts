import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  exactOverlapGroupsV1,
  applyOverlapGroups,
  draftItems,
} from '../packages/frontend-domain/overlap.ts';
import { overlapFixture } from './fixtures/overlap.ts';

test('overlap grouping uses absolute Unicode anchors and exact context, independent of chunk/local-ID order', () => {
  const { draft, chunks } = overlapFixture();
  const groups = exactOverlapGroupsV1(draft, chunks);
  assert.equal(groups.concepts.length, 2);
  assert.equal(groups.relations.length, 1);
  const input = applyOverlapGroups(draft, groups);
  assert.equal(input.concepts.length, 2);
  assert.equal(input.relations.length, 1);
  assert.ok(input.concepts.some((c) => c.localId === input.relations[0].fromLocalId));
  assert.ok(input.concepts.some((c) => c.localId === input.relations[0].toLocalId));
  const reordered = structuredClone(draft);
  reordered.chunks.reverse();
  // IDs returned by a model are chunk-local and must not influence identity.
  for (const chunk of reordered.chunks) {
    chunk.output.concepts[0].localId = 'new_mqtt';
    chunk.output.concepts[1].localId = 'new_broker';
    chunk.output.relations[0].fromLocalId = 'new_mqtt';
    chunk.output.relations[0].toLocalId = 'new_broker';
  }
  assert.deepEqual(exactOverlapGroupsV1(reordered, chunks), groups);
  const swapped = structuredClone(draft);
  swapped.chunks[1].output.concepts.reverse();
  const swappedInput = applyOverlapGroups(swapped, exactOverlapGroupsV1(swapped, chunks));
  assert.equal(swappedInput.concepts.length, 2);
  assert.equal(swappedInput.relations.length, 1);
  assert.equal(
    swappedInput.concepts.find((c) => c.localId === swappedInput.relations[0].fromLocalId)?.name,
    'MQTT',
  );
  assert.equal(
    swappedInput.concepts.find((c) => c.localId === swappedInput.relations[0].toLocalId)?.name,
    'Broker',
  );
  const untrusted = structuredClone(draft);
  untrusted.chunks[1].output.concepts[0].evidenceQuotes = ['fabricated'];
  assert.equal(exactOverlapGroupsV1(untrusted, chunks).concepts.length, 0);
  assert.equal(exactOverlapGroupsV1(draft, {}).concepts.length, 0);
});

test('same names, aliases or quotations never collapse different meanings, revisions, occurrences or relation directions', () => {
  for (const difference of [
    'name',
    'summary',
    'alias',
    'lang',
    'status',
    'revision',
    'occurrence',
    'quote',
    'direction',
    'label',
    'origin',
    'missing_relation',
    'ambiguous_within_chunk',
  ]) {
    const { draft, chunks } = overlapFixture();
    const second = draft.chunks[1],
      concept = second.output.concepts[0];
    if (difference === 'name') concept.name = 'mqtt';
    else if (difference === 'summary') concept.summary = 'MQTT does not require a broker.';
    else if (difference === 'alias') concept.aliases.push({ text: 'MQTT protocol', lang: 'en' });
    else if (difference === 'lang') second.output.lang = 'vi';
    else if (difference === 'status') concept.contentStatus = 'mentioned_only';
    else if (difference === 'revision') chunks[second.chunkId].sourceRevisionId = 'revision-b';
    else if (difference === 'occurrence') chunks[second.chunkId].sourceStart += 5000;
    else if (difference === 'quote') chunks[second.chunkId].text += 'MQTT uses a broker.';
    else if (difference === 'direction')
      [second.output.relations[0].fromLocalId, second.output.relations[0].toLocalId] = [
        'broker',
        'mqtt',
      ];
    else if (difference === 'label') second.output.relations[0].label = 'does not use';
    else if (difference === 'origin') second.output.relations[0].origin = 'inferred';
    else if (difference === 'missing_relation') second.output.relations = [];
    else {
      for (const chunk of draft.chunks) {
        chunk.output.relations = [];
        chunk.output.concepts.push({
          ...structuredClone(chunk.output.concepts[0]),
          localId: 'second_meaning',
        });
      }
    }
    const groups = exactOverlapGroupsV1(draft, chunks);
    assert.equal(
      groups.concepts.some((group) => group.includes(draftItems(draft).concepts[0].localId)),
      false,
      difference,
    );
    assert.equal(groups.relations.length, 0, difference);
    assert.deepEqual(
      exactOverlapGroupsV1({ ...draft, chunks: [...draft.chunks].reverse() }, chunks),
      groups,
      difference,
    );
  }
  for (const [left, right] of [
    ['C', 'C++'],
    ['C++', 'C#'],
    ['.NET', 'NET'],
    ['REST', 'rest'],
    ['Publish/Subscribe', 'Xuất bản/Đăng ký'],
  ]) {
    const { draft, chunks } = overlapFixture();
    draft.chunks[0].output.concepts[0].name = left;
    draft.chunks[1].output.concepts[0].name = right;
    assert.equal(exactOverlapGroupsV1(draft, chunks).concepts.length, 0, `${left}/${right}`);
  }
});
