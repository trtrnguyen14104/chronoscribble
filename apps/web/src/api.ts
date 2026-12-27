export type Automation = Pick<Preferences, 'autoAnalyze' | 'autoGroup' | 'autoCreateTopics'>;
export interface Notebook {
  id: string;
  name: string;
  revision: number;
  graphRevision: number;
  updatedAt: string;
  automation: Automation;
}
export interface Source {
  id: string;
  notebookId: string;
  title: string;
  kind: string;
  status: string;
  activeRevisionId?: string;
  addedAt: string;
  revision: number;
  url?: string;
  analysis?: Pick<Job, 'state' | 'progress'> & { reviewPending: boolean };
}
export interface Topic {
  id: string;
  name: string;
  parentId?: string;
  sourceIds: string[];
  conceptIds: string[];
  revision: number;
}
export interface ClaimState {
  origin: string;
  reviewStatus: string;
  verificationStatus?: 'unverified';
  lifecycleStatus?: 'active' | 'superseded' | 'unavailable';
  evidenceIds: string[];
}
export interface Concept {
  id: string;
  names: { vi?: string; en?: string };
  userNote: string;
  contentStatus: string;
  revision: number;
  suggestedSourceIds: string[];
  mentionEvidenceIds: string[];
  preferredContentId?: string;
  possibleDuplicateIds?: string[];
  contents: (ClaimState & {
    id: string;
    lang: string;
    name: string;
    summary: string;
    needsSourceReview?: boolean;
    study?: { kind: string; level: number; markdown: string };
  })[];
  aliases: { text: string; lang?: string; accepted: boolean }[];
}
export function isCurrentContent(content: Concept['contents'][number]) {
  return !content.needsSourceReview && content.reviewStatus !== 'rejected';
}
export interface Chunk {
  id: string;
  sourceRevisionId: string;
  text: string;
  index: number;
  sourceStart: number;
  sourceEnd: number;
  locator?: { pdf?: PdfRange[] };
  reviewedConcepts?: { conceptId: string; start: number; end: number }[];
}
export type PdfRange = {
  page: number;
  start: number;
  end: number;
  box?: number[];
  warning?: 'PDF_TABLE_AMBIGUOUS';
};
export interface Job {
  id: string;
  notebookId?: string;
  state: string;
  kind: string;
  createdAt: string;
  error?: { code: string; message: string };
  progress: { stage: string; completed: number; total?: number };
}
export interface Preferences {
  uiLang: 'vi' | 'en';
  outputLang: 'vi' | 'en' | 'auto';
  revision: number;
  autoAnalyze: boolean;
  autoGroup: boolean;
  autoCreateTopics: boolean;
  allowInferred: boolean;
}

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(message: string, code: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export async function api<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    revision?: number;
    key?: string;
    signal?: AbortSignal;
    binary?: boolean;
  } = {},
): Promise<T> {
  const method = options.method ?? 'GET';
  const response = await fetch(`/api/v1${path}`, {
    method,
    credentials: 'same-origin',
    signal: options.signal,
    headers: {
      ...(options.body !== undefined
        ? { 'Content-Type': options.binary ? 'application/octet-stream' : 'application/json' }
        : {}),
      ...(method !== 'GET'
        ? { 'X-CSRF-Token': sessionStorage.getItem('chronoscribble-csrf') ?? '' }
        : {}),
      ...(options.revision !== undefined ? { 'If-Match': `"${options.revision}"` } : {}),
      ...(method === 'POST' ? { 'Idempotency-Key': options.key ?? crypto.randomUUID() } : {}),
    },
    body:
      options.body === undefined
        ? undefined
        : options.binary
          ? (options.body as Blob)
          : JSON.stringify(options.body),
  });
  if (response.status === 204) return undefined as T;
  const body = await response.json();
  if (!response.ok) throw new ApiError(body.message, body.code, response.status);
  return body as T;
}

export function uploadContent(
  path: string,
  file: File,
  signal: AbortSignal,
  onProgress: (loaded: number) => void,
) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted();
    const request = new XMLHttpRequest();
    const abort = () => request.abort();
    request.upload.onprogress = (event) => onProgress(event.loaded);
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) resolve();
      else
        reject(
          new ApiError(
            request.response?.message ?? 'Upload failed.',
            request.response?.code ?? 'UPLOAD_FAILED',
            request.status,
          ),
        );
    };
    request.onerror = () => reject(new Error('The upload connection was lost.'));
    request.onabort = () => reject(new DOMException('Upload canceled.', 'AbortError'));
    request.onloadend = () => signal.removeEventListener('abort', abort);
    request.open('PUT', `/api/v1${path}`);
    request.responseType = 'json';
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.setRequestHeader('X-CSRF-Token', sessionStorage.getItem('chronoscribble-csrf') ?? '');
    signal.addEventListener('abort', abort, { once: true });
    request.send(file);
  });
}

export async function all<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const items: T[] = [];
  let cursor: string | null = null;
  do {
    const result: { items: T[]; nextCursor: string | null } = await api(
      `${path}${path.includes('?') ? '&' : '?'}limit=200${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`,
      { signal },
    );
    items.push(...result.items);
    cursor = result.nextCursor;
  } while (cursor);
  return items;
}

export async function bootstrap() {
  const params = new URLSearchParams(location.hash.slice(1));
  const token = params.get('token');
  if (token) {
    history.replaceState(null, '', '/#/notebooks');
    const session = await api<{ csrfToken: string }>('/session/bootstrap', {
      method: 'POST',
      body: { token },
    });
    sessionStorage.setItem('chronoscribble-csrf', session.csrfToken);
  }
  return api<Preferences>('/settings/preferences');
}
