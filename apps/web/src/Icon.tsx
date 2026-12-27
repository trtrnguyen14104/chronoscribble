import type { PhosphorIcon } from '@phosphor-icons/core';

declare const __ICON_CATALOG__: Record<string, string>;
export const iconCatalog = __ICON_CATALOG__;
const sheets = import.meta.glob<string>('../.icons/*.svg', {
  eager: true,
  query: '?no-inline',
  import: 'default',
});

const aliases = {
  documents: 'files',
  diagrams: 'flow-arrow',
  add: 'plus',
  notebooks: 'books',
  settings: 'sliders-horizontal',
  models: 'plugs',
  preferences: 'sliders',
  data: 'database',
  upload: 'cloud-arrow-up',
  paste: 'clipboard-text',
  activity: 'pulse',
  'chevron-down': 'caret-down',
  'chevron-right': 'caret-right',
  'circle-alert': 'warning-circle',
  'circle-check': 'check-circle',
  'circle-question-mark': 'question',
  'exit-fullscreen': 'corners-in',
  'external-link': 'arrow-square-out',
  'folder-add': 'folder-plus',
  fullscreen: 'corners-out',
  languages: 'translate',
  layers: 'stack',
  'list-tree': 'tree-structure',
  'loader-circle': 'circle-notch',
  'locate-fixed': 'crosshair',
  menu: 'list',
  'panel-right': 'sidebar-simple',
  search: 'magnifying-glass',
  sparkles: 'sparkle',
  'trash-2': 'trash',
} satisfies Record<string, PhosphorIcon['name']>;

type IconProps = { size?: number; className?: string; x?: number; y?: number };
export function Glyph({ id, size = 24, className, x, y }: { id: string } & IconProps) {
  const sheet = sheets['../.icons/' + id.slice(0, 3) + '.svg'];
  return (
    <svg
      className={className}
      x={x}
      y={y}
      width={size}
      height={size}
      fill="currentColor"
      aria-hidden="true"
      focusable="false"
      data-icon={id}
    >
      <use href={sheet + '#' + id} width="100%" height="100%" />
    </svg>
  );
}
export function Icon({
  name,
  ...props
}: { name: keyof typeof aliases | PhosphorIcon['name'] } & IconProps) {
  return (
    <Glyph
      id={'p-' + (Object.hasOwn(aliases, name) ? aliases[name as keyof typeof aliases] : name)}
      {...props}
    />
  );
}
