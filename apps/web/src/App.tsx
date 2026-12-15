import {
  Suspense,
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
  type RefObject,
} from 'react';
import {
  all,
  api,
  ApiError,
  bootstrap,
  uploadContent,
  type Chunk,
  type Concept,
  type Notebook,
  type Preferences,
  type Source,
  type Topic,
} from './api';
import { preferences as defaultPreferences } from '../../../packages/contracts/defaults.json';
import { DocumentOutline } from './DocumentOutline';
import { clipboardMarkdown } from './clipboard-markdown';
import { translate, type CopyKey } from './i18n';
import { KnowledgeTree, KnowledgeAdditions } from './KnowledgeTree';
import { analysisIsActive, SourceAnalysis, SourceAnalysisBadge } from './SourceAnalysis';
import { hasSourceMarkdown, SourceMarkdown } from './SourceMarkdown';
import { ConceptKnowledge } from './ConceptKnowledge';
import { DiagramsPage } from './DiagramsPage';
import { Icon } from './Icon';
import { lazyView } from './lazy-view';
import chronoscribbleLogo from './assets/chronoscribble.svg';
import { NoteMarkdown } from './NoteMarkdown';
import {
  sourceHref,
  parseSourceTarget,
  selectionOffsets,
  rememberReturnContext,
  readReturnContext,
  revealSourceSelection,
  joinSourceChunks,
} from './source-context';

const productName = 'Chronoscribble';
const SettingsPage = lazyView(async () => ({
  default: (await import('./SettingsPage')).SettingsPage,
}));
const PdfPages = lazyView(() => import('./PdfPages'));
let sessionPromise: Promise<Preferences> | undefined;
const initialize = () => (sessionPromise ??= bootstrap());
const routeValue = () => (location.hash.startsWith('#/') ? location.hash.slice(1) : '/notebooks');
const navigate = (route: string) => {
  location.hash = route;
};
const conceptDrafts = new Map<string, string>();
type T = ReturnType<typeof translate>;
type DeleteTarget = { kind: 'notebook'; item: Notebook } | { kind: 'source'; item: Source };
type Selection = { chunkId: string; start: number; end: number; text: string };

function IconFile({ kind, small = false }: { kind: string; small?: boolean }) {
  return (
    <span className={`file-icon ${kind} ${small ? 'small' : ''}`}>
      <Icon name="documents" size={small ? 17 : 22} />
      <span>{kind === 'pdf' ? 'PDF' : kind === 'markdown' ? 'MD' : 'TXT'}</span>
    </span>
  );
}
function Modal({
  title,
  children,
  onClose,
  wide = false,
  initialFocus,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  wide?: boolean;
  initialFocus?: RefObject<HTMLElement | null>;
}) {
  const titleId = useId();
  const returnFocus = useRef(document.activeElement as HTMLElement | null);
  const ref = useRef<HTMLDialogElement>(null),
    close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    ref.current?.showModal();
    initialFocus?.current?.focus();
    return () => {
      requestAnimationFrame(() => {
        if (document.querySelector('dialog[open]')) return;
        if (returnFocus.current?.isConnected) returnFocus.current.focus();
        else document.getElementById('main')?.focus();
      });
    };
  }, [initialFocus]);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className={wide ? 'wide' : ''}
      onCancel={(e) => {
        e.preventDefault();
        close.current();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <div className="dialog-heading">
        <h2 id={titleId}>{title}</h2>
        <button className="icon-button" aria-label="Close" onClick={onClose}>
          <Icon name="x" size={20} />
        </button>
      </div>
      {children}
    </dialog>
  );
}
function Empty({
  icon,
  title,
  text,
  children,
}: {
  icon: ReactNode;
  title: string;
  text: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <div className="empty-icon">{icon}</div>
      <h2>{title}</h2>
      <p>{text}</p>
      {children}
    </div>
  );
}
function ErrorNotice({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="notice error" role="alert">
      <Icon name="circle-alert" size={18} />
      <span>{message}</span>
      {onRetry && <button onClick={onRetry}>↻</button>}
    </div>
  );
}

