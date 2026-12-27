import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as brands from 'simple-icons';
import { icons } from '@phosphor-icons/core';
import { makeResolver } from '../apps/web/src/node-icons.ts';
import { layoutGraph, connectionPath } from '../apps/web/src/graph-layout.ts';
import type { GraphNode, KnowledgeGraphView } from '../packages/contracts/knowledge-graph.ts';

const catalog = Object.fromEntries([
  ...Object.values(brands).map(({ slug, title }) => ['s-' + slug, title]),
  ...icons.map(({ name }) => ['p-' + name, name]),
]);
const resolve = makeResolver(catalog);
test('recognizes technology names, punctuation and abbreviations within node titles', () => {
  for (const [label, slug] of Object.entries({
    'Lập trình C++': 'cplusplus',
    'Python cơ bản.pdf': 'python',
    'Node.js': 'nodedotjs',
    'NodeJS streams': 'nodedotjs',
    'Vue.js components': 'vuedotjs',
    K8s: 'kubernetes',
    MQTT: 'mqtt',
    TypeScript: 'typescript',
    'GitHub Actions': 'githubactions',
  })) {
    const icon = resolve(label, 'topic');
    assert.equal(icon, 's-' + slug, label);
    assert.ok(catalog[icon]);
  }
});
test('handles ordinary subjects and falls back by kind for unfamiliar labels', () => {
  for (const [label, slug] of Object.entries({
    'Lịch sử Việt Nam': 'bank',
    'sINH_HỌC.md': 'dna',
    'Thuật toán': 'code',
    'English grammar': 'translate',
    Music: 'music-notes',
    'Vật lý lượng tử': 'atom',
    'Toán học': 'math-operations',
    'Nghệ thuật': 'paint-brush',
    'Mạng máy tính': 'tree-structure',
    'Pub/Sub': 'paper-plane-tilt',
    'hoá học': 'flask',
    'Quang hợp': 'plant',
  })) {
    const icon = resolve(label, 'topic');
    assert.equal(icon, 'p-' + slug, label);
    assert.ok(catalog[icon]);
  }
  assert.equal(resolve('星座早見盤', 'topic'), 'p-folder');
  assert.equal(resolve('A completely new field', 'concept'), 'p-lightbulb');
  assert.equal(resolve('A completely new field', 'source'), 'p-file-text');
});
test('graph layout tolerates a filtered middle generation and a branch with long labels', () => {
  const node = (id: string, depth: number): GraphNode => ({
    id,
    kind: 'topic',
    label: id.repeat(30),
    depth,
    parentId: null,
    clusterId: 'a',
    count: 0,
  });
  const view: KnowledgeGraphView = {
    focusId: 'a',
    nodes: [node('a', 0), node('b', 3), node('c', 3)],
    edges: [],
    totalNodes: 3,
    totalEdges: 0,
    graphRevision: 1,
    notebookRevision: 1,
  };
  for (const compact of [true, false]) {
    const boxes = layoutGraph(view, compact, (text, size) => text.length * size);
    const a = boxes.get('a')!,
      b = boxes.get('b')!,
      c = boxes.get('c')!;
    assert.doesNotMatch(connectionPath(a, b, compact), /NaN|undefined|Infinity/);
    assert.ok(Math.abs(c.x - b.x) >= (b.w + c.w) / 2 || Math.abs(c.y - b.y) >= (b.h + c.h) / 2);
  }
});
