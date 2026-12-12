import icons from './assets/icons.svg?no-inline';

type IconName =
  | 'graph'
  | 'documents'
  | 'diagrams'
  | 'add'
  | 'notebooks'
  | 'settings'
  | 'models'
  | 'preferences'
  | 'data'
  | 'upload'
  | 'paste'
  | 'activity'
  | 'arrow-left'
  | 'arrow-right'
  | 'arrow-up'
  | 'arrow-up-right'
  | 'book-open'
  | 'check'
  | 'chevron-down'
  | 'chevron-right'
  | 'circle-alert'
  | 'circle-check'
  | 'circle-question-mark'
  | 'code'
  | 'download'
  | 'exit-fullscreen'
  | 'external-link'
  | 'folder'
  | 'folder-open'
  | 'folder-add'
  | 'fullscreen'
  | 'globe'
  | 'languages'
  | 'layers'
  | 'lightbulb'
  | 'list-tree'
  | 'loader-circle'
  | 'locate-fixed'
  | 'menu'
  | 'minus'
  | 'moon'
  | 'panel-right'
  | 'pencil'
  | 'plug'
  | 'search'
  | 'shield-check'
  | 'sparkles'
  | 'sun'
  | 'trash-2'
  | 'x';

export function Icon({
  name,
  size = 24,
  className,
  x,
  y,
}: {
  name: IconName;
  size?: number;
  className?: string;
  x?: number;
  y?: number;
}) {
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
    >
      <use href={`${icons}#${name}`} width="100%" height="100%" />
    </svg>
  );
}
