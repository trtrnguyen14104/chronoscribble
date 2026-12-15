import { lazy, type ComponentType } from 'react';

const entrySelector = 'script[type="module"][src]';
const reloadKey = 'chronoscribble.reloadedEntry';
let reloading = false;

async function reloadUpdatedBuild() {
  if (reloading) return true;
  const current = document.querySelector(entrySelector)?.getAttribute('src');
  if (!current) return false;

  const response = await fetch(location.pathname, { cache: 'no-store' });
  if (!response.ok) return false;
  const html = new DOMParser().parseFromString(await response.text(), 'text/html');
  const latest = html.querySelector(entrySelector)?.getAttribute('src');
  if (!latest || latest === current) return false;
  if (reloading) return true;

  const transition = JSON.stringify([current, latest]);
  if (sessionStorage.getItem(reloadKey) === transition) return false;
  sessionStorage.setItem(reloadKey, transition);
  reloading = true;
  location.reload();
  return true;
}

function ViewLoadError() {
  const vi = document.documentElement.lang === 'vi';
  return (
    <div className="notice error" role="alert">
      <span>{vi ? 'Không tải được trang này.' : 'This page could not be loaded.'}</span>
      <button type="button" onClick={() => location.reload()}>
        {vi ? 'Tải lại trang' : 'Reload page'}
      </button>
    </div>
  );
}

export function lazyView<Props extends object>(
  load: () => Promise<{ default: ComponentType<Props> }>,
) {
  return lazy(async () => {
    try {
      return await load();
    } catch (error) {
      if (await reloadUpdatedBuild().catch(() => false)) {
        // Keep the existing Suspense fallback mounted until navigation.
        return new Promise<{ default: ComponentType<Props> }>(() => {});
      }
      console.error(error);
      return { default: ViewLoadError };
    }
  });
}
