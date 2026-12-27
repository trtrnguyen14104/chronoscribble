import { type ReactNode, useState, useSyncExternalStore } from 'react';
import { Glyph, iconCatalog, Icon } from './Icon';
import { fold, makeResolver } from './node-icons';
import { Modal } from './Modal';

export const resolveIcon = makeResolver(iconCatalog);
const options = Object.entries(iconCatalog).map(([id, title]) => ({
  id,
  title,
  keywords: fold(title + ' ' + id.slice(2)),
}));
const listen = (notify: () => void) => {
  window.addEventListener('iconchange', notify);
  window.addEventListener('storage', notify);
  return () => {
    window.removeEventListener('iconchange', notify);
    window.removeEventListener('storage', notify);
  };
};
export const savedIcon = (id: string) => localStorage.getItem('chronoscribble.icon.' + id);
export function setIcon(id: string, icon?: string | null) {
  const key = 'chronoscribble.icon.' + id;
  if (icon) localStorage.setItem(key, icon);
  else localStorage.removeItem(key);
  window.dispatchEvent(new Event('iconchange'));
}
type Item = { id: string; label: string; kind: string };
export function NodeIcon({
  item,
  size = 20,
  x,
  y,
  fallback,
}: {
  fallback?: ReactNode;
  item: Item;
  size?: number;
  x?: number;
  y?: number;
}) {
  const override = useSyncExternalStore(listen, () => savedIcon(item.id));
  if (fallback && (!override || !Object.hasOwn(iconCatalog, override))) return fallback;
  const icon =
    override && Object.hasOwn(iconCatalog, override)
      ? override
      : resolveIcon(item.label, item.kind);
  return <Glyph id={icon} size={size} x={x} y={y} />;
}
export function IconPicker({
  item,
  lang,
  close,
  onSelect,
}: {
  item: Item;
  lang: string;
  close: () => void;
  onSelect?: (id: string | null) => void;
}) {
  const vi = lang === 'vi';
  const [brand, setBrand] = useState(false);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(60);
  const term = fold(query);
  const suggested = term && resolveIcon(term, '');
  const filtered = options.filter(
    ({ id, keywords }) =>
      id.startsWith(brand ? 's-' : 'p-') &&
      (keywords.includes(term) || (suggested !== 'p-folder' && id === suggested)),
  );
  if (term) filtered.sort((a, b) => Number(b.id === suggested) - Number(a.id === suggested));
  function choose(id?: string) {
    if (onSelect) onSelect(id ?? null);
    else setIcon(item.id, id);
    close();
  }
  return (
    <Modal title={vi ? 'Biểu tượng của nút' : 'Node icon'} onClose={close}>
      <p className="icon-selection">
        <NodeIcon item={item} />
        {item.label}
      </p>
      <div className="segmented">
        {['Phosphor', 'Simple Icons'].map((name, i) => (
          <button
            key={name}
            aria-pressed={brand === !!i}
            className={brand === !!i ? 'selected' : ''}
            onClick={() => {
              setBrand(!!i);
              setLimit(60);
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <input
        className="icon-search"
        type="search"
        autoFocus
        value={query}
        aria-label={vi ? 'Tìm biểu tượng' : 'Find icons'}
        placeholder={vi ? 'Tìm theo tên hoặc chủ đề…' : 'Search icons…'}
        onChange={(e) => {
          setQuery(e.target.value);
          setLimit(60);
        }}
      />
      <div className="icon-grid" key={brand + query}>
        {filtered.slice(0, limit).map(({ id, title }) => (
          <button title={title} aria-label={title} key={id} onClick={() => choose(id)}>
            <Glyph id={id} />
          </button>
        ))}
        {!filtered.length && <p>{vi ? 'Không tìm thấy biểu tượng.' : 'No icons found.'}</p>}
        {limit < filtered.length && (
          <button onClick={() => setLimit(limit + 60)}>{vi ? 'Xem thêm' : 'Show more'}</button>
        )}
      </div>
      <div className="dialog-actions">
        <button className="secondary" onClick={() => choose()}>
          <Icon name="arrows-clockwise" size={16} />
          {vi ? 'Tự động' : 'Automatic'}
        </button>
      </div>
    </Modal>
  );
}
