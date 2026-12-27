import { useMemo, type MouseEventHandler } from 'react';
import {
  documentOutline,
  type OutlineSection,
} from '../../../packages/frontend-domain/document-outline';
import type { Chunk, Concept } from './api';
import { conceptName } from './i18n';
import { sourceHref } from './source-context';

export function DocumentOutline({
  text,
  kind,
  chunks,
  concepts,
  root,
  sourceId,
  revisionId,
  lang,
  onJump,
}: {
  text: string;
  kind: string;
  chunks: Chunk[];
  concepts: Concept[];
  root: string;
  sourceId: string;
  revisionId: string;
  lang: 'vi' | 'en';
  onJump: MouseEventHandler<HTMLAnchorElement>;
}) {
  const sections = useMemo(() => documentOutline(text, kind), [text, kind]);
  const ordered: OutlineSection[] = [];
  function collect(items: OutlineSection[]) {
    for (const item of items) {
      ordered.push(item);
      collect(item.children);
    }
  }
  collect(sections);

  const names = new Map(concepts.map((item) => [item.id, conceptName(item, lang)]));
  const grouped = new Map<number | undefined, Map<string, { title: string; href: string }>>();
  const href = (chunkId: string, start: number, end: number) =>
    '#' + sourceHref(root, { sourceId, sourceRevisionId: revisionId, chunkId, start, end });
  // Overlapping chunks may carry the same anchor. Keep one link per concept in each section.
  for (const chunk of chunks) {
    for (const evidence of chunk.reviewedConcepts ?? []) {
      const title = names.get(evidence.conceptId);
      if (!title) continue;
      const start = chunk.sourceStart + evidence.start;
      const section = ordered.findLast((item) => item.start <= start);
      const links = grouped.get(section?.start) ?? new Map();
      if (!links.has(evidence.conceptId)) {
        links.set(evidence.conceptId, {
          title,
          href: href(chunk.id, evidence.start, evidence.end),
        });
        grouped.set(section?.start, links);
      }
    }
  }
  if (!sections.length && !grouped.size) return null;

  function conceptLinks(sectionStart?: number) {
    const items = grouped.get(sectionStart);
    return (
      items && (
        <ul className="outline-concepts">
          {[...items].map(([id, item]) => (
            <li key={id}>
              <a
                href={item.href}
                onClick={onJump}
                title={lang === 'vi' ? 'Mở trích dẫn' : 'Open quotation'}
              >
                {item.title}
              </a>
            </li>
          ))}
        </ul>
      )
    );
  }

  function sectionLinks(items: OutlineSection[]) {
    return (
      <ol className="outline-sections">
        {items.map((section) => {
          const chunk =
            chunks.find(
              (item) => item.sourceStart <= section.start && item.sourceEnd >= section.end,
            ) ??
            chunks.find(
              (item) => item.sourceStart <= section.start && item.sourceEnd > section.start,
            );
          return (
            <li key={section.start}>
              {chunk ? (
                <a
                  onClick={onJump}
                  href={href(
                    chunk.id,
                    section.start - chunk.sourceStart,
                    Math.min(section.end, chunk.sourceEnd) - chunk.sourceStart,
                  )}
                >
                  {section.title}
                </a>
              ) : (
                section.title
              )}
              {conceptLinks(section.start)}
              {section.children.length > 0 && sectionLinks(section.children)}
            </li>
          );
        })}
      </ol>
    );
  }

  const label = lang === 'vi' ? 'Mục lục tài liệu' : 'Document outline';
  return (
    <nav className="reader-tip document-outline" aria-label={label}>
      <h2>{label}</h2>
      {conceptLinks()}
      {sections.length > 0 && sectionLinks(sections)}
    </nav>
  );
}
