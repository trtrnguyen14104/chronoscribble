import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationNodeDatum,
} from 'd3-force';
import { select } from 'd3-selection';
import { zoom, zoomIdentity, type ZoomBehavior } from 'd3-zoom';
import { Icon } from './Icon';
import { AnimatedBeam, DotPattern } from './GraphEffects';
import { edgeName } from './i18n';
import { SourceMarkdown } from './SourceMarkdown';
import type {
  GraphEdge,
  GraphNode,
  KnowledgeGraphView,
} from '../../../packages/contracts/knowledge-graph.ts';

const width = 1000,
  height = 640;
const colors = [
  '#677fcc',
  '#479583',
  '#ad7750',
  '#9762bb',
  '#bc616b',
  '#6c914b',
  '#7562c7',
  '#b35c91',
];
type Position = SimulationNodeDatum & {
  id: string;
  x: number;
  y: number;
  radius: number;
  halfWidth: number;
  top: number;
  tx: number;
  ty: number;
};
const stableNumber = (value: string) =>
  Array.from(value).reduce(
    (hash, character) => (Math.imul(hash, 31) + character.charCodeAt(0)) >>> 0,
    17,
  );
const color = (cluster: string) =>
  cluster === 'notebook' ? 'var(--graph-accent)' : colors[stableNumber(cluster) % colors.length];
const radius = (node: GraphNode, showAll: boolean) =>
  node.kind === 'notebook'
    ? 39
    : node.kind === 'concept'
      ? showAll
        ? node.count
          ? 15
          : 9
        : ([30, 22, 16][node.depth ?? 1] ?? 12)
      : Math.min(31, 21 + Math.sqrt(node.count));
const center = { x: width / 2, y: height / 2 };
const shorten = (label: string, limit: number) =>
  Array.from(label).length > limit
    ? Array.from(label)
        .slice(0, limit - 1)
        .join('') + '…'
    : label;

