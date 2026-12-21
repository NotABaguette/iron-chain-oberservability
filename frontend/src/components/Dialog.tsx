// Modal dialog and side drawer: focus moves inside on open, Tab and Shift+Tab stay inside, Escape
// closes, focus returns to the control that opened it, and the page behind is inert meanwhile.
import { useEffect, useId, useRef, type KeyboardEvent, type ReactNode, type RefObject } from 'react';
import { createPortal } from 'react-dom';

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function focusables(el: HTMLElement): HTMLElement[] {
  return [...el.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((x) => x.getClientRects().length > 0);
}

/**
 * Open/close side effects of a modal: initial focus, inert background, focus return, and Escape
 * anywhere on the page (also after the dialog's content was replaced and focus fell to the body).
 */
export function useModal(ref: RefObject<HTMLElement | null>, open: boolean, onClose: () => void) {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    if (!open) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        close.current();
      } else if (e.key === 'Tab' && ref.current && !ref.current.contains(document.activeElement)) {
        e.preventDefault();
        (focusables(ref.current)[0] ?? ref.current).focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, ref]);
  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const el = ref.current;
    const root = document.getElementById('root');
    root?.setAttribute('inert', '');
    const first = el?.querySelector<HTMLElement>('[data-autofocus]') ?? (el ? focusables(el)[0] : null) ?? el;
    first?.focus();
    return () => {
      root?.removeAttribute('inert');
      if (opener && document.contains(opener)) opener.focus();
    };
  }, [open, ref]);
}

/** onKeyDown for the modal box: Escape closes, Tab wraps around. */
export function trapKeys(e: KeyboardEvent<HTMLElement>, onClose: () => void) {
  if (e.key === 'Escape') {
    e.stopPropagation();
    e.preventDefault();
    onClose();
    return;
  }
  if (e.key !== 'Tab') return;
  const box = e.currentTarget;
  const items = focusables(box);
  if (items.length === 0) {
    e.preventDefault();
    box.focus();
    return;
  }
  const first = items[0];
  const last = items[items.length - 1];
  const active = document.activeElement;
  if (e.shiftKey && (active === first || active === box)) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && active === last) {
    e.preventDefault();
    first.focus();
  }
}

export function CloseButton({ onClose, label = 'بستن' }: { onClose: () => void; label?: string }) {
  return (
    <button type="button" className="icon-btn" aria-label={label} title={label} onClick={onClose}>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
        <path d="M3.5 3.5l9 9M12.5 3.5l-9 9" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      </svg>
    </button>
  );
}

export function Dialog({
  open,
  title,
  onClose,
  children,
  footer,
  wide,
}: {
  open: boolean;
  title: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useModal(ref, open, onClose);
  if (!open) return null;
  return createPortal(
    <div
      className="modal-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div ref={ref} className={`modal${wide ? ' wide' : ''}`} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} onKeyDown={(e) => trapKeys(e, onClose)}>
        <div className="modal-head">
          <h2 id={titleId}>{title}</h2>
          <CloseButton onClose={onClose} />
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}

/** Side panel at the inline end (left in RTL); modal, like the dialog. */
export function Drawer({
  open,
  title,
  onClose,
  children,
  head,
  labelledBy,
}: {
  open: boolean;
  title: ReactNode;
  onClose: () => void;
  children: ReactNode;
  /** Extra controls in the header, before the close button (e.g. «بازگشت»). */
  head?: ReactNode;
  labelledBy?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useModal(ref, open, onClose);
  if (!open) return null;
  return createPortal(
    <div
      className="drawer-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside ref={ref} className="drawer" role="dialog" aria-modal="true" aria-labelledby={labelledBy ?? titleId} tabIndex={-1} onKeyDown={(e) => trapKeys(e, onClose)}>
        <div className="drawer-head">
          {head}
          <h2 id={titleId}>{title}</h2>
          <CloseButton onClose={onClose} />
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </div>,
    document.body,
  );
}
