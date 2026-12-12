import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ajv, defaults, openapi, validate } from '../packages/contracts/index.ts';
import { classifierPresets } from '../packages/contracts/classifier-connection.ts';
import { outputTokenLimits } from '../packages/contracts/types.generated.ts';

test('Draft 2020-12 validators resolve domain and API references offline', () => {
  const api = openapi;
  for (const name of Object.keys(api.components.schemas)) {
    assert.ok(
      ajv.getSchema(
        `https://specs.example.invalid/ai-notebook/v2/openapi.json#/components/schemas/${name}`,
      ),
      name,
    );
  }
  const validator = ajv.getSchema(
    'https://specs.example.invalid/ai-notebook/v2/extraction.schema.json',
  )!;
  assert.equal(
    validator({
      schemaVersion: 2,
      lang: 'en',
      coverage: 'no_concepts',
      warnings: [],
      concepts: [],
      relations: [],
    }),
    true,
  );
  assert.equal(
    validator({
      schemaVersion: 2,
      lang: 'en',
      coverage: 'complete',
      warnings: [],
      concepts: [],
      relations: [],
      tools: ['shell'],
    }),
    false,
  );
});

test('the published contract has unique operations and one model settings resource', () => {
  const operations = Object.values(openapi.paths).flatMap((methods: any) =>
    Object.values(methods).map((op: any) => op.operationId),
  );
  assert.equal(new Set(operations).size, operations.length);
  assert.ok(Object.keys(openapi.paths).every((path) => !path.startsWith('/extensions/')));
  const paths = openapi.paths;
  assert.equal(paths['/settings/model'].get.operationId, 'getModelSettingsV2');
  for (const settings of paths['/settings/model'].patch.requestBody.content['application/json']
    .schema.oneOf)
    assert.deepEqual(settings.properties.classifierConnection, {
      $ref: '#/components/schemas/ClassifierConnection',
    });
  const classifier = { $ref: '#/components/schemas/ClassifierConnection' };
  for (const [preset, { models }] of Object.entries(classifierPresets)) {
    for (const model of models) {
      const connection = {
        preset,
        model,
        ...(preset === 'cloudflare' ? { accountId: 'a'.repeat(32) } : {}),
      };
      assert.equal(validate(classifier, connection), true, preset);
    }
  }
  assert.equal(validate(classifier, { preset: 'cloudflare', model: 'typesafe/jev' }), false);
  assert.deepEqual(outputTokenLimits, defaults.modelConnection.outputTokens);
  assert.equal(paths['/notebooks/{notebookId}/extractions'].post.operationId, 'analyzeSources');
  assert.equal(
    paths['/notebooks/{notebookId}/extractions/{jobId}/commit'].post.operationId,
    'commitExtraction',
  );
});
