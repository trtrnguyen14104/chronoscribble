import { useState, useEffect } from 'react';
import { type Notebook, type Source, api } from './api';
import { Icon } from './Icon';
import { NodeIcon } from './NodeIcon';
import { fold } from './node-icons';
import { translate } from './i18n';
import welcome from './assets/welcome.png';

export const colors = ['#ffe49f', '#3ecbe4', '#ffbb65', '#df98ef', '#a5e3c3'];
export const tints = ['#ffe49f', '#d5f6fa', '#ffe5c1', '#f4dffa', '#d7f4e3'];
export function topicColorIndex(id: string) {
  const saved = localStorage.getItem('chronoscribble.color.' + id);
  return saved !== null && colors[+saved] ? +saved : -1;
}
export function saveTopicColor(id: string, index: number) {
  if (colors[index]) localStorage.setItem('chronoscribble.color.' + id, String(index));
  else localStorage.removeItem('chronoscribble.color.' + id);
}
export function coverIndex(id: string) {
  const saved = localStorage.getItem('chronoscribble.cover.' + id);
  return saved !== null && colors[+saved]
    ? +saved
    : parseInt(id.slice(0, 4), 16) % colors.length || 0;
}
export function ColorChoice({
  lang,
  choice,
  change,
  label,
}: {
  label?: string;
  lang: string;
  choice: number;
  change: (i: number) => void;
}) {
  return (
    <fieldset className="cover-colors">
      <legend>{label ?? (lang === 'vi' ? 'Màu bìa' : 'Cover color')}</legend>
      {colors.map((color, i) => (
        <button
          key={color}
          type="button"
          aria-label={
            (lang === 'vi'
              ? ['Vàng', 'Xanh lam', 'Cam', 'Tím', 'Xanh lá']
              : ['Yellow', 'Blue', 'Orange', 'Purple', 'Green'])[i]
          }
          style={{ background: color }}
          aria-pressed={choice === i}
          onClick={() => change(i)}
        >
          {choice === i && <Icon name="check" size={18} />}
        </button>
      ))}
    </fieldset>
  );
}

export function CoverArt({ index = 0 }: { index?: number }) {
  return (
    <svg
      viewBox="0 0 260 138"
      className="cover-art"
      aria-hidden="true"
      stroke="#161616"
      strokeWidth="2"
    >
      <path
        d="M16 56 Q76 -2 127 68 Q175 71 213 124 L248 88 M46 112 Q78 69 126 70 Q155 8 218 29"
        fill="none"
        strokeLinecap="round"
      />
      {[
        [16, 56, 6, '#fff'],
        [50, 27, 14, colors[0]],
        [46, 112, 15, '#d5f6fa'],
        [218, 29, 16, '#e5a6f2'],
        [213, 124, 13, colors[2]],
        [248, 88, 6, '#fff'],
        [127, 69, 25, [colors[1], '#ff9d00', colors[3], '#c964df', colors[1]][index]],
      ].map(([cx, cy, r, fill], i) => (
        <circle key={i} cx={cx} cy={cy} r={r} fill={String(fill)} />
      ))}
    </svg>
  );
}
export function Shelf({
  books,
  current,
  lang,
  create,
}: {
  books: Notebook[];
  current?: string;
  lang: string;
  create: () => void;
}) {
  const vi = lang === 'vi';
  return (
    <nav className="bookshelf" aria-label={vi ? 'Sổ tay' : 'Notebooks'}>
      <a href="#/notebooks" className="shelf-title">
        {vi ? 'Sổ tay' : 'Notebooks'}
      </a>
      {books.map((book) => (
        <a
          key={book.id}
          href={'#/n/' + book.id}
          aria-current={book.id === current ? 'page' : undefined}
          title={book.name}
        >
          <span className="spine" style={{ background: colors[coverIndex(book.id)] }}>
            <NodeIcon item={{ kind: 'notebook', label: book.name, id: book.id }} size={21} />
          </span>
          <span>{book.name}</span>
        </a>
      ))}
      <button onClick={create} aria-label={vi ? 'Tạo sổ mới' : 'New notebook'}>
        <Icon name="add" size={18} />
        {vi ? 'Tạo sổ' : 'New'}
      </button>
    </nav>
  );
}

export function forgetVisit(bookId: string, sourceId?: string) {
  const remaining = recentIds().filter((id) =>
    sourceId ? id !== bookId + '/' + sourceId : !id.startsWith(bookId + '/'),
  );
  localStorage.setItem('chronoscribble.recent', remaining.join(','));
  localStorage.removeItem('chronoscribble.icon.' + (sourceId ?? bookId));
  if (!sourceId)
    for (const key of ['cover', 'opened', 'counts'])
      localStorage.removeItem('chronoscribble.' + key + '.' + bookId);
}
const openedKey = (id: string) => 'chronoscribble.opened.' + id;
export function recordVisit(
  book: Notebook,
  sourceId: string | undefined,
  sourceCount: number,
  conceptCount: number,
) {
  localStorage.setItem(openedKey(book.id), String(Date.now()));
  localStorage.setItem(
    'chronoscribble.counts.' + book.id,
    [book.revision, sourceCount, conceptCount].join('/'),
  );
  if (sourceId) {
    const recent = recentIds().filter((id) => id !== book.id + '/' + sourceId);
    localStorage.setItem(
      'chronoscribble.recent',
      [book.id + '/' + sourceId, ...recent].slice(0, 8).join(','),
    );
  }
}
function recentIds() {
  return (localStorage.getItem('chronoscribble.recent') ?? '')
    .split(',')
    .filter((id) => /^[a-f0-9-]{36}\/[a-f0-9-]{36}$/.test(id));
}

