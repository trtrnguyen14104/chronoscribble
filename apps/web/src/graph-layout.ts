import type { GraphNode, KnowledgeGraphView } from '../../../packages/contracts/knowledge-graph.ts';

export type Position = {
  x: number;
  y: number;
  w: number;
  h: number;
  label: string;
  fill: string;
  level: number;
  side: number;
  lines?: string[];
  rail?: number;
};
const palette = ['#3ecbe4', '#ffb957', '#da98ee', '#b4d99a', '#ffa996', '#ffe49f'];
export function shorten(value: string, length: number) {
  const label = value.normalize('NFC');
  const letters = Array.from(label);
  return letters.length > length ? letters.slice(0, length - 1).join('') + '…' : label;
}

// Each subtree owns a continuous vertical band. Only the layout uses one
// parent per node. All secondary memberships and relations remain on the canvas.
export function layoutGraph(
  view: KnowledgeGraphView,
  compact: boolean,
  measure: (value: string, size: number) => number,
  tight = false,
  labelWidth = Infinity,
) {
  const result = new Map<string, Position>();
  const byId = new Map(view.nodes.map((node) => [node.id, node]));
  const children = new Map<string, GraphNode[]>();
  const focus = view.focusId;
  const root = byId.get(focus);
  const split = compact || focus === 'notebook';
  const stack = compact && Number.isFinite(labelWidth);
  const adjacent = new Map<string, string>();
  for (const edge of view.edges) {
    const from = byId.get(edge.from),
      to = byId.get(edge.to);
    if (!from || !to) continue;
    if ((from.depth ?? 0) < (to.depth ?? 0)) adjacent.set(to.id, from.id);
    if ((from.depth ?? 0) > (to.depth ?? 0)) adjacent.set(from.id, to.id);
  }
  const sizes = new Map<number, number>();
  for (const node of view.nodes) {
    const level = node.depth ?? (node === root ? 0 : 1);
    const parent = byId.get(node.parentId ?? '');
    const pid =
      parent && (parent.depth ?? 0) < level ? parent.id : (adjacent.get(node.id) ?? focus);
    if (node.id !== focus) {
      if (!children.has(pid)) children.set(pid, []);
      children.get(pid)!.push(node);
    }
    const main = node.id === focus;
    const section = node.kind === 'section';
    let label = shorten(
      node.label,
      main ? (compact ? 16 : 22) : compact ? 12 : level === 1 ? 22 : 18,
    );
    const lines: string[] = [];
    const font = level === 1 ? 18 : 14;
    if (!main) {
      const limit = Math.min(
        labelWidth,
        compact && !stack ? 116 : section ? 225 : level === 1 ? 245 : tight ? 172 : 245,
      );
      let rest = node.label.normalize('NFC');
      const wrap = section || (tight && level === 1);
      for (let i = 0; i < (wrap ? 2 : 1) && rest; i++) {
        let length = Math.min(Array.from(rest).length, 36);
        while (length > 2 && measure(shorten(rest, length), font) > limit) length--;
        let part = shorten(rest, length);
        if (!i && part !== rest && wrap) {
          const space = part.lastIndexOf(' ');
          part = part.slice(0, space > 0 ? space : -1);
        }
        lines.push(part);
        rest = rest.slice(part.length).trimStart();
      }
      label = lines.join(' ');
    }
    const w = main
      ? compact
        ? 122
        : 174
      : Math.max(
          compact ? 82 : 92,
          Math.max(...lines.map((line) => measure(line, font))) +
            (level === 1 ? (section ? 94 : 62) : 34),
        );
    const h = main ? w : level === 1 ? (lines.length > 1 ? 60 : 52) : tight ? 32 : 36;
    result.set(node.id, {
      x: 0,
      y: 0,
      w,
      h,
      level,
      label,
      lines,
      fill: main && focus === 'notebook' ? '#ffe49f' : palette[0],
      side: 1,
    });
    sizes.set(level, Math.max(sizes.get(level) ?? 0, compact ? h : w));
  }
  if (stack) {
    const rail = -Math.max(0, ...[...result.values()].map((box) => box.w / 2)) - 18;
    let y = root ? 81 : 0;
    (children.get(focus) ?? []).forEach((node, i) => {
      const box = result.get(node.id)!;
      Object.assign(box, { y: y + box.h / 2, rail, fill: palette[i % palette.length] });
      y += box.h + 14;
    });
    return result;
  }
  const spans = new Map<string, number>();
  function span(id: string): number {
    if (spans.has(id)) return spans.get(id)!;
    const box = result.get(id)!;
    const total = (children.get(id) ?? []).reduce((sum, node) => sum + span(node.id), 0);
    const gap = box.level === 1 ? (tight ? 14 : 42) : tight ? 10 : 19;
    const size = Math.max(total, compact ? box.w + 18 : box.h + gap);
    spans.set(id, size);
    return size;
  }
  const offsets = [0];
  const maxDepth = Math.max(0, ...sizes.keys());
  for (let i = 1; i <= maxDepth; i++)
    offsets.push(
      offsets[i - 1] +
        ((sizes.get(i - 1) ?? 0) + (sizes.get(i) ?? 0)) / 2 +
        (tight ? 32 : compact ? 46 : focus === 'notebook' ? 52 : 94),
    );
  function place(node: GraphNode, origin: number, side: number, fill: string) {
    const box = result.get(node.id)!;
    const start = origin + span(node.id) / 2;
    const out = side * offsets[box.level];
    Object.assign(box, { x: compact ? start : out, y: compact ? out : start, side, fill });
    const group = children.get(node.id) ?? [];
    let cursor = start - group.reduce((sum, entry) => sum + span(entry.id), 0) / 2;
    for (const child of group) {
      place(child, cursor, side, fill);
      cursor += span(child.id);
    }
  }
  const branches = children.get(focus) ?? [];
  const totals = [0, 0];
  const sides = branches.map((node) => {
    const side = split && totals[0] <= totals[1] ? 0 : 1;
    totals[side] += span(node.id);
    return side;
  });
  const cursors = totals.map((size) => -size / 2);
  branches.forEach((node, index) => {
    const side = sides[index];
    const fill = focus === 'notebook' || compact ? palette[index % palette.length] : '#d5f6fa';
    place(node, cursors[side], side ? 1 : -1, node.kind === 'unfiled' ? '#b4d99a' : fill);
    cursors[side] += span(node.id);
  });
  if (root && view.parent && !compact) {
    const label = shorten(view.parent.label, tight ? 10 : 20);
    const w = measure(label, 14) + 56;
    result.set('parent', {
      x: -(tight ? 128 : 190) - w / 2,
      y: 0,
      w,
      h: 46,
      label,
      level: -1,
      side: -1,
      fill: '#ffe49f',
    });
  }
  return result;
}

