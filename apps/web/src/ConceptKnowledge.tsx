import { useEffect, useState } from 'react';
import { Icon } from './Icon';
import { all, api, ApiError, isCurrentContent, type Concept } from './api';
import { sourceHref, type SourceLocation } from './source-context';
import { conceptName, statusLabel } from './i18n';
import { SourceMarkdown } from './SourceMarkdown';

interface Evidence {
  id: string;
  chunkId: string;
  start: number;
  end: number;
  quote: string;
  reviewStatus: string;
  revision: number;
}
interface Relation {
  id: string;
  revision: number;
  fromConceptId: string;
  toConceptId: string;
  type: string;
  labels: { en?: string; vi?: string };
  claims: {
    id: string;
    origin: string;
    reviewStatus: string;
    evidenceIds: string[];
    note?: string;
    structural?: boolean;
  }[];
}

export function EvidenceView({
  evidenceId,
  npath,
  root,
  lang,
  onChanged,
  readOnly = false,
}: {
  evidenceId: string;
  npath: string;
  root: string;
  lang: string;
  onChanged: () => void;
  readOnly?: boolean;
}) {
  const [evidence, setEvidence] = useState<Evidence>(),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  useEffect(() => {
    const controller = new AbortController();
    api<Evidence>(`${npath}/evidence/${evidenceId}`, { signal: controller.signal })
      .then(setEvidence)
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [evidenceId]);
  const review = async (decision: string) => {
    if (!evidence) return;
    setBusy(true);
    setError('');
    try {
      setEvidence(
        await api(`${npath}/evidence/${evidence.id}/review`, {
          method: 'POST',
          revision: evidence.revision,
          body: { decision },
        }),
      );
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="evidence-view">
      {evidence ? (
        <>
          <blockquote>{evidence.quote}</blockquote>
          <div className="evidence-controls">
            <span className="status-badge">
              {c('Khớp trích dẫn', 'Quote matched')} · {statusLabel(lang, evidence.reviewStatus)}
            </span>
            <button
              className="text-button"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                setError('');
                try {
                  const point = await api<SourceLocation>(
                    `${npath}/evidence/${evidence.id}/location`,
                  );
                  location.hash = sourceHref(root, point);
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <Icon name="external-link" size={13} />
              {c('Mở đúng nguồn', 'Open source')}
            </button>
          </div>
          {!readOnly && (
            <div className="evidence-controls">
              <button
                className="secondary"
                disabled={busy || evidence.reviewStatus === 'accepted'}
                onClick={() => review('accepted')}
              >
                <Icon name="check" size={13} />
                {c('Chấp nhận trích dẫn', 'Accept quotation')}
              </button>
              <button
                className="secondary"
                disabled={busy || evidence.reviewStatus === 'rejected'}
                onClick={() => review('rejected')}
              >
                <Icon name="x" size={13} />
                {c('Từ chối', 'Reject')}
              </button>
            </div>
          )}
        </>
      ) : (
        <Icon name="loader-circle" className="spin" size={18} />
      )}
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export function ConceptKnowledge({
  concept,
  concepts,
  npath,
  root,
  lang,
  onChanged,
}: {
  concept: Concept;
  concepts: Concept[];
  npath: string;
  root: string;
  lang: string;
  onChanged: () => void;
}) {
  const [relations, setRelations] = useState<Relation[]>([]),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState<{ text: string; revision: number; lang: string }>();
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  useEffect(() => {
    const controller = new AbortController();
    all<Relation>(`${npath}/relations`, controller.signal)
      .then((r) =>
        setRelations(
          r.filter((r) => r.fromConceptId === concept.id || r.toConceptId === concept.id),
        ),
      )
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [concept.id, concept.revision]);
  const name = (id: string) => {
    const item = concepts.find((c) => c.id === id);
    return item ? conceptName(item, lang) || id : id;
  };
  const current = concept.contents.filter(isCurrentContent);
  const preferred =
    current.find((item) => item.id === concept.preferredContentId) ??
    current.find((item) => item.lang === lang) ??
    current[0];
  const generated = concept.contents.some((item) => item.study);
  useEffect(() => setEdit(undefined), [concept.id]);
  async function saveSummary() {
    if (!edit?.text.trim()) return;
    setBusy(true);
    setError('');
    try {
      await api(`${npath}/concepts/${concept.id}`, {
        method: 'PATCH',
        revision: edit.revision,
        body: { summary: edit.text.trim(), summaryLang: edit.lang },
      });
      setEdit(undefined);
      onChanged();
    } catch (err) {
      setError((err as Error).message);
      if (err instanceof ApiError && err.code === 'STALE_VERSION') onChanged();
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="concept-knowledge">
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      <section className="knowledge-content">
        {edit === undefined ? (
          <button
            className="secondary"
            onClick={() =>
              setEdit({
                text: preferred?.summary ?? '',
                revision: concept.revision,
                lang: preferred?.lang ?? lang,
              })
            }
          >
            {c('Sửa tóm tắt', 'Edit summary')}
          </button>
        ) : (
          <>
            <textarea
              aria-label={c('Tóm tắt', 'Summary')}
              value={edit.text}
              disabled={busy}
              maxLength={2000}
              onChange={(event) => setEdit({ ...edit, text: event.target.value })}
            />
            <div className="evidence-controls">
              <button
                className="primary"
                disabled={busy || !edit.text.trim()}
                onClick={() => void saveSummary()}
              >
                {c('Lưu tóm tắt', 'Save summary')}
              </button>
              <button
                className="secondary"
                disabled={busy}
                onClick={() => {
                  setEdit(undefined);
                  setError('');
                }}
              >
                {c('Hủy', 'Cancel')}
              </button>
            </div>
          </>
        )}
      </section>
      {!!concept.possibleDuplicateIds?.length && (
        <p>
          {c('Có thể trùng', 'Possible duplicates')} ·{' '}
          {concept.possibleDuplicateIds.map((id) => (
            <a key={id} href={`#${root}/c/${id}`}>
              {name(id)}{' '}
            </a>
          ))}
        </p>
      )}
      {concept.mentionEvidenceIds.length > 0 && (
        <section className="knowledge-content">
          <h3>{c('Vị trí được ghi nhận trong nguồn', 'Recorded source locations')}</h3>
          {concept.mentionEvidenceIds.map((evidenceId) => (
            <EvidenceView
              key={evidenceId}
              evidenceId={evidenceId}
              npath={npath}
              root={root}
              lang={lang}
              onChanged={onChanged}
              readOnly={generated}
            />
          ))}
        </section>
      )}
      {concept.contents.map((content) => (
        <article className="knowledge-content" key={content.id}>
          <header>
            <h3>{content.name}</h3>
            <span className="status-badge">
              {content.lang} · {statusLabel(lang, content.origin)} ·{' '}
              {content.study && content.reviewStatus === 'pending'
                ? c('Nháp', 'Draft')
                : statusLabel(lang, content.reviewStatus)}
            </span>
          </header>
          {content.needsSourceReview && (
            <p className="notice">
              {c(
                'Bản đã duyệt dùng nguồn cũ hoặc thiếu trích dẫn. Hãy đối chiếu với tài liệu hiện tại.',
                'This approved note cites an earlier version or lacks evidence. Check the current document.',
              )}
            </p>
          )}
          <SourceMarkdown
            value={[content.summary, content.study?.markdown].filter(Boolean).join('\n\n')}
          />
          {content.evidenceIds.map((evidenceId) => (
            <EvidenceView
              key={evidenceId}
              evidenceId={evidenceId}
              npath={npath}
              root={root}
              lang={lang}
              onChanged={onChanged}
              readOnly={!!content.study}
            />
          ))}
          {!content.study && content.origin !== 'user' && (
            <div className="evidence-controls">
              <button
                className="secondary"
                disabled={busy || content.reviewStatus === 'accepted'}
                onClick={async () => {
                  setBusy(true);
                  setError('');
                  try {
                    await api(`${npath}/concepts/${concept.id}/contents/${content.id}/review`, {
                      method: 'POST',
                      revision: concept.revision,
                      body: { decision: 'accepted' },
                    });
                    onChanged();
                  } catch (e) {
                    setError((e as Error).message);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                {c('Chấp nhận giải thích', 'Accept explanation')}
              </button>
              <button
                className="text-button"
                disabled={busy || content.reviewStatus === 'rejected'}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await api(`${npath}/concepts/${concept.id}/contents/${content.id}/review`, {
                      method: 'POST',
                      revision: concept.revision,
                      body: { decision: 'rejected' },
                    });
                    onChanged();
                  } catch (e) {
                    setError((e as Error).message);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                {c('Từ chối giải thích', 'Reject explanation')}
              </button>
            </div>
          )}
        </article>
      ))}
      {relations.length > 0 && <h3>{c('Quan hệ', 'Relationships')}</h3>}
      {relations.map((relation) => (
        <article className="knowledge-content" key={relation.id}>
          <h3>
            {name(relation.fromConceptId)} → {name(relation.toConceptId)}
          </h3>
          <p>
            {relation.type} ·{' '}
            {relation.labels[lang as 'vi' | 'en'] ?? relation.labels.vi ?? relation.labels.en}
          </p>
          {relation.claims.map((claim) => (
            <section className="relation-claim" key={claim.id}>
              <span className="status-badge">
                {claim.structural === undefined
                  ? `${statusLabel(lang, claim.origin)} · ${statusLabel(lang, claim.reviewStatus)}`
                  : claim.structural
                    ? c('Cấu trúc nguồn', 'Source structure')
                    : c('Suy luận', 'Inferred')}
              </span>
              {claim.note && <p>{claim.note}</p>}
              {claim.evidenceIds.map((evidenceId) => (
                <EvidenceView
                  key={evidenceId}
                  evidenceId={evidenceId}
                  npath={npath}
                  root={root}
                  lang={lang}
                  onChanged={onChanged}
                  readOnly={claim.structural !== undefined}
                />
              ))}
              {claim.structural === undefined && (
                <div className="evidence-controls">
                  {['accepted', 'rejected'].map((decision) => (
                    <button
                      className="secondary"
                      key={decision}
                      disabled={busy || claim.reviewStatus === decision}
                      onClick={async () => {
                        setBusy(true);
                        setError('');
                        try {
                          const updated = await api<Relation>(
                            `${npath}/relations/${relation.id}/claims/${claim.id}/review`,
                            { method: 'POST', revision: relation.revision, body: { decision } },
                          );
                          setRelations((current) =>
                            current.map((r) => (r.id === relation.id ? updated : r)),
                          );
                          onChanged();
                        } catch (e) {
                          setError((e as Error).message);
                        } finally {
                          setBusy(false);
                        }
                      }}
                    >
                      {decision === 'accepted'
                        ? c('Chấp nhận quan hệ', 'Accept relation')
                        : c('Từ chối quan hệ', 'Reject relation')}
                    </button>
                  ))}
                </div>
              )}
            </section>
          ))}
        </article>
      ))}
    </section>
  );
}
