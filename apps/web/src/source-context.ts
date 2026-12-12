export interface SourceLocation {
  sourceId: string;
  sourceRevisionId: string;
  chunkId: string;
  start: number;
  end: number;
}
export interface ReturnContext extends SourceLocation {
  notebookId: string;
  windowScrollY: number;
  readerScrollTop: number;
  readerPageTop?: number;
}

export function joinSourceChunks(
  chunks: { text: string; sourceStart: number; sourceEnd: number }[],
) {
  return chunks
    .map((chunk, index) =>
      index && chunks[index - 1].sourceEnd > chunk.sourceStart
        ? Array.from(chunk.text)
            .slice(chunks[index - 1].sourceEnd - chunk.sourceStart)
            .join('')
        : chunk.text,
    )
    .join('');
}
type ContextStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem' | 'key' | 'length'>;
const uuid = (value: unknown): value is string =>
  typeof value === 'string' &&
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
const range = (start: unknown, end: unknown) =>
  Number.isSafeInteger(start) &&
  Number.isSafeInteger(end) &&
  Number(start) >= 0 &&
  Number(end) > Number(start);
export function sourceHref(root: string, point: SourceLocation, contextId?: string) {
  const params = new URLSearchParams({
    revision: point.sourceRevisionId,
    chunk: point.chunkId,
    start: String(point.start),
    end: String(point.end),
  });
  if (contextId) params.set('context', contextId);
  return `${root}/s/${point.sourceId}?${params}`;
}
export function parseSourceTarget(query: string) {
  const params = new URLSearchParams(query);
  for (const name of ['revision', 'chunk', 'start', 'end', 'context'])
    if (params.getAll(name).length > 1) throw new Error('INVALID_SOURCE_LOCATION');
  const revision = params.get('revision'),
    chunk = params.get('chunk'),
    start = params.get('start'),
    end = params.get('end'),
    contextId = params.get('context');
  if (![revision, chunk, start, end, contextId].some((item) => item !== null)) return {};
  if (!uuid(revision) || (contextId !== null && !uuid(contextId)))
    throw new Error('INVALID_SOURCE_LOCATION');
  if (chunk === null && start === null && end === null && contextId === null)
    return { sourceRevisionId: revision };
  if (
    !uuid(chunk) ||
    !/^(0|[1-9]\d*)$/.test(start ?? '') ||
    !/^[1-9]\d*$/.test(end ?? '') ||
    !range(Number(start), Number(end))
  )
    throw new Error('INVALID_SOURCE_LOCATION');
  return {
    sourceRevisionId: revision,
    chunkId: chunk,
    start: Number(start),
    end: Number(end),
    contextId: contextId ?? undefined,
  };
}
export function selectionOffsets(
  text: string,
  chunk: { sourceStart: number; text: string },
  start: number,
  end: number,
) {
  if (!range(start, end) || end > Array.from(chunk.text).length)
    throw new Error('INVALID_SOURCE_LOCATION');
  const points = Array.from(text),
    absolute = chunk.sourceStart + start;
  if (
    points.slice(chunk.sourceStart, chunk.sourceStart + Array.from(chunk.text).length).join('') !==
    chunk.text
  )
    throw new Error('INVALID_SOURCE_LOCATION');
  return {
    start: points.slice(0, absolute).join('').length,
    end: points.slice(0, chunk.sourceStart + end).join('').length,
  };
}
export function rememberReturnContext(
  context: ReturnContext,
  storage: ContextStorage = sessionStorage,
) {
  const keys = Array.from({ length: storage.length }, (_, i) => storage.key(i)).filter(
    (key): key is string => !!key?.startsWith('chronoscribble-return:'),
  );
  // shortcut: retain at most 20 contexts in this tab; evicted links show an unavailable-context message.
  for (const key of keys.slice(0, Math.max(0, keys.length - 19))) storage.removeItem(key);
  const contextId = crypto.randomUUID();
  storage.setItem(`chronoscribble-return:${contextId}`, JSON.stringify(context));
  return contextId;
}
export function readReturnContext(
  contextId: string | undefined,
  notebookId: string,
  storage: ContextStorage = sessionStorage,
): ReturnContext | undefined {
  if (!uuid(contextId)) return;
  try {
    const value = JSON.parse(storage.getItem(`chronoscribble-return:${contextId}`) ?? 'null');
    if (
      !value ||
      value.notebookId !== notebookId ||
      ![value.notebookId, value.sourceId, value.sourceRevisionId, value.chunkId].every(uuid) ||
      !range(value.start, value.end) ||
      ![
        value.windowScrollY,
        value.readerScrollTop,
        ...(value.readerPageTop === undefined ? [] : [value.readerPageTop]),
      ].every((offset) => Number.isFinite(offset) && offset >= 0 && offset <= 100_000_000)
    )
      return;
    return value;
  } catch {
    return;
  }
}

export function revealSourceSelection(
  input: HTMLTextAreaElement,
  offsets: { start: number; end: number },
  saved?: ReturnContext,
) {
  input.focus({ preventScroll: true });
  input.setSelectionRange(offsets.start, offsets.end);
  if (saved) {
    input.scrollTop = saved.readerScrollTop;
    const layoutShift =
      saved.readerPageTop === undefined
        ? 0
        : window.scrollY + input.getBoundingClientRect().top - saved.readerPageTop;
    window.scrollTo({ top: saved.windowScrollY + layoutShift, behavior: 'instant' });
    return;
  }
  // Measure wrapped text with the reader's own font and width, including Vietnamese.
  const mirror = document.createElement('div'),
    style = getComputedStyle(input);
  for (const property of [
    'box-sizing',
    'font',
    'line-height',
    'letter-spacing',
    'padding',
    'border',
    'white-space',
    'overflow-wrap',
    'word-break',
    'tab-size',
  ])
    mirror.style.setProperty(property, style.getPropertyValue(property));
  Object.assign(mirror.style, {
    position: 'absolute',
    left: '-100000px',
    visibility: 'hidden',
    width: `${input.offsetWidth}px`,
  });
  mirror.append(document.createTextNode(input.value.slice(0, offsets.start)));
  const marker = document.createElement('span');
  marker.textContent = input.value.slice(offsets.start, offsets.start + 2) || '.';
  mirror.append(marker);
  document.body.append(mirror);
  const lineY = marker.offsetTop;
  mirror.remove();
  input.scrollTop = Math.max(0, lineY - input.clientHeight / 3);
  window.scrollTo({
    top:
      window.scrollY +
      input.getBoundingClientRect().top +
      lineY -
      input.scrollTop -
      window.innerHeight / 3,
    behavior: 'instant',
  });
}
