import type { ExtractionDraft } from './extraction.ts';
import { incomingId } from './identity.ts';

export interface ChunkContext {
  text: string;
  sourceRevisionId: string;
  sourceStart: number;
}
export interface OverlapGroups {
  concepts: string[][];
  relations: string[][];
}

export function draftItems(draft: ExtractionDraft) {
  const concepts = draft.chunks.flatMap((chunk) =>
    chunk.output.concepts.map((concept, index) => ({
      ...concept,
      localId: incomingId(chunk.chunkId, index),
      chunkId: chunk.chunkId,
      lang: chunk.output.lang,
    })),
  );
  const relations = draft.chunks.flatMap((chunk) =>
    chunk.output.relations.map((relation, index) => ({
      ...relation,
      localId: `r_${incomingId(chunk.chunkId, index)}`,
      fromLocalId: incomingId(
        chunk.chunkId,
        chunk.output.concepts.findIndex((c) => c.localId === relation.fromLocalId),
      ),
      toLocalId: incomingId(
        chunk.chunkId,
        chunk.output.concepts.findIndex((c) => c.localId === relation.toLocalId),
      ),
      chunkId: chunk.chunkId,
      lang: chunk.output.lang,
    })),
  );
  return { concepts, relations };
}

function anchors(quotes: string[], chunk?: ChunkContext): string | undefined {
  if (!chunk || !quotes.length) return;
  const ranges: string[] = [];
  for (const quote of quotes) {
    const start = chunk.text.indexOf(quote);
    if (!quote || start < 0 || chunk.text.indexOf(quote, start + 1) !== -1) return;
    const absolute = chunk.sourceStart + Array.from(chunk.text.slice(0, start)).length;
    ranges.push(
      JSON.stringify([
        chunk.sourceRevisionId,
        absolute,
        absolute + Array.from(quote).length,
        quote,
      ]),
    );
  }
  return JSON.stringify([...new Set(ranges)].sort());
}

function repeatedAcrossChunks(items: { localId: string; chunkId: string; key?: string }[]) {
  const candidates = new Map<string, typeof items>();
  for (const item of items) {
    if (item.key) candidates.set(item.key, [...(candidates.get(item.key) ?? []), item]);
  }
  return [...candidates.values()]
    .filter(
      (group) =>
        group.length > 1 && new Set(group.map((item) => item.chunkId)).size === group.length,
    )
    .map((group) => group.map((item) => item.localId).sort())
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
}

// V1 is deliberately strict: equal names alone never prove the same occurrence.
// shortcut: paraphrases stay separate; add explicit incoming-to-incoming review before grouping them.
export function exactOverlapGroupsV1(
  draft: ExtractionDraft,
  chunks: Record<string, ChunkContext>,
): OverlapGroups {
  const raw = draftItems(draft);
  const meanings = new Map(
    raw.concepts.map((concept) => {
      const evidence = anchors(concept.evidenceQuotes, chunks[concept.chunkId]);
      return [
        concept.localId,
        evidence &&
          JSON.stringify([
            concept.lang,
            concept.name.normalize('NFC'),
            concept.summary.normalize('NFC'),
            concept.contentStatus,
            [
              ...new Set(
                concept.aliases.map((a) => JSON.stringify([a.lang, a.text.normalize('NFC')])),
              ),
            ].sort(),
            evidence,
          ]),
      ];
    }),
  );
  const incident = new Map<string, string[]>();
  const ambiguous = new Set<string>();
  for (const relation of raw.relations) {
    for (const [localId, otherId, direction] of [
      [relation.fromLocalId, relation.toLocalId, 'from'],
      [relation.toLocalId, relation.fromLocalId, 'to'],
    ]) {
      const evidence = anchors(relation.evidenceQuotes, chunks[relation.chunkId]);
      const key = JSON.stringify([
        direction,
        relation.type,
        relation.label.normalize('NFC'),
        relation.origin,
        meanings.get(otherId),
        evidence,
      ]);
      incident.set(localId, [...(incident.get(localId) ?? []), key]);
      // A context that cannot be anchored must not help collapse two meanings.
      if (!meanings.get(otherId) || !evidence) ambiguous.add(localId);
    }
  }
  const concepts = repeatedAcrossChunks(
    raw.concepts.map((concept) => ({
      ...concept,
      key:
        !ambiguous.has(concept.localId) && meanings.get(concept.localId)
          ? JSON.stringify([
              meanings.get(concept.localId),
              (incident.get(concept.localId) ?? []).sort(),
            ])
          : undefined,
    })),
  );
  const representatives = new Map(
    concepts.flatMap((group) => group.map((member) => [member, group[0]] as const)),
  );
  const relations = repeatedAcrossChunks(
    raw.relations.map((relation) => {
      const evidence = anchors(relation.evidenceQuotes, chunks[relation.chunkId]);
      return {
        ...relation,
        key:
          evidence &&
          JSON.stringify([
            representatives.get(relation.fromLocalId) ?? relation.fromLocalId,
            representatives.get(relation.toLocalId) ?? relation.toLocalId,
            relation.lang,
            relation.type,
            relation.label.normalize('NFC'),
            relation.origin,
            evidence,
          ]),
      };
    }),
  );
  return { concepts, relations };
}

export function applyOverlapGroups(draft: ExtractionDraft, groups: OverlapGroups) {
  const raw = draftItems(draft);
  const representatives = new Map(
    groups.concepts.flatMap((group) => group.map((member) => [member, group[0]] as const)),
  );
  const relationDuplicates = new Set(groups.relations.flatMap((group) => group.slice(1)));
  return {
    concepts: raw.concepts.filter(
      (c) => !representatives.has(c.localId) || representatives.get(c.localId) === c.localId,
    ),
    relations: raw.relations
      .filter((r) => !relationDuplicates.has(r.localId))
      .map((r) => ({
        ...r,
        fromLocalId: representatives.get(r.fromLocalId) ?? r.fromLocalId,
        toLocalId: representatives.get(r.toLocalId) ?? r.toLocalId,
      })),
    representatives,
  };
}
