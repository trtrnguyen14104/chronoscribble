import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  bounds,
  canvasProjection,
  connectionPath,
  edgeOffsets,
} from '../apps/web/src/graph-layout.ts';
import type { GraphNode, KnowledgeGraphView } from '../packages/contracts/knowledge-graph.ts';

function star(count: number): KnowledgeGraphView {
  const root: GraphNode = {
    id: 'notebook',
    label: 'Notebook',
    kind: 'notebook',
    depth: 0,
    parentId: null,
    clusterId: 'notebook',
    count,
  };
  const peers = Array.from({ length: count }, (_, i): GraphNode => ({
    id: 'id' + i,
    label: 'Cơ sở dữ liệu phân tán và các máy chủ ' + i,
    kind: 'concept',
    depth: 1,
    count: 0,
    parentId: root.id,
    clusterId: 'id' + i,
  }));
  return {
    graphRevision: 1,
    notebookRevision: 1,
    focusId: root.id,
    nodes: [root, ...peers],
    edges: peers.map((n) => ({ id: 'edge' + n.id, from: root.id, to: n.id, kind: 'hierarchy' })),
    totalNodes: count + 1,
    totalEdges: count,
  };
}
const measure = (s: string, size: number) => s.length * size * 0.6;

test('wide views page peers without duplicates, clipped labels or missing endpoints', () => {
  for (const [width, height] of [
    [1236, 476],
    [1790, 788],
    [390, 480],
  ]) {
    const raw = star(199);
    const first = canvasProjection(raw, width, height, measure);
    assert.ok(first.pages > 1);
    const ids: string[] = [];
    for (const [page, anchor] of first.starts.entries()) {
      const p = canvasProjection(raw, width, height, measure, anchor);
      assert.equal(p.page, page);
      assert.equal(p.view.edges.length, p.view.nodes.length - 1);
      assert.ok(p.view.edges.every((e) => p.layout.has(e.from) && p.layout.has(e.to)));
      const b = bounds(p.layout);
      assert.ok(((b.right - b.left) * 12) / 14 <= width - 40);
      assert.ok(((b.bottom - b.top) * 12) / 14 <= height - 46);
      ids.push(...p.view.nodes.slice(1).map((n) => n.id));
    }
    assert.deepEqual(
      ids,
      raw.nodes.slice(1).map((n) => n.id),
    );
  }
});

test('a small hierarchy expands after semantic zoom without changing the source graph', () => {
  const raw = star(2);
  raw.nodes.push({ ...raw.nodes[1], id: 'child', parentId: 'id0', depth: 2 });
  raw.edges.push({ id: 'child-edge', kind: 'relation', from: 'id0', to: 'child' });
  const compact = canvasProjection(raw, 1300, 600, measure, undefined, true);
  assert.deepEqual(
    compact.view.nodes.map((n) => n.id),
    ['notebook', 'id0', 'id1'],
  );
  assert.equal(compact.view.edges.length, 2);
  const detailed = canvasProjection(raw, 1300, 600, measure);
  assert.equal(detailed.view.nodes.length, 4);
  assert.equal(detailed.view.edges.length, 3);
});

test('parallel links to the same concept have distinct paths in either direction', () => {
  const offsets = edgeOffsets([
    { id: 'one', from: 'a', to: 'b', kind: 'relation' },
    { id: 'two', from: 'a', to: 'b', kind: 'relation' },
    { id: 'three', from: 'b', to: 'a', kind: 'relation' },
    { id: 'other', from: 'a', to: 'c', kind: 'relation' },
  ]);
  assert.deepEqual([...offsets.values()], [-14, 0, 14]);
  const a = { x: 0, y: 0, level: 0, side: 0, w: 120, h: 60, label: 'a', fill: '' };
  for (const compact of [true, false]) {
    const b = { ...a, level: 1, x: compact ? 0 : 220, y: compact ? 100 : 0 };
    const paths = [...offsets.values()].map((offset) =>
      connectionPath(a, b, compact, true, offset),
    );
    assert.equal(new Set(paths).size, 3);
  }
});