export function bounds(positions: Map<string, Position>) {
  const boxes = [...positions.values()];
  const left = Math.min(...boxes.map((p) => p.rail ?? p.x - p.w / 2));
  const right = Math.max(...boxes.map((p) => p.x + p.w / 2));
  const top = Math.min(...boxes.map((p) => p.y - p.h / 2));
  const bottom = Math.max(154, ...boxes.map((p) => p.y + p.h / 2));
  return { left, right, top, bottom };
}

// Work on the display copy only. Narrow deep trees before paging siblings,
// keeping a complete path and both endpoints of every displayed edge.
export function canvasProjection(
  raw: KnowledgeGraphView,
  width: number,
  height: number,
  measure: (value: string, size: number) => number,
  anchor?: string,
  collapsed = false,
) {
  const compact = width <= 580;
  const focus = raw.nodes.filter((node) => node.id === raw.focusId);
  const peers = raw.nodes.filter((node) => node.depth === 1);
  const maxDepth = Math.max(0, ...raw.nodes.map((node) => node.depth ?? 0));
  const minScale = 12 / 14;
  const cache = new Map<string, number>();
  function metric(text: string, font: number) {
    const key = font + '/' + text;
    if (!cache.has(key)) cache.set(key, measure(text, font));
    return cache.get(key)!;
  }
  function make(nodes: GraphNode[], tight: boolean, labelWidth?: number) {
    const ids = new Set(nodes.map((node) => node.id));
    const view = {
      ...raw,
      nodes,
      edges: raw.edges.filter((e) => ids.has(e.from) && ids.has(e.to)),
    };
    const layout = layoutGraph(view, compact, metric, tight, labelWidth);
    const { left, right, top, bottom } = bounds(layout);
    const fits =
      (right - left) * minScale <= width - 40 && (bottom - top) * minScale <= height - 30;
    return { view, layout, fits };
  }
  const single = { page: 0, pages: 1, starts: [] as string[], range: '' };
  // Only the first three generations can fit comfortably on typical screens.
  // Still try the complete tree first on large monitors.
  const depths = [...new Set([maxDepth, 3, 2, 1])].filter(
    (d) => d <= maxDepth && (!collapsed || d <= 1),
  );
  for (const depth of depths) {
    const nodes = raw.nodes.filter((node) => (node.depth ?? 0) <= depth);
    if (peers.length > (compact ? 2 : 1 + height / 27)) continue;
    for (const tight of [false, true]) {
      const candidate = make(nodes, tight);
      if (candidate.fits) return { ...candidate, ...single };
    }
  }
  const sides = !compact && raw.focusId === 'notebook' ? 2 : 1;
  const room = (width - 40) / minScale;
  const available = compact ? room - 36 : (room - 174 - (raw.parent ? 260 : 0)) / sides - 32;
  const extra = peers.some((n) => n.kind === 'section') ? 94 : 62;
  const labelWidth = Math.max(50, available - extra);
  const perSide = compact
    ? Math.max(1, Math.floor(((height - 76) / minScale - (focus.length ? 142 : 0) + 14) / 74))
    : Math.max(1, Math.floor(((height - 76) / minScale + 14) / 74));
  const size = perSide * sides;
  const page = Math.max(0, Math.floor(peers.findIndex((n) => n.id === anchor) / size));
  const starts = peers.filter((_, i) => i % size === 0).map((n) => n.id);
  const slice = peers.slice(page * size, (page + 1) * size);
  const range = `${page * size + 1}–${page * size + slice.length} / ${peers.length}`;
  return {
    ...make([...focus, ...slice], true, labelWidth),
    page,
    pages: starts.length,
    starts,
    range,
  };
}

