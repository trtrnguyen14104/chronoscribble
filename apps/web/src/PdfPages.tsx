import { useEffect, useRef, useState } from 'react';
import {
  getDocument,
  GlobalWorkerOptions,
  type PDFDocumentProxy,
  type PDFPageProxy,
  type RenderTask,
} from 'pdfjs-dist';
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import type { PdfRange } from './api';

GlobalWorkerOptions.workerSrc = worker;

async function quoteBoxes(page: PDFPageProxy, quote: string) {
  const normalize = (text: string) => text.normalize('NFC').replace(/\s+/g, ' ').trim();
  const items = (await page.getTextContent()).items;
  let text = '';
  const parts = [];
  for (const item of items) {
    if (!('str' in item)) continue;
    const value = normalize(item.str);
    if (!value) continue;
    if (text) text += ' ';
    const start = text.length;
    text += value;
    parts.push({ start, end: text.length, item });
  }
  const needle = normalize(quote);
  const first = text.indexOf(needle);
  if (!needle || first < 0 || text.indexOf(needle, first + 1) >= 0) return [];
  return parts.flatMap(({ start, end, item }) => {
    if (first >= end || start >= first + needle.length) return [];
    const [a, b, c, d, x, y] = item.transform;
    const horizontal = Math.hypot(a, b);
    const vertical = Math.hypot(c, d);
    if (!horizontal || !vertical) return [];
    const dx = (a * item.width) / horizontal;
    const dy = (b * item.width) / horizontal;
    const vx = (c * item.height) / vertical;
    const vy = (d * item.height) / vertical;
    return [
      [
        Math.min(x, x + dx, x + vx, x + dx + vx),
        Math.min(y, y + dy, y + vy, y + dy + vy),
        Math.max(x, x + dx, x + vx, x + dx + vx),
        Math.max(y, y + dy, y + vy, y + dy + vy),
      ],
    ];
  });
}

export default function PdfPages({
  url,
  lang,
  locations,
  quote,
}: {
  url: string;
  lang: string;
  locations?: PdfRange[];
  quote?: string;
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [document, setDocument] = useState<PDFDocumentProxy>();
  const firstPage = locations?.[0]?.page ?? 1;
  const [page, setPage] = useState(firstPage);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => setPage(firstPage), [firstPage]);

  useEffect(() => {
    const load = getDocument({ url, useWasm: false, enableXfa: false });
    let current = true;
    void load.promise
      .then((pdf) => {
        if (current) setDocument(pdf);
      })
      .catch(() => {
        if (current) setFailed(true);
      });
    return () => {
      current = false;
      void load.destroy().catch(() => {});
    };
  }, [url]);

  useEffect(() => {
    if (!document) return;
    let active = true;
    let task: RenderTask | undefined;
    setReady(false);
    setFailed(false);
    void document
      .getPage(page)
      .then(async (pdfPage) => {
        const target = canvas.current;
        if (!active || !target) return;
        const original = pdfPage.getViewport({ scale: 1 });
        const scale = Math.min(2, 1800 / Math.max(original.width, original.height));
        const viewport = pdfPage.getViewport({ scale });
        target.width = Math.ceil(viewport.width);
        target.height = Math.ceil(viewport.height);
        task = pdfPage.render({ canvas: target, viewport });
        await task.promise;
        if (!active) return;
        const context = target.getContext('2d');
        if (context && locations) {
          const onPage = locations.filter((item) => item.page === page);
          let boxes = onPage.flatMap((item) => (item.box ? [item.box] : []));
          if (!boxes.length && onPage.length && quote) {
            boxes = await quoteBoxes(pdfPage, quote).catch(() => []);
          }
          if (!active) return;
          context.fillStyle = 'rgba(244, 194, 58, 0.32)';
          for (const [x1, y1, x2, y2] of boxes) {
            const [a, b, c, d, e, f] = viewport.transform;
            const left = a * x1 + c * y1 + e;
            const right = a * x2 + c * y2 + e;
            const bottom = b * x1 + d * y1 + f;
            const top = b * x2 + d * y2 + f;
            context.fillRect(
              Math.min(left, right),
              Math.min(top, bottom),
              Math.abs(left - right),
              Math.abs(top - bottom),
            );
          }
        }
        setReady(true);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
      task?.cancel();
    };
  }, [document, page, locations, quote]);

  return (
    <div className="pdf-pages">
      {document && document.numPages > 1 && (
        <nav aria-label={c('Các trang PDF', 'PDF pages')}>
          <button
            type="button"
            className="secondary"
            disabled={page <= 1}
            onClick={() => setPage(page - 1)}
          >
            {c('Trang trước', 'Previous page')}
          </button>
          <span role="status">
            {page} / {document.numPages}
          </span>
          <button
            type="button"
            className="secondary"
            disabled={page >= document.numPages}
            onClick={() => setPage(page + 1)}
          >
            {c('Trang sau', 'Next page')}
          </button>
        </nav>
      )}
      {failed ? (
        <p role="alert">
          {c(
            'Không hiển thị được trang PDF. Bạn có thể tải bản gốc hoặc mở văn bản trích dẫn.',
            'Could not display this PDF page. Download the original or open the citation text.',
          )}
        </p>
      ) : (
        !ready && <p role="status">{c('Đang hiển thị PDF…', 'Rendering PDF…')}</p>
      )}
      <canvas
        ref={canvas}
        hidden={!ready}
        role="img"
        aria-label={c(`Trang PDF ${page}`, `PDF page ${page}`)}
      />
    </div>
  );
}
