import * as Accordion from '@radix-ui/react-accordion';
import { Icon } from './Icon';
import type { ReactNode } from 'react';

// Adapted from Magic UI's MIT-licensed File Tree registry component.
export type TreeViewElement = {
  id: string;
  name: string;
  href?: string;
  actionLabel?: string;
  initiallyOpen?: boolean;
  folder?: boolean;
  icon?: ReactNode;
  children?: TreeViewElement[];
  preview?: ReactNode;
  badge?: ReactNode;
};

function File({ entry }: { entry: TreeViewElement }) {
  return (
    <a className="file-tree-row file-tree-file" href={entry.href}>
      {entry.icon ?? <Icon name={entry.folder ? 'folder' : 'documents'} size={16} />}
      <span className="file-tree-label">{entry.name}</span>
      {entry.badge}
    </a>
  );
}

function Folder({ entry }: { entry: TreeViewElement }) {
  return (
    <Accordion.Item value={entry.id} className="file-tree-item">
      <div className="file-tree-heading">
        <Accordion.Header asChild>
          <div>
            <Accordion.Trigger className="file-tree-row file-tree-trigger">
              <Icon name="chevron-right" className="file-tree-caret" size={14} />
              {entry.icon ??
                (entry.folder ? (
                  <>
                    <Icon name="folder" className="file-tree-closed" size={17} />
                    <Icon name="folder-open" className="file-tree-open" size={17} />
                  </>
                ) : (
                  <Icon name="documents" size={16} />
                ))}
              <span className="file-tree-label">{entry.name}</span>
              {entry.badge}
            </Accordion.Trigger>
          </div>
        </Accordion.Header>
        {entry.href && (
          <a
            className="file-tree-open-link"
            href={entry.href}
            aria-label={entry.actionLabel}
            title={entry.actionLabel}
          >
            <Icon name="arrow-up-right" size={15} />
          </a>
        )}
      </div>
      <Accordion.Content className="file-tree-content" role="group">
        <div className="file-tree-children">
          {entry.preview}
          {!!entry.children?.length && <TreeItems elements={entry.children} />}
        </div>
      </Accordion.Content>
    </Accordion.Item>
  );
}

function TreeItems({ elements }: { elements: TreeViewElement[] }) {
  return (
    <Accordion.Root
      type="multiple"
      className="file-tree-items"
      defaultValue={elements.filter((entry) => entry.initiallyOpen).map((entry) => entry.id)}
    >
      {elements.map((entry) =>
        entry.children?.length || entry.preview ? (
          <Folder key={entry.id} entry={entry} />
        ) : (
          <File key={entry.id} entry={entry} />
        ),
      )}
    </Accordion.Root>
  );
}

export function Tree({ elements, label }: { elements: TreeViewElement[]; label: string }) {
  return (
    <nav className="file-tree" aria-label={label}>
      <TreeItems elements={elements} />
    </nav>
  );
}
