import type { ExtractionDraft, Extraction } from '../../packages/frontend-domain/extraction.ts';
import type { ChunkContext } from '../../packages/frontend-domain/overlap.ts';
import { extractionFixture } from './extraction.ts';

export const overlapText =
  '😀'.repeat(100) + 'x'.repeat(1000) + 'MQTT uses a broker.' + ' tail'.repeat(60);
export function overlapFixture() {
  const points = Array.from(overlapText);
  const chunks: Record<string, ChunkContext> = {
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa': {
      text: points.slice(0, 1200).join(''),
      sourceStart: 0,
      sourceRevisionId: 'revision-a',
    },
    'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb': {
      text: points.slice(1080).join(''),
      sourceStart: 1080,
      sourceRevisionId: 'revision-a',
    },
  };
  const draft: ExtractionDraft = {
    kind: 'extraction',
    jobId: 'job-a',
    sourceRevisionIds: ['revision-a'],
    chunks: Object.keys(chunks).map((chunkId) => ({
      chunkId,
      output: structuredClone(extractionFixture) as Extraction,
    })),
    failedChunkIds: [],
    complete: true,
  };
  return { draft, chunks };
}
