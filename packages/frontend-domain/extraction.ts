import { AppError, requireValue, ajv, apiId } from '../contracts/index.ts';
export { incomingId, identityKey } from './identity.ts';
const extractionValidator = ajv.getSchema(new URL('extraction.schema.json', apiId).href)!;

export interface ExtractedConcept {
  localId: string;
  name: string;
  aliases: { text: string; lang: 'vi' | 'en' }[];
  summary: string;
  contentStatus: 'mentioned_only' | 'explained';
  evidenceQuotes: string[];
}
export interface ExtractedRelation {
  fromLocalId: string;
  toLocalId: string;
  type: 'includes' | 'prerequisite' | 'leads_to' | 'alternative' | 'uses' | 'other';
  label: string;
  origin: 'stated' | 'inferred';
  evidenceQuotes: string[];
}
export interface Extraction {
  schemaVersion: 2;
  lang: 'vi' | 'en';
  coverage: 'complete' | 'partial' | 'no_concepts';
  warnings: string[];
  concepts: ExtractedConcept[];
  relations: ExtractedRelation[];
}
export interface ExtractionDraft {
  kind: 'extraction';
  jobId: string;
  sourceRevisionIds: string[];
  chunks: { chunkId: string; output: Extraction }[];
  failedChunkIds: string[];
  complete: boolean;
}
export function quoteAnchor(text: string, quote: string) {
  const first = text.indexOf(quote);
  requireValue(
    first >= 0,
    422,
    'EVIDENCE_MISMATCH',
    'A quotation was not found in the source chunk.',
  );
  requireValue(
    text.indexOf(quote, first + 1) < 0,
    422,
    'EVIDENCE_AMBIGUOUS',
    'A quotation occurs more than once. This chunk requires a more specific quotation.',
  );
  return {
    start: Array.from(text.slice(0, first)).length,
    end: Array.from(text.slice(0, first + quote.length)).length,
    quote,
  };
}

export function parseExtraction(
  raw: string,
  text: string,
  outputLang: 'vi' | 'en',
  allowInferred: boolean,
): Extraction {
  let json = raw.trim();
  for (const opening of ['```json\n', '```\n'])
    if (json.startsWith(opening) && json.endsWith('\n```'))
      json = json.slice(opening.length, -4).trim();
  let output: Extraction;
  try {
    output = JSON.parse(json);
  } catch {
    throw new AppError(
      422,
      'INVALID_MODEL_OUTPUT',
      'The model did not return a complete JSON object.',
    );
  }
  if (!extractionValidator(output))
    throw new AppError(
      422,
      'INVALID_MODEL_OUTPUT',
      'The model output does not match extraction schema v2: ' +
        extractionValidator.errors
          ?.slice(0, 5)
          .map((error) => `${error.instancePath || '/'} ${error.message}`)
          .join('; '),
    );
  requireValue(
    output.lang === outputLang,
    422,
    'OUTPUT_LANGUAGE_MISMATCH',
    'The model output language differs from the requested language.',
  );
  const ids = new Set<string>();
  for (const [index, concept] of output.concepts.entries()) {
    requireValue(
      !ids.has(concept.localId),
      422,
      'DUPLICATE_LOCAL_ID',
      'Concept local IDs must be unique within each chunk.',
    );
    ids.add(concept.localId);
    const nameWords = concept.name.trim().split(/\s+/).length;
    requireValue(
      concept.name.trim() && nameWords <= 8,
      422,
      'INVALID_MODEL_OUTPUT',
      `/concepts/${index}/name must have 1–8 whitespace-separated words (received ${nameWords}).`,
    );
    requireValue(
      concept.summary.trim(),
      422,
      'INVALID_MODEL_OUTPUT',
      `/concepts/${index}/summary cannot be blank.`,
    );
    for (const quote of concept.evidenceQuotes) quoteAnchor(text, quote);
  }
  for (const [index, relation] of output.relations.entries()) {
    requireValue(
      ids.has(relation.fromLocalId) &&
        ids.has(relation.toLocalId) &&
        relation.fromLocalId !== relation.toLocalId,
      422,
      'INVALID_GRAPH',
      'A relation has a missing or self-referencing endpoint.',
    );
    const labelWords = relation.label.trim().split(/\s+/).length;
    requireValue(
      relation.label.trim() && labelWords <= 6,
      422,
      'INVALID_MODEL_OUTPUT',
      `/relations/${index}/label must have 1–6 whitespace-separated words (received ${labelWords}). Shorten this label without changing its meaning.`,
    );
    requireValue(
      allowInferred || relation.origin !== 'inferred',
      422,
      'INFERENCE_DISABLED',
      'Inferred relations were not requested.',
    );
    for (const quote of relation.evidenceQuotes) quoteAnchor(text, quote);
  }
  assertAcyclic(
    output.relations.filter((r) => r.type === 'includes').map((r) => [r.fromLocalId, r.toLocalId]),
  );
  return output;
}

export function assertAcyclic(edges: string[][]) {
  const graph = new Map<string, string[]>(),
    visiting = new Set<string>(),
    done = new Set<string>();
  for (const [from, to] of edges) graph.set(from, [...(graph.get(from) ?? []), to]);
  const visit = (node: string) => {
    requireValue(
      !visiting.has(node),
      422,
      'INVALID_GRAPH',
      'The includes hierarchy contains a cycle.',
    );
    if (done.has(node)) return;
    visiting.add(node);
    for (const next of graph.get(node) ?? []) visit(next);
    visiting.delete(node);
    done.add(node);
  };
  for (const node of graph.keys()) visit(node);
}

export function outputLanguage(text: string, requested: 'vi' | 'en' | 'auto'): 'vi' | 'en' {
  if (requested !== 'auto') return requested;
  const letters = text.match(/\p{L}/gu) ?? [];
  const latin = text.match(/\p{Script=Latin}/gu) ?? [];
  requireValue(
    letters.length > 0 && latin.length / letters.length > 0.75,
    422,
    'UNSUPPORTED_LANGUAGE',
    'Choose Vietnamese or English explicitly for this source.',
  );
  // shortcut: heuristic language detection, replace after vi/en/mixed gold runs at G-02.
  const vietnamese =
    text.match(/[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]/giu)
      ?.length ?? 0;
  return vietnamese > Math.max(1, letters.length * 0.01) ? 'vi' : 'en';
}
