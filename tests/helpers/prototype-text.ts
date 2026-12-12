import { createHash } from 'node:crypto';

export const hash = (text: string | Uint8Array) => createHash('sha256').update(text).digest('hex');
export const normalizeText = (text: string) =>
  text
    .replace(/\r\n?/g, '\n')
    .normalize('NFC')
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, '');
export const searchKey = (text: string) =>
  text
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLocaleLowerCase('vi');

export function splitText(text: string, maxPoints = 1200, overlap = 120) {
  const points = Array.from(text);
  const chunks: { text: string; start: number; end: number }[] = [];
  for (let start = 0; start < points.length;) {
    let end = Math.min(start + maxPoints, points.length);
    if (end < points.length) {
      for (let i = end; i > start + maxPoints / 2; i--) {
        if (points[i - 1] === '\n') {
          end = i;
          break;
        }
      }
    }
    chunks.push({ text: points.slice(start, end).join(''), start, end });
    if (end === points.length) break;
    start = Math.max(start + 1, end - overlap);
  }
  return chunks;
}
