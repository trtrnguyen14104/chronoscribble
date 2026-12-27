import {
  useEffect,
  useEffectEvent,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import {
  bounds,
  canvasProjection,
  connectionPath,
  edgeOffsets,
  type Position,
} from './graph-layout';
import { NodeIcon, IconPicker } from './NodeIcon';
import { colors, topicColorIndex } from './Library';
import logo from './assets/chronoscribble.svg';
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

const width = 1100,
  height = 560;
const center = { x: width / 2, y: height / 2 };

function graphLabel(label: string) {
  if (label.length <= 12) return [label];
  const mid = Math.floor(label.length / 2);
  const breaks = Array.from(label.matchAll(/[ /-]/g), (m) => m.index! + 1);
  const at = breaks.sort((a, b) => Math.abs(a - mid) - Math.abs(b - mid))[0];
  const split = at && Math.abs(at - mid) < 4 ? at : mid;
  return [label.slice(0, split).trim(), label.slice(split).trim()];
}

export default function GraphCanvas({
  view: source,
  showAll,
  selectedId,
  lang,
  summary,
  onNode,
  onEdge,
  toolbar,
  onParent,
  onExitSection,
  onOpen,
  bookId,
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
  onParent: () => void;
  onExitSection: () => void;
  onOpen: () => void;
  bookId: string;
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
  const [percent, setPercent] = useState(100);
  const [picker, setPicker] = useState<GraphNode>();
  const zoomLevel = useRef(1);
  const fittedZoom = useRef(1);
  const [frame, setFrame] = useState({ width, height });
  const compactViewport = frame.width <= 580;
  const [anchors, setAnchors] = useState<Record<string, string>>({});
  const [collapsedScope, setCollapsedScope] = useState<string>();
  const scope = JSON.stringify([
    bookId,
    source?.focusId,
    source?.sectionLabel,
    source?.sectionLabel && source.nodes[1]?.id,
    showAll,
  ]);
  const collapsed = collapsedScope === scope;
  const projection = useMemo(() => {
    if (!source) return;
    const canvas = document.createElement('canvas').getContext('2d');
    return canvasProjection(
      source,
      frame.width,
      frame.height,
      (label, size) => {
        if (!canvas) return label.length * size;
        canvas.font = '600 ' + size + 'px "Be Vietnam Pro", sans-serif';
        return Math.ceil(canvas.measureText(label).width);
      },
      anchors[scope],
      collapsed,
    );
  }, [source, frame, anchors, scope, collapsed]);
  const view = projection?.view;
  const layout = projection?.layout ?? new Map<string, Position>();
  const paged = !!projection && projection.pages > 1;
  const pruned = source && view && source.nodes.length > view.nodes.length && !paged;
  const hasDepth = source?.nodes.some((node) => (node.depth ?? 0) > 1);
  const parent = layout.get('parent');
  const focusBox = layout.get(view?.focusId ?? '');
  const current = view?.nodes.find((node) => node.id === view.focusId);
  const iconItem = (node: GraphNode) =>
    node.kind === 'notebook'
      ? { ...node, id: bookId }
      : node.kind === 'unfiled'
        ? { ...node, id: bookId + '.unfiled' }
        : node;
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
  const offsets = useMemo(() => edgeOffsets(view?.edges ?? []), [view]);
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

  const finishZoom = useEffectEvent((event: Event | null) => {
    const element = svg.current;
    if (!element) return;
    const scale =
      zoomLevel.current * Math.min(element.clientWidth / width, element.clientHeight / height);
    setPercent(Math.round(scale * 100));
    if (!interaction.current || (event && event.type !== 'wheel' && event.type !== 'touchend'))
      return;
    const relative = zoomLevel.current / fittedZoom.current;
    if (relative < 0.72) {
      if (view?.sectionLabel) onExitSection();
      else if (hasDepth && !pruned && !paged) setCollapsedScope(scope);
    } else if (relative > 1.4) {
      const target = hovered && byId.get(hovered);
      if (target && target.kind === 'section') onNode(target);
      else if (collapsed) setCollapsedScope(undefined);
    }
  });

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
      .scaleExtent([0.025, 12])
      .clickDistance(7)
      .filter(
        (event) =>
          !event.target.closest('foreignObject') &&
          event.type !== 'dblclick' &&
          (!event.ctrlKey || event.type === 'wheel') &&
          !event.button,
      )
      .on('start', (event) => {
        if (event.sourceEvent) interaction.current = true;
      })
      .on('zoom', (event) => {
        layer.setAttribute('transform', event.transform.toString());
        zoomLevel.current = event.transform.k;
        positionPreview();
      })
      .on('end', (event) => finishZoom(event.sourceEvent));
    browser.call(behavior).on('dblclick.zoom', null);
    zoomBehavior.current = behavior;
    const resized = () => {
      const w = element.clientWidth;
      const h = element.clientHeight + (element.dataset.paged === 'true' ? 46 : 0);
      if (w && h)
        setFrame((old) => (old.width === w && old.height === h ? old : { width: w, height: h }));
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
    const { left: x0, right: x1, top: y0, bottom: y1 } = bounds(positions.current);
    const ratio = Math.max(
      12 / 14 / displayScale,
      Math.min(1.05, (clientWidth - 40) / (x1 - x0), (clientHeight - 30) / (y1 - y0)) /
        displayScale,
    );
    fittedZoom.current = ratio;
    zoomBehavior.current.scaleExtent([0.45 / displayScale, 4 / displayScale]);
    select(svg.current).call(
      zoomBehavior.current.transform,
      zoomIdentity
        .translate(center.x - ((x0 + x1) * ratio) / 2, center.y - ((y0 + y1) * ratio) / 2)
        .scale(ratio),
    );
  }

  useLayoutEffect(() => {
    if (!view || !svg.current) return;
    const signature = [scope, projection.page, frame.width, frame.height, collapsed].join('/');
    const fresh = previousScope.current !== signature;
    previousScope.current = signature;
    positions.current = layout;
    if (fresh || !interaction.current) fit();
    if (restoreFocus.current && byId.has(restoreFocus.current)) {
      nodeElements.current.get(restoreFocus.current)?.focus();
      restoreFocus.current = undefined;
      setHovered(undefined);
    }
    positionPreview();
  }, [view, layout, scope, projection, frame, collapsed, byId]);

  useEffect(() => {
    const keys = (event: globalThis.KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.ctrlKey ||
        event.altKey ||
        event.metaKey ||
        document.querySelector('dialog[open]') ||
        (event.target instanceof HTMLElement &&
          event.target.closest('input,textarea,select,[contenteditable]'))
      )
        return;
      if (event.key.toLowerCase() === 'f') {
        setCollapsedScope(undefined);
        fit();
      }
    };
    window.addEventListener('keydown', keys);
    return () => window.removeEventListener('keydown', keys);
  }, []);
  function moveFocus(event: KeyboardEvent<SVGGElement>, node: GraphNode) {
    if (!view) return;
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      if (view.focusId !== node.id) restoreFocus.current = node.id;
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
  function changePage(index: number) {
    const id = projection?.starts[index];
    if (!id) return;
    setHovered(undefined);
    setAnchors((previous) => ({ ...previous, [scope]: id }));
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
            data-paged={paged}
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
            </defs>
            <g ref={viewport} data-graph-viewport>
              {parent && focusBox && view?.parent && (
                <>
                  <path d={connectionPath(focusBox, parent, false)} className="parent-connector" />
                  <g
                    className="parent-node"
                    transform={'translate(' + parent.x + ',0)'}
                    tabIndex={0}
                    role="button"
                    aria-label={c('Lên nhánh cha', 'Go to parent branch')}
                    onClick={onParent}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        onParent();
                      }
                    }}
                  >
                    <rect
                      x={-parent.w / 2}
                      y="-23"
                      width={parent.w}
                      height="46"
                      rx="23"
                      fill={parent.fill}
                      stroke="#161616"
                    />
                    {view.parent.kind === 'notebook' ? (
                      <Icon name="book-open" size={18} x={-parent.w / 2 + 14} y={-9} />
                    ) : (
                      <NodeIcon item={view.parent} size={18} x={-parent.w / 2 + 14} y={-9} />
                    )}
                    <text x="11" y="5">
                      {parent.label}
                    </text>
                    <text className="parent-caption" y="51">
                      {c('Nút cha', 'Parent')}
                    </text>
                  </g>
                </>
              )}
              {view?.edges.map((edge) => {
                const from = layout.get(edge.from),
                  to = layout.get(edge.to);
                if (!from || !to) return null;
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
                      color: edge.kind === 'hierarchy' ? 'var(--graph-hierarchy)' : undefined,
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
                      <path
                        id={pathId}
                        pathLength={100}
                        d={connectionPath(
                          from,
                          to,
                          compactViewport,
                          edge.directed,
                          offsets.get(edge.id),
                        )}
                      />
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
                const box = layout.get(node.id)!;
                const { w, h, level, label } = box;
                const choice = node.kind === 'topic' ? topicColorIndex(node.id) : -1;
                const fill = colors[choice] ?? box.fill;
                const main = node.id === view.focusId;
                const featured = level === 1;
                const isFocus = activeNodeId === node.id;
                const showCount = node.kind !== 'concept' && node.count > 0;
                const lines = graphLabel(label);
                const size = Math.max(
                  14,
                  Math.min(
                    compactViewport ? 19 : 28,
                    (compactViewport ? 139 : 195) /
                      Math.max(...lines.map((l) => Array.from(l).length)),
                  ),
                );
                const kind =
                  node.kind === 'topic'
                    ? c('Chủ đề', 'Topic')
                    : node.kind === 'concept'
                      ? c('Khái niệm', 'Concept')
                      : node.kind === 'source'
                        ? c('Tài liệu', 'Document')
                        : '';
                const leaf = showAll && level >= 3 && !node.count;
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
                    transform={'translate(' + box.x + ',' + box.y + ')'}
                    data-level={level}
                    data-main={main}
                    data-muted={showAll && !!neighbors && !neighbors.has(node.id)}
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
                    <rect
                      className="graph-node-hit"
                      x={-w / 2 - 4}
                      y={-h / 2 - 4}
                      width={w + 8}
                      height={h + 8}
                    />
                    {main ? (
                      <>
                        <circle className="graph-node-dot" r={w / 2} fill={fill} />
                        <NodeIcon
                          item={iconItem(node)}
                          size={30}
                          x={-15}
                          y={-h * 0.36}
                          fallback={
                            node.kind === 'notebook' ? (
                              <image x={-20} y={-h * 0.37} width="40" height="40" href={logo} />
                            ) : undefined
                          }
                        />
                        <text className="hub-label" style={{ fontSize: size }}>
                          {lines.map((line, i) => (
                            <tspan
                              key={i}
                              x="0"
                              y={size * (i - (lines.length - 1) / 2) + size * 0.43}
                            >
                              {line}
                            </tspan>
                          ))}
                        </text>
                        {node.kind === 'notebook' ? (
                          <path
                            d={'M-42 ' + h * 0.28 + 'q42 -9 84 -4m-68 6q24 -4 51 -2'}
                            stroke="#161616"
                            strokeWidth="2.6"
                            fill="none"
                            strokeLinecap="round"
                          />
                        ) : (
                          <text y={h * 0.31}>{kind}</text>
                        )}
                        <path
                          d="M0 0l6 -16M8 5l16 -14M12 13l17 -3"
                          transform={'translate(' + w * 0.39 + ',' + -h * 0.34 + ')'}
                          fill="none"
                          stroke="#ff9800"
                          strokeWidth="3"
                          strokeLinecap="round"
                        />
                        <Icon
                          name="sparkle"
                          x={-w * 0.66}
                          y={h * 0.28}
                          size={20}
                          className="hub-spark"
                        />
                      </>
                    ) : leaf ? (
                      <>
                        <circle
                          className="graph-node-dot"
                          cx={box.side > 0 ? -w / 2 + 9 : w / 2 - 9}
                          r={8}
                          fill={fill}
                        />
                        <text y="5" x={box.side * 10}>
                          {label}
                        </text>
                      </>
                    ) : (
                      <>
                        <rect
                          className="graph-node-dot"
                          x={-w / 2}
                          y={-h / 2}
                          width={w}
                          height={h}
                          rx={featured ? 16 : h / 2}
                          fill={featured ? fill : '#fffef8'}
                        />
                        {featured && node.kind === 'section' ? (
                          <Icon name="layers" x={-w / 2 + 14} y={-10} size={20} />
                        ) : (
                          featured && (
                            <NodeIcon item={iconItem(node)} x={-w / 2 + 15} y={-10} size={20} />
                          )
                        )}
                        <text>
                          {(box.lines ?? [label]).map((line, i, parts) => (
                            <tspan
                              key={i}
                              x={node.kind === 'section' ? 0 : featured ? 13 : 0}
                              y={(featured ? 6 : 5) + (i - (parts.length - 1) / 2) * 20}
                            >
                              {line}
                            </tspan>
                          ))}
                        </text>
                        {node.kind === 'section' && (
                          <>
                            <rect
                              x={w / 2 - 41}
                              y={-14}
                              width={34}
                              height={28}
                              rx={12}
                              fill="#ffffffaa"
                            />
                            <text className="section-count" x={w / 2 - 24} y={5}>
                              {node.count}
                            </text>
                          </>
                        )}
                      </>
                    )}
                  </g>
                );
              })}
              {current && focusBox && !compactViewport && (
                <foreignObject x="-99" y={focusBox.h / 2 + 18} width="198" height="56">
                  <div className="node-tools">
                    <button onClick={onOpen}>
                      <Icon name="arrow-up-right" size={16} />
                      {c('Mở', 'Open')}
                    </button>
                    <button
                      title={c('Đổi biểu tượng', 'Change icon')}
                      aria-label={c('Đổi biểu tượng', 'Change icon')}
                      onClick={() => setPicker(current)}
                    >
                      <Icon name="shapes" size={19} />
                    </button>
                    <button
                      aria-label={c('Phóng to nút', 'Zoom to node')}
                      title={c('Phóng to nút', 'Zoom to node')}
                      onClick={() => {
                        if (svg.current && zoomBehavior.current) {
                          interaction.current = true;
                          select(svg.current).call(
                            zoomBehavior.current.transform,
                            zoomIdentity
                              .translate(center.x, center.y - 12)
                              .scale(Math.min(4, fittedZoom.current * 1.5)),
                          );
                        }
                      }}
                    >
                      <Icon name="magnifying-glass-plus" size={18} />
                    </button>
                  </div>
                </foreignObject>
              )}
            </g>
          </svg>
          {paged && projection && (
            <nav className="graph-pages capsule" aria-label={c('Trang đồ thị', 'Graph pages')}>
              <button
                type="button"
                disabled={projection.page === 0}
                aria-label={c('Trang trước', 'Previous page')}
                onClick={() => changePage(projection.page - 1)}
              >
                <Icon name="caret-left" size={16} />
              </button>
              <span aria-live="polite">{projection.range}</span>
              <button
                type="button"
                disabled={projection.page + 1 === projection.pages}
                aria-label={c('Trang sau', 'Next page')}
                onClick={() => changePage(projection.page + 1)}
              >
                <Icon name="caret-right" size={16} />
              </button>
            </nav>
          )}
          {pruned && (
            <div className="graph-depth-hint">
              {collapsed ? (
                <button onClick={() => setCollapsedScope(undefined)}>
                  {c('Mở rộng nhánh', 'Expand branches')}
                </button>
              ) : (
                c('Chọn một nhánh để xem sâu hơn', 'Open a branch to see more')
              )}
            </div>
          )}
          {compactViewport && view?.parent && (
            <button
              className="mobile-parent icon-button"
              aria-label={c('Lên nhánh cha', 'Go to parent branch')}
              onClick={onParent}
            >
              <Icon name="arrow-bend-up-left" size={20} />
            </button>
          )}
          {compactViewport && current && (
            <button
              className="mobile-node-icon icon-button"
              aria-label={c('Đổi biểu tượng', 'Change icon')}
              onClick={() => setPicker(current)}
            >
              <Icon name="shapes" size={20} />
            </button>
          )}
          {picker && (
            <IconPicker item={iconItem(picker)} lang={lang} close={() => setPicker(undefined)} />
          )}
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
          <span>{percent}%</span>
          <button
            type="button"
            onClick={() => scaleBy(1.25)}
            title={c('Phóng to', 'Zoom in')}
            aria-label={c('Phóng to', 'Zoom in')}
          >
            <Icon name="add" size={16} />
          </button>
          <div className="graph-controls-divider" aria-hidden="true" />
          <button
            type="button"
            onClick={() => {
              setCollapsedScope(undefined);
              fit();
            }}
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
