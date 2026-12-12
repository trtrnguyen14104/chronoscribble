import assert from 'node:assert/strict';
import { test } from 'node:test';
import { documentOutline } from '../packages/frontend-domain/document-outline.ts';

test('finds source headings and uses Unicode offsets without repeating numbered review questions', () => {
  const text = [
    'HTTP 📚',
    '1. Các HTTP method',
    '2. Nhóm mã trạng thái',
    '3. Header quan trọng',
    '4. Một số mã ít gặp',
    '1. GET có nên thay đổi dữ liệu không?',
    '5. 304 Not Modified giúp gì?',
  ].join('\n');
  const outline = documentOutline(text, 'pdf');
  assert.deepEqual(
    outline.map((item) => item.title),
    text.split('\n').slice(1, 5),
  );
  for (const item of outline) {
    assert.equal(Array.from(text).slice(item.start, item.end).join(''), item.title);
  }
});

test('nests real Markdown headings and preserves raw spans across Unicode and code blocks', () => {
  const text = [
    'Tài liệu 📚',
    '',
    '# **Giao thức**',
    '',
    '~~~md',
    '## Mục giả',
    '~~~',
    '',
    'Chi tiết',
    '--------',
    '',
    '1. Ví dụ trong danh sách',
    '',
    '# Kết luận',
  ].join('\n');
  const [first, last] = documentOutline(text, 'markdown');
  assert.equal(first.title, 'Giao thức');
  assert.equal(last.title, 'Kết luận');
  assert.deepEqual(
    first.children.map(({ title }) => title),
    ['Chi tiết'],
  );
  assert.equal(Array.from(text).slice(first.start, first.end).join(''), '# **Giao thức**');
  const child = first.children[0];
  assert.equal(Array.from(text).slice(child.start, child.end).join(''), 'Chi tiết\n--------');
});

test('nests numbered text sections only under their matching parent', () => {
  const [first, second] = documentOutline(
    '1. Mạng\n1.1 MQTT\n1.2. HTTP\n2. Lưu trữ\n1.3 Không còn cùng mục\n2.1 SQLite',
    'text',
  );
  assert.deepEqual(
    first.children.map(({ title }) => title),
    ['1.1 MQTT', '1.2. HTTP'],
  );
  assert.deepEqual(
    second.children.map(({ title }) => title),
    ['2.1 SQLite'],
  );
});