export default function GraphCanvas({
  view,
  showAll,
  selectedId,
  lang,
  summary,
  onNode,
  onEdge,
  toolbar,
  details,
  legend,
  children,
}: {
  view?: KnowledgeGraphView;
  showAll: boolean;
  selectedId: string;
  lang: string;
  summary: (node: GraphNode) => string;
  onNode: (node: GraphNode) => void;
  onEdge: (edge: GraphEdge) => void;
  toolbar: ReactNode;
  details: ReactNode;
  legend: ReactNode;
  children: ReactNode;
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const uid = useId();
  const svg = useRef<SVGSVGElement>(null);
  const previewBox = useRef<HTMLDivElement>(null);
  const viewport = useRef<SVGGElement>(null);
  const zoomBehavior = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const positions = useRef(new Map<string, Position>());
  const previousScope = useRef<string | undefined>(undefined);
  const interaction = useRef(false);
  const nodeElements = useRef(new Map<string, SVGGElement>());
  const edgeElements = useRef(new Map<string, SVGGElement>());
  const [hovered, setHovered] = useState<string>();
  const [focus, setFocus] = useState<string>();
  const restoreFocus = useRef<string | undefined>(undefined);
  const [edgeFocus, setEdgeFocus] = useState<string>();
  const hideTimer = useRef<number | undefined>(undefined);
  const [preview, setPreview] = useState<string>();
  const [scale, setScale] = useState(1);
  const zoomLevel = useRef(1);
  const fittedZoom = useRef(1);
  const [compactViewport, setCompactViewport] = useState(false);
  const byId = useMemo(() => new Map(view?.nodes.map((node) => [node.id, node])), [view]);
  const activeNodeId = byId.has(selectedId)
    ? selectedId
    : byId.has(view?.focusId ?? '')
      ? view?.focusId
      : undefined;
  const beamNode = hovered ?? activeNodeId;
  const beams = useMemo(
    () =>
      new Set(
        view?.edges
          .filter((edge) => edge.from === beamNode || edge.to === beamNode)
          .slice(0, 14)
          .map((edge) => edge.id),
      ),
    [beamNode, view],
  );
  const selectableEdges = useMemo(
    () => view?.edges.filter((edge) => edge.kind !== 'hierarchy') ?? [],
    [view],
  );
  const edgeTabStop = selectableEdges.some((edge) => edge.id === edgeFocus)
    ? edgeFocus
    : selectableEdges[0]?.id;
  const neighbors = useMemo(() => {
    if (!hovered) return undefined;
    const visible = new Set([hovered]);
    for (const edge of view?.edges ?? []) {
      if (edge.from === hovered) visible.add(edge.to);
      if (edge.to === hovered) visible.add(edge.from);
    }
    return visible;
  }, [hovered, view]);

  useLayoutEffect(() => {
    if (!svg.current || !viewport.current) return;
    const element = svg.current,
      layer = viewport.current;
    const browser = select<SVGSVGElement, unknown>(element);
    const behavior = zoom<SVGSVGElement, unknown>()
      .extent([
        [0, 0],
        [width, height],
      ])
      .scaleExtent([0.1, 4])
      .clickDistance(7)
      .filter(
        (event) =>
          event.type !== 'dblclick' && (!event.ctrlKey || event.type === 'wheel') && !event.button,
      )
      .on('start', (event) => {
        if (event.sourceEvent) interaction.current = true;
      })
      .on('zoom', (event) => {
        layer.setAttribute('transform', event.transform.toString());
        zoomLevel.current = event.transform.k;
        positionPreview();
      })
      .on('end', () => setScale(zoomLevel.current));
    browser.call(behavior).on('dblclick.zoom', null);
    zoomBehavior.current = behavior;
    const resized = () => {
      setCompactViewport(element.clientWidth <= 520);
      if (!interaction.current) fit();
      positionPreview();
    };
    resized();
    const resize = new ResizeObserver(resized);
    resize.observe(element);
    return () => {
      resize.disconnect();
      browser.on('.zoom', null);
      zoomBehavior.current = null;
    };
  }, []);

  useEffect(() => {
    if (!hovered) {
      setPreview(undefined);
      return;
    }
    setPreview(undefined);
    const timer = window.setTimeout(() => setPreview(hovered), 130);
    return () => clearTimeout(timer);
  }, [hovered]);
  useEffect(() => {
    const dismiss = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape' && hovered) {
        event.stopImmediatePropagation();
        clearTimeout(hideTimer.current);
        setHovered(undefined);
        setPreview(undefined);
      }
    };
    window.addEventListener('keydown', dismiss, true);
    return () => window.removeEventListener('keydown', dismiss, true);
  }, [hovered]);
  useEffect(() => () => clearTimeout(hideTimer.current), []);
  function show(node: string) {
    clearTimeout(hideTimer.current);
    setHovered(node);
  }
  function hide() {
    clearTimeout(hideTimer.current);
    hideTimer.current = window.setTimeout(() => setHovered(undefined), 220);
  }

  function positionPreview() {
    const popup = previewBox.current;
    const canvas = svg.current?.parentElement;
    const anchor = nodeElements.current
      .get(popup?.dataset.node ?? '')
      ?.querySelector('.graph-node-dot');
    if (!popup || !canvas || !anchor) return;
    const frame = canvas.getBoundingClientRect();
    const node = anchor.getBoundingClientRect();
    const bounds = popup.getBoundingClientRect();
    const right = node.right - frame.left + 10;
    const left = node.left - frame.left - bounds.width - 10;
    popup.style.left = `${Math.max(8, Math.min(frame.width - bounds.width - 8, right + bounds.width < frame.width ? right : left))}px`;
    popup.style.top = `${Math.max(8, Math.min(frame.height - bounds.height - 8, node.top - frame.top))}px`;
    popup.style.visibility =
      node.right < frame.left ||
      node.left > frame.right ||
      node.bottom < frame.top ||
      node.top > frame.bottom
        ? 'hidden'
        : 'visible';
  }

  useLayoutEffect(positionPreview, [preview]);

  function fit() {
    if (!svg.current || !zoomBehavior.current || positions.current.size === 0) return;
    const { clientWidth, clientHeight } = svg.current;
    const displayScale = Math.min(clientWidth / width, clientHeight / height);
    if (!displayScale) return;
    interaction.current = false;
    const visible = [...positions.current.values()];
    const x0 = Math.min(...visible.map((p) => p.x - p.halfWidth));
    const x1 = Math.max(...visible.map((p) => p.x + p.halfWidth));
    const y0 = Math.min(...visible.map((p) => p.y - p.top));
    const y1 = Math.max(...visible.map((p) => p.y + p.radius + 28));
    const smallViewport = clientWidth <= 520;
    const ratio = Math.max(
      0.1,
      Math.min(
        smallViewport ? (visible.length > 1 ? 3.2 : 1.65) : visible.length > 1 ? 1.25 : 1,
        (clientWidth / displayScale - (smallViewport ? 54 : 128)) / (x1 - x0),
        (clientHeight / displayScale - 104) / (y1 - y0),
      ),
    );
    fittedZoom.current = ratio;
    select(svg.current).call(
      zoomBehavior.current.transform,
      zoomIdentity
        .translate(center.x - ((x0 + x1) * ratio) / 2, center.y - ((y0 + y1) * ratio) / 2)
        .scale(ratio),
    );
  }

  useLayoutEffect(() => {
    if (!view || !svg.current) return;
    const previous = positions.current;
    const scope = `${view.focusId}/${showAll}/${compactViewport}`;
    const freshScope = previousScope.current !== scope;
    previousScope.current = scope;
    const clusterIds = [
      ...new Set(
        view.nodes.filter((node) => node.clusterId !== 'notebook').map((node) => node.clusterId),
      ),
    ];
    const anchors = new Map(
      clusterIds.map((id, index) => {
        const angle = -Math.PI / 2 + (2 * Math.PI * index) / clusterIds.length;
        return [id, { x: center.x + Math.cos(angle) * 259, y: center.y + Math.sin(angle) * 182 }];
      }),
    );
    const measure = document.createElement('canvas').getContext('2d');
    if (measure) measure.font = '700 18px "Be Vietnam Pro", sans-serif';
    const layout = view.nodes.map((node, index): Position => {
      const old = previous.get(node.id);
      const group =
        view.focusId === 'notebook'
          ? anchors.get(node.clusterId)
          : node.clusterId === byId.get(view.focusId)?.clusterId
            ? center
            : anchors.get(node.clusterId);
      const base = group ?? center;
      const seed = stableNumber(node.id);
      const angle = (seed % 6283) / 1000;
      const spread =
        node.kind === 'concept' || node.parentId !== 'notebook'
          ? 28 + (seed % 110) + (node.depth ?? 0) * 70
          : 4;
      const location =
        node.id === view.focusId
          ? center
          : {
              x: base.x + Math.cos(angle) * spread,
              y: base.y + Math.sin(angle) * spread,
            };
      const keep = old && !freshScope;
      const x = keep ? old.x : location.x,
        y = keep ? old.y : location.y;
      const nodeRadius = radius(node, showAll);
      if (measure)
        measure.font = `700 ${!showAll && (node.depth ?? 0) <= 1 ? 22 : 18}px "Be Vietnam Pro", sans-serif`;
      const label = shorten(node.label, compactViewport ? 24 : 36);
      const labelWidth = measure?.measureText(label).width ?? Array.from(label).length * 13;
      return {
        id: node.id,
        x,
        y,
        tx: keep ? old.x : location.x,
        ty: keep ? old.y : location.y,
        radius: nodeRadius,
        halfWidth: Math.max(nodeRadius, labelWidth / 2),
        top: nodeRadius + 40,
        ...(node.id === view.focusId ? { fx: x, fy: y } : {}),
        index,
      };
    });
    positions.current = new Map(layout.map((item) => [item.id, item]));
    const links = view.edges
      .filter((edge) => edge.kind === 'hierarchy' || edge.kind === 'relation')
      .map((edge) => ({
        source: edge.from,
        target: edge.to,
        hierarchy: edge.kind === 'hierarchy',
      }));
    const simulation = forceSimulation(layout)
      .stop()
      .force(
        'charge',
        forceManyBody<Position>()
          .strength((p) => (p.radius > 15 ? -235 : -90))
          .distanceMax(390),
      )
      .force(
        'collision',
        forceCollide<Position>((p) => p.radius + (p.radius > 15 ? 20 : 8)).iterations(2),
      )
      .force(
        'links',
        forceLink<Position, (typeof links)[number]>(links)
          .id((p) => p.id)
          .distance((link) => (link.hierarchy ? (view.focusId === 'notebook' ? 215 : 125) : 88))
          .strength((link) => (link.hierarchy ? 0.16 : 0.07)),
      )
      .force('x', forceX<Position>((p) => p.tx).strength(0.19))
      .force('y', forceY<Position>((p) => p.ty).strength(0.24))
      .alphaDecay(0.065);
    function draw() {
      for (const p of layout)
        nodeElements.current.get(p.id)?.setAttribute('transform', `translate(${p.x} ${p.y})`);
      for (const edge of view!.edges) {
        const from = positions.current.get(edge.from),
          to = positions.current.get(edge.to);
        const target = edgeElements.current.get(edge.id);
        if (!from || !to || !target) continue;
        const dx = to.x - from.x,
          dy = to.y - from.y,
          length = Math.hypot(dx, dy) || 1;
        const bend = (stableNumber(edge.id) % 2 ? 1 : -1) * Math.min(33, length / 5);
        const path = `M${from.x + (dx / length) * from.radius},${from.y + (dy / length) * from.radius} Q${(from.x + to.x) / 2 - (dy / length) * bend},${(from.y + to.y) / 2 + (dx / length) * bend} ${to.x - (dx / length) * (to.radius + (edge.directed ? 3 : 0))},${to.y - (dy / length) * (to.radius + (edge.directed ? 3 : 0))}`;
        target.querySelector('path')?.setAttribute('d', path);
      }
    }
    simulation.tick(view.nodes.length > 80 ? 52 : 100);
    const gap = 12;
    const placed: Position[] = [];
    for (const position of layout) {
      if (compactViewport && (freshScope || !previous.has(position.id)))
        position.x = center.x + (position.x - center.x) * 0.62;
      const candidates = placed.filter(
        (other) => Math.abs(position.x - other.x) < position.halfWidth + other.halfWidth + gap,
      );
      for (const other of candidates.sort((a, b) => a.y - b.y)) {
        if (position.y + position.radius + gap <= other.y - other.top) break;
        if (position.y - position.top < other.y + other.radius + gap)
          position.y = other.y + other.radius + position.top + gap;
      }
      placed.push(position);
    }
    draw();
    if (freshScope || !interaction.current) fit();
    if (restoreFocus.current && byId.has(restoreFocus.current)) {
      nodeElements.current.get(restoreFocus.current)?.focus();
      restoreFocus.current = undefined;
      setHovered(undefined);
    }
    positionPreview();
    return () => {
      simulation.stop();
    };
  }, [view, byId, showAll, compactViewport]);

  function moveFocus(event: KeyboardEvent<SVGGElement>, node: GraphNode) {
    if (!view) return;
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      if (!showAll && view.focusId !== node.id) restoreFocus.current = node.id;
      onNode(node);
      setHovered(undefined);
      return;
    }
    const index = view.nodes.findIndex((item) => item.id === node.id);
    const next =
      event.key === 'Home'
        ? view.nodes[0]
        : event.key === 'End'
          ? view.nodes.at(-1)
          : event.key === 'ArrowRight' || event.key === 'ArrowDown'
            ? view.nodes[(index + 1) % view.nodes.length]
            : event.key === 'ArrowLeft' || event.key === 'ArrowUp'
              ? view.nodes[(index + view.nodes.length - 1) % view.nodes.length]
              : undefined;
    if (next) {
      event.preventDefault();
      nodeElements.current.get(next.id)?.focus();
    }
  }
  function scaleBy(factor: number) {
    if (svg.current && zoomBehavior.current) {
      interaction.current = true;
      select(svg.current).call(zoomBehavior.current.scaleBy, factor);
    }
  }
  const previewNode = preview ? byId.get(preview) : undefined;
  const previewText = previewNode && summary(previewNode);
  const focusId = byId.has(focus ?? '') ? focus : (activeNodeId ?? view?.nodes[0]?.id);
  return (
    <section
      className="graph-canvas"
      aria-label={c('Đồ thị tri thức', 'Knowledge graph')}
      onPointerLeave={() => setHovered(undefined)}
    >
      <DotPattern />
      <header className="graph-top">{toolbar}</header>
      <div className="graph-body">
        <div className="graph-field">
          <svg
            ref={svg}
            viewBox={`0 0 ${width} ${height}`}
            role="group"
            aria-label={c('Các nút và liên kết', 'Nodes and connections')}
          >
            <defs>
              <marker
                id={`${uid}-arrow`}
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="5"
                markerHeight="5"
                orient="auto-start-reverse"
              >
                <path d="M 0 0 L 10 5 L 0 10 z" fill="context-stroke" />
              </marker>
              <radialGradient id={`${uid}-halo`}>
                <stop offset="22%" stopColor="currentColor" stopOpacity=".26" />
                <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
              </radialGradient>
            </defs>
            <g ref={viewport} data-graph-viewport>
              {view?.edges.map((edge) => {
                const interactive = edge.kind !== 'hierarchy';
                const active = hovered === edge.from || hovered === edge.to;
                const pathId = `${uid}-${edge.id}`;
                const path = `#${pathId}`;
                return (
                  <g
                    key={edge.id}
                    ref={(el) => {
                      if (el) edgeElements.current.set(edge.id, el);
                      else edgeElements.current.delete(edge.id);
                    }}
                    className="graph-edge"
                    data-kind={edge.kind}
                    data-tone={edge.tone}
                    data-distance={
                      showAll
                        ? undefined
                        : Math.max(byId.get(edge.from)?.depth ?? 0, byId.get(edge.to)?.depth ?? 0)
                    }
                    data-muted={showAll && !!hovered && !active}
                    style={{
                      color:
                        edge.kind === 'hierarchy'
                          ? color(byId.get(edge.to)?.clusterId ?? '')
                          : undefined,
                    }}
                    role={interactive ? 'button' : undefined}
                    aria-label={interactive ? edgeName(edge, lang) : undefined}
                    tabIndex={interactive ? (edgeTabStop === edge.id ? 0 : -1) : undefined}
                    onFocus={interactive ? () => setEdgeFocus(edge.id) : undefined}
                    onClick={interactive ? () => onEdge(edge) : undefined}
                    onKeyDown={
                      interactive
                        ? (event) => {
                            if (event.key === 'Enter' || event.key === ' ') {
                              event.preventDefault();
                              onEdge(edge);
                            }
                            if (
                              ['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp'].includes(
                                event.key,
                              )
                            ) {
                              event.preventDefault();
                              const index = selectableEdges.findIndex(
                                (item) => item.id === edge.id,
                              );
                              const step =
                                event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1;
                              edgeElements.current
                                .get(
                                  selectableEdges[
                                    (index + step + selectableEdges.length) % selectableEdges.length
                                  ].id,
                                )
                                ?.focus();
                            }
                          }
                        : undefined
                    }
                  >
                    <defs>
                      <path id={pathId} pathLength={100} />
                    </defs>
                    <use
                      href={path}
                      className="graph-edge-line"
                      markerEnd={edge.directed ? `url(#${uid}-arrow)` : undefined}
                    />
                    {beams.has(edge.id) && <AnimatedBeam key={beamNode} path={path} />}
                    {interactive && <use href={path} className="graph-edge-hit" />}
                  </g>
                );
              })}
              {view?.nodes.map((node) => {
                const r = radius(node, showAll);
                const isFocus = activeNodeId === node.id;
                const hot = hovered === node.id;
                const showLabel =
                  ((!showAll || node.kind !== 'concept') && view.nodes.length <= 24) ||
                  isFocus ||
                  hot ||
                  scale / fittedZoom.current >= 1.45;
                const label = showLabel
                  ? shorten(node.label, compactViewport ? 24 : 36)
                  : node.label;
                const showCount = node.kind !== 'concept' && node.count > 0;
                const square = node.kind === 'notebook' || node.kind === 'source';
                const icon =
                  node.kind === 'notebook'
                    ? 'book-open'
                    : node.kind === 'source'
                      ? 'documents'
                      : node.kind === 'concept'
                        ? undefined
                        : 'folder';
                return (
                  <g
                    key={node.id}
                    ref={(el) => {
                      if (el) nodeElements.current.set(node.id, el);
                      else nodeElements.current.delete(node.id);
                    }}
                    className="graph-node"
                    data-draft={node.draft ? 'true' : undefined}
                    data-kind={node.kind}
                    data-current={isFocus}
                    data-distance={showAll ? undefined : node.depth}
                    data-muted={showAll && !!neighbors && !neighbors.has(node.id)}
                    style={{ color: color(node.clusterId) }}
                    role="button"
                    tabIndex={focusId === node.id ? 0 : -1}
                    aria-label={showCount ? `${node.label} ${node.count}` : node.label}
                    aria-describedby={previewNode?.id === node.id ? `${uid}-preview` : undefined}
                    onPointerEnter={(event) => {
                      if (event.pointerType === 'mouse') show(node.id);
                    }}
                    onPointerLeave={hide}
                    onFocus={() => {
                      setFocus(node.id);
                      show(node.id);
                    }}
                    onBlur={hide}
                    onClick={(event) => {
                      if (!event.defaultPrevented) {
                        setHovered(undefined);
                        onNode(node);
                      }
                    }}
                    onKeyDown={(event) => moveFocus(event, node)}
                  >
                    {(node.kind !== 'concept' || (!showAll && (node.depth ?? 0) < 2)) && (
                      <circle r={r + 23} className="graph-node-halo" fill={`url(#${uid}-halo)`} />
                    )}
                    <circle
                      r={Math.max(compactViewport ? 36 : 23, r + 4)}
                      className="graph-node-hit"
                    />
                    {square ? (
                      <rect
                        className="graph-node-dot"
                        x={-r}
                        y={-r}
                        width={r * 2}
                        height={r * 2}
                        rx={r * 0.42}
                      />
                    ) : (
                      <circle r={r} className="graph-node-dot" />
                    )}
                    {icon && (node.kind === 'notebook' || !showCount) && (
                      <Icon
                        name={icon}
                        className="graph-node-symbol"
                        x={-r * 0.46}
                        y={-r * 0.46}
                        size={r * 0.92}
                      />
                    )}
                    {(showLabel || (showCount && node.kind !== 'notebook')) && (
                      <text textAnchor="middle">
                        {showLabel && (
                          <tspan x="0" y={-r - 13} className="graph-node-label">
                            {label}
                          </tspan>
                        )}
                        {showCount && node.kind !== 'notebook' && (
                          <tspan x="0" y="4" className="graph-node-count">
                            {showLabel ? ` ${node.count}` : node.count}
                          </tspan>
                        )}
                      </text>
                    )}
                  </g>
                );
              })}
            </g>
          </svg>
          {previewNode && (
            <div
              className="graph-preview"
              ref={previewBox}
              data-node={previewNode.id}
              role="tooltip"
              id={`${uid}-preview`}
              onPointerEnter={() => clearTimeout(hideTimer.current)}
              onPointerLeave={hide}
            >
              <div className="graph-preview-heading">
                <strong>{previewNode.label}</strong>
                {previewNode.draft && <span className="status-badge">{c('Nháp', 'Draft')}</span>}
              </div>
              {previewText && (
                <div className="knowledge-preview-content">
                  <SourceMarkdown value={previewText} preview />
                </div>
              )}
            </div>
          )}
          {children}
        </div>
        {details}
      </div>
      <footer className="graph-footer">
        {legend}
        <div className="graph-controls" aria-label={c('Điều khiển đồ thị', 'Graph controls')}>
          <button
            type="button"
            onClick={() => scaleBy(0.8)}
            title={c('Thu nhỏ', 'Zoom out')}
            aria-label={c('Thu nhỏ', 'Zoom out')}
          >
            <Icon name="minus" size={16} />
          </button>
          <button
            type="button"
            onClick={() => scaleBy(1.25)}
            title={c('Phóng to', 'Zoom in')}
            aria-label={c('Phóng to', 'Zoom in')}
          >
            <Icon name="add" size={16} />
          </button>
          <button
            type="button"
            onClick={fit}
            title={c('Vừa khung', 'Fit view')}
            aria-label={c('Vừa khung', 'Fit view')}
          >
            <Icon name="locate-fixed" size={16} />
          </button>
        </div>
      </footer>
    </section>
  );
}