export function App() {
  const [route, setRoute] = useState(routeValue),
    [prefs, setPrefs] = useState<Preferences>(),
    [sessionError, setSessionError] = useState('');
  const [notebooks, setNotebooks] = useState<Notebook[]>([]),
    [sources, setSources] = useState<Source[]>([]),
    [topics, setTopics] = useState<Topic[]>([]),
    [concepts, setConcepts] = useState<Concept[]>([]);
  const [loading, setLoading] = useState(true),
    [error, setError] = useState(''),
    [tick, setTick] = useState(0),
    [modal, setModal] = useState<'notebook' | 'rename' | 'upload' | 'topic' | 'concept' | null>(
      null,
    ),
    [deleteTarget, setDeleteTarget] = useState<DeleteTarget>(),
    [editTopic, setEditTopic] = useState<Topic>(),
    [topicParent, setTopicParent] = useState<string>(),
    [search, setSearch] = useState(''),
    [menuOpen, setMenuOpen] = useState(false),
    [railExpanded, setRailExpanded] = useState(false),
    [toast, setToast] = useState('');
  const lang = prefs?.uiLang ?? (defaultPreferences.uiLang === 'vi' ? 'vi' : 'en'),
    t = translate(lang),
    parts = route.split('?')[0].split('/').filter(Boolean);
  const query = route.includes('?') ? route.slice(route.indexOf('?') + 1) : '';
  const notebookId = parts[0] === 'n' ? parts[1] : undefined,
    section =
      parts[0] === 'settings'
        ? 'settings'
        : parts[0] === 'notebooks'
          ? 'notebooks'
          : (parts[2] ?? 'home');
  const notebook = notebooks.find((n) => n.id === notebookId),
    refresh = () => setTick((v) => v + 1);
  const npath = (suffix = '') => `/notebooks/${notebookId}${suffix}`;
  const root = notebookId ? `/n/${notebookId}` : '/notebooks';
  const showError = (e: unknown) => setError(e instanceof Error ? e.message : String(e));
  const loadedNotebook = useRef<string | undefined>(undefined);
  const watchingAnalysis = sources.some(
    (source) => source.notebookId === notebookId && analysisIsActive(source.analysis?.state),
  );

  useEffect(() => {
    const change = () => {
      setRoute(routeValue());
      setSearch('');
      setMenuOpen(false);
      setError('');
    };
    addEventListener('hashchange', change);
    initialize()
      .then(setPrefs)
      .catch((e) => setSessionError(e.message));
    return () => removeEventListener('hashchange', change);
  }, []);
  useEffect(() => {
    if (!prefs) return;
    const controller = new AbortController();
    if (loadedNotebook.current !== notebookId) setLoading(true);
    setError('');
    (async () => {
      const notebooks = await all<Notebook>('/notebooks', controller.signal);
      setNotebooks(notebooks);
      if (notebookId) {
        if (!notebooks.some((n) => n.id === notebookId))
          throw new Error(lang === 'vi' ? 'Sổ không tồn tại.' : 'Notebook not found.');
        const [s, t, c] = await Promise.all([
          all<Source>(npath('/sources'), controller.signal),
          all<Topic>(npath('/topics'), controller.signal),
          all<Concept>(npath('/concepts'), controller.signal),
        ]);
        setSources(s);
        setTopics(t);
        setConcepts(c);
        loadedNotebook.current = notebookId;
      } else {
        setSources([]);
        setTopics([]);
        setConcepts([]);
        loadedNotebook.current = undefined;
      }
    })()
      .catch((e) => {
        if (!controller.signal.aborted) showError(e);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [prefs?.uiLang, notebookId, tick]);
  useEffect(() => {
    if (!notebookId || !watchingAnalysis) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const [latest, current] = await Promise.all([
          all<Source>(`/notebooks/${notebookId}/sources`, controller.signal),
          api<Notebook>(`/notebooks/${notebookId}`, { signal: controller.signal }),
        ]);
        if (controller.signal.aborted) return;
        setSources(latest);
        if (current.graphRevision !== notebook?.graphRevision) {
          refresh();
          return;
        }
        if (!latest.some((source) => analysisIsActive(source.analysis?.state))) return;
      } catch {
        // Keep the last observed state while the local service is temporarily unavailable.
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, document.hidden ? 6000 : 1200);
    }
    timer = setTimeout(poll, 1200);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [notebookId, watchingAnalysis, tick, notebook?.graphRevision]);
  useEffect(() => {
    if (toast) {
      const timer = setTimeout(() => setToast(''), 3500);
      return () => clearTimeout(timer);
    }
  }, [toast]);
  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = notebook ? `${notebook.name} — ${productName}` : productName;
  }, [lang, notebook?.name]);

  const nav: { key: CopyKey; icon: ReactNode; path: string }[] = [
    { key: 'tree', icon: <Icon name="graph" />, path: root },
    { key: 'documents', icon: <Icon name="documents" />, path: `${root}/documents` },
    { key: 'diagrams', icon: <Icon name="diagrams" />, path: `${root}/diagrams` },
  ];
  const openUpload = () => {
    setError('');
    setModal('upload');
  };
  const activeTopic = section === 't' ? topics.find((tp) => tp.id === parts[3]) : undefined;
  const inTree = ['home', 'topics', 't', 'concepts', 'c'].includes(section);

  if (sessionError)
    return (
      <main className="session-screen">
        <div className="brand">
          <img className="brand-mark" src={chronoscribbleLogo} alt="" />
          {productName}
        </div>
        <Icon name="shield-check" size={52} />
        <h1>{t('session')}</h1>
        <p>{t('sessionHint')}</p>
        <ErrorNotice message={sessionError} />
      </main>
    );
  if (!prefs)
    return (
      <main className="session-screen">
        <Icon name="loader-circle" className="spin" />
        <p>{t('loading')}</p>
      </main>
    );
  const loadingContent = (
    <div className="loading" role="status">
      <Icon name="loader-circle" className="spin" />
      {t('loading')}
    </div>
  );
  return (
    <div className={railExpanded ? 'app-shell rail-expanded' : 'app-shell rail-collapsed'}>
      <a
        href="#main"
        className="skip-link"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById('main')?.focus();
        }}
      >
        Skip to content
      </a>
      <button
        className="mobile-menu icon-button"
        aria-label={t('menu')}
        aria-expanded={menuOpen}
        onClick={() => setMenuOpen(!menuOpen)}
      >
        <Icon name="menu" />
      </button>
      {menuOpen && <div className="sidebar-backdrop" onClick={() => setMenuOpen(false)} />}
      <aside className={`sidebar ${menuOpen ? 'open' : ''}`}>
        <a className="brand" href="#/notebooks" aria-label={productName}>
          <img className="brand-mark" src={chronoscribbleLogo} alt="" />
          <span>
            {productName}
            <span className="brand-caption">a space for curious minds</span>
          </span>
        </a>
        <button
          className="workspace-switch"
          aria-label={t('notebooks')}
          title={t('notebooks')}
          onClick={() => navigate('/notebooks')}
        >
          <span className="workspace-avatar">
            {notebook?.name[0]?.toUpperCase() ?? productName[0]}
          </span>
          <span>
            <small>{t('activeNotebook')}</small>
            <strong>{notebook?.name ?? t('notebooks')}</strong>
          </span>
          <Icon name="chevron-down" size={14} />
        </button>
        <button
          className="primary add-main"
          aria-label={notebookId ? t('add') : t('newNotebook')}
          title={notebookId ? t('add') : t('newNotebook')}
          onClick={() => (notebookId ? openUpload() : setModal('notebook'))}
        >
          <Icon name="add" size={18} />
          <span>{notebookId ? t('add') : t('newNotebook')}</span>
        </button>
        <nav aria-label={t('menu')}>
          {notebookId ? (
            nav.map((item) => (
              <a
                key={item.key}
                href={`#${item.path}`}
                aria-label={t(item.key)}
                title={t(item.key)}
                className={
                  (
                    item.key === 'tree'
                      ? inTree
                      : item.key === section || (item.key === 'documents' && section === 's')
                  )
                    ? 'active'
                    : ''
                }
              >
                {item.icon}
                <span>{t(item.key)}</span>
                {item.key === 'documents' && <small>{sources.length}</small>}
              </a>
            ))
          ) : (
            <a
              href="#/notebooks"
              aria-label={t('notebooks')}
              title={t('notebooks')}
              className={section === 'notebooks' ? 'active' : ''}
            >
              <Icon name="notebooks" />
              <span>{t('notebooks')}</span>
            </a>
          )}
          <a
            href="#/settings"
            aria-label={t('settings')}
            title={t('settings')}
            aria-current={section === 'settings' ? 'page' : undefined}
            className={section === 'settings' ? 'active' : ''}
          >
            <Icon name="settings" />
            <span>{t('settings')}</span>
          </a>
        </nav>
        <button
          className="icon-button sidebar-toggle"
          aria-expanded={railExpanded}
          aria-label={t('menu')}
          title={t('menu')}
          onClick={() => setRailExpanded(!railExpanded)}
        >
          <Icon name="menu" size={19} />
        </button>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            <span>{notebook?.name ?? t('notebooks')}</span>
            <Icon name="chevron-right" size={13} />
            <strong>
              {t(
                section === 'settings'
                  ? 'settings'
                  : section === 'notebooks'
                    ? 'notebooks'
                    : section === 's'
                      ? 'reading'
                      : section === 't'
                        ? 'topics'
                        : section === 'c'
                          ? 'concepts'
                          : ['documents', 'topics', 'concepts', 'diagrams'].includes(section)
                            ? (section as CopyKey)
                            : 'tree',
              )}
            </strong>
          </div>
          <form
            className="search-box"
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              if (notebookId && search.trim())
                navigate(`${root}/search/${encodeURIComponent(search.trim())}`);
            }}
          >
            <Icon name="search" size={16} />
            <input
              aria-label={t('search')}
              placeholder={t('search')}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              disabled={!notebookId}
            />
            <kbd>↵</kbd>
          </form>
          <span className="profile" role="img" aria-label={t('local')} title={t('local')}>
            {productName[0]}
          </span>
        </header>
        <main id="main" tabIndex={-1} className="main-content">
          {error && <ErrorNotice message={error} onRetry={refresh} />}
          {loading ? (
            loadingContent
          ) : section === 'settings' ? (
            <Suspense fallback={loadingContent}>
              <SettingsPage
                section={new URLSearchParams(query).get('section')}
                returnTo={new URLSearchParams(query).get('returnTo')}
                prefs={prefs}
                setPrefs={setPrefs}
                onSaved={(lang) => setToast(translate(lang)('saved'))}
              />
            </Suspense>
          ) : section === 'notebooks' ? (
            <>
              <div className="page-heading">
                <div>
                  <p className="eyebrow">YOUR KNOWLEDGE, YOUR SPACE</p>
                  <h1>{t('notebooks')}</h1>
                  <p>{t('libraryHint')}</p>
                </div>
                <button className="primary" onClick={() => setModal('notebook')}>
                  <Icon name="add" size={18} />
                  {t('newNotebook')}
                </button>
              </div>
              {notebooks.length ? (
                <div className="notebook-grid">
                  {notebooks.map((n, i) => (
                    <div key={n.id} className="notebook-card-wrap">
                      <button
                        className={`notebook-card color-${i % 4}`}
                        onClick={() => navigate(`/n/${n.id}`)}
                      >
                        <Icon name="book-open" size={29} />
                        <h2>{n.name}</h2>
                        <p>
                          {t('updated')} {new Date(n.updatedAt).toLocaleDateString(lang)}
                        </p>
                        <span>
                          {t('open')}
                          <Icon name="arrow-right" size={16} />
                        </span>
                      </button>
                      <DeleteButton
                        label={t('deleteNotebook')}
                        name={n.name}
                        onClick={() => setDeleteTarget({ kind: 'notebook', item: n })}
                      />
                    </div>
                  ))}
                </div>
              ) : (
                <Empty
                  icon={<Icon name="book-open" size={36} />}
                  title={t('libraryTitle')}
                  text={t('libraryHint')}
                >
                  <button className="primary" onClick={() => setModal('notebook')}>
                    <Icon name="add" size={18} />
                    {t('newNotebook')}
                  </button>
                </Empty>
              )}
            </>
          ) : notebook && inTree ? (
            <KnowledgeTree
              key={notebookId}
              root={root}
              npath={npath()}
              name={notebook.name}
              revision={notebook.revision}
              lang={lang}
              folders={topics}
              notes={concepts}
              sources={sources}
              folderId={section === 't' ? parts[3] : undefined}
              noteId={section === 'c' ? parts[3] : undefined}
              sourceId={new URLSearchParams(query).get('source') ?? undefined}
              preferences={prefs}
              unfiled={new URLSearchParams(query).get('view') === 'unfiled'}
              onUpload={openUpload}
              onRename={() => setModal('rename')}
              onFolder={(topic, parent) => {
                setEditTopic(topic);
                setTopicParent(parent);
                setModal('topic');
              }}
              onNote={() => setModal('concept')}
              onChanged={refresh}
              noteContent={
                section === 'c' && (
                  <ConceptDetails
                    key={parts[3]}
                    concepts={concepts}
                    sources={sources}
                    selectedId={parts[3]}
                    returnId={new URLSearchParams(query).get('from') ?? undefined}
                    npath={npath()}
                    root={root}
                    t={t}
                    lang={lang}
                    refresh={refresh}
                    onSaved={() => setToast(t('saved'))}
                  />
                )
              }
            />
          ) : notebook && section === 'documents' ? (
            <>
              <div className="page-heading">
                <h1>{t('documents')}</h1>
                <button className="primary" onClick={openUpload}>
                  <Icon name="add" size={18} />
                  {t('add')}
                </button>
              </div>
              {sources.length ? (
                <section className="panel document-panel">
                  <SourceList
                    sources={sources}
                    root={root}
                    t={t}
                    lang={lang}
                    onDelete={(item) => setDeleteTarget({ kind: 'source', item })}
                  />
                </section>
              ) : (
                <Empty
                  icon={<Icon name="documents" size={36} />}
                  title={t('start')}
                  text={t('emptyDocs')}
                />
              )}
            </>
          ) : notebook && section === 's' ? (
            <Reader
              key={route}
              source={sources.find((s) => s.id === parts[3])}
              graphRevision={notebook.graphRevision}
              query={query}
              concepts={concepts}
              npath={npath()}
              root={root}
              t={t}
              lang={lang}
              preferences={prefs}
              onDelete={(item) => setDeleteTarget({ kind: 'source', item })}
              onAnalysisStarted={refresh}
              onCreated={() => {
                refresh();
                setToast(t('saved'));
              }}
            />
          ) : notebook && section === 'diagrams' ? (
            <DiagramsPage
              key={`${notebookId}-${parts[3] ?? 'list'}`}
              npath={npath()}
              root={root}
              lang={lang}
              diagramId={parts[3]}
              sources={sources}
              topics={topics}
              concepts={concepts}
            />
          ) : notebook && section === 'search' ? (
            <SearchPage
              key={route}
              query={decodeURIComponent(parts.slice(3).join('/'))}
              npath={npath()}
              root={root}
              t={t}
            />
          ) : (
            <Empty
              icon={<Icon name="circle-question-mark" size={36} />}
              title="404"
              text={lang === 'vi' ? 'Màn hình không tồn tại.' : 'Page not found.'}
            >
              <button className="primary" onClick={() => navigate('/notebooks')}>
                {t('back')}
              </button>
            </Empty>
          )}
        </main>
        <footer className="app-footer">
          <span>
            <span className="live-dot" />
            {t('local')}
          </span>
          <span>
            {productName} <small>·</small> made for your next idea
          </span>
        </footer>
      </div>
      {(modal === 'notebook' || modal === 'rename') && (
        <NameDialog
          title={t(modal === 'rename' ? 'rename' : 'newNotebook')}
          initial={modal === 'rename' ? notebook?.name : ''}
          placeholder={t('notebookName')}
          t={t}
          onClose={() => setModal(null)}
          onSave={async (name) => {
            const n = await api<Notebook>(modal === 'rename' ? npath() : '/notebooks', {
              method: modal === 'rename' ? 'PATCH' : 'POST',
              revision: modal === 'rename' ? notebook?.revision : undefined,
              body: { name },
            });
            setModal(null);
            refresh();
            navigate(`/n/${n.id}`);
          }}
        />
      )}
      {modal === 'upload' && notebookId && (
        <UploadDialog
          t={t}
          lang={lang}
          npath={npath()}
          topics={topics}
          initialTopicId={activeTopic?.id}
          onClose={() => {
            setModal(null);
            refresh();
          }}
          onImported={refresh}
          onOpen={(sourceId) => {
            setModal(null);
            navigate(`${root}/s/${sourceId}`);
          }}
        />
      )}
      {modal === 'topic' && notebookId && (
        <TopicDialog
          t={t}
          npath={npath()}
          topics={topics}
          sources={sources}
          concepts={concepts}
          lang={lang}
          topic={editTopic}
          initialParent={topicParent}
          onClose={() => {
            setModal(null);
            setEditTopic(undefined);
          }}
          onSaved={(deletedTopicId) => {
            setModal(null);
            setEditTopic(undefined);
            if (deletedTopicId && routeValue().split('?')[0] === `${root}/t/${deletedTopicId}`)
              location.replace(`#${root}`);
            refresh();
          }}
        />
      )}
      {modal === 'concept' && notebookId && (
        <NewConceptDialog
          t={t}
          lang={lang}
          npath={npath()}
          onClose={() => setModal(null)}
          onSaved={(c) => {
            setModal(null);
            refresh();
            navigate(`${root}/c/${c.id}`);
          }}
        />
      )}
      {deleteTarget && (
        <DeleteDialog
          target={deleteTarget}
          t={t}
          onClose={() => setDeleteTarget(undefined)}
          onConflict={refresh}
          onDeleted={() => {
            if (deleteTarget.kind === 'notebook') {
              setNotebooks((items) => items.filter((item) => item.id !== deleteTarget.item.id));
            } else {
              const sourceRoute = `/n/${deleteTarget.item.notebookId}/s/${deleteTarget.item.id}`;
              if (routeValue().split('?')[0] === sourceRoute)
                location.replace(`#/n/${deleteTarget.item.notebookId}/documents`);
              setSources((items) => items.filter((item) => item.id !== deleteTarget.item.id));
            }
            setDeleteTarget(undefined);
            setToast(t('deleted'));
            refresh();
          }}
        />
      )}
      {toast && (
        <div role="status" className="toast">
          <Icon name="circle-check" size={17} />
          {toast}
        </div>
      )}
    </div>
  );
}

