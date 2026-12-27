import {
  useMemo,
  Suspense,
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import { Icon } from './Icon';
import { Modal } from './Modal';
import { NodeIcon } from './NodeIcon';
import guide from './assets/guide.png';
import welcome from './assets/welcome.png';
import { lazyView } from './lazy-view';
import { conceptName as noteName, edgeName, translate } from './i18n';
import type {
  GraphEdge,
  GraphNode,
  KnowledgeGraphView,
} from '../../../packages/contracts/knowledge-graph.ts';
import { api, type Concept, type Preferences, type Source, type Topic } from './api';
import { sourceHref, type SourceLocation } from './source-context';
import { SourceAnalysisBadge } from './SourceAnalysis';
import { SourceMarkdown, SourceReading } from './SourceMarkdown';
import { Tree, type TreeViewElement } from './FileTree';

const GraphCanvas = lazyView(() => import('./GraphCanvas'));

type Node = {
  key: string;
  kind: 'folder' | 'note';
  id: string;
  label: string;
  level: number;
  parent?: string;
  children: boolean;
};
type NotePlacement = { id: string; parentId: string | null };
const normalizeSearch = (value: string) =>
  value.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/g, 'd');

function notePreview(note?: Concept) {
  const preferred = note?.contents.find(
    (content) => content.id === note.preferredContentId && content.reviewStatus !== 'rejected',
  );
  const content = preferred ?? note?.contents.find((item) => item.reviewStatus !== 'rejected');
  const parts = [content?.summary, content?.study?.markdown].map((value) => value?.trim());
  return [...new Set(parts.filter(Boolean))].join('\n\n') || note?.userNote || '';
}

