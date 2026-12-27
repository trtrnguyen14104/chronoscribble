import { useEffect, useRef, useState } from 'react';
import { all } from './api';
import { translate } from './i18n';
import { Icon } from './Icon';
import { NodeIcon } from './NodeIcon';
import { Modal } from './Modal';

type Hit = {
  id: string;
  entityType: 'source' | 'topic' | 'concept';
  title: string;
  snippet: string;
};
export function useSearch(npath: string, query: string, delay = 0) {
  const [result, setResult] = useState<{ url: string; hits: Hit[]; error?: string }>();
  const url = query ? npath + '/search?q=' + encodeURIComponent(query) : '';
  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      all<Hit>(url, controller.signal)
        .then((hits) => {
          if (!controller.signal.aborted) setResult({ url, hits });
        })
        .catch((error) => {
          if (!controller.signal.aborted) setResult({ url, hits: [], error: error.message });
        });
    }, delay);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [url, delay]);
  return result?.url === url
    ? { ...result, loading: false }
    : { loading: !!url, hits: [], error: undefined };
}
export const hitHref = (root: string, hit: Hit) =>
  '#' + root + '/' + { source: 's', topic: 't', concept: 'c' }[hit.entityType] + '/' + hit.id;
export function QuickSearch({
  root,
  npath,
  lang,
  initial,
  close,
}: {
  root: string;
  npath: string;
  lang: 'vi' | 'en';
  initial: string;
  close: () => void;
}) {
  const t = translate(lang),
    vi = lang === 'vi';
  const [query, setQuery] = useState(initial);
  const [filter, setFilter] = useState('');
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const term = query.trim();
  const { hits, loading, error } = useSearch(npath, term, 180);
  const labels: Record<string, string> = {
    '': vi ? 'Tất cả' : 'All',
    concept: t('concepts'),
    source: t('documents'),
    topic: t('topics'),
  };
  const results = hits.filter((h) => !filter || h.entityType === filter).slice(0, 5);
  return (
    <Modal wide title={t('search')} initialFocus={input} onClose={close}>
      <div className="quick-search">
        <label>
          <Icon name="search" />
          <input
            ref={input}
            type="search"
            aria-label={t('search')}
            value={query}
            placeholder={t('search')}
            maxLength={256}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
            }}
            onKeyDown={(event) => {
              if (!results.length) return;
              if (event.key === 'Enter') {
                event.preventDefault();
                location.hash = hitHref(root, results[active]);
                close();
              }
              if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
                event.preventDefault();
                setActive(
                  (active + results.length + (event.key === 'ArrowUp' ? -1 : 1)) % results.length,
                );
              }
            }}
          />
        </label>
        <div className="segmented">
          {Object.entries(labels).map(([key, label]) => (
            <button
              key={key}
              aria-pressed={key === filter}
              className={key === filter ? 'selected' : ''}
              onClick={() => {
                setFilter(key);
                setActive(0);
                input.current?.focus();
              }}
            >
              {label} {hits.filter((h) => !key || h.entityType === key).length}
            </button>
          ))}
        </div>
        <div className="quick-results">
          {results.map((hit, i) => (
            <a
              key={hit.id}
              href={hitHref(root, hit)}
              onClick={close}
              onPointerMove={() => setActive(i)}
              aria-current={i === active}
              data-kind={hit.entityType}
            >
              <span className="disc">
                <NodeIcon item={{ id: hit.id, kind: hit.entityType, label: hit.title }} size={19} />
              </span>
              <span>
                <strong>{hit.title}</strong>
                <small>
                  {labels[hit.entityType]}
                  {hit.snippet ? ' · ' + hit.snippet : ''}
                </small>
              </span>
              <Icon name={i === active ? 'arrow-elbow-down-left' : 'arrow-up-right'} size={17} />
            </a>
          ))}
          {!results.length && (
            <p role="status">
              {loading
                ? t('loading')
                : error ||
                  (!term
                    ? vi
                      ? 'Nhập tên hoặc một đoạn văn để tìm trong sổ tay.'
                      : 'Enter a name or passage to search this notebook.'
                    : t('noResults'))}
            </p>
          )}
        </div>
        <footer>
          <small>
            ↑ ↓ {vi ? 'Di chuyển · Enter Mở · Esc Đóng' : 'Navigate · Enter Open · Esc Close'}
          </small>
          {!!hits.length && (
            <a href={'#' + root + '/search/' + encodeURIComponent(term)} onClick={close}>
              {vi ? 'Xem tất cả kết quả' : 'Show all results'} ({hits.length})
            </a>
          )}
        </footer>
      </div>
    </Modal>
  );
}
