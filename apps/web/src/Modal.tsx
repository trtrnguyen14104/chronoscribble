import { useId, useRef, useEffect, type ReactNode, type RefObject } from 'react';
import { Icon } from './Icon';
export function Modal({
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
