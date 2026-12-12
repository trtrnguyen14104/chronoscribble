import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  parseExtraction,
  quoteAnchor,
  incomingId,
  identityKey,
} from '../packages/frontend-domain/extraction.ts';
import { extractionFixture as output } from './fixtures/extraction.ts';

test('untrusted extraction validates Unicode anchors, IDs, language, inference and hierarchy', () => {
  assert.throws(
    () =>
      parseExtraction(
        JSON.stringify({
          ...output,
          relations: [{ ...output.relations[0], label: 'one two three four five six seven' }],
        }),
        'MQTT uses a broker.',
        'en',
        false,
      ),
    (error) =>
      error instanceof Error &&
      error.message.includes('/relations/0/label') &&
      error.message.includes('received 7'),
  );
  assert.throws(
    () =>
      parseExtraction(
        JSON.stringify({ ...output, concepts: [{ ...output.concepts[0], localId: 'TOPSECRET' }] }),
        'MQTT uses a broker.',
        'en',
        false,
      ),
    (error) =>
      error instanceof Error &&
      error.message.includes('/concepts/0/localId') &&
      !error.message.includes('TOPSECRET'),
  );
  assert.deepEqual(quoteAnchor('😀 MQTT', 'MQTT'), { start: 2, end: 6, quote: 'MQTT' });
  assert.throws(() => quoteAnchor('MQTT MQTT', 'MQTT'), { code: 'EVIDENCE_AMBIGUOUS' });
  assert.throws(() => quoteAnchor('MQTT does not use HTTP.', 'MQTT uses HTTP.'), {
    code: 'EVIDENCE_MISMATCH',
  });
  assert.equal(
    parseExtraction(
      '\n```json\n' + JSON.stringify(output) + '\n```\n',
      'MQTT uses a broker.',
      'en',
      false,
    ).concepts.length,
    2,
  );
  assert.throws(
    () =>
      parseExtraction(
        JSON.stringify({ ...output, concepts: [output.concepts[0], output.concepts[0]] }),
        'MQTT uses a broker.',
        'en',
        false,
      ),
    { code: 'DUPLICATE_LOCAL_ID' },
  );
  assert.throws(() => parseExtraction(JSON.stringify(output), 'MQTT uses a broker.', 'vi', false), {
    code: 'OUTPUT_LANGUAGE_MISMATCH',
  });
  assert.throws(
    () =>
      parseExtraction(
        JSON.stringify({
          ...output,
          relations: [{ ...output.relations[0], origin: 'inferred', evidenceQuotes: [] }],
        }),
        'MQTT uses a broker.',
        'en',
        false,
      ),
    { code: 'INFERENCE_DISABLED' },
  );
  assert.notEqual(identityKey('C'), identityKey('C++'));
  assert.notEqual(identityKey('.NET'), identityKey('NET'));
  assert.equal(incomingId('chunk-a', 0).length <= 40, true);
  assert.notEqual(incomingId('chunk-a', 0), incomingId('chunk-b', 0));
  const reverse = { ...output.relations[0], fromLocalId: 'broker', toLocalId: 'mqtt' };
  assert.throws(
    () =>
      parseExtraction(
        JSON.stringify({
          ...output,
          relations: [output.relations[0], reverse].map((r) => ({ ...r, type: 'includes' })),
        }),
        'MQTT uses a broker.',
        'en',
        false,
      ),
    { code: 'INVALID_GRAPH' },
  );
  assert.equal(
    parseExtraction(
      JSON.stringify({ ...output, relations: [output.relations[0], reverse] }),
      'MQTT uses a broker.',
      'en',
      false,
    ).relations.length,
    2,
  );
});
