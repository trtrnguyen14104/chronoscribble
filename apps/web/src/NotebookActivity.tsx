import { useState } from 'react';
import type { Concept, Source, Preferences } from './api';
import { conceptName, translate } from './i18n';
import { Icon } from './Icon';
import { NodeIcon } from './NodeIcon';
import { SourceAnalysis, SourceAnalysisBadge, analysisIsActive } from './SourceAnalysis';
import { SourceMarkdown } from './SourceMarkdown';

export function NotebookActivity({
  review,
  root,
  npath,
  preferences,
  lang,
  sources,
  concepts,
  refresh,
}: {
  review: boolean;
  root: string;
  npath: string;
  preferences: Preferences;
  lang: 'vi' | 'en';
  sources: Source[];
  concepts: Concept[];
  refresh: () => void;
}) {
  const vi = lang === 'vi',
    t = translate(lang);
  const [selected, setSelected] = useState('');
  const documents = review ? sources.filter((source) => source.analysis?.reviewPending) : sources;
  const drafts = review
    ? concepts.filter((note) => note.contents.some((content) => content.reviewStatus === 'pending'))
    : [];
  const note = drafts.find((item) => item.id === selected) ?? (!selected ? drafts[0] : undefined);
  const draft = note?.contents.find((item) => item.reviewStatus === 'pending');
  const source =
    documents.find((doc) => doc.id === selected) ??
    documents.find((doc) => analysisIsActive(doc.analysis?.state)) ??
    documents[0];
  const status = (doc: Source) =>
    doc.analysis ? (
      <SourceAnalysisBadge analysis={doc.analysis} lang={lang} />
    ) : (
      t(
        doc.status === 'failed'
          ? 'failed'
          : doc.status === 'ready'
            ? 'ready'
            : doc.status === 'needs_ocr'
              ? 'needs_ocr'
              : 'processing',
      )
    );
  const title = (item: Concept) => conceptName(item, lang);
  const heading = review ? t('review') : t('activity');
  const empty = !documents.length && !drafts.length;
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>{heading}</h1>
          <p>
            {review
              ? vi
                ? 'Đối chiếu bản nháp với tài liệu gốc.'
                : 'Compare draft notes with their sources.'
              : vi
                ? 'Theo dõi quá trình nhập và phân tích tài liệu.'
                : 'Follow imports and analysis across this notebook.'}
          </p>
        </div>
        <a className="ink-button" href={'#' + root + (review ? '/documents' : '/review')}>
          <Icon name={review ? 'documents' : 'list-checks'} size={18} />
          {review ? t('documents') : t('review')}
        </a>
      </div>
      {empty ? (
        <div className="start-card">
          <Icon name={review ? 'checks' : 'pulse'} size={40} />
          <h2>
            {review
              ? vi
                ? 'Không có bản nháp cần duyệt.'
                : 'No drafts to review.'
              : t('noActivity')}
          </h2>
        </div>
      ) : (
        <div className="activity-view" data-review={review}>
          <aside>
            <h2>
              <Icon name={review ? 'list-checks' : 'clock-counter-clockwise'} size={20} />
              {review
                ? vi
                  ? 'Danh sách chờ duyệt'
                  : 'Draft outline'
                : vi
                  ? 'Tài liệu gần đây'
                  : 'Recent documents'}
            </h2>
            {drafts.map((item) => (
              <button
                key={item.id}
                aria-pressed={note === item}
                onClick={() => setSelected(item.id)}
              >
                <span className="disc">
                  <NodeIcon item={{ id: item.id, label: title(item), kind: 'concept' }} />
                </span>
                <strong>{title(item)}</strong>
                <Icon name="caret-right" size={16} />
              </button>
            ))}
            {documents.map((doc) => (
              <button
                key={doc.id}
                aria-pressed={!note && source === doc}
                onClick={() => setSelected(doc.id)}
              >
                <span className="disc">
                  <Icon name={doc.kind === 'pdf' ? 'file-pdf' : 'file-text'} size={19} />
                </span>
                <span>
                  <strong>{doc.title}</strong>
                  <small>{status(doc)}</small>
                </span>
                <Icon name="caret-right" size={16} />
              </button>
            ))}
          </aside>
          <article>
            {note && draft ? (
              <>
                <div className="row-heading">
                  <h2>
                    <NodeIcon item={{ id: note.id, label: title(note), kind: 'concept' }} />
                    {title(note)}
                  </h2>
                  <span className="status-badge">
                    {vi ? 'Nháp' : 'Draft'} · {draft.lang.toUpperCase()}
                  </span>
                </div>
                <h3>{vi ? 'Tóm tắt đề xuất' : 'Proposed summary'}</h3>
                <SourceMarkdown value={draft.summary} preview />
                <a className="primary" href={'#' + root + '/c/' + note.id}>
                  {vi ? 'Xem ghi chú và trích dẫn' : 'Open note and evidence'}
                  <Icon name="arrow-up-right" size={16} />
                </a>
              </>
            ) : (
              source && (
                <>
                  <h2>
                    <Icon name="activity" size={20} />
                    {vi ? 'Tiến độ phân tích' : 'Analysis progress'}
                  </h2>
                  <div className="row-heading">
                    <h3>{source.title}</h3>
                    {status(source)}
                  </div>
                  {source.status === 'ready' && (
                    <SourceAnalysis
                      key={source.id}
                      id={source.id}
                      npath={npath}
                      root={root}
                      lang={lang}
                      preferences={preferences}
                      onStarted={refresh}
                      onChanged={refresh}
                    />
                  )}
                  <a className="secondary" href={'#' + root + '/s/' + source.id}>
                    {vi ? 'Mở tài liệu' : 'Open document'}
                    <Icon name="arrow-up-right" size={16} />
                  </a>
                </>
              )
            )}
          </article>
        </div>
      )}
    </>
  );
}
