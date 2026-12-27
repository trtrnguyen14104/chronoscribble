import { useState } from 'react';
import type { Concept, Source, Topic } from './api';
import { conceptName, translate } from './i18n';
import { Icon } from './Icon';
import { NodeIcon } from './NodeIcon';
import { SourceAnalysisBadge } from './SourceAnalysis';
import { CoverArt, tints, topicColorIndex } from './Library';

export function NotebookPages({
  section,
  root,
  lang,
  sources,
  topics,
  concepts,
  onTopic,
  onConcept,
  onDelete,
}: {
  section: string;
  root: string;
  lang: 'vi' | 'en';
  sources: Source[];
  topics: Topic[];
  concepts: Concept[];
  onTopic: (topic?: Topic, parent?: string) => void;
  onConcept: () => void;
  onDelete: (s: Source) => void;
}) {
  const vi = lang === 'vi',
    t = translate(lang);
  const [filter, setFilter] = useState(0);
  const [topic, setTopic] = useState('');
  const [page, setPage] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const isTopic = section === 'topics',
    isConcept = section === 'concepts';
  const heading = isTopic ? t('topics') : isConcept ? t('concepts') : t('documents');
  const subtitle = isTopic
    ? t('topicDescription')
    : isConcept
      ? vi
        ? 'Mở khái niệm để xem ghi chú và bằng chứng.'
        : 'Open a concept to see its notes and evidence.'
      : vi
        ? 'Mở tài liệu để đọc hoặc xem trích dẫn.'
        : 'Open a source to read it or follow its citations.';
  const name = (item: Concept) => conceptName(item, lang);
  const topicFor = (id: string) =>
    topics.filter((item) =>
      isConcept ? item.conceptIds.includes(id) : item.sourceIds.includes(id),
    );
  const attention = (s: Source) =>
    s.status === 'failed' || s.status === 'needs_ocr' || s.analysis?.state === 'failed';
  const documents = sources.filter((s) => !topic || topicFor(s.id).some((t) => t.id === topic));
  const notes = concepts.filter((note) => !topic || topicFor(note.id).some((t) => t.id === topic));
  const state = (note: Concept) =>
    note.contents.some((x) => x.reviewStatus === 'pending')
      ? 2
      : note.contentStatus === 'explained'
        ? 1
        : 3;
  const labels = isConcept
    ? [
        vi ? 'Tất cả' : 'All',
        vi ? 'Đã duyệt' : 'Reviewed',
        vi ? 'Nháp' : 'Draft',
        vi ? 'Chỉ đề cập' : 'Mentioned only',
      ]
    : [vi ? 'Tất cả' : 'All', vi ? 'Chưa xếp' : 'Unfiled', vi ? 'Cần xử lý' : 'Needs attention'];
  const groups = isConcept
    ? labels.map((_, i) => notes.filter((n) => !i || state(n) === i))
    : [documents, documents.filter((d) => !topicFor(d.id).length), documents.filter(attention)];
  const rows = groups[filter];
  const currentPage = Math.min(page, Math.max(0, Math.ceil(rows.length / 8) - 1));
  const sliced = rows.slice(currentPage * 8, currentPage * 8 + 8);
  const [selected, setSelected] = useState('');
  const current = topics.find((item) => item.id === selected) ?? topics[0];
  const groupTopics = topics.filter((item) => (item.parentId ?? '') === (current?.id ?? ''));
  const scoped =
    filter === 1
      ? concepts.filter((note) => current?.conceptIds.includes(note.id))
      : sources.filter((source) => current?.sourceIds.includes(source.id));
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>{heading}</h1>
          <p>{subtitle}</p>
        </div>
        {isTopic ? (
          <button className="ink-button" onClick={() => onTopic()}>
            <Icon name="folder-add" size={18} />
            {t('newTopic')}
          </button>
        ) : isConcept ? (
          <button className="ink-button" onClick={onConcept}>
            <Icon name="add" size={18} />
            {t('newConcept')}
          </button>
        ) : (
          <a className="ink-button" href={'#' + root + '/topics'}>
            <Icon name="folders" size={17} />
            {t('topics')}
          </a>
        )}
      </div>
      {isTopic ? (
        current ? (
          <>
            <div
              className="topic-banner"
              style={{ background: tints[topicColorIndex(current.id)] }}
            >
              <div>
                <label>
                  {t('topics')}
                  <select value={current.id} onChange={(e) => setSelected(e.target.value)}>
                    {topics.map((tp) => (
                      <option key={tp.id} value={tp.id}>
                        {tp.name}
                      </option>
                    ))}
                  </select>
                </label>
                <h2>
                  <NodeIcon
                    item={{ kind: 'topic', label: current.name, id: current.id }}
                    size={26}
                  />
                  {current.name}
                </h2>
                <div className="banner-actions">
                  <a className="secondary" href={'#' + root + '/t/' + current.id}>
                    <Icon name="graph" size={16} />
                    {vi ? 'Xem nhánh' : 'Explore branch'}
                  </a>
                  <button className="secondary" onClick={() => onTopic(current)}>
                    <Icon name="pencil" size={16} />
                    {t('edit')}
                  </button>
                  <button className="secondary" onClick={() => onTopic(undefined, current.id)}>
                    <Icon name="folder-add" size={16} />
                    {vi ? 'Chủ đề con' : 'New subtopic'}
                  </button>
                </div>
              </div>
              <CoverArt />
            </div>
            <div className="segmented">
              {[
                t('documents') + ' ' + current.sourceIds.length,
                t('concepts') + ' ' + current.conceptIds.length,
                t('topics') + ' ' + groupTopics.length,
              ].map((label, i) => (
                <button
                  key={label}
                  className={filter === i ? 'selected' : ''}
                  onClick={() => setFilter(i)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="records topic-records">
              {(filter === 2 ? groupTopics : scoped).map((item) => {
                const label =
                  'title' in item ? item.title : 'name' in item ? item.name : name(item);
                return (
                  <a
                    key={item.id}
                    href={
                      '#' +
                      root +
                      '/' +
                      (filter === 2 ? 't' : filter === 1 ? 'c' : 's') +
                      '/' +
                      item.id
                    }
                  >
                    <NodeIcon
                      item={{
                        id: item.id,
                        label,
                        kind: filter === 2 ? 'topic' : filter === 1 ? 'concept' : 'source',
                      }}
                    />
                    {label}
                    <Icon name="arrow-up-right" size={18} />
                  </a>
                );
              })}
              {!(filter === 2 ? groupTopics : scoped).length && <p>{t('noResults')}</p>}
            </div>
          </>
        ) : (
          <p>{t('noTopics')}</p>
        )
      ) : (
        <>
          <div className="row-heading">
            <div className="segmented">
              {labels.map((label, i) => (
                <button
                  className={filter === i ? 'selected' : ''}
                  key={label}
                  onClick={() => {
                    setFilter(i);
                    setPage(0);
                  }}
                >
                  {label} {groups[i].length}
                </button>
              ))}
            </div>
            <button
              className="secondary"
              aria-expanded={expanded}
              onClick={() => setExpanded(!expanded)}
            >
              <Icon name="sliders-horizontal" size={16} />
              {vi ? 'Bộ lọc' : 'Filter'}
            </button>
          </div>
          {expanded && (
            <label>
              {t('topics')}
              <select
                value={topic}
                onChange={(e) => {
                  setTopic(e.target.value);
                  setPage(0);
                }}
              >
                <option value="">{labels[0]}</option>
                {topics.map((tp) => (
                  <option key={tp.id} value={tp.id}>
                    {tp.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="records">
            <div className="record record-head">
              <span>{t('name')}</span>
              <span>{t('topics')}</span>
              <span>{vi ? 'Trạng thái' : 'Status'}</span>
              <span>
                {isConcept ? (vi ? 'Trích dẫn' : 'Citations') : vi ? 'Ngày thêm' : 'Added'}
              </span>
            </div>
            {sliced.map((item) => {
              const doc = 'title' in item ? item : null;
              const label = 'title' in item ? item.title : name(item);
              const memberships = topicFor(item.id)
                .map((tp) => tp.name)
                .join(', ');
              return (
                <div className="record" key={item.id}>
                  <a href={'#' + root + (doc ? '/s/' : '/c/') + item.id}>
                    <span className="record-title">
                      <span className="disc">
                        {doc ? (
                          <Icon name={doc.kind === 'pdf' ? 'file-pdf' : 'file-text'} size={20} />
                        ) : (
                          <NodeIcon item={{ id: item.id, label, kind: 'concept' }} />
                        )}
                      </span>
                      <span>
                        <strong>{label}</strong>
                        <small>
                          {'title' in item
                            ? item.kind.toUpperCase()
                            : item.aliases
                                .filter((a) => a.accepted)
                                .map((a) => a.text)
                                .join(', ')}
                        </small>
                      </span>
                    </span>
                    <span>{memberships || (vi ? 'Chưa xếp' : 'Unfiled')}</span>
                    <span>
                      {doc ? (
                        doc.analysis ? (
                          <SourceAnalysisBadge analysis={doc.analysis} lang={lang} />
                        ) : (
                          <span className="status-badge" data-state={doc.status}>
                            {t(
                              doc.status === 'ready'
                                ? 'ready'
                                : doc.status === 'failed'
                                  ? 'failed'
                                  : doc.status === 'needs_ocr'
                                    ? 'needs_ocr'
                                    : 'processing',
                            )}
                          </span>
                        )
                      ) : (
                        'contents' in item && (
                          <span
                            className="status-badge"
                            data-state={state(item) === 1 ? 'ready' : 'pending'}
                          >
                            {labels[state(item)]}
                          </span>
                        )
                      )}
                    </span>
                    {doc ? (
                      <time>{new Date(doc.addedAt).toLocaleDateString(lang)}</time>
                    ) : (
                      'contents' in item && (
                        <span>
                          {
                            new Set(
                              item.contents
                                .flatMap((x) => x.evidenceIds)
                                .concat(item.mentionEvidenceIds),
                            ).size
                          }
                        </span>
                      )
                    )}
                  </a>
                  {doc ? (
                    <button
                      className="icon-button delete-action"
                      aria-label={t('deleteSource') + ' ' + label}
                      onClick={() => onDelete(doc)}
                    >
                      <Icon name="trash" size={17} />
                    </button>
                  ) : (
                    <Icon name="arrow-up-right" size={16} />
                  )}
                </div>
              );
            })}
            {!rows.length && section === 'documents' && !sources.length && (
              <div className="empty">
                <h2>{t('start')}</h2>
                <p>{t('emptyDocs')}</p>
              </div>
            )}
            {!rows.length && (section !== 'documents' || !!sources.length) && (
              <p>{t('noResults')}</p>
            )}
          </div>
          {!!rows.length && (
            <div className="record-pages">
              <span>
                {currentPage * 8 + 1}–{currentPage * 8 + sliced.length} / {rows.length}
              </span>
              <button
                className="icon-button"
                disabled={!currentPage}
                onClick={() => setPage(currentPage - 1)}
                aria-label={vi ? 'Trang trước' : 'Previous page'}
              >
                <Icon name="caret-left" size={16} />
              </button>
              <button
                className="icon-button"
                disabled={(currentPage + 1) * 8 >= rows.length}
                onClick={() => setPage(currentPage + 1)}
                aria-label={vi ? 'Trang sau' : 'Next page'}
              >
                <Icon name="caret-right" size={16} />
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}