function DeleteButton({
  label,
  name,
  onClick,
}: {
  label: string;
  name: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className="icon-button delete-action"
      aria-label={`${label} ${name}`}
      title={label}
      onClick={onClick}
    >
      <Icon name="trash-2" size={17} />
    </button>
  );
}

function DeleteDialog({
  target,
  t,
  onClose,
  onConflict,
  onDeleted,
}: {
  target: DeleteTarget;
  t: T;
  onClose: () => void;
  onConflict: () => void;
  onDeleted: () => void;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [stale, setStale] = useState(false);
  const cancel = useRef<HTMLButtonElement>(null);
  const isNotebook = target.kind === 'notebook';
  async function remove() {
    setBusy(true);
    setError('');
    try {
      const { item } = target;
      const path =
        target.kind === 'notebook'
          ? `/notebooks/${target.item.id}`
          : `/notebooks/${target.item.notebookId}/sources/${target.item.id}`;
      await api(path, { method: 'DELETE', revision: item.revision });
      onDeleted();
    } catch (e) {
      if (e instanceof ApiError && ['STALE_VERSION', 'NOT_FOUND'].includes(e.code)) {
        setStale(true);
        onConflict();
        setError(t('deleteStale'));
      } else if (e instanceof ApiError && ['DELETION_BUSY', 'WORKSPACE_BUSY'].includes(e.code)) {
        setError(t('deleteBusy'));
      } else {
        setError((e as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title={t(isNotebook ? 'deleteNotebook' : 'deleteSource')}
      onClose={() => !busy && onClose()}
      initialFocus={cancel}
    >
      <p>
        <strong>{target.kind === 'notebook' ? target.item.name : target.item.title}</strong>
      </p>
      <p>{t(isNotebook ? 'deleteNotebookImpact' : 'deleteSourceImpact')}</p>
      <p>{t('deletePermanent')}</p>
      {error && <ErrorNotice message={error} />}
      <div className="dialog-actions">
        <button ref={cancel} type="button" className="secondary" disabled={busy} onClick={onClose}>
          {t('cancel')}
        </button>
        <button
          type="button"
          className="secondary delete-action"
          disabled={busy || stale}
          onClick={remove}
        >
          {busy && <Icon name="loader-circle" size={16} className="spin" />}
          {t('deleteConfirm')}
        </button>
      </div>
    </Modal>
  );
}

function SourceList({
  sources,
  root,
  t,
  lang,
  onDelete,
}: {
  sources: Source[];
  root: string;
  t: T;
  lang: string;
  onDelete: (item: Source) => void;
}) {
  return (
    <ul className="source-list">
      {sources.map((s) => (
        <li key={s.id}>
          <a href={`#${root}/s/${s.id}`}>
            <IconFile kind={s.kind} />
            <span className="source-name">
              <strong>{s.title}</strong>
              <small>
                {s.kind.toUpperCase()}{' '}
                {s.status !== 'ready' && (
                  <span className="status-badge">
                    {t(
                      s.status === 'needs_ocr'
                        ? 'needs_ocr'
                        : s.status === 'failed'
                          ? 'failed'
                          : 'processing',
                    )}
                  </span>
                )}
              </small>
              <SourceAnalysisBadge analysis={s.analysis} lang={lang} />
            </span>
            <time>
              {new Date(s.addedAt).toLocaleDateString(lang, { day: 'numeric', month: 'short' })}
            </time>
            <Icon name="chevron-right" size={14} className="row-arrow" />
          </a>
          <DeleteButton label={t('deleteSource')} name={s.title} onClick={() => onDelete(s)} />
        </li>
      ))}
    </ul>
  );
}
function NameDialog({
  title,
  initial = '',
  placeholder,
  t,
  onClose,
  onSave,
}: {
  title: string;
  initial?: string;
  placeholder: string;
  t: T;
  onClose: () => void;
  onSave: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState(initial),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  return (
    <Modal
      title={title}
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            await onSave(name.trim());
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          {t('name')}
          <input
            autoFocus
            required
            maxLength={200}
            placeholder={placeholder}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        {error && <ErrorNotice message={error} />}
        <div className="dialog-actions">
          <button type="button" className="secondary" disabled={busy} onClick={onClose}>
            {t('cancel')}
          </button>
          <button className="primary" disabled={busy || !name.trim()}>
            {busy ? t('saving') : t('save')}
          </button>
        </div>
      </form>
    </Modal>
  );
}

type UploadRow = {
  file: File;
  name: string;
  state: 'queued' | 'uploading' | 'processing' | 'ready' | 'failed' | 'canceled';
  loaded: number;
  error?: string;
  sourceId?: string;
};

function UploadDialog({
  t,
  lang,
  npath,
  topics,
  initialTopicId,
  onClose,
  onImported,
  onOpen,
}: {
  t: T;
  lang: 'vi' | 'en';
  npath: string;
  topics: Topic[];
  initialTopicId?: string;
  onClose: () => void;
  onImported: () => void;
  onOpen: (sourceId: string) => void;
}) {
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  const [tab, setTab] = useState('files'),
    [title, setTitle] = useState(''),
    [text, setText] = useState(''),
    [topicId, setTopicId] = useState(initialTopicId ?? ''),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const [queue, setQueue] = useState<UploadRow[]>([]);
  const controller = useRef<AbortController | undefined>(undefined),
    activeUpload = useRef<string | undefined>(undefined),
    canceled = useRef(false);
  const [pasteKey] = useState(() => crypto.randomUUID());
  useEffect(
    () => () => {
      canceled.current = true;
      controller.current?.abort();
    },
    [],
  );
  async function runFiles(files: File[], retryIndex?: number) {
    if (busy) return;
    if (files.length > 20) {
      setError(c('Mỗi lượt tải tối đa 20 tệp.', 'Upload up to 20 files at a time.'));
      return;
    }
    const pending = files.map((file): UploadRow => ({
      name: file.name,
      state: 'queued',
      file,
      loaded: 0,
    }));
    const rows = retryIndex === undefined ? pending : [...queue];
    if (retryIndex !== undefined) rows[retryIndex] = pending[0];
    setQueue([...rows]);
    setBusy(true);
    setError('');
    canceled.current = false;
    const update = () => setQueue(rows.map((r) => ({ ...r })));
    for (const row of pending) {
      if (canceled.current) {
        row.state = 'canceled';
        continue;
      }
      row.state = 'uploading';
      update();
      controller.current = new AbortController();
      activeUpload.current = undefined;
      try {
        const ext = row.file.name.toLowerCase().split('.').at(-1),
          mediaType =
            ext === 'pdf'
              ? 'application/pdf'
              : ['md', 'markdown'].includes(ext ?? '')
                ? 'text/markdown'
                : 'text/plain';
        const upload = await api<{ id: string }>(`${npath}/uploads`, {
          method: 'POST',
          body: {
            fileName: row.file.name,
            mediaType,
            byteSize: row.file.size,
            ...(topicId ? { topicId } : {}),
          },
          signal: controller.current.signal,
        });
        activeUpload.current = upload.id;
        await uploadContent(
          `${npath}/uploads/${upload.id}/content`,
          row.file,
          controller.current.signal,
          (loaded) => {
            row.loaded = Math.min(loaded, row.file.size);
            update();
          },
        );
        row.state = 'processing';
        update();
        const imported = await api<{ source: Source }>(`${npath}/uploads/${upload.id}/finalize`, {
          method: 'POST',
          body: {},
          signal: controller.current.signal,
        });
        row.sourceId = imported.source.id;
        row.state = 'ready';
        onImported();
      } catch (e) {
        row.state = canceled.current ? 'canceled' : 'failed';
        row.error = canceled.current ? undefined : (e as Error).message;
        if (activeUpload.current)
          await api(`${npath}/uploads/${activeUpload.current}`, { method: 'DELETE' }).catch(
            () => undefined,
          );
      }
      update();
    }
    update();
    setBusy(false);
    activeUpload.current = undefined;
  }
  const close = () => {
    if (!busy) onClose();
  };
  return (
    <Modal title={t('add')} onClose={close} wide>
      <div className="segmented">
        <button
          className={tab === 'files' ? 'selected' : ''}
          disabled={busy}
          onClick={() => setTab('files')}
        >
          <Icon name="upload" size={16} />
          {t('files')}
        </button>
        <button
          className={tab === 'text' ? 'selected' : ''}
          disabled={busy}
          onClick={() => setTab('text')}
        >
          <Icon name="paste" size={16} />
          {t('paste')}
        </button>
      </div>
      <label>
        {t('addToTopic')}
        <select value={topicId} onChange={(e) => setTopicId(e.target.value)} disabled={busy}>
          <option value="">{t('none')}</option>
          {topics.map((tp) => (
            <option key={tp.id} value={tp.id}>
              {tp.name}
            </option>
          ))}
        </select>
      </label>
      {tab === 'files' ? (
        <>
          <label
            className={`dropzone ${busy ? 'disabled' : ''}`}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              runFiles(Array.from(e.dataTransfer.files));
            }}
          >
            <span className="upload-cloud">
              <Icon name="upload" size={30} />
            </span>
            <strong>{t('start')}</strong>
            <span>{t('supported')}</span>
            <span className="secondary">{t('browse')}</span>
            <input
              type="file"
              multiple
              accept=".pdf,.txt,.md,.markdown"
              disabled={busy}
              onChange={(e) => {
                runFiles(Array.from(e.target.files ?? []));
                e.target.value = '';
              }}
            />
          </label>
          {queue.length > 0 && (
            <ul className="upload-queue" aria-label={t('selectedFiles')}>
              {queue.map((row, i) => (
                <li key={i}>
                  <Icon name="documents" size={18} />
                  <span>
                    <strong>{row.name}</strong>
                    {row.error && <small className="error-text">{row.error}</small>}
                    {row.state === 'uploading' && row.file.size > 0 && (
                      <progress max={row.file.size} value={row.loaded} aria-label={row.name} />
                    )}
                  </span>
                  {row.state === 'uploading' ? (
                    <small>
                      {row.file.size ? `${Math.floor((row.loaded / row.file.size) * 100)}%` : '0%'}
                    </small>
                  ) : row.state === 'processing' ? (
                    <small role="status">{c('Đang xử lý tài liệu', 'Processing document')}</small>
                  ) : row.state === 'ready' ? (
                    <>
                      <small role="status">{c('Đã nhập', 'Imported')}</small>
                      <button
                        className="text-button"
                        disabled={busy}
                        onClick={() => {
                          if (row.sourceId) onOpen(row.sourceId);
                        }}
                      >
                        {c('Mở tài liệu', 'Open document')}
                      </button>
                    </>
                  ) : row.state === 'failed' || row.state === 'canceled' ? (
                    <button
                      className="text-button"
                      disabled={busy}
                      onClick={() => void runFiles([row.file], i)}
                    >
                      {c('Thử lại', 'Retry')}
                    </button>
                  ) : (
                    <small>{t('queued')}</small>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <form
          id="paste-form"
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy) return;
            setBusy(true);
            setError('');
            controller.current = new AbortController();
            try {
              await api(`${npath}/sources`, {
                method: 'POST',
                key: pasteKey,
                signal: controller.current.signal,
                body: {
                  title: title.trim(),
                  kind: 'text',
                  text,
                  topicIds: topicId ? [topicId] : [],
                },
              });
              onImported();
              onClose();
            } catch (e) {
              if (!controller.current.signal.aborted) setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            {t('title')}
            <input
              required
              autoFocus
              maxLength={300}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            {t('text')}
            <textarea
              required
              rows={9}
              maxLength={2_000_000}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onPaste={(event) => {
                const plain = event.clipboardData.getData('text/plain');
                const converted = clipboardMarkdown(
                  plain,
                  event.clipboardData.getData('text/html'),
                );
                if (converted === plain) return;
                event.preventDefault();
                const field = event.currentTarget;
                const start = field.selectionStart;
                const end = field.selectionEnd;
                const insertion = converted.slice(
                  0,
                  Math.max(0, field.maxLength - text.length + end - start),
                );
                setText(text.slice(0, start) + insertion + text.slice(end));
                requestAnimationFrame(() =>
                  field.setSelectionRange(start + insertion.length, start + insertion.length),
                );
              }}
              disabled={busy}
            />
          </label>
        </form>
      )}
      {error && <ErrorNotice message={error} />}
      <div className="dialog-actions">
        <button
          className="secondary"
          onClick={() => {
            if (busy) {
              canceled.current = true;
              controller.current?.abort();
            } else onClose();
          }}
        >
          {t(busy ? 'cancel' : 'close')}
        </button>
        {tab === 'text' && (
          <button
            form="paste-form"
            className="primary"
            disabled={busy || !title.trim() || !text.trim()}
          >
            {busy ? t('importing') : t('import')}
          </button>
        )}
      </div>
    </Modal>
  );
}

function TopicDialog({
  t,
  npath,
  topics,
  sources,
  concepts,
  lang,
  topic,
  initialParent,
  onClose,
  onSaved,
}: {
  t: T;
  npath: string;
  topics: Topic[];
  sources: Source[];
  concepts: Concept[];
  lang: 'vi' | 'en';
  topic?: Topic;
  initialParent?: string;
  onClose: () => void;
  onSaved: (deletedTopicId?: string) => void;
}) {
  const [name, setName] = useState(topic?.name ?? ''),
    [parent, setParent] = useState(topic?.parentId ?? initialParent ?? ''),
    [sourceIds, setSourceIds] = useState(topic?.sourceIds ?? []),
    [conceptIds, setConceptIds] = useState(topic?.conceptIds ?? []),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [confirmDelete, setConfirmDelete] = useState(false);
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api(topic ? `${npath}/topics/${topic.id}` : `${npath}/topics`, {
        method: topic ? 'PATCH' : 'POST',
        revision: topic?.revision,
        body: {
          name: name.trim(),
          ...(parent ? { parentId: parent } : topic ? { parentId: null } : {}),
          sourceIds,
          conceptIds,
        },
      });
      onSaved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title={t(topic ? 'edit' : 'newTopic')}
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <form onSubmit={save}>
        <label>
          {t('name')}
          <input
            required
            autoFocus
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          {t('parent')}
          <select value={parent} onChange={(e) => setParent(e.target.value)}>
            <option value="">{t('none')}</option>
            {topics
              .filter((tp) => tp.id !== topic?.id)
              .map((tp) => (
                <option key={tp.id} value={tp.id}>
                  {tp.name}
                </option>
              ))}
          </select>
        </label>
        <fieldset className="membership-list">
          <legend>{t('documents')}</legend>
          {sources.map((s) => (
            <label key={s.id}>
              <input
                type="checkbox"
                checked={sourceIds.includes(s.id)}
                onChange={(e) =>
                  setSourceIds(
                    e.target.checked ? [...sourceIds, s.id] : sourceIds.filter((id) => id !== s.id),
                  )
                }
              />
              {s.title}
            </label>
          ))}
        </fieldset>
        {concepts.length > 0 && (
          <fieldset className="membership-list">
            <legend>{t('concepts')}</legend>
            {concepts.map((concept) => (
              <label key={concept.id}>
                <input
                  type="checkbox"
                  checked={conceptIds.includes(concept.id)}
                  onChange={(e) =>
                    setConceptIds(
                      e.target.checked
                        ? [...conceptIds, concept.id]
                        : conceptIds.filter((id) => id !== concept.id),
                    )
                  }
                />
                {concept.names[lang] ?? concept.names.vi ?? concept.names.en}
              </label>
            ))}
          </fieldset>
        )}
        {error && <ErrorNotice message={error} />}
        {confirmDelete && (
          <div className="notice error">
            <p>{t('removeTopic')}</p>
            <button
              type="button"
              onClick={async () => {
                setBusy(true);
                try {
                  await api(`${npath}/topics/${topic!.id}`, {
                    method: 'DELETE',
                    revision: topic!.revision,
                  });
                  onSaved(topic!.id);
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {t('deleteConfirm')}
            </button>
          </div>
        )}
        <div className="dialog-actions">
          {topic && (
            <button
              type="button"
              className="danger-link"
              disabled={busy}
              onClick={() => setConfirmDelete(!confirmDelete)}
            >
              <Icon name="trash-2" size={16} />
              {t('delete')}
            </button>
          )}
          <button type="button" className="secondary" onClick={onClose} disabled={busy}>
            {t('cancel')}
          </button>
          <button className="primary" disabled={busy || !name.trim()}>
            {busy ? t('saving') : t('save')}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function NewConceptDialog({
  t,
  lang,
  npath,
  selection,
  onClose,
  onSaved,
}: {
  t: T;
  lang: string;
  npath: string;
  selection?: Selection;
  onClose: () => void;
  onSaved: (concept: Concept) => void;
}) {
  const [name, setName] = useState(selection?.text.slice(0, 120) ?? ''),
    [note, setNote] = useState(''),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  return (
    <Modal
      title={t('newConcept')}
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            const c = await api<Concept>(`${npath}/concepts`, {
              method: 'POST',
              body: {
                names: { [lang]: name.trim() },
                contentStatus: 'mentioned_only',
                userNote: note,
                ...(selection
                  ? {
                      mention: {
                        chunkId: selection.chunkId,
                        start: selection.start,
                        end: selection.end,
                      },
                    }
                  : {}),
              },
            });
            onSaved(c);
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          {t('name')}
          <input
            required
            autoFocus
            maxLength={120}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        {selection && <blockquote>{selection.text}</blockquote>}
        <label>
          {t('note')}
          <textarea
            rows={5}
            maxLength={20000}
            placeholder={t('noteHint')}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </label>
        <p className="hint">{t('mentioned')}</p>
        {error && <ErrorNotice message={error} />}
        <div className="dialog-actions">
          <button type="button" className="secondary" onClick={onClose} disabled={busy}>
            {t('cancel')}
          </button>
          <button className="primary" disabled={busy || !name.trim()}>
            {busy ? t('saving') : t('save')}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Reader({
  source: initialSource,
  graphRevision,
  query,
  concepts,
  npath,
  root,
  t,
  lang,
  preferences,
  onDelete,
  onAnalysisStarted,
  onCreated,
}: {
  source?: Source;
  graphRevision: number;
  query: string;
  concepts: Concept[];
  npath: string;
  root: string;
  t: T;
  lang: 'vi' | 'en';
  preferences?: Preferences;
  onDelete: (item: Source) => void;
  onAnalysisStarted: () => void;
  onCreated: () => void;
}) {
  const [source, setSource] = useState(initialSource),
    [chunks, setChunks] = useState<Chunk[]>([]),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(true),
    [selection, setSelection] = useState<Selection>(),
    [create, setCreate] = useState(false),
    [lookup, setLookup] = useState<{
      occurrenceConceptIds: string[];
      candidateConceptIds: string[];
    }>(),
    [lookingUp, setLookingUp] = useState(false),
    [lookupError, setLookupError] = useState('');
  const [readerView, setReaderView] = useState<{ query: string; visual: boolean }>();
  const [citationJump, setCitationJump] = useState(0);
  const reader = useRef<HTMLTextAreaElement>(null);
  const returnId = useRef<string | undefined>(undefined);
  const lookupRequest = useRef<AbortController | undefined>(undefined);
  const lastSelection = useRef<Selection | undefined>(undefined);
  useEffect(() => () => lookupRequest.current?.abort(), []);
  const c = (vi: string, en: string) => (lang === 'vi' ? vi : en);
  let target: ReturnType<typeof parseSourceTarget> = {},
    invalidTarget = false;
  try {
    target = parseSourceTarget(query);
  } catch {
    invalidTarget = true;
  }
  const revisionId = target.sourceRevisionId ?? source?.activeRevisionId;
  const historical = !!source && !!revisionId && revisionId !== source.activeRevisionId;
  const citedChunk = target.chunkId
    ? chunks.find((chunk) => chunk.id === target.chunkId)
    : undefined;
  const pdfRanges = citedChunk?.locator?.pdf?.filter(
    (item) =>
      item.start < citedChunk.sourceStart + target.end! &&
      item.end > citedChunk.sourceStart + target.start!,
  );
  const citedText =
    citedChunk && Array.from(citedChunk.text).slice(target.start, target.end).join('');
  const showOriginalPdf =
    source?.kind === 'pdf' &&
    (readerView?.query === query
      ? readerView.visual
      : !target.chunkId || (!target.contextId && !!pdfRanges?.length));
  const fullText = joinSourceChunks(chunks);
  const markdownSource =
    source?.kind === 'markdown' || (source?.kind !== 'pdf' && hasSourceMarkdown(fullText));
  const showMarkdown =
    markdownSource && (readerView?.query === query ? readerView.visual : !target.chunkId);
  useEffect(() => {
    if (reader.current)
      reader.current.style.height = `${Math.min(reader.current.scrollHeight, 50000)}px`;
  }, [fullText, loading, showOriginalPdf, showMarkdown]);
  useEffect(() => {
    const controller = new AbortController();
    if (invalidTarget) {
      setError(c('Liên kết vị trí nguồn không hợp lệ.', 'The source location link is invalid.'));
      setLoading(false);
    } else if (initialSource)
      (async () => {
        const current = await api<Source>(`${npath}/sources/${initialSource.id}`, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        const selectedRevision = target.sourceRevisionId ?? current.activeRevisionId;
        const items = selectedRevision
          ? await all<Chunk>(
              `${npath}/sources/${current.id}/revisions/${selectedRevision}/chunks?include=reviewedConcepts`,
              controller.signal,
            )
          : [];
        return { current, items };
      })()
        .then((result) => {
          if (controller.signal.aborted || !result) return;
          const { current, items } = result;
          if (
            target.chunkId &&
            !items.some(
              (item) => item.id === target.chunkId && target.end! <= Array.from(item.text).length,
            )
          )
            throw new Error(
              c(
                'Vị trí trích dẫn không thuộc revision này.',
                'The quotation location does not belong to this revision.',
              ),
            );
          setSource(current);
          setChunks(items);
          setError('');
        })
        .catch((e) => {
          if (!controller.signal.aborted) setError(e.message);
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false);
        });
    else setLoading(false);
    return () => controller.abort();
  }, [initialSource?.id, query, graphRevision]);
  useEffect(() => {
    if (loading || error || showOriginalPdf || showMarkdown || !fullText || !target.chunkId) return;
    let canceled = false;
    const restore = async () => {
      try {
        await document.fonts.ready;
        await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        if (canceled || !reader.current) return;
        const chunk = chunks.find((item) => item.id === target.chunkId)!;
        const offsets = selectionOffsets(fullText, chunk, target.start!, target.end!);
        const saved = readReturnContext(target.contextId, root.split('/')[2]);
        const same =
          saved &&
          saved.sourceId === source?.id &&
          saved.sourceRevisionId === revisionId &&
          saved.chunkId === chunk.id &&
          saved.start === target.start &&
          saved.end === target.end;
        revealSourceSelection(reader.current, offsets, same ? saved : undefined);
        select();
      } catch {
        if (!canceled)
          setError(
            c(
              'Không thể khôi phục vị trí nguồn này.',
              'This source location could not be restored.',
            ),
          );
      }
    };
    void restore();
    return () => {
      canceled = true;
    };
  }, [loading, fullText, query, showOriginalPdf, showMarkdown, citationJump]);
  const select = () => {
    const input = reader.current;
    if (!input) return;
    const text = fullText.slice(input.selectionStart, input.selectionEnd);
    const start = Array.from(fullText.slice(0, input.selectionStart)).length;
    const end = start + Array.from(text).length;
    const chunk = chunks.find((c) => c.sourceStart <= start && c.sourceEnd >= end);
    if (!chunk || !text.trim() || Array.from(text).length > 300) {
      lookupRequest.current?.abort();
      setLookup(undefined);
      setLookingUp(false);
      lastSelection.current = undefined;
      setSelection(undefined);
      return;
    }
    if (
      lastSelection.current?.chunkId !== chunk.id ||
      lastSelection.current.start !== start - chunk.sourceStart ||
      lastSelection.current.end !== end - chunk.sourceStart
    ) {
      lookupRequest.current?.abort();
      setLookup(undefined);
      setLookupError('');
      setLookingUp(false);
    }
    lastSelection.current = {
      chunkId: chunk.id,
      start: start - chunk.sourceStart,
      end: end - chunk.sourceStart,
      text,
    };
    setSelection({
      chunkId: chunk.id,
      start: start - chunk.sourceStart,
      end: end - chunk.sourceStart,
      text,
    });
  };
  const openConcept = (conceptId: string) =>
    navigate(`${root}/c/${conceptId}?from=${returnId.current}`);
  const captureReturnContext = () => {
    if (!selection || !source || !revisionId) return;
    returnId.current = rememberReturnContext({
      notebookId: root.split('/')[2],
      sourceId: source.id,
      sourceRevisionId: revisionId,
      chunkId: selection.chunkId,
      start: selection.start,
      end: selection.end,
      windowScrollY: window.scrollY,
      readerScrollTop: reader.current?.scrollTop ?? 0,
      readerPageTop: window.scrollY + (reader.current?.getBoundingClientRect().top ?? 0),
    });
  };
  const openExistingConcept = (conceptId: string) => {
    captureReturnContext();
    openConcept(conceptId);
  };
  const explore = async () => {
    if (!selection || !source || !revisionId) return;
    const controller = new AbortController();
    lookupRequest.current = controller;
    setLookingUp(true);
    setLookupError('');
    setLookup(undefined);
    try {
      const params = new URLSearchParams({
        chunkId: selection.chunkId,
        start: String(selection.start),
        end: String(selection.end),
      });
      const result = await api<{ occurrenceConceptIds: string[]; candidateConceptIds: string[] }>(
        `${npath}/concept-lookup?${params}`,
        { signal: controller.signal },
      );
      if (controller.signal.aborted) return;
      if (result.occurrenceConceptIds.length === 1)
        openExistingConcept(result.occurrenceConceptIds[0]);
      else if (result.occurrenceConceptIds.length || result.candidateConceptIds.length)
        setLookup(result);
      else {
        captureReturnContext();
        setCreate(true);
      }
    } catch (e) {
      if (!controller.signal.aborted) setLookupError((e as Error).message);
    } finally {
      if (lookupRequest.current === controller) setLookingUp(false);
    }
  };
  if (!source)
    return (
      <>
        <ErrorNotice
          message={c(
            'Nguồn này không còn khả dụng trong sổ.',
            'This source is no longer available in this notebook.',
          )}
        />
        <a href={`#${root}/topics`}>{t('topics')}</a>
      </>
    );
  return (
    <>
      <button className="back-button" onClick={() => navigate(`${root}/documents`)}>
        <Icon name="arrow-left" size={16} />
        {t('documents')}
      </button>
      <div className="reader-heading">
        <IconFile kind={source.kind} />
        <div>
          <p className="eyebrow">{t('reading')}</p>
          <h1>{source.title}</h1>
          <p>
            {source.kind.toUpperCase()} <span>·</span>{' '}
            {new Date(source.addedAt).toLocaleDateString(lang)}
          </p>
        </div>
        {(source.kind === 'pdf' || markdownSource) && revisionId && !loading && !error && (
          <button
            type="button"
            className="secondary"
            onClick={() => {
              setReaderView({ query, visual: !showOriginalPdf && !showMarkdown });
              setSelection(undefined);
            }}
          >
            {showOriginalPdf || showMarkdown
              ? c('Văn bản trích dẫn', 'Citation text')
              : source.kind === 'pdf'
                ? c('Bố cục PDF gốc', 'Original PDF layout')
                : c('Đọc Markdown', 'Formatted Markdown')}
          </button>
        )}
        {revisionId && !loading && !invalidTarget && !error && (
          <a
            className="secondary"
            href={`/api/v1${npath}/sources/${source.id}/revisions/${revisionId}/content`}
          >
            <Icon name="download" size={17} />
            {t('original')}
          </a>
        )}
        <DeleteButton
          label={t('deleteSource')}
          name={source.title}
          onClick={() => onDelete(source)}
        />
      </div>
      {historical && !loading && !error && (
        <div className="notice" role="status">
          {c(
            'Đang đọc revision được trích dẫn; nguồn hiện tại đã có revision khác.',
            'You are reading the cited revision; the source has a different active revision.',
          )}{' '}
          <a href={`#${root}/s/${source.id}`}>
            {c('Mở revision hiện tại', 'Open the active revision')}
          </a>
        </div>
      )}
      {!historical && !loading && !invalidTarget && !error && source.status === 'ready' && (
        <SourceAnalysis
          id={source.id}
          npath={npath}
          root={root}
          lang={lang}
          preferences={preferences}
          onStarted={onAnalysisStarted}
          onChanged={onCreated}
        />
      )}
      <div className="reader-layout">
        <article className="reader-paper" aria-label={source.title}>
          {error && <ErrorNotice message={error} />}
          {chunks.some((chunk) => chunk.locator?.pdf?.some((item) => item.warning)) && (
            <p className="notice">
              {c(
                'Một số ô bảng không xác định được. Hãy đối chiếu bảng trong PDF gốc.',
                'Some table cells could not be reconstructed. Refer to the table in the original PDF.',
              )}
            </p>
          )}
          {loading ? (
            <Icon name="loader-circle" className="spin" />
          ) : error ? (
            <a href={`#${root}/topics`}>{c('Quay về chủ đề', 'Return to topics')}</a>
          ) : source.status === 'needs_ocr' ? (
            <Empty icon={<Icon name="documents" />} title={t('needs_ocr')} text={t('ocrHint')} />
          ) : showOriginalPdf && revisionId ? (
            <Suspense fallback={<p role="status">{c('Đang mở PDF…', 'Opening PDF…')}</p>}>
              <PdfPages
                key={revisionId}
                lang={lang}
                locations={pdfRanges}
                quote={citedText || undefined}
                url={`/api/v1${npath}/sources/${source.id}/revisions/${revisionId}/content`}
              />
              {citedText && <blockquote className="reader-citation">{citedText}</blockquote>}
            </Suspense>
          ) : showMarkdown ? (
            <div className="source-prose">
              <SourceMarkdown value={fullText} />
            </div>
          ) : (
            <textarea
              ref={reader}
              className="reader-textarea"
              aria-label={source.title}
              aria-readonly="true"
              value={fullText}
              // Chromium blocks caret navigation with the native readonly attribute.
              onBeforeInput={(event) => event.preventDefault()}
              onPaste={(event) => event.preventDefault()}
              onCut={(event) => event.preventDefault()}
              onDrop={(event) => event.preventDefault()}
              onChange={() => {}}
              onSelect={select}
              onKeyUp={select}
              onMouseUp={select}
              spellCheck={false}
            />
          )}
        </article>
        <aside className="reader-aside">
          {revisionId && !loading && !error && (
            <DocumentOutline
              text={fullText}
              kind={source.kind}
              chunks={chunks}
              concepts={concepts}
              root={root}
              sourceId={source.id}
              revisionId={revisionId}
              lang={lang}
              onJump={(event) => {
                if (
                  event.currentTarget.hash === location.hash &&
                  !event.ctrlKey &&
                  !event.metaKey &&
                  !event.shiftKey &&
                  !event.altKey
                ) {
                  setReaderView(undefined);
                  setCitationJump((value) => value + 1);
                }
              }}
            />
          )}
          <div className="reader-tip">
            <span className="stat-icon lilac">
              <Icon name="lightbulb" size={21} />
            </span>
            <h2>{t('concepts')}</h2>
            <p>{t('noSelection')}</p>
            {selection && <blockquote>{selection.text}</blockquote>}
            {lookupError && <ErrorNotice message={lookupError} />}
            <button
              className="primary"
              disabled={!selection || lookingUp || !!error}
              onClick={explore}
            >
              <Icon name="lightbulb" size={16} />
              {t('explore')}
            </button>
            {lookup && (
              <div
                className="source-candidates"
                role="group"
                aria-label={c('Chọn khái niệm', 'Choose a concept')}
              >
                <p>
                  {lookup.occurrenceConceptIds.length
                    ? c(
                        'Có nhiều khái niệm gắn với vị trí này. Hãy chọn rõ.',
                        'Several concepts refer to this occurrence. Choose explicitly.',
                      )
                    : c(
                        'Tên hoặc alias trùng chỉ là ứng viên; hãy kiểm tra nghĩa.',
                        'A matching name or alias is only a candidate; check the meaning.',
                      )}
                </p>
                {(lookup.occurrenceConceptIds.length
                  ? lookup.occurrenceConceptIds
                  : lookup.candidateConceptIds
                ).map((conceptId) => {
                  const item = concepts.find((concept) => concept.id === conceptId);
                  const summary =
                    item &&
                    (item.contents.find((content) => content.lang === lang) ?? item.contents[0])
                      ?.summary;
                  const hint = summary || item?.userNote || t('mentioned');
                  return item ? (
                    <button
                      key={conceptId}
                      className="secondary"
                      onClick={() => openExistingConcept(conceptId)}
                    >
                      <strong>
                        {item.names[lang as 'vi' | 'en'] ?? item.names.vi ?? item.names.en}
                      </strong>
                      <span className="hint">{Array.from(hint).slice(0, 160).join('')}</span>
                    </button>
                  ) : null;
                })}
                <button
                  className="text-button"
                  onClick={() => {
                    captureReturnContext();
                    setCreate(true);
                  }}
                >
                  {c('Tạo khái niệm riêng', 'Create a separate concept')}
                </button>
              </div>
            )}
          </div>
          <div className="reader-privacy">
            <Icon name="shield-check" size={18} />
            <p>{t('local')}</p>
          </div>
        </aside>
      </div>
      {create && selection && (
        <NewConceptDialog
          t={t}
          lang={lang}
          npath={npath}
          selection={selection}
          onClose={() => setCreate(false)}
          onSaved={(concept) => {
            setCreate(false);
            onCreated();
            openConcept(concept.id);
          }}
        />
      )}
    </>
  );
}

function ConceptDetails({
  concepts,
  sources,
  selectedId,
  returnId,
  npath,
  root,
  t,
  lang,
  refresh,
  onSaved,
}: {
  concepts: Concept[];
  sources: Source[];
  selectedId?: string;
  returnId?: string;
  npath: string;
  root: string;
  t: T;
  lang: string;
  refresh: () => void;
  onSaved: () => void;
}) {
  const selected = concepts.find((c) => c.id === selectedId),
    [note, setNote] = useState(
      (selectedId && conceptDrafts.get(selectedId)) ?? selected?.userNote ?? '',
    ),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [savedNote, setSavedNote] = useState(selected?.userNote ?? '');
  const dirty = note !== savedNote;
  const returnContext = readReturnContext(returnId, root.split('/')[2]);
  useEffect(() => {
    if (!selected) return;
    setSavedNote(selected.userNote);
    setNote(conceptDrafts.get(selected.id) ?? selected.userNote);
  }, [selected?.id, selected?.userNote]);
  useEffect(() => {
    if (!selectedId || selected) return;
    const controller = new AbortController();
    api<Concept>(`${npath}/concepts/${selectedId}`, { signal: controller.signal })
      .then((concept) => {
        if (concept.id !== selectedId)
          navigate(`${root}/c/${concept.id}${returnId ? `?from=${returnId}` : ''}`);
      })
      .catch((error) => {
        if (!controller.signal.aborted) setError(error.message);
      });
    return () => controller.abort();
  }, [selectedId, selected, npath, root, returnId]);
  useEffect(() => {
    if (returnId) {
      window.scrollTo({ top: 0, behavior: 'instant' });
      document.getElementById('main')?.focus({ preventScroll: true });
    }
  }, [returnId]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty) e.preventDefault();
    };
    addEventListener('beforeunload', warn);
    return () => removeEventListener('beforeunload', warn);
  }, [dirty]);
  return (
    <>
      {returnContext ? (
        <button
          className="back-button"
          onClick={() => {
            if (!dirty || confirm(t('unsaved')))
              navigate(sourceHref(root, returnContext, returnId));
          }}
        >
          <Icon name="arrow-left" size={16} />
          {lang === 'vi' ? 'Quay lại nguồn đang đọc' : 'Return to the source'}
        </button>
      ) : (
        returnId && (
          <div className="notice">
            {lang === 'vi'
              ? 'Ngữ cảnh đọc không còn trong tab này.'
              : 'The reading context is no longer available in this tab.'}
          </div>
        )
      )}
      {selected ? (
        <section className="concept-editor knowledge-detail">
          <div className="panel-heading">
            <h2>{selected.names[lang as 'vi' | 'en'] ?? selected.names.vi ?? selected.names.en}</h2>
            <span className="status-badge">
              {selected.contentStatus === 'explained'
                ? t('explained')
                : selected.contents.some((content) => content.reviewStatus === 'pending')
                  ? lang === 'vi'
                    ? 'Nội dung chờ duyệt'
                    : 'Unreviewed content'
                  : t('mentioned')}
            </span>
          </div>
          <KnowledgeAdditions note={selected} npath={npath} root={root} lang={lang} />
          {savedNote && (
            <section className="knowledge-personal">
              <h3>{t('note')}</h3>
              <div className="knowledge-markdown">
                <NoteMarkdown value={savedNote} />
              </div>
            </section>
          )}
          <details className="knowledge-tools" open={dirty ? true : undefined}>
            <summary>{lang === 'vi' ? 'Sửa ghi chú' : 'Edit note'}</summary>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                setBusy(true);
                try {
                  await api(`${npath}/concepts/${selected.id}`, {
                    method: 'PATCH',
                    revision: selected.revision,
                    body: { userNote: note },
                  });
                  setSavedNote(note);
                  conceptDrafts.delete(selected.id);
                  refresh();
                  onSaved();
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <label>
                {t('note')}
                <textarea
                  rows={12}
                  placeholder={t('noteHint')}
                  maxLength={20000}
                  value={note}
                  onChange={(e) => {
                    setNote(e.target.value);
                    conceptDrafts.set(selected.id, e.target.value);
                  }}
                />
              </label>
              {error && <ErrorNotice message={error} />}
              <div className="editor-footer">
                <span>{t(dirty ? 'draft' : 'saved')}</span>
                <button className="primary" disabled={!dirty || busy}>
                  {busy ? t('saving') : t('save')}
                  <Icon name="check" size={15} />
                </button>
              </div>
            </form>
          </details>
          <details className="knowledge-tools">
            <summary>
              {lang === 'vi'
                ? 'Duyệt nguồn và quản lý khái niệm'
                : 'Review sources and manage concept'}
            </summary>
            <ConceptKnowledge
              concept={selected}
              concepts={concepts}
              npath={npath}
              root={root}
              lang={lang}
              onChanged={refresh}
            />
            {selected.suggestedSourceIds.length > 0 && (
              <div>
                <h3>{t('sources')}</h3>
                {sources
                  .filter((s) => selected.suggestedSourceIds.includes(s.id))
                  .map((s) => (
                    <a key={s.id} href={`#${root}/s/${s.id}`}>
                      {s.title}
                    </a>
                  ))}
              </div>
            )}
          </details>
        </section>
      ) : (
        <Empty
          icon={<Icon name="lightbulb" size={32} />}
          title={t('concepts')}
          text={error || t('conceptDescription')}
        />
      )}
    </>
  );
}

function SearchPage({
  query,
  npath,
  root,
  t,
}: {
  query: string;
  npath: string;
  root: string;
  t: T;
}) {
  const [hits, setHits] = useState<
      { id: string; entityType: string; title: string; snippet: string }[]
    >([]),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(true);
  useEffect(() => {
    const c = new AbortController();
    all<{ id: string; entityType: string; title: string; snippet: string }>(
      `${npath}/search?q=${encodeURIComponent(query)}`,
      c.signal,
    )
      .then(setHits)
      .catch((e) => {
        if (!c.signal.aborted) setError(e.message);
      })
      .finally(() => {
        if (!c.signal.aborted) setLoading(false);
      });
    return () => c.abort();
  }, [query, npath]);
  return (
    <>
      <div className="page-heading">
        <div>
          <p className="eyebrow">FIND A THREAD. FOLLOW AN IDEA.</p>
          <h1>{t('searchResults')}</h1>
          <p>“{query}”</p>
        </div>
      </div>
      {error && <ErrorNotice message={error} />}
      {loading ? (
        <Icon name="loader-circle" className="spin" />
      ) : hits.length ? (
        <ul className="search-results">
          {hits.map((h) => (
            <li key={h.id}>
              <a
                href={`#${root}/${h.entityType === 'source' ? 's' : h.entityType === 'topic' ? 't' : 'c'}/${h.id}`}
              >
                <span className="stat-icon lilac">
                  <Icon name="search" size={19} />
                </span>
                <div>
                  <h2>{h.title}</h2>
                  <p>{h.snippet}</p>
                </div>
                <Icon name="chevron-right" size={17} />
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <Empty icon={<Icon name="search" size={36} />} title={t('noResults')} text={query} />
      )}
    </>
  );
}