// Keep separate hit targets even when two links run in opposite directions.
export function edgeOffsets(edges: KnowledgeGraphView['edges']) {
  const pairs = new Map<string, string[]>();
  for (const edge of edges) {
    const key = JSON.stringify([edge.from, edge.to].sort());
    const ids = pairs.get(key) ?? [];
    ids.push(edge.id);
    pairs.set(key, ids);
  }
  const offsets = new Map<string, number>();
  for (const ids of pairs.values()) {
    if (ids.length < 2) continue;
    const step = Math.min(14, 36 / (ids.length - 1));
    ids.forEach((id, i) => offsets.set(id, (i - (ids.length - 1) / 2) * step));
  }
  return offsets;
}

export function connectionPath(
  a: Position,
  b: Position,
  compact: boolean,
  directed = false,
  offset = 0,
) {
  if (b.rail !== undefined && a.level === 0)
    return `M${-a.w / 2} ${offset} H${b.rail + 9 - offset} q-9 0 -9 9 V${b.y - 9 + offset} q0 9 9 9 H${-b.w / 2 - (directed ? 3 : 0)}`;
  const vertical = compact ? Math.abs(a.y - b.y) > 0 : Math.abs(a.x - b.x) < 1;
  const sign = Math.sign(vertical ? b.y - a.y : b.x - a.x) || 1;
  const x0 = a.x + (vertical ? offset : (sign * a.w) / 2),
    y0 = a.y + (vertical ? (sign * a.h) / 2 : offset);
  const x1 = b.x - (vertical ? -offset : sign * (b.w / 2 + (directed ? 3 : 0))),
    y1 = b.y - (vertical ? sign * (b.h / 2 + (directed ? 3 : 0)) : -offset);
  const x = (x0 + x1) / 2,
    y = (y0 + y1) / 2;
  const arc = Math.abs(y1 - y0) < 2 ? 6 : 0;
  return vertical
    ? `M${x0} ${y0} C${x0} ${y} ${x1} ${y} ${x1} ${y1}`
    : `M${x0} ${y0} C${x} ${y0 - arc} ${x} ${y1 - arc} ${x1} ${y1}`;
}
