import { useEffect, useState, type ReactNode } from 'react';
import { all, type Chunk, type Preferences, type Source } from './api';
import { NoteMarkdown } from './NoteMarkdown';
import { SourceAnalysis } from './SourceAnalysis';
import { joinSourceChunks } from './source-context';

const blockBreak = /(\n[ \t]*\n+)/;
const cells = (row: string) =>
  row
    .trim()
    .replace(/^\||(?<!\\)\|$/g, '')
    .split(/(?<!\\)\|/)
    .map((cell) => cell.trim().replace(/\\([\\|])/g, '$1'));

function table(block: string) {
  const [first, delimiter, ...lines] = block.trimEnd().split('\n');
  if (!first.includes('|') || !delimiter || /^ {4}|^\t/.test(first)) return;
  if (/^(?: {4}|\t| {0,3}-[ \t])/.test(delimiter)) return;
  const headers = cells(first);
  const markers = cells(delimiter);
  if (headers.length !== markers.length || !markers.every((marker) => /^:?-+:?$/.test(marker)))
    return;
  if (
    lines.some((line) =>
      /^(?: {4}|\t| {0,3}(?:#{1,6}\s|`{3,}|~{3,}|>|[-+*]\s|\d+[.)]\s))/.test(line),
    )
  )
    return;
  const rows = lines.map(cells);
  const added = rows.reduce((total, row) => total + Math.max(0, headers.length - row.length), 0);
  // Match the ingestion parser's limit on synthesized cells from short rows.
  if (added > 0x10000) return;
  return { headers, rows: rows.map((row) => headers.map((_, column) => row[column] ?? '')) };
}

export const hasSourceMarkdown = (value: string) =>
  /^ {0,3}(?:#{1,6} +\S|`{3,}|~{3,}|[-+*] +\S|\d+[.)] +\S|\| *:?-{3,})/m.test(value) ||
  value.split(blockBreak).some((block) => Boolean(table(block)));

export function SourceMarkdown({ value, preview = false }: { value: string; preview?: boolean }) {
  const parts: ReactNode[] = [];
  let prose = '';
  let fence = '';
  for (const block of value.split(blockBreak)) {
    const grid = !fence && table(block);
    if (grid) {
      const { headers, rows } = grid;
      if (prose.trim())
        parts.push(<NoteMarkdown key={parts.length} value={prose} preview={preview} />);
      prose = '';
      parts.push(
        <div
          className="source-table"
          role={preview ? undefined : 'region'}
          aria-label={preview ? undefined : headers.join(' · ')}
          tabIndex={preview ? undefined : 0}
          key={parts.length}
        >
          <table>
            <thead>
              <tr>
                {headers.map((header, column) => (
                  <th key={column} scope="col">
                    <NoteMarkdown value={header} preview={preview} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, position) => (
                <tr key={position}>
                  <th scope="row">
                    <NoteMarkdown value={row[0]} preview={preview} />
                  </th>
                  {row.slice(1).map((cell, column) => (
                    <td key={column}>
                      <NoteMarkdown value={cell} preview={preview} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    for (const marker of block.matchAll(/^ {0,3}(`{3,}|~{3,})(.*)$/gm)) {
      if (!fence) fence = marker[1];
      else if (marker[1].startsWith(fence) && !marker[2].trim()) fence = '';
    }
    prose += block;
  }
  if (prose.trim()) parts.push(<NoteMarkdown key={parts.length} value={prose} preview={preview} />);
  return parts;
}

export function SourceReading({
  source,
  root,
  npath,
  lang,
  preferences,
  onChanged,
}: {
  source: Source & { activeRevisionId: string };
  root: string;
  npath: string;
  lang: string;
  preferences?: Preferences;
  onChanged: () => void;
}) {
  const [chunks, setChunks] = useState<Chunk[]>();
  const [error, setError] = useState('');
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  useEffect(() => {
    const controller = new AbortController();
    all<Chunk>(
      `${npath}/sources/${source.id}/revisions/${source.activeRevisionId}/chunks`,
      controller.signal,
    )
      .then((items) => {
        if (!controller.signal.aborted) setChunks(items);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [npath, source.id, source.activeRevisionId]);

  return (
    <section className="source-reading" aria-label={c('Nội dung tài liệu', 'Document content')}>
      <header>
        <h2>{source.title}</h2>
        <a href={`#${root}/s/${source.id}`}>{c('Mở tài liệu gốc', 'Open original document')}</a>
      </header>
      {error ? (
        <p role="alert">{error}</p>
      ) : !chunks ? (
        <p role="status">{c('Đang tải nội dung…', 'Loading document…')}</p>
      ) : (
        <>
          <SourceAnalysis
            id={source.id}
            npath={npath}
            root={root}
            lang={lang}
            preferences={preferences}
            onStarted={onChanged}
            onChanged={onChanged}
          />
          <div className="source-prose">
            <SourceMarkdown value={joinSourceChunks(chunks)} />
          </div>
        </>
      )}
    </section>
  );
}
