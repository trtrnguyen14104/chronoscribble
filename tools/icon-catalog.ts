import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { icons } from '@phosphor-icons/core';
import * as brands from 'simple-icons';

// Keep the SVG paths outside the JS bundle. Browsers fetch only the sheets in use.
export function prepareIcons() {
  const directory = 'apps/web/.icons';
  mkdirSync(directory, { recursive: true });
  const catalog: Record<string, string> = {};
  const sheets = new Map<string, string[]>();
  function add(key: string, title: string, size: number, paths: string) {
    const sheet = key.slice(0, 3);
    if (!sheets.has(sheet)) sheets.set(sheet, []);
    sheets.get(sheet)!.push(`<symbol id="${key}" viewBox="0 0 ${size} ${size}">${paths}</symbol>`);
    catalog[key] = title;
  }
  for (const { name } of icons) {
    const svg = readFileSync(
      `node_modules/@phosphor-icons/core/assets/regular/${name}.svg`,
      'utf8',
    );
    add(
      'p-' + name,
      name.replaceAll('-', ' '),
      256,
      svg.slice(svg.indexOf('>') + 1, svg.lastIndexOf('</svg>')),
    );
  }
  for (const { slug, title, path } of Object.values(brands)) {
    add('s-' + slug, title, 24, `<path d="${path}"/>`);
  }
  for (const [sheet, symbols] of sheets) {
    writeFileSync(
      `${directory}/${sheet}.svg`,
      `<svg xmlns="http://www.w3.org/2000/svg">${symbols.join('')}</svg>`,
    );
  }
  return catalog;
}
