import { useEffect, useId, useState } from 'react';
import type { AnalysisBlockReason } from '../../../packages/contracts/types.generated.ts';
import { api, type Job, type Preferences, type Source } from './api';
import { AnimatedCircularProgressBar } from './GraphEffects';
import { sourceHref } from './source-context';

type Missing = {
  chunkId: string;
  index: number;
  code: string;
  sections: string[];
  unclassified?: { start: number; end: number; text: string; context?: string }[];
};
type OutlineEntry = {
  id: string;
  parentId: string | null;
  label: string;
  chunkId: string;
  start: number;
  end: number;
  needsReview: boolean;
};
type Analysis = {
  job: Job | null;
  canAnalyze: boolean;
  blockedReason?: AnalysisBlockReason;
  missing?: Missing[];
  replacing?: boolean;
  canRecoverStructure?: boolean;
  sourceDrafts?: boolean;
  sourceDraftsOutdated?: boolean;
  ambiguousRelations?: number;
  semanticEngine?: 'jev' | 'llm';
  semanticRevisionId?: string;
  semanticCandidates?: 'embedding' | 'lexical';
  publishedNotes?: number;
  timings?: { prepareMs: number; decideMs: number; writeMs: number };
  usage?: { requests: number; inputTokens: number; outputTokens: number; unreported: number };
  interruptedStage?: 'boundary' | 'content' | 'identity' | 'relation' | 'writing';
  draftOutline?: { sourceRevisionId: string; entries: OutlineEntry[]; warnings: string[] };
  estimate: {
    chunks: number;
    inputTokens: number;
    outputTokens: number;
    remote: boolean;
    decisionEngine?: 'jev' | 'llm';
    inputByStage?: Record<'boundary' | 'content' | 'identity' | 'relation' | 'writing', number>;
    confirmationRequired: boolean;
  };
};

export const analysisIsActive = (state?: string) =>
  state === 'queued' || state === 'running' || state === 'cancel_requested';

function analysisLabel(state: string, stage: string, lang: string) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  if (state === 'queued') return c('Đang chờ phân tích', 'Analysis queued');
  if (state === 'cancel_requested') return c('Đang dừng phân tích', 'Stopping analysis');
  if (state === 'running') {
    if (stage === 'classify') return c('Đang xác định chủ đề', 'Classifying topic');
    if (stage === 'structure') return c('Đang dựng dàn ý tài liệu', 'Recovering document outline');
    if (stage === 'semantic_decisions') return c('Đang phân nhóm các ý', 'Grouping ideas');
    if (stage === 'semantic_boundary') return c('Đang tách chủ đề', 'Finding topic boundaries');
    if (stage === 'semantic_content') return c('Đang phân loại nội dung', 'Classifying content');
    if (stage === 'semantic_identity') return c('Đang đối chiếu các ý', 'Matching ideas');
    if (stage === 'semantic_relation')
      return c('Đang xác định quan hệ', 'Identifying relationships');
    if (stage === 'semantic_writing') return c('Đang viết ghi chú', 'Writing study notes');
    if (stage === 'retry') return c('Đang thử lại đoạn hiện tại', 'Retrying current chunk');
    return c('Đang phân tích', 'Analyzing');
  }
  if (state === 'failed') return c('Phân tích bị gián đoạn', 'Analysis interrupted');
  if (state === 'canceled') return c('Đã hủy phân tích', 'Analysis canceled');
  return c('Đã phân tích', 'Analysis complete');
}

export function SourceAnalysisBadge({
  analysis,
  lang,
}: {
  analysis?: Source['analysis'];
  lang: string;
}) {
  if (!analysis) return null;
  const { state, progress } = analysis;
  const incomplete =
    !analysisIsActive(state) && progress.total && progress.completed < progress.total;
  const label = incomplete
    ? lang === 'vi'
      ? 'Phân tích thiếu'
      : 'Incomplete analysis'
    : analysisLabel(state, progress.stage, lang);
  return (
    <span className="status-badge analysis-badge" role="status" data-state={state}>
      {label}
      {analysisIsActive(state) && !!progress.total && ` · ${progress.completed}/${progress.total}`}
    </span>
  );
}