export function KnowledgeTree({
  root,
  npath,
  lang,
  name,
  folders,
  notes,
  sources,
  folderId,
  noteId,
  sourceId,
  graphSection,
  preferences,
  unfiled,
  noteContent,
  revision,
  onSearch,
  onUpload,
  settingsLink,
  onRename,
  onFolder,
  onNote,
  onChanged,
}: {
  root: string;
  npath: string;
  lang: string;
  name: string;
  folders: Topic[];
  notes: Concept[];
  sources: Source[];
  folderId?: string;
  noteId?: string;
  sourceId?: string;
  graphSection?: string;
  preferences?: Preferences;
  unfiled: boolean;
  noteContent: ReactNode;
  revision: number;
  onSearch: () => void;
  onUpload: (paste?: boolean, files?: File[]) => void;
  settingsLink: ReactNode;
  onRename: () => void;
  onFolder: (folder?: Topic, parent?: string) => void;
  onNote: () => void;
  onChanged: () => void;
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const heading = useId();
  const workspace = useRef<HTMLElement>(null);
  const tree = useRef<HTMLDivElement>(null);
  const navigation = useRef<number | undefined>(undefined);
  const [branch, setBranch] = useState<Record<string, boolean>>({});
  const [focusKey, setFocus] = useState('');
  const [preview, setPreview] = useState<string>();
  const [dockedDetails, setDockedDetails] = useState(
    () => !!noteId || !!sourceId || localStorage.getItem('chronoscribble.graph.details') === 'open',
  );
  const [generations, setGenerations] = useState(2);
  const [tools, setTools] = useState(false);
  const [shortcuts, setShortcuts] = useState(false);
  const [filters, setFilters] = useState(false);
  const [excluded, setExcluded] = useState<string[]>([]);
  const [drafts, setDrafts] = useState(true);
  const [inferred, setInferred] = useState(true);
  const t = translate(lang === 'vi' ? 'vi' : 'en');
  const empty = !notes.length && !folders.length && !sources.length;
  const needsReview =
    sources.filter((s) => s.analysis?.reviewPending).length +
    notes.filter((note) => note.contents.some((content) => content.reviewStatus === 'pending'))
      .length;
  const [fullscreen, setFullscreen] = useState(false);
  const [fullscreenDetails, setFullscreenDetails] = useState(false);
  const [fullscreenError, setFullscreenError] = useState(false);
  const detailsOpen = fullscreen ? fullscreenDetails : dockedDetails;
  const setDetailsOpen = fullscreen ? setFullscreenDetails : setDockedDetails;
  const [theme, setTheme] = useState(() => {
    const saved =
      localStorage.getItem('chronoscribble.graph.theme') ??
      localStorage.getItem('omniscribe.graph.theme');
    return saved === 'dark' || saved === 'light'
      ? saved
      : matchMedia('(prefers-color-scheme: dark)').matches
        ? 'dark'
        : 'light';
  });
  const [allMode, setShowAll] = useState(false);
  const [hops, setHops] = useState('');
  const [ideaGroup, setIdeaGroup] = useState<string>();
  const [returnGroup, setReturnGroup] = useState<{ nodeId: string; label: string; hash: string }>();
  const [groupError, setGroupError] = useState('');
  const [groupPending, setGroupPending] = useState(false);
  const [outline, setOutline] = useState(false);
  const [activeEdge, setActiveEdge] = useState<GraphEdge>();
  const readingSource = sources.find((source) => source.id === sourceId);
  const [projection, setProjection] = useState<{ url: string; view: KnowledgeGraphView }>();
  const [notePlacements, setNotePlacements] = useState<NotePlacement[]>();
  const [contentsError, setContentsError] = useState(false);
  const [contentsRetry, setContentsRetry] = useState(0);
  const [graphError, setGraphError] = useState('');
  const [retry, setRetry] = useState(0);
  const [query, setQuery] = useState('');
  const outlineToggle = useRef<HTMLButtonElement>(null);
  const outlinePanel = useRef<HTMLElement>(null);
  const results = useRef<HTMLDivElement>(null);
  const kind =
    readingSource?.status === 'ready'
      ? 'source'
      : noteId
        ? 'concept'
        : folderId
          ? 'topic'
          : unfiled
            ? 'unfiled'
            : 'notebook';
  const selectedId = (kind === 'source' ? sourceId : (noteId ?? folderId)) ?? kind;
  const showAll = kind === 'notebook' || allMode;
  const section =
    graphSection && /^section:[a-f0-9]{24}$/.test(graphSection) && (!showAll || kind === 'notebook')
      ? graphSection
      : undefined;
  function changeSection(id?: string) {
    const [route, query] = location.hash.slice(1).split('?');
    const params = new URLSearchParams(showAll && kind !== 'notebook' ? '' : query);
    if (id) params.set('group', id);
    else params.delete('group');
    location.hash =
      (showAll && kind !== 'notebook' ? root : route) + (params.size ? '?' + params : '');
  }
  const scope = new URLSearchParams({
    kind: showAll ? 'notebook' : kind,
    lang,
    depth: 'all',
    browse: section ?? 'overview',
    drafts: drafts ? 'show' : 'hide',
  });
  if (!showAll && kind !== 'unfiled') scope.set('id', selectedId);
  if (!showAll && kind === 'concept' && hops) scope.set('hops', hops);
  const graphUrl = `${npath}/graph/projection?${scope}`;
  const raw = projection?.url === graphUrl ? projection.view : undefined;
  const priorGroup =
    !section && !showAll && returnGroup?.nodeId === selectedId ? returnGroup : undefined;
  const graph = useMemo(() => {
    if (!raw) return undefined;
    const shown = new Set<string>();
    let deeper = raw.hiddenDescendants ?? 0;
    const visible = raw.nodes.filter((node) => {
      if (node.id === raw.focusId) return true;
      if (!drafts && node.draft) return false;
      if (!showAll && !hops && (node.depth ?? 0) > generations) {
        deeper++;
        return false;
      }
      if (showAll && excluded.includes(node.clusterId)) return false;
      return true;
    });
    visible.forEach((n) => shown.add(n.id));
    const edges = raw.edges.filter(
      (e) => shown.has(e.from) && shown.has(e.to) && (inferred || e.tone !== 'inferred'),
    );
    return {
      ...raw,
      ...(priorGroup
        ? { parent: { kind: 'section' as const, id: priorGroup.hash, label: priorGroup.label } }
        : {}),
      nodes: visible,
      edges,
      hiddenDescendants: deeper,
      totalNodes: raw.totalNodes - raw.nodes.length + visible.length,
      totalEdges: raw.totalEdges - raw.edges.length + edges.length,
    };
  }, [raw, showAll, hops, generations, excluded, drafts, inferred, priorGroup]);
  const picked = raw?.nodes.find((n) => n.id === selectedId);
  const chooseBranch = () => {
    setShowAll(false);
    if (kind === 'notebook') {
      const first = graph?.nodes.find((n) => n.depth === 1);
      if (first) openNode(first);
      else toggleOutline();
    }
  };
  const parent = () => {
    if (section) changeSection();
    else if (priorGroup) location.hash = priorGroup.hash;
    else if (graph?.parent) openNode(graph.parent);
  };
  useEffect(() => {
    if (noteId || sourceId) setDetailsOpen(true);
    if (kind === 'notebook') setShowAll(false);
    setHops('');
    setTools(false);
  }, [noteId, sourceId, folderId, kind]);
  useEffect(() => {
    const handle = (event: globalThis.KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.altKey ||
        document.querySelector('dialog[open]') ||
        (event.target instanceof HTMLElement &&
          event.target.closest('input,textarea,select,[contenteditable]'))
      )
        return;
      if (event.ctrlKey || event.metaKey) {
        if (event.key.toLowerCase() === 'o') {
          event.preventDefault();
          toggleOutline();
        }
        return;
      }
      if (event.key === 'Backspace' && (section || graph?.parent)) {
        event.preventDefault();
        parent();
      }
      if (event.key.toLowerCase() === 'a') {
        if (section) changeSection();
        setShowAll(true);
      }
      if (event.key === 'Escape' && !outline) {
        if (tools) setTools(false);
        else if (filters) setFilters(false);
        else if (detailsOpen) setDetailsOpen(false);
      }
    };
    window.addEventListener('keydown', handle);
    return () => window.removeEventListener('keydown', handle);
  });
  const shortcutList = [
    [t('search'), 'Ctrl K'],
    [c('Mở dàn ý', 'Open graph outline'), 'Ctrl O'],
    [c('Di chuyển giữa các nút', 'Move between nodes'), '← ↑ ↓ →'],
    [c('Mở nút', 'Open node'), 'Enter'],
    [c('Lên nhánh cha', 'Go to parent branch'), 'Backspace'],
    [c('Vừa khung', 'Fit graph to view'), 'F'],
    [c('Tất cả các nút', 'Show all nodes'), 'A'],
    [c('Đóng bảng', 'Close panel'), 'Esc'],
  ];
  const showContents = detailsOpen && !noteId && readingSource?.status !== 'ready' && !activeEdge;
  const loadPlacements = showContents && notes.length > 0;
  const folderById = new Map(folders.map((folder) => [folder.id, folder]));
  const noteById = new Map(notes.map((note) => [note.id, note]));
  const assigned = new Set(folders.flatMap((folder) => folder.conceptIds));
  const unclassified = sources.filter(
    (source) => !folders.some((folder) => folder.sourceIds.includes(source.id)),
  );
  const noteFolder = noteId
    ? folders.find((folder) => folder.conceptIds.includes(noteId))
    : undefined;
  const selectedFolder = folderById.get(folderId ?? '') ?? noteFolder;
  const path: Topic[] = [];
  for (
    let cursor = selectedFolder;
    cursor && !path.some((entry) => entry.id === cursor!.id);
    cursor = folderById.get(cursor.parentId ?? '')
  )
    path.unshift(cursor);
  const expanded = (item: string) => branch[item] ?? path.some((folder) => folder.id === item);
  const nodes: Node[] = [];
  function append(parent: string | undefined, level: number) {
    for (const folder of folders.filter((item) =>
      folderById.has(item.parentId ?? '') ? item.parentId === parent : !parent,
    )) {
      const children =
        folders.some((item) => item.parentId === folder.id) ||
        folder.conceptIds.some((item) => noteById.has(item));
      nodes.push({
        key: folder.id,
        kind: 'folder',
        id: folder.id,
        label: folder.name,
        level,
        parent,
        children,
      });
      if (children && expanded(folder.id)) append(folder.id, level + 1);
    }
    const ids = new Set(
      parent
        ? folderById.get(parent)?.conceptIds
        : notes.filter((note) => !assigned.has(note.id)).map((note) => note.id),
    );
    for (const note of notes
      .filter((item) => ids.has(item.id))
      .sort((a, b) => noteName(a, lang).localeCompare(noteName(b, lang), lang))) {
      nodes.push({
        key: `${parent ?? 'root'}:${note.id}`,
        kind: 'note',
        id: note.id,
        label: noteName(note, lang),
        level,
        parent,
        children: false,
      });
    }
  }
  append(undefined, 1);
  const selectedKey = noteId ? `${noteFolder?.id ?? 'root'}:${noteId}` : folderId;
  const activeKey = [focusKey, selectedKey, nodes[0]?.key].find((key) =>
    nodes.some((node) => node.key === key),
  );
  const itemUrl = (node: Node) => `${root}/${node.kind === 'folder' ? 't' : 'c'}/${node.id}`;
  useEffect(() => {
    setActiveEdge(undefined);
    setPreview(undefined);
    if (navigation.current !== undefined) clearTimeout(navigation.current);
  }, [folderId, noteId, sourceId, unfiled]);
  useEffect(() => {
    if (!loadPlacements) return;
    const controller = new AbortController();
    setContentsError(false);
    api<{ notes?: NotePlacement[] }>(`${npath}/tree`, { signal: controller.signal })
      .then(({ notes }) => {
        if (!controller.signal.aborted) setNotePlacements(notes ?? []);
      })
      .catch(() => {
        if (!controller.signal.aborted) setContentsError(true);
      });
    return () => controller.abort();
  }, [npath, revision, loadPlacements, contentsRetry]);
  useEffect(() => {
    if (sourceId) {
      if (document.fullscreenElement === workspace.current) setFullscreenDetails(true);
      else setDockedDetails(true);
    }
  }, [sourceId]);
  useEffect(() => {
    const update = () => setFullscreen(document.fullscreenElement === workspace.current);
    document.addEventListener('fullscreenchange', update);
    return () => document.removeEventListener('fullscreenchange', update);
  }, []);
  const revisionRef = useRef(revision);
  revisionRef.current = revision;
  useEffect(() => {
    const controller = new AbortController();
    setGraphError('');
    let loaded: KnowledgeGraphView | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      try {
        if (loaded) {
          const state = await api<{ revision: number }>(npath, { signal: controller.signal });
          if (state.revision === loaded.notebookRevision) return;
        }
        const data = await api<KnowledgeGraphView>(graphUrl, { signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!loaded || loaded.notebookRevision !== data.notebookRevision) {
          setProjection({ url: graphUrl, view: data });
          loaded = data;
        }
        setGraphError('');
        if (data.notebookRevision !== revisionRef.current) onChanged();
      } catch (error) {
        if (!controller.signal.aborted) setGraphError((error as Error).message);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, document.hidden ? 6000 : 2000);
      }
    }
    void load();
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [graphUrl, name, retry]);
  useEffect(
    () => () => {
      if (navigation.current !== undefined) clearTimeout(navigation.current);
    },
    [],
  );
  useEffect(() => {
    const close = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') {
        if (navigation.current !== undefined) clearTimeout(navigation.current);
        setPreview(undefined);
      }
    };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, []);

  function move(node?: Node) {
    if (!node) return;
    setFocus(node.key);
    tree.current?.querySelector<HTMLElement>(`[data-tree-key="${CSS.escape(node.key)}"]`)?.focus();
  }
  function keys(event: KeyboardEvent, index: number) {
    const node = nodes[index];
    if (event.key === 'ArrowDown') move(nodes[index + 1]);
    else if (event.key === 'ArrowUp') move(nodes[index - 1]);
    else if (event.key === 'Home') move(nodes[0]);
    else if (event.key === 'End') move(nodes.at(-1));
    else if (event.key === 'ArrowRight' && node.children) {
      if (!expanded(node.id)) setBranch({ ...branch, [node.id]: true });
      else move(nodes[index + 1]);
    } else if (event.key === 'ArrowLeft') {
      if (node.children && expanded(node.id)) setBranch({ ...branch, [node.id]: false });
      else move(nodes.find((item) => item.key === node.parent));
    } else if (event.key === 'Escape') {
      if (navigation.current !== undefined) clearTimeout(navigation.current);
      setPreview(undefined);
    } else return;
    event.preventDefault();
  }
  function showPreview(node: Node) {
    if (navigation.current !== undefined) clearTimeout(navigation.current);
    navigation.current = window.setTimeout(() => setPreview(node.key), 220);
  }
  const folder = folderById.get(folderId ?? '');
  const selectedNote = noteById.get(noteId ?? '');
  const nameFor = (id: string) => graph?.nodes.find((node) => node.id === id)?.label ?? id;
  const related = selectedNote
    ? [
        ...new Set(
          graph?.edges.flatMap((edge) =>
            edge.kind === 'suggestion'
              ? edge.from === selectedNote.id
                ? [edge.to]
                : edge.to === selectedNote.id
                  ? [edge.from]
                  : []
              : [],
          ) ?? [],
        ),
      ].flatMap((id) => noteById.get(id) ?? [])
    : [];
  const suggested = query.trim()
    ? [
        ...folders.map((item) => ({ id: item.id, label: item.name, kind: 'topic' as const })),
        ...notes.map((item) => ({
          id: item.id,
          label: noteName(item, lang),
          kind: 'concept' as const,
        })),
        ...sources
          .filter((item) => item.status === 'ready')
          .map((item) => ({
            id: item.id,
            label: item.title,
            kind: 'source' as const,
          })),
      ]
        .filter((item) => normalizeSearch(item.label).includes(normalizeSearch(query.trim())))
        .slice(0, 12)
    : [];
  function openNode(node: Pick<GraphNode, 'kind' | 'id'>) {
    setQuery('');
    setFilters(false);
    setTools(false);
    if (node.kind === 'section') {
      setActiveEdge(undefined);
      setOutline(false);
      changeSection(node.id);
      return;
    }
    if (node.id === selectedId && node.kind !== 'ideaGroup') {
      setShowAll(false);
      setActiveEdge(undefined);
      setDetailsOpen(true);
      return;
    }
    if (node.kind === 'topic' || node.kind === 'unfiled') setDetailsOpen(false);
    if (node.kind !== 'ideaGroup') {
      if (raw?.sectionLabel) setShowAll(false);
      setReturnGroup(
        raw?.sectionLabel
          ? { nodeId: node.id, label: raw.sectionLabel, hash: location.hash }
          : undefined,
      );
    }
    setActiveEdge(undefined);
    setOutline(false);
    setIdeaGroup(node.kind === 'ideaGroup' ? node.id : undefined);
    if (node.kind === 'notebook' && selectedId !== 'notebook') {
      location.hash = root;
      return;
    }
    if (node.kind === 'topic') location.hash = `${root}/t/${node.id}`;
    if (node.kind === 'concept') location.hash = `${root}/c/${node.id}`;
    if (node.kind === 'source') {
      setDetailsOpen(true);
      location.hash = `${root}?source=${encodeURIComponent(node.id)}`;
    }
    if (node.kind === 'unfiled') location.hash = `${root}?view=unfiled`;
  }
  async function reviewGroup(firstId: string, secondId: string, accepted: boolean) {
    setGroupPending(true);
    setGroupError('');
    try {
      await api(`${npath}/topics/${folderId}/semantic-group-review`, {
        method: 'POST',
        body: { firstId, secondId, accepted },
      });
      setRetry((value) => value + 1);
    } catch (error) {
      setGroupError((error as Error).message);
    } finally {
      setGroupPending(false);
    }
  }
  function toggleOutline() {
    setFilters(false);
    setOutline(!outline);
    requestAnimationFrame(() => {
      if (outline) outlineToggle.current?.focus();
      else outlinePanel.current?.querySelector<HTMLButtonElement>('button')?.focus();
    });
  }
  function toggleDetails() {
    setDetailsOpen(!detailsOpen);
    if (!fullscreen)
      localStorage.setItem('chronoscribble.graph.details', detailsOpen ? 'closed' : 'open');
  }
  function toggleTheme() {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    localStorage.setItem('chronoscribble.graph.theme', next);
  }
  async function toggleFullscreen() {
    if (!workspace.current) return;
    setFullscreenError(false);
    try {
      if (fullscreen) await document.exitFullscreen();
      else {
        setFullscreenDetails(false);
        await workspace.current.requestFullscreen();
      }
    } catch {
      setFullscreenError(true);
    }
  }
  useEffect(() => {
    if (!outline) return;
    const escape = (event: globalThis.KeyboardEvent) => {
      if (
        event.key === 'Escape' &&
        !event.defaultPrevented &&
        !(
          event.target instanceof HTMLElement &&
          event.target.closest('dialog, [role="dialog"], input,textarea,select')
        )
      )
        toggleOutline();
    };
    window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
  }, [outline]);
  const describeNode = (node: GraphNode) => {
    if (node.kind === 'section') return node.examples?.join(' · ') ?? '';
    if (node.kind === 'concept') return notePreview(noteById.get(node.id));
    const topic = folderById.get(node.id);
    if (node.kind === 'source') return sources.find((item) => item.id === node.id)?.title ?? '';
    const children = folders
      .filter((folder) => folder.parentId === node.id)
      .map((folder) => folder.name);
    const documentIds = new Set(topic?.sourceIds ?? []);
    const examples = [
      ...children,
      ...sources.filter((source) => documentIds.has(source.id)).map((source) => source.title),
    ].slice(0, 3);
    return examples.join(' · ') || c(`${node.count} mục trực tiếp`, `${node.count} direct items`);
  };

  function notebookContents() {
    const childTopics = new Map<string | undefined, Topic[]>();
    const sourceById = new Map(sources.map((item) => [item.id, item]));
    const placementById = new Map(notePlacements?.map((item) => [item.id, item]));
    for (const entry of folders) {
      const parent = folderById.has(entry.parentId ?? '') ? entry.parentId : undefined;
      const siblings = childTopics.get(parent) ?? [];
      siblings.push(entry);
      childTopics.set(parent, siblings);
    }

    function entries(topic?: Topic): TreeViewElement[] {
      const contents: TreeViewElement[] = (unfiled ? [] : (childTopics.get(topic?.id) ?? [])).map(
        (entry) => ({
          id: entry.id,
          name: entry.name,
          icon: <NodeIcon item={{ id: entry.id, kind: 'topic', label: entry.name }} size={17} />,
          folder: true,
          href: `#${root}/t/${entry.id}`,
          actionLabel: c(`Mở chủ đề ${entry.name}`, `Open folder ${entry.name}`),
          children: entries(entry),
        }),
      );
      const docs = topic ? topic.sourceIds.flatMap((id) => sourceById.get(id) ?? []) : unclassified;
      const read = topic
        ? topic.conceptIds.flatMap((id) => noteById.get(id) ?? [])
        : notes.filter((note) => !assigned.has(note.id));
      const readIds = new Set(read.map((note) => note.id));
      const byParent = new Map<string | undefined, Concept[]>();
      for (const note of read) {
        const parentId = placementById.get(note.id)?.parentId;
        const parent = parentId && readIds.has(parentId) ? parentId : undefined;
        const siblings = byParent.get(parent) ?? [];
        siblings.push(note);
        byParent.set(parent, siblings);
      }
      function noteEntries(parent?: string): TreeViewElement[] {
        return (byParent.get(parent) ?? []).map((note) => {
          const title = noteName(note, lang);
          const text = notePreview(note);
          const children = noteEntries(note.id);
          return {
            id: note.id,
            name: title,
            icon: <NodeIcon item={{ id: note.id, kind: 'concept', label: title }} size={17} />,
            folder: children.length > 0,
            href: `#${root}/c/${note.id}`,
            actionLabel: c(`Mở mục đọc ${title}`, `Open note ${title}`),
            children,
            preview: text && (
              <div className="file-tree-excerpt knowledge-preview-content">
                <SourceMarkdown value={text} />
              </div>
            ),
          };
        });
      }
      const standalone = noteEntries();
      if (standalone.length) {
        contents.push({
          id: 'notes',
          name: c('Mục đọc', 'Notes'),
          folder: true,
          initiallyOpen: true,
          children: standalone,
        });
      }
      if (docs.length) {
        contents.push({
          id: 'sources',
          name: topic
            ? c('Tài liệu nguồn', 'Source documents')
            : c('Tài liệu chưa phân loại', 'Unfiled documents'),
          folder: true,
          initiallyOpen: true,
          children: docs.map((source) => ({
            id: source.id,
            name: source.title,
            href: `#${root}/s/${source.id}`,
            badge: <SourceAnalysisBadge analysis={source.analysis} lang={lang} />,
          })),
        });
      }
      return contents;
    }
    return entries(folder);
  }
  const reading = readingSource?.activeRevisionId && readingSource.status === 'ready';
  const contents =
    showContents && (!loadPlacements || notePlacements || contentsError) ? notebookContents() : [];
  const fullscreenLabel = fullscreen
    ? c('Thoát toàn màn hình', 'Exit full screen')
    : c('Toàn màn hình', 'Full screen');
  const themeLabel =
    theme === 'dark'
      ? c('Đổi sang giao diện sáng', 'Switch to light theme')
      : c('Đổi sang giao diện tối', 'Switch to dark theme');
  const details = (
    <article
      className="graph-paper"
      id={`${heading}-details`}
      data-contents={!activeEdge && !noteId && !reading}
      hidden={!detailsOpen}
    >
      <button
        className="icon-button paper-close"
        aria-label={c('Đóng chi tiết', 'Close details')}
        onClick={toggleDetails}
      >
        <Icon name="x" size={17} />
      </button>
      {activeEdge ? (
        <GraphConnection
          edge={activeEdge}
          nameFor={nameFor}
          root={root}
          npath={npath}
          lang={lang}
          onEndpoint={(id) => {
            const node = graph?.nodes.find((item) => item.id === id);
            if (node) openNode(node);
          }}
        />
      ) : readingSource?.activeRevisionId && readingSource.status === 'ready' ? (
        <SourceReading
          key={readingSource.activeRevisionId}
          source={{ ...readingSource, activeRevisionId: readingSource.activeRevisionId }}
          root={root}
          npath={npath}
          lang={lang}
          preferences={preferences}
          onChanged={onChanged}
        />
      ) : (
        <>
          {(folder || selectedNote) && (
            <nav className="knowledge-breadcrumb" aria-label={c('Đường dẫn mục', 'Item path')}>
              <a href={`#${root}`}>{c('Sổ', 'Notebook')}</a>
              {path.map((item) => (
                <a key={item.id} href={`#${root}/t/${item.id}`}>
                  <Icon name="chevron-right" size={13} />
                  {item.name}
                </a>
              ))}
            </nav>
          )}
          {noteId ? (
            <>
              {noteContent}
              {related.length > 0 && (
                <section className="knowledge-related">
                  <h3>{c('AI gợi ý mục liên quan', 'AI-suggested related notes')}</h3>
                  {related.map((note) => (
                    <a key={note.id} href={`#${root}/c/${note.id}`}>
                      {noteName(note, lang)} <Icon name="arrow-up-right" size={14} />
                    </a>
                  ))}
                </section>
              )}
            </>
          ) : (
            <>
              <div className="knowledge-article-heading">
                <h2>
                  {folder?.name ??
                    (unfiled
                      ? c('Chưa phân loại', 'Unfiled')
                      : c('Tổng quan sổ', 'Notebook overview'))}
                </h2>
                {folder && (
                  <div className="folder-actions">
                    <button
                      className="icon-button"
                      onClick={() => onFolder(folder)}
                      aria-label={c('Sửa chủ đề', 'Edit folder')}
                      title={c('Sửa chủ đề', 'Edit folder')}
                    >
                      <Icon name="pencil" size={15} />
                    </button>
                    <button
                      className="icon-button"
                      onClick={() => onFolder(undefined, folder.id)}
                      aria-label={c('Tạo chủ đề con', 'Create child folder')}
                      title={c('Tạo chủ đề con', 'Create child folder')}
                    >
                      <Icon name="folder-add" size={17} />
                    </button>
                  </div>
                )}
              </div>
              {loadPlacements && !notePlacements && !contentsError && (
                <p role="status">{c('Đang tải cây nội dung…', 'Loading notebook contents…')}</p>
              )}
              {contentsError && (
                <p role="status">
                  {c('Chưa tải được phân cấp mục đọc.', 'Could not load the note hierarchy.')}{' '}
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => setContentsRetry((count) => count + 1)}
                  >
                    {c('Thử lại', 'Retry')}
                  </button>
                </p>
              )}
              {contents.length > 0 && (
                <Tree
                  key={`${folderId ?? root}-${unfiled}`}
                  elements={contents}
                  label={c('Nội dung sổ', 'Notebook contents')}
                />
              )}
              {!folders.length && !notes.length && !sources.length && (
                <p className="knowledge-empty">
                  {c(
                    'Thêm tài liệu để bắt đầu xây cây tri thức.',
                    'Add a document to start building your knowledge tree.',
                  )}
                </p>
              )}
            </>
          )}
        </>
      )}
    </article>
  );
  return (
    <section
      className="graph-workspace"
      data-empty={empty}
      data-graph-theme={theme}
      ref={workspace}
    >
      <Suspense
        fallback={
          <div className="graph-canvas">
            <p className="graph-message" role="status">
              {c('Đang mở đồ thị…', 'Opening graph…')}
            </p>
          </div>
        }
      >
        <GraphCanvas
          bookId={root.slice(3)}
          onParent={parent}
          onExitSection={() => changeSection()}
          onOpen={() => {
            setActiveEdge(undefined);
            setDetailsOpen(true);
          }}
          view={graph}
          showAll={showAll}
          selectedId={selectedId}
          lang={lang}
          summary={describeNode}
          onNode={openNode}
          onEdge={(edge) => {
            setActiveEdge(edge);
            setDetailsOpen(true);
          }}
          toolbar={
            <>
              <nav className="graph-title">
                <a href={'#' + root} aria-label={t('tree')}>
                  <h1>{name}</h1>
                </a>
              </nav>
              {!empty && (
                <div className="view-bar">
                  <div className="view-switch capsule">
                    <button
                      aria-label={
                        raw?.scopeNodes || section
                          ? c('Tổng quan', 'Overview')
                          : c('Hiện tất cả nút', 'Show all nodes')
                      }
                      aria-pressed={showAll && !section}
                      onClick={() => {
                        if (section) changeSection();
                        else if (kind !== 'notebook') setShowAll(!showAll);
                        else setExcluded([]);
                      }}
                    >
                      <Icon name="graph" size={18} />
                      {raw?.scopeNodes || section
                        ? c('Tổng quan', 'Overview')
                        : c('Tất cả', 'All nodes')}
                    </button>
                    <button aria-pressed={!showAll || !!section} onClick={chooseBranch}>
                      <Icon name="selection-all" size={18} />
                      {c('Theo nút', 'By node')}
                    </button>
                  </div>
                  {!showAll && (
                    <div className="generations capsule">
                      <span>{c('Thế hệ', 'Generations')}</span>
                      {[1, 2, 3].map((i) => (
                        <button
                          key={i}
                          aria-pressed={generations === i && !hops}
                          onClick={() => {
                            setHops('');
                            setGenerations(i);
                          }}
                        >
                          {i}
                        </button>
                      ))}
                    </div>
                  )}
                  <div className="view-caption">
                    {raw?.sectionLabel ? (
                      <button
                        className="section-back"
                        onClick={() => changeSection()}
                        title={raw.sectionLabel}
                      >
                        <Icon name="arrow-bend-up-left" size={16} />
                        <strong>{raw.sectionLabel}</strong>
                        <span>
                          {raw.totalNodes - 1} {c('mục', 'items')}
                        </span>
                      </button>
                    ) : raw?.scopeNodes ? (
                      <>
                        {raw.nodes.filter((n) => n.kind === 'section').length} {c('nhóm', 'groups')}{' '}
                        · {raw.scopeNodes} {c('nút', 'nodes')}
                      </>
                    ) : showAll ? (
                      <>
                        {raw?.totalNodes ?? 0} {c('nút', 'nodes')} · {sources.length}{' '}
                        {c('tài liệu', sources.length === 1 ? 'document' : 'documents')}
                      </>
                    ) : (
                      <>
                        <a href={'#' + root} aria-label={c('Toàn sổ', 'Overview')}>
                          {name}
                        </a>
                        {path
                          .filter((item) => item.id !== selectedId)
                          .slice(-2)
                          .map((item) => (
                            <a
                              className="ancestor"
                              key={item.id}
                              href={'#' + root + '/t/' + item.id}
                            >
                              <Icon name="caret-right" size={13} /> {item.name}
                            </a>
                          ))}
                        <Icon name="caret-right" size={13} />
                        <strong>{(picked?.label ?? readingSource?.title)?.normalize('NFC')}</strong>
                      </>
                    )}
                  </div>
                </div>
              )}
              <nav className="graph-actions">
                {!empty && (
                  <div className="capsule">
                    <button
                      className="graph-tool"
                      aria-label={t('search')}
                      title={t('search')}
                      onClick={onSearch}
                    >
                      <Icon name="search" size={19} />
                    </button>
                    <button
                      className="graph-tool"
                      ref={outlineToggle}
                      onClick={toggleOutline}
                      aria-expanded={outline}
                      aria-controls={heading + '-outline'}
                      title={c('Dàn ý', 'Outline')}
                      aria-label={c('Dàn ý', 'Outline')}
                    >
                      <Icon name="list-tree" size={19} />
                    </button>
                    <button
                      className="graph-tool"
                      aria-label={c('Bộ lọc đồ thị', 'Graph filters')}
                      title={c('Bộ lọc đồ thị', 'Graph filters')}
                      aria-expanded={filters}
                      onClick={() => {
                        setOutline(false);
                        setFilters(!filters);
                      }}
                    >
                      <Icon name="faders" size={20} />
                    </button>
                    <button
                      className="graph-tool"
                      aria-label={c('Vùng chi tiết', 'Details panel')}
                      title={c('Vùng chi tiết', 'Details panel')}
                      aria-pressed={detailsOpen}
                      onClick={toggleDetails}
                    >
                      <Icon name="panel-right" size={20} />
                    </button>
                    <button
                      className="graph-tool"
                      onClick={toggleTheme}
                      aria-label={themeLabel}
                      title={themeLabel}
                    >
                      <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={19} />
                    </button>
                    {document.fullscreenEnabled && (
                      <button
                        className="graph-tool"
                        onClick={() => void toggleFullscreen()}
                        aria-label={fullscreenLabel}
                        title={fullscreenLabel}
                      >
                        <Icon name={fullscreen ? 'exit-fullscreen' : 'fullscreen'} size={19} />
                      </button>
                    )}
                  </div>
                )}
                {settingsLink}
              </nav>
            </>
          }
          details={details}
          legend={
            <>
              {!empty && (
                <>
                  <button
                    className="shortcut-trigger"
                    aria-label={c('Phím tắt', 'Keyboard shortcuts')}
                    onClick={() => setShortcuts(true)}
                  >
                    <Icon name="keyboard" size={21} />
                    <span>{c('Phím tắt', 'Shortcuts')}</span>
                  </button>
                  <div className="graph-dock">
                    {tools && (
                      <div className="more-tools">
                        <div className="row-heading">
                          <strong>{c('Công cụ khác', 'More tools')}</strong>
                          <button
                            className="icon-button"
                            onClick={() => setTools(false)}
                            aria-label={t('close')}
                          >
                            <Icon name="x" size={16} />
                          </button>
                        </div>
                        <button
                          onClick={() => {
                            setTools(false);
                            setActiveEdge(undefined);
                            setDetailsOpen(true);
                            location.hash = root;
                          }}
                        >
                          <Icon name="book-open" size={18} />
                          {c('Tổng quan sổ', 'Notebook overview')}
                        </button>
                        <button
                          className="mobile-extra"
                          onClick={() => {
                            setTools(false);
                            onSearch();
                          }}
                        >
                          <Icon name="search" size={18} />
                          {t('search')}
                        </button>
                        <a className="mobile-extra" href={'#' + root + '/topics'}>
                          <Icon name="folders" size={18} />
                          {t('topics')}
                        </a>
                        <a className="mobile-extra" href={'#' + root + '/diagrams'}>
                          <Icon name="diagrams" size={18} />
                          {t('diagrams')}
                        </a>
                        <a className="mobile-extra" href={'#' + root + '/review'}>
                          <Icon name="list-checks" size={18} />
                          {t('review')}
                        </a>
                        <button
                          onClick={() => {
                            setTools(false);
                            onRename();
                          }}
                        >
                          <Icon name="pencil" size={18} />
                          {t('rename')}
                        </button>
                        <button
                          onClick={() => {
                            setTools(false);
                            onFolder();
                          }}
                        >
                          <Icon name="folder-add" size={18} />
                          {t('newTopic')}
                        </button>
                        <button
                          onClick={() => {
                            setTools(false);
                            onNote();
                          }}
                        >
                          <Icon name="lightbulb" size={18} />
                          {t('newConcept')}
                        </button>
                        <button
                          onClick={() => {
                            setTools(false);
                            onUpload(true);
                          }}
                        >
                          <Icon name="paste" size={18} />
                          {t('paste')}
                        </button>
                        <a href={'#' + root + '/activity'}>
                          <Icon name="activity" size={18} />
                          {t('activity')}
                        </a>
                        <button
                          onClick={() => {
                            setTools(false);
                            setShortcuts(true);
                          }}
                        >
                          <Icon name="keyboard" size={18} />
                          {c('Phím tắt', 'Keyboard shortcuts')}
                        </button>
                      </div>
                    )}
                    <nav className="dock-nav capsule" aria-label={t('menu')}>
                      <a className="mobile-graph" href={'#' + root} aria-label={t('tree')}>
                        <Icon name="graph" size={19} />
                        {c('Đồ thị', 'Graph')}
                      </a>
                      <button
                        className="primary graph-upload"
                        aria-label={t('add')}
                        title={t('add')}
                        onClick={() => onUpload()}
                      >
                        <Icon name="add" size={18} />
                        {c('Thêm', 'Add')}
                      </button>
                      <a
                        href={'#' + root + '/documents'}
                        aria-label={t('documents')}
                        title={t('documents')}
                      >
                        <Icon name="documents" size={18} />
                        {c('Tài liệu', 'Files')}
                      </a>
                      <a className="dock-extra" href={'#' + root + '/topics'} title={t('topics')}>
                        <Icon name="folders" size={18} />
                        {t('topics')}
                      </a>
                      <a href={'#' + root + '/concepts'} title={t('concepts')}>
                        <Icon name="shapes" size={18} />
                        {t('concepts')}
                      </a>
                      <a
                        className="dock-extra"
                        href={'#' + root + '/diagrams'}
                        title={t('diagrams')}
                      >
                        <Icon name="diagrams" size={18} />
                        {t('diagrams')}
                      </a>
                      <a className="dock-extra" href={'#' + root + '/review'} title={t('review')}>
                        <Icon name="list-checks" size={18} />
                        {c('Duyệt', 'Review')}
                        {!!needsReview && <b>{needsReview}</b>}
                      </a>
                      <button
                        aria-label={c('Công cụ khác', 'More tools')}
                        title={c('Công cụ khác', 'More tools')}
                        aria-expanded={tools}
                        onClick={() => setTools(!tools)}
                      >
                        <Icon name="dots-three" size={23} />
                        <span>{c('Khác', 'More')}</span>
                      </button>
                    </nav>
                    <div className="dock-bottom">
                      <img src={guide} alt="" />
                      <form
                        className="graph-search capsule"
                        role="search"
                        onSubmit={(e) => {
                          e.preventDefault();
                          if (query.trim())
                            location.hash = root + '/search/' + encodeURIComponent(query.trim());
                        }}
                      >
                        <Icon name="sparkle" size={24} />
                        <input
                          aria-label={t('search')}
                          placeholder={t('search')}
                          value={query}
                          onChange={(e) => setQuery(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Escape') setQuery('');
                            if (e.key === 'ArrowDown' && suggested.length) {
                              e.preventDefault();
                              results.current?.querySelector('button')?.focus();
                            }
                          }}
                        />
                        <button
                          type="button"
                          onClick={() => onFolder()}
                          aria-label={c('Tạo chủ đề', 'Create folder')}
                          title={t('newTopic')}
                        >
                          <Icon name="folder-add" size={17} />
                          <span>{t('newTopic')}</span>
                        </button>
                        <button aria-label={c('Tìm kiếm', 'Search')}>
                          <Icon name="arrow-up" size={22} />
                        </button>
                      </form>
                    </div>
                  </div>
                </>
              )}
              {shortcuts && (
                <Modal
                  title={c('Phím tắt', 'Keyboard shortcuts')}
                  onClose={() => setShortcuts(false)}
                >
                  {shortcutList.map(([title, key]) => (
                    <div className="shortcut-row" key={key}>
                      {title}
                      <kbd>{key}</kbd>
                    </div>
                  ))}
                </Modal>
              )}
              <div className="graph-legend">
                {filters && (
                  <aside className="graph-filters">
                    <div className="row-heading">
                      <h2>{c('Bộ lọc đồ thị', 'Graph filters')}</h2>
                      <button
                        className="icon-button"
                        onClick={() => setFilters(false)}
                        aria-label={t('close')}
                      >
                        <Icon name="x" size={18} />
                      </button>
                    </div>
                    {showAll &&
                      raw?.nodes
                        .filter((n) => n.depth === 1)
                        .map((n) => (
                          <label key={n.id}>
                            <input
                              type="checkbox"
                              checked={!excluded.includes(n.clusterId)}
                              onChange={() =>
                                setExcluded(
                                  excluded.includes(n.clusterId)
                                    ? excluded.filter((id) => id !== n.clusterId)
                                    : [...excluded, n.clusterId],
                                )
                              }
                            />
                            {n.label}
                          </label>
                        ))}
                    <label>
                      <input
                        type="checkbox"
                        checked={inferred}
                        onChange={() => setInferred(!inferred)}
                      />
                      {c('Liên kết suy luận', 'Show inferred links')}
                    </label>
                    <label>
                      <input type="checkbox" checked={drafts} onChange={() => setDrafts(!drafts)} />
                      {c('Khái niệm nháp', 'Show draft concepts')}
                    </label>
                    {!showAll && kind === 'concept' && (
                      <label>
                        {c('Số bước quan hệ', 'Relationship hops')}
                        <select value={hops} onChange={(e) => setHops(e.target.value)}>
                          <option value="">{c('Phân cấp', 'Hierarchy')}</option>
                          {[1, 2, 3].map((i) => (
                            <option key={i}>{i}</option>
                          ))}
                        </select>
                      </label>
                    )}
                    <div className="legend-key">
                      <span>
                        <i data-edge="hierarchy" />
                        {c('Chủ đề', 'Hierarchy')}
                      </span>
                      <span>
                        <i data-edge="relation" />
                        {c('Đã duyệt', 'Reviewed')}
                      </span>
                      <span>
                        <i data-edge="pending" />
                        {c('Chờ duyệt', 'Pending')}
                      </span>
                      <span>
                        <i data-edge="inferred" />
                        {c('Suy luận', 'Inferred')}
                      </span>
                      <span>
                        <i data-edge="suggestion" />
                        {c('Gợi ý AI', 'AI suggestion')}
                      </span>
                    </div>
                    <button
                      className="secondary"
                      onClick={() => {
                        setExcluded([]);
                        setDrafts(true);
                        setInferred(true);
                        setHops('');
                      }}
                    >
                      {c('Đặt lại', 'Reset')}
                    </button>
                  </aside>
                )}
                {graph &&
                  (graph.nodes.length < graph.totalNodes ||
                    graph.edges.length < graph.totalEdges) && (
                    <span role="status">
                      {c(
                        `${graph.nodes.length}/${graph.totalNodes} nút · ${graph.edges.length}/${graph.totalEdges} cạnh. Tìm để mở thêm.`,
                        `${graph.nodes.length}/${graph.totalNodes} nodes · ${graph.edges.length}/${graph.totalEdges} edges. Search to open more.`,
                      )}
                    </span>
                  )}
                {!!graph?.hiddenDescendants && (
                  <button
                    className="deeper-nodes"
                    onClick={() => {
                      if (generations < 3 && !hops) setGenerations(generations + 1);
                      else setShowAll(true);
                    }}
                  >
                    {c(
                      `${graph.hiddenDescendants} nút sâu hơn`,
                      `${graph.hiddenDescendants} deeper ${graph.hiddenDescendants === 1 ? 'node' : 'nodes'}`,
                    )}
                  </button>
                )}
              </div>
            </>
          }
        >
          {empty && (
            <div className="empty-notebook">
              <div
                className="start-card"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  onUpload(false, Array.from(e.dataTransfer.files));
                }}
              >
                <img src={welcome} alt="" />
                <h2>{t('start')}</h2>
                <p>
                  {c(
                    'Thả tệp PDF có văn bản, Markdown hoặc TXT vào đây.',
                    'Drop a text PDF, Markdown or TXT file here.',
                  )}
                  <small>{c('Tối đa 50 MiB mỗi tệp', 'Up to 50 MiB per file')}</small>
                </p>
                <div>
                  <button className="primary" aria-label={t('add')} onClick={() => onUpload()}>
                    <Icon name="folder-open" size={18} />
                    {t('browse')}
                  </button>
                  <button className="secondary" onClick={() => onUpload(true)}>
                    <Icon name="paste" size={18} />
                    {t('paste')}
                  </button>
                </div>
              </div>
              <button onClick={() => onFolder()}>
                {c('Tạo chủ đề trước', 'Create a topic first')}
              </button>
            </div>
          )}
          {query.trim() && (
            <div
              ref={results}
              className="graph-results"
              aria-label={c('Kết quả tìm trên đồ thị', 'Graph search results')}
            >
              {suggested.map((item) => (
                <button key={item.id} type="button" onClick={() => openNode(item)}>
                  {item.kind === 'topic' ? (
                    <Icon name="folder" size={15} />
                  ) : item.kind === 'source' ? (
                    <Icon name="documents" size={15} />
                  ) : (
                    <Icon name="lightbulb" size={15} />
                  )}{' '}
                  {item.label}
                </button>
              ))}
              {!suggested.length && <p>{c('Không tìm thấy mục phù hợp.', 'No matching items.')}</p>}
            </div>
          )}
          {ideaGroup && graph?.ideaGroups?.[ideaGroup] && (
            <section
              className="graph-results"
              aria-label={c('Các ý cùng nhóm', 'Ideas in this group')}
            >
              <button type="button" onClick={() => setIdeaGroup(undefined)}>
                {c('Đóng', 'Close')}
              </button>
              {graph.ideaGroups[ideaGroup].map((id) => (
                <button key={id} type="button" onClick={() => openNode({ id, kind: 'concept' })}>
                  {nameFor(id)}
                </button>
              ))}
            </section>
          )}
          {!ideaGroup && folderId && !!graph?.groupReviews?.length && (
            <details className="graph-results">
              <summary>{c('Gom ý giữa tài liệu', 'Group ideas across documents')}</summary>
              {graph.groupReviews.map((review) => (
                <div key={`${review.firstId}:${review.secondId}`}>
                  <button
                    type="button"
                    onClick={() => openNode({ id: review.firstId, kind: 'concept' })}
                  >
                    {review.firstLabel}
                  </button>
                  <button
                    type="button"
                    onClick={() => openNode({ id: review.secondId, kind: 'concept' })}
                  >
                    {review.secondLabel}
                  </button>
                  {review.state === 'needs_review' && (
                    <small>
                      {c(
                        'Cần duyệt lại. Bỏ nhóm cũ và duyệt đề xuất mới khi có.',
                        'Review again. Remove the old grouping and review the new suggestion when available.',
                      )}
                    </small>
                  )}
                  <button
                    type="button"
                    disabled={groupPending}
                    onClick={() =>
                      void reviewGroup(
                        review.firstId,
                        review.secondId,
                        review.state === 'suggested',
                      )
                    }
                  >
                    {review.state === 'suggested'
                      ? c('Duyệt gom', 'Approve grouping')
                      : c('Bỏ gom', 'Remove grouping')}
                  </button>
                </div>
              ))}
              {groupError && <p role="alert">{groupError}</p>}
            </details>
          )}
          {graphError && (
            <div className="graph-message" role="alert">
              <span>{graphError}</span>
              <button onClick={() => setRetry((value) => value + 1)}>
                {c('Thử lại', 'Retry')}
              </button>
            </div>
          )}
          {fullscreenError && (
            <p className="graph-message" role="alert">
              {c('Không mở được chế độ toàn màn hình.', 'Could not open full screen.')}
            </p>
          )}
          {!graph && !graphError && !fullscreenError && (
            <p className="graph-message" role="status">
              {c('Đang mở đồ thị…', 'Opening graph…')}
            </p>
          )}
          <aside
            className="knowledge-navigation graph-outline"
            ref={outlinePanel}
            id={`${heading}-outline`}
            aria-labelledby={heading}
            hidden={!outline}
          >
            <div className="knowledge-tree-heading">
              <h2 id={heading}>{c('Dàn ý tri thức', 'Knowledge outline')}</h2>
              <button
                className="icon-button"
                onClick={toggleOutline}
                aria-label={c('Đóng dàn ý', 'Close outline')}
              >
                <Icon name="x" size={16} />
              </button>
            </div>
            <a
              className="tree-overview"
              href={`#${root}`}
              aria-current={selectedId === 'notebook' ? 'page' : undefined}
              onClick={() => setActiveEdge(undefined)}
            >
              <Icon name="book-open" size={16} />
              {c('Tổng quan sổ', 'Notebook overview')}
            </a>
            {nodes.length > 0 && (
              <div
                className="knowledge-tree"
                role="tree"
                aria-labelledby={heading}
                ref={tree}
                onBlur={(event) => {
                  if (!event.currentTarget.contains(event.relatedTarget)) {
                    if (navigation.current !== undefined) clearTimeout(navigation.current);
                    setPreview(undefined);
                  }
                }}
                onPointerLeave={() => {
                  if (navigation.current !== undefined) clearTimeout(navigation.current);
                  setPreview(undefined);
                }}
              >
                {nodes.map((node, index) => {
                  const current = preview === node.key;
                  const note =
                    node.kind === 'note'
                      ? noteById.get(node.id)
                      : folderById
                          .get(node.id)
                          ?.conceptIds.map((id) => noteById.get(id))
                          .find((item) => item?.contents.length);
                  const excerpt = notePreview(note);
                  return (
                    <div
                      key={node.key}
                      role="none"
                      className="tree-entry"
                      style={{ marginInlineStart: Math.min(8, node.level - 1) * 15 }}
                      onPointerEnter={(event) => {
                        if (event.pointerType === 'mouse') showPreview(node);
                      }}
                    >
                      <a
                        role="treeitem"
                        href={`#${itemUrl(node)}`}
                        data-tree-key={node.key}
                        aria-level={node.level}
                        aria-selected={selectedKey === node.key}
                        aria-expanded={node.children ? expanded(node.id) : undefined}
                        aria-describedby={current ? `${heading}-preview` : undefined}
                        tabIndex={activeKey === node.key ? 0 : -1}
                        onFocus={() => {
                          setFocus(node.key);
                          showPreview(node);
                        }}
                        onKeyDown={(event) => keys(event, index)}
                        onClick={() => setPreview(undefined)}
                      >
                        <span
                          className="tree-branch-caret"
                          onClick={(event) => {
                            if (!node.children) return;
                            event.preventDefault();
                            event.stopPropagation();
                            setBranch({ ...branch, [node.id]: !expanded(node.id) });
                          }}
                        >
                          {node.children && (
                            <Icon
                              name="chevron-right"
                              size={14}
                              className={expanded(node.id) ? 'expanded' : ''}
                            />
                          )}
                        </span>
                        <NodeIcon
                          item={{ ...node, kind: node.kind === 'folder' ? 'topic' : 'concept' }}
                          size={17}
                        />
                        <span>{node.label}</span>
                      </a>
                      {current && (
                        <div className="tree-preview" id={`${heading}-preview`} role="tooltip">
                          <strong>{node.label}</strong>
                          <div className="knowledge-preview-content">
                            <SourceMarkdown
                              value={
                                excerpt ||
                                (node.kind === 'folder'
                                  ? c(
                                      'Mở để xem nội dung và các mục con.',
                                      'Open to read and browse child items.',
                                    )
                                  : c(
                                      'Mở để xem ghi chú và nguồn.',
                                      'Open to view notes and sources.',
                                    ))
                              }
                              preview
                            />
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
            <button type="button" className="tree-new-note text-button" onClick={onNote}>
              <Icon name="add" size={16} />
              {c('Tạo khái niệm', 'Create concept')}
            </button>
          </aside>
        </GraphCanvas>
      </Suspense>
    </section>
  );
}

function GraphConnection({
  edge,
  nameFor,
  root,
  npath,
  lang,
  onEndpoint,
}: {
  edge: GraphEdge;
  nameFor: (id: string) => string;
  root: string;
  npath: string;
  lang: string;
  onEndpoint: (id: string) => void;
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const [detail, setDetail] = useState<{
    id: string;
    claims: { id: string; origin: string; reviewStatus: string; evidenceIds: string[] }[];
  }>();
  const [error, setError] = useState('');
  useEffect(() => {
    setError('');
    if (!edge.relationId) return;
    const controller = new AbortController();
    api<NonNullable<typeof detail>>(`${npath}/graph/relations/${edge.relationId}`, {
      signal: controller.signal,
    })
      .then(setDetail)
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [edge.relationId, npath]);
  const status = (value: string) =>
    value === 'accepted'
      ? c('Đã duyệt', 'Reviewed')
      : value === 'rejected'
        ? c('Đã từ chối', 'Rejected')
        : c('Chờ duyệt', 'Pending review');
  return (
    <section className="graph-connection">
      <h2>{edgeName(edge, lang)}</h2>
      <div className="graph-endpoints">
        <button className="secondary" onClick={() => onEndpoint(edge.from)}>
          {nameFor(edge.from)}
        </button>
        <span aria-hidden="true">{edge.directed ? '→' : '—'}</span>
        <button className="secondary" onClick={() => onEndpoint(edge.to)}>
          {nameFor(edge.to)}
        </button>
      </div>
      {edge.kind === 'aggregate' && (
        <p>
          {c(
            'Chọn một chủ đề để mở cụm và xem từng kết nối.',
            'Open one of the topics to see individual connections.',
          )}
        </p>
      )}
      {edge.kind === 'suggestion' && (
        <p>
          {c(
            'Gợi ý đọc thêm giữa hai mục này.',
            'An AI suggestion to explore these two notes together.',
          )}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {edge.relationId && detail?.id !== edge.relationId && !error && (
        <p role="status">{c('Đang tải quan hệ…', 'Loading relationship…')}</p>
      )}
      {detail?.id === edge.relationId &&
        detail?.claims.map((claim) => (
          <section key={claim.id} className="knowledge-section">
            <h3>
              {claim.origin === 'inferred'
                ? c('Quan hệ suy luận', 'Inferred relationship')
                : claim.origin === 'user'
                  ? c('Quan hệ do bạn tạo', 'User-created relationship')
                  : c('Quan hệ từ tài liệu', 'Source relationship')}{' '}
              · {status(claim.reviewStatus)}
            </h3>
            {claim.evidenceIds.length > 0 && (
              <SourceAnnotation
                ids={claim.evidenceIds}
                root={root}
                npath={npath}
                lang={lang}
                checked={claim.reviewStatus === 'accepted'}
                label={c('Xem trích dẫn', 'View quotations')}
              />
            )}
          </section>
        ))}
    </section>
  );
}

export function KnowledgeAdditions({
  note,
  root,
  npath,
  lang,
}: {
  note: Concept;
  root: string;
  npath: string;
  lang: string;
}) {
  const sections = note.contents.filter((content) => content.reviewStatus !== 'rejected');
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  if (!sections.length) return null;
  return (
    <section className="knowledge-additions">
      <h3>{c('Giải thích', 'Explanation')}</h3>
      {sections.map((content) => (
        <details key={content.id} className="knowledge-section" open={sections[0] === content}>
          <summary>{content.name}</summary>
          <div
            className={
              content.origin === 'extracted'
                ? 'knowledge-markdown ai-markdown'
                : 'knowledge-markdown'
            }
          >
            <SourceMarkdown
              value={[content.summary, content.study?.markdown].filter(Boolean).join('\n\n')}
            />
          </div>
          {content.origin === 'extracted' && content.evidenceIds.length > 0 && (
            <SourceAnnotation
              npath={npath}
              root={root}
              ids={content.evidenceIds}
              lang={lang}
              checked={content.reviewStatus === 'accepted'}
            />
          )}
        </details>
      ))}
    </section>
  );
}

function SourceAnnotation({
  ids,
  root,
  npath,
  lang,
  checked,
  label,
}: {
  ids: string[];
  root: string;
  npath: string;
  lang: string;
  checked: boolean;
  label?: string;
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const [open, setOpen] = useState(false);
  const [quotes, setQuotes] = useState<{ id: string; quote: string; location: SourceLocation }[]>(
    [],
  );
  const [error, setError] = useState('');
  const panel = useId();
  useEffect(() => {
    if (!open || quotes.length) return;
    const controller = new AbortController();
    Promise.all(
      ids.map(async (id) => {
        const [evidence, location] = await Promise.all([
          api<{ quote: string }>(`${npath}/evidence/${id}`, { signal: controller.signal }),
          api<SourceLocation>(`${npath}/evidence/${id}/location`, {
            signal: controller.signal,
          }),
        ]);
        return { id, quote: evidence.quote, location };
      }),
    )
      .then(setQuotes)
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [open, npath, ids.join(',')]);
  return (
    <div className="source-annotation">
      <button
        type="button"
        className="analysis-mark"
        aria-controls={panel}
        aria-expanded={open}
        onClick={() => {
          setOpen(!open);
          setError('');
        }}
      >
        <Icon name="sparkles" size={14} /> {label ?? c('AI bổ sung', 'AI addition')}{' '}
        {!label && (
          <span>· {checked ? c('Đã duyệt', 'Reviewed') : c('Chưa duyệt', 'Unreviewed')}</span>
        )}
      </button>
      <div id={panel} hidden={!open}>
        {error ? (
          <p role="alert">{error}</p>
        ) : !quotes.length ? (
          <p role="status">{c('Đang tải trích dẫn…', 'Loading quotations…')}</p>
        ) : (
          quotes.map((quote) => (
            <div key={quote.id}>
              <blockquote>{quote.quote}</blockquote>
              <a href={`#${sourceHref(root, quote.location)}`}>
                {c('Mở đúng nguồn', 'Open exact source')} <Icon name="arrow-up-right" size={13} />
              </a>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