export function Library({
  books,
  lang,
  search,
  create,
  remove,
}: {
  books: Notebook[];
  lang: 'en' | 'vi';
  search: string;
  create: () => void;
  remove: (book: Notebook) => void;
}) {
  const t = translate(lang),
    vi = lang === 'vi';
  const [sort, setSort] = useState('opened');
  const [recent, setRecent] = useState<Source[]>([]);
  const [expanded, setExpanded] = useState(false);
  const matches = books.filter((book) => fold(book.name).includes(fold(search)));
  if (sort === 'updated') matches.sort((a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt));
  if (sort === 'name') matches.sort((a, b) => a.name.localeCompare(b.name, lang));
  if (sort === 'opened')
    matches.sort(
      (a, b) =>
        Number(localStorage.getItem(openedKey(b.id))) -
        Number(localStorage.getItem(openedKey(a.id))),
    );
  useEffect(() => {
    const controller = new AbortController();
    const ids = recentIds()
      .map((id) => id.split('/'))
      .filter(([id]) => books.some((book) => book.id === id));
    Promise.all(
      ids.map(([id, source]) =>
        api<Source>('/notebooks/' + id + '/sources/' + source, { signal: controller.signal }).catch(
          () => undefined,
        ),
      ),
    ).then((sources) => {
      if (!controller.signal.aborted)
        setRecent(
          sources.filter((source): source is Source => !!source && source.status !== 'deleted'),
        );
    });
    return () => controller.abort();
  }, [books]);
  return (
    <section className="library">
      <div className="page-heading">
        <div>
          <h1 aria-label={t('notebooks')} className="accent-title">
            {vi ? 'Sổ tay của bạn' : 'Your notebooks'}
          </h1>
          <p>
            {books.length
              ? vi
                ? 'Tiếp tục từ nơi bạn đã dừng lại.'
                : 'Pick up where you left off.'
              : t('libraryHint')}
          </p>
        </div>
        {!!books.length && (
          <label className="sort">
            <Icon name="sort-ascending" size={19} />
            <select
              aria-label={vi ? 'Sắp xếp' : 'Sort notebooks'}
              value={sort}
              onChange={(event) => setSort(event.target.value)}
            >
              <option value="opened">{vi ? 'Mở gần nhất' : 'Last opened'}</option>
              <option value="updated">{vi ? 'Cập nhật gần nhất' : 'Last updated'}</option>
              <option value="name">{t('name')}</option>
            </select>
          </label>
        )}
      </div>
      {!books.length ? (
        <div className="start-card">
          <img alt="" src={welcome} />
          <h2>{vi ? 'Tạo sổ tay đầu tiên' : 'Your first notebook starts here.'}</h2>
          <p>
            {vi
              ? 'Lưu tài liệu và ghi chú ngay trên máy này.'
              : 'Keep your documents and notes on this computer.'}
          </p>
          <button className="primary" onClick={create}>
            <Icon name="add" size={18} />
            {t('newNotebook')}
          </button>
        </div>
      ) : !matches.length ? (
        <p>{t('noResults')}</p>
      ) : (
        <div className="book-grid">
          {matches.map((book) => {
            const i = coverIndex(book.id);
            const [revision, docs, concepts] = (
              localStorage.getItem('chronoscribble.counts.' + book.id) ?? ''
            )
              .split('/')
              .map(Number);
            return (
              <article key={book.id} className="book-card">
                <a href={'#/n/' + book.id}>
                  <div
                    className="book-cover"
                    style={{
                      background: tints[i],
                    }}
                  >
                    <CoverArt index={i} />
                  </div>
                  <div className="book-info">
                    <div>
                      <h2>{book.name}</h2>
                      <p>
                        {docs !== undefined && revision === book.revision
                          ? vi
                            ? docs + ' tài liệu · ' + concepts + ' khái niệm'
                            : docs + ' documents · ' + concepts + ' concepts'
                          : t('updated') + ' ' + new Date(book.updatedAt).toLocaleDateString(lang)}
                      </p>
                    </div>
                    <Icon name="arrow-up-right" size={21} />
                  </div>
                </a>
                <button
                  className="icon-button delete-action"
                  onClick={() => remove(book)}
                  aria-label={t('deleteNotebook') + ' ' + book.name}
                  title={t('deleteNotebook')}
                >
                  <Icon name="trash" size={18} />
                </button>
              </article>
            );
          })}
        </div>
      )}
      {!!recent.length && !search && (
        <div className="recents">
          <div className="row-heading">
            <h2>{t('recent')}</h2>
            {recent.length > 3 && (
              <button onClick={() => setExpanded(!expanded)}>
                {expanded ? t('close') : t('all')}
              </button>
            )}
          </div>
          {recent.slice(0, expanded ? 8 : 3).map((doc) => (
            <a key={doc.id} href={'#/n/' + doc.notebookId + '/s/' + doc.id}>
              <span className="disc">
                <Icon name="file-text" size={20} />
              </span>
              <div>
                <strong>{doc.title}</strong>
                <small>
                  {books.find((b) => b.id === doc.notebookId)?.name} / {doc.kind.toUpperCase()}
                </small>
              </div>
              <Icon name="arrow-up-right" size={17} />
            </a>
          ))}
        </div>
      )}
    </section>
  );
}