export function SourceAnalysis({
  id,
  npath,
  root,
  lang,
  preferences,
  onStarted,
  onChanged,
}: {
  id: string;
  npath: string;
  root: string;
  lang: string;
  preferences?: Pick<Preferences, 'outputLang' | 'allowInferred'>;
  onStarted: () => void;
  onChanged: () => void;
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const path = `${npath}/sources/${id}/analysis`;
  const noticeId = useId();
  const [result, setResult] = useState<Analysis>();
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let lastProgress: number | undefined;
    let lastSourceDrafts: boolean | undefined;
    async function load() {
      try {
        const data = await api<Analysis>(path, { signal: controller.signal });
        if (controller.signal.aborted) return;
        if (
          lastProgress !== undefined &&
          (lastProgress !== data.job?.progress.completed || lastSourceDrafts !== data.sourceDrafts)
        )
          onChanged();
        lastProgress = data.job?.progress.completed;
        lastSourceDrafts = data.sourceDrafts;
        setResult(data);
        if (analysisIsActive(data.job?.state)) timer = setTimeout(load, 950);
      } catch (err) {
        if (!controller.signal.aborted) setError((err as Error).message);
      }
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [path, reload]);

  const job = result?.job;
  const estimate = result?.estimate;
  const usage = result?.usage;
  const timings = result?.timings;
  const missing = result?.missing ?? [];
  const unresolved = missing.reduce((total, item) => total + (item.unclassified?.length ?? 0), 0);
  const [limit, setLimit] = useState(12);
  useEffect(() => setLimit(12), [id, job?.id]);
  const stages = {
    boundary: c('Tách chủ đề', 'Topic boundaries'),
    content: c('Phân loại nội dung', 'Content classification'),
    identity: c('Gom nhóm ý', 'Grouping ideas'),
    relation: c('Xác định quan hệ', 'Finding relationships'),
    writing: c('Viết ghi chú', 'Writing notes'),
  };
  const sharedError =
    result?.semanticEngine &&
    missing.length &&
    missing.every((item) => item.code === missing[0].code)
      ? missing[0].code
      : undefined;
  const active = job && analysisIsActive(job.state);
  const confirmEstimate = () =>
    !estimate?.confirmationRequired ||
    window.confirm(
      c(
        'Xác nhận chạy phân tích với số token ước lượng đang hiển thị?',
        'Run analysis with the displayed token estimate?',
      ),
    );
  async function perform(action: 'start' | 'retry' | 'reanalyze' | 'cancel' | 'source') {
    if (
      action === 'reanalyze' &&
      !window.confirm(
        c(
          'Phân tích lại từ bản đã lưu? Các đoạn cũ được giữ đến khi có kết quả mới đầy đủ.',
          'Reanalyze the saved document? Existing chunks remain until a complete replacement is available.',
        ),
      )
    )
      return;
    if (action !== 'cancel' && action !== 'source' && !confirmEstimate()) return;
    setBusy(true);
    setError('');
    try {
      const outline =
        result?.canRecoverStructure && (action === 'start' || action === 'reanalyze')
          ? { structureOptions: { extractConcepts: true } }
          : {};
      const endpoint =
        action === 'cancel'
          ? `/jobs/${job?.id}/cancel`
          : action === 'start'
            ? `${npath}/extractions`
            : `${path}/${action === 'source' ? 'retry' : action}`;
      const updated = await api<Job>(endpoint, {
        method: 'POST',
        key: crypto.randomUUID(),
        body:
          action === 'cancel'
            ? {}
            : action === 'start'
              ? {
                  sourceIds: [id],
                  outputLang: preferences?.outputLang ?? 'auto',
                  allowInferred: preferences?.allowInferred ?? false,
                  confirmEstimate: true,
                  ...outline,
                }
              : action === 'source'
                ? { sourceOnly: true }
                : { confirmEstimate: true, ...outline },
      });
      if (result) setResult({ ...result, job: updated });
      setReload((value) => value + 1);
      if (action !== 'cancel') onStarted();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const reasons: Record<string, string> = {
    MODEL_TIMEOUT: c('Mô hình phản hồi quá thời hạn', 'Model timed out'),
    MODEL_RATE_LIMIT: c('Tạm vượt giới hạn lượt gọi', 'Temporarily rate limited'),
    MODEL_QUOTA: c('Đã hết quota', 'Quota exhausted'),
    MODEL_NETWORK_ERROR: c('Lỗi kết nối', 'Network error'),
    MODEL_LOCAL_OFFLINE: c('Máy chủ mô hình cục bộ chưa chạy', 'Local model server unavailable'),
    MODEL_PROVIDER_BUSY: c('Nhà cung cấp đang quá tải', 'Provider is overloaded'),
    MODEL_UNAVAILABLE: c('Nhà cung cấp trả lỗi máy chủ', 'Provider returned a server error'),
    MODEL_KEY_REJECTED: c('Nhà cung cấp từ chối quyền truy cập', 'Provider denied access'),
    MODEL_NOT_FOUND: c('Không tìm thấy mô hình', 'Model not found'),
    MODEL_OUTPUT_INVALID: c('Phản hồi không hợp lệ', 'Invalid model response'),
    MODEL_OUTPUT_TRUNCATED: c('Phản hồi bị cắt', 'Truncated model response'),
    MODEL_EVIDENCE_INVALID: c('Trích dẫn không hợp lệ', 'Invalid quotation'),
    MODEL_NODE_INVALID: c('Node không hợp lệ', 'Invalid node'),
    MODEL_RELATION_INVALID: c('Cạnh không hợp lệ', 'Invalid relation'),
    COVERAGE_INCOMPLETE: result?.semanticEngine
      ? c('Còn đoạn hoặc ghi chú cần kiểm tra', 'Some passages or notes still need review')
      : c('Còn mục chưa có trích dẫn', 'Some sections lack a cited node'),
    NOT_PROCESSED: c('Chưa xử lý', 'Not processed'),
  };
  const title =
    !active && missing.length
      ? result?.semanticEngine
        ? c('Phân tích chưa hoàn tất', 'Analysis incomplete')
        : c(
            `Phân tích thiếu ${missing.length}/${estimate?.chunks} đoạn`,
            `Incomplete analysis · ${missing.length}/${estimate?.chunks} chunks`,
          )
      : job
        ? analysisLabel(job.state, job.progress.stage, lang)
        : result?.canAnalyze
          ? c('Sẵn sàng phân tích', 'Ready to analyze')
          : result?.blockedReason === 'document_access_required'
            ? c(
                'Model đã xác minh. Bật phân tích trong Cài đặt.',
                'Model verified. Enable analysis in Settings.',
              )
            : c('Phân tích tài liệu', 'Document analysis');

  return (
    <section className="source-analysis" aria-label={c('Phân tích tài liệu', 'Document analysis')}>
      <div className="source-analysis-bar">
        {active && (
          <AnimatedCircularProgressBar
            label={c('Tiến trình phân tích', 'Analysis progress')}
            completed={job.progress.completed}
            total={job.progress.total ?? 0}
          />
        )}
        <div role="status">
          <strong>{title}</strong>
          {!active && result?.publishedNotes !== undefined && (
            <small>
              {c(
                `${result.publishedNotes} ghi chú đang có trong đồ thị`,
                `${result.publishedNotes} notes in the graph`,
              )}
            </small>
          )}
          {!active && sharedError && (
            <small>
              {reasons[sharedError] ?? sharedError}
              {result?.interruptedStage && ' · ' + stages[result.interruptedStage]}
              {sharedError === 'MODEL_QUOTA' &&
                c(
                  '. Kiểm tra hạn mức trước khi thử lại.',
                  '. Check your provider quota before retrying.',
                )}
            </small>
          )}
          {job?.state === 'canceled' && missing.length > 0 && (
            <small>{analysisLabel(job.state, job.progress.stage, lang)}</small>
          )}
          {result?.replacing && (
            <small>{c('Đang chờ thay kết quả cũ', 'Existing results awaiting replacement')}</small>
          )}
          {result?.sourceDrafts && (
            <small>{c('Đã có bản nháp từ tài liệu', 'Source-backed drafts available')}</small>
          )}
          {result?.semanticEngine && (
            <small>
              {c('Phân tích theo ý thử nghiệm', 'Experimental idea analysis')} ·{' '}
              {result.semanticEngine === 'jev' ? 'Jev' : 'LLM'}
            </small>
          )}
          {active && !!job.progress.total && (
            <small>
              {job.progress.completed}/{job.progress.total}{' '}
              {job.progress.stage === 'semantic_writing'
                ? c('ghi chú đã kiểm tra', 'notes validated')
                : [
                      'semantic_boundary',
                      'semantic_content',
                      'semantic_identity',
                      'semantic_relation',
                    ].includes(job.progress.stage)
                  ? c('lượt đã xử lý', 'batches processed')
                  : c('đoạn đã xử lý', 'chunks processed')}
            </small>
          )}
          {!active && usage && timings && (
            <small>
              {c('Lần chạy này', 'This run')} · {usage.requests} {c('lượt gọi', 'requests')} ·{' '}
              {c('Chuẩn bị', 'Preparation')} {(timings.prepareMs / 1000).toFixed(1)}s ·{' '}
              {c('Phân loại', 'Decisions')} {(timings.decideMs / 1000).toFixed(1)}s ·{' '}
              {c('Viết', 'Writing')} {(timings.writeMs / 1000).toFixed(1)}s
              {usage.requests > usage.unreported && (
                <>
                  {' · '}
                  {usage.inputTokens.toLocaleString()} {c('token vào', 'input tokens')} ·{' '}
                  {usage.outputTokens.toLocaleString()} {c('token ra', 'output tokens')}
                </>
              )}
              {usage.unreported > 0 &&
                c(
                  ` · ${usage.unreported} lượt chưa có số liệu token`,
                  ` · ${usage.unreported} requests without token counts`,
                )}
            </small>
          )}
          {!!estimate?.remote && (!usage || estimate.confirmationRequired) && (
            <>
              <small>
                {estimate.chunks} {c('đoạn', 'chunks')} · {c('Ước lượng', 'Estimated')}{' '}
                {estimate.inputTokens.toLocaleString()} {c('token đầu vào và', 'input tokens and')}{' '}
                {estimate.outputTokens.toLocaleString()} {c('token đầu ra', 'output tokens')}
              </small>
              {estimate.inputByStage && !active && (
                <details>
                  <summary>{c('Token đầu vào theo bước', 'Input tokens by stage')}</summary>
                  {(Object.keys(stages) as Array<keyof typeof stages>).map((stage) => {
                    const tokens = estimate.inputByStage?.[stage];
                    if (!tokens) return null;
                    const engine =
                      stage === 'writing' || estimate.decisionEngine === 'llm' ? 'LLM' : 'Jev';
                    return (
                      <div key={stage}>
                        {stages[stage]} · {engine} · {tokens.toLocaleString()}
                      </div>
                    );
                  })}
                  <small>
                    {c(
                      'Ước lượng từ phần đầu tài liệu cho một lần phân tích đầy đủ, chưa tính thử lại và so sánh với tài liệu khác.',
                      'Based on the start of the document for one full pass. Retries and comparisons with other documents are excluded.',
                    )}
                  </small>
                </details>
              )}
            </>
          )}
        </div>
        {active ? (
          <button className="secondary" disabled={busy} onClick={() => void perform('cancel')}>
            {c('Hủy phân tích', 'Cancel analysis')}
          </button>
        ) : result?.canAnalyze ? (
          <div className="evidence-controls">
            {missing.length > 0 && (
              <button className="secondary" disabled={busy} onClick={() => void perform('retry')}>
                {c('Thử lại các đoạn lỗi', 'Retry incomplete chunks')}
              </button>
            )}
            <button
              className="secondary"
              disabled={busy}
              aria-describedby={result.canRecoverStructure ? noticeId : undefined}
              onClick={() => void perform(job ? 'reanalyze' : 'start')}
            >
              {job ? c('Phân tích lại', 'Reanalyze') : c('Phân tích', 'Analyze')}
            </button>
          </div>
        ) : (
          result?.blockedReason && (
            <a
              className="secondary"
              href={`#/settings?${new URLSearchParams({ section: 'access', returnTo: `${root}/s/${id}` })}`}
            >
              {result.blockedReason === 'document_access_required'
                ? c('Mở cài đặt phân tích', 'Open analysis settings')
                : c('Thiết lập quyền phân tích', 'Configure analysis access')}
            </a>
          )
        )}
      </div>
      {!active &&
        missing.length > 0 &&
        !result?.semanticEngine &&
        (!result?.sourceDrafts || result.sourceDraftsOutdated) && (
          <button className="secondary" disabled={busy} onClick={() => void perform('source')}>
            {result?.sourceDraftsOutdated
              ? c('Cập nhật node từ tài liệu', 'Refresh nodes from source')
              : c('Dựng node từ tài liệu', 'Build nodes from source')}
          </button>
        )}
      {result?.canRecoverStructure && !active && (
        <p className="source-classifier-notice" id={noticeId}>
          {c(
            'Jev đang bật. Phân tích sẽ gửi trích đoạn cho Jev để dựng dàn ý, phân loại, gom ý và xác định quan hệ. Bước dựng dàn ý có thể phát sinh thêm yêu cầu ngoài ước tính.',
            'Jev is enabled. Analysis sends excerpts to Jev to recover the outline, classify and group ideas and identify relationships. Outline recovery may add requests beyond the estimate.',
          )}
        </p>
      )}
      {result?.draftOutline && (
        <DraftOutline outline={result.draftOutline} sourceId={id} root={root} lang={lang} />
      )}
      {result?.semanticCandidates === 'lexical' && (
        <small>
          {c(
            'Ứng viên được tìm theo từ khóa. Chưa có mô hình embedding cục bộ.',
            'Candidates were found by keywords. The local embedding model is unavailable.',
          )}
        </small>
      )}
      {!active && result?.semanticRevisionId && unresolved > 0 && (
        <details className="unresolved-passages">
          <summary>
            {c('Chưa phân loại', 'Unclassified')} ({unresolved})
          </summary>
          <ul>
            {missing
              .flatMap((item) => (item.unclassified ?? []).map((unit) => ({ unit, item })))
              .slice(0, limit)
              .map(({ item, unit }) => (
                <li key={`${item.chunkId}:${unit.start}`}>
                  <small>
                    {c('Đoạn', 'Chunk')} {item.index + 1}
                    {unit.context && ' · ' + unit.context}
                  </small>
                  <a
                    href={`#${sourceHref(root, {
                      sourceId: id,
                      sourceRevisionId: result.semanticRevisionId!,
                      chunkId: item.chunkId,
                      start: unit.start,
                      end: unit.end,
                    })}`}
                  >
                    {unit.text}
                  </a>
                </li>
              ))}
          </ul>
          {unresolved > limit && (
            <button className="secondary" onClick={() => setLimit(limit + 12)}>
              {c('Xem thêm', 'Show more')} ({unresolved - limit})
            </button>
          )}
        </details>
      )}
      {(error || job?.error) && <p role="alert">{error || job?.error?.message}</p>}
      {!!result?.ambiguousRelations && (
        <p role="status">
          {c(
            `${result.ambiguousRelations} quan hệ có đầu mút khớp với nhiều node. Các node đã được lưu.`,
            `${result.ambiguousRelations} relationships had ambiguous endpoints. Their nodes were saved.`,
          )}
        </p>
      )}
      {!active && !sharedError && missing.length > 0 && (
        <ul>
          {missing.map((item) => (
            <li key={item.chunkId}>
              {c('Đoạn', 'Chunk')} {item.index + 1} · {reasons[item.code] ?? item.code}
              {!!item.sections.length && <small> · {item.sections.join(', ')}</small>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function DraftOutline({
  outline,
  sourceId,
  root,
  lang,
}: {
  outline: NonNullable<Analysis['draftOutline']>;
  sourceId: string;
  root: string;
  lang: string;
}) {
  const ids = new Set(outline.entries.map(({ id }) => id));
  const children = new Map<string | null, OutlineEntry[]>();
  for (const entry of outline.entries) {
    const parent = entry.parentId && ids.has(entry.parentId) ? entry.parentId : null;
    const items = children.get(parent) ?? [];
    items.push(entry);
    children.set(parent, items);
  }
  function branch(parent: string | null) {
    const items = children.get(parent);
    if (!items?.length) return null;
    return (
      <ol className="outline-sections">
        {items.map((entry) => (
          <li key={entry.id}>
            <a
              href={`#${sourceHref(root, { ...entry, sourceId, sourceRevisionId: outline.sourceRevisionId })}`}
            >
              {entry.label}
            </a>
            {entry.needsReview && <small> · {lang === 'vi' ? 'Cần xem' : 'Needs review'}</small>}
            {branch(entry.id)}
          </li>
        ))}
      </ol>
    );
  }
  return (
    <details className="source-draft-outline" open>
      <summary>{lang === 'vi' ? 'Dàn ý nháp' : 'Draft outline'}</summary>
      {outline.warnings.length > 0 && (
        <p role="status">
          {lang === 'vi'
            ? 'Một phần đánh giá cần xem lại hoặc chạy lại.'
            : 'Some judgments need review or another run.'}
        </p>
      )}
      {children.size ? (
        branch(null)
      ) : (
        <p>
          {lang === 'vi'
            ? 'Chưa tìm thấy tiêu đề hoặc ranh giới rõ.'
            : 'No clear headings or boundaries found.'}
        </p>
      )}
    </details>
  );
}
