import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { useT } from "../../lib/i18n";

interface Props {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
}

export function Modal({ open, onClose, title, description, children, footer }: Props) {
  const t = useT();
  const id = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    if (!open || !dialog) return;
    if (!returnFocus.current && document.activeElement instanceof HTMLElement) {
      returnFocus.current = document.activeElement;
    }
    dialog.showModal();
    dialog.querySelector<HTMLElement>("[data-modal-autofocus]")?.focus();
    return () => {
      dialog.close();
      queueMicrotask(() => {
        if (dialogRef.current?.open) return;
        const target = returnFocus.current;
        returnFocus.current = null;
        if (target?.isConnected) target.focus({ preventScroll: true });
      });
    };
  }, [open]);

  if (!open) return null;

  return (
    <dialog
      ref={dialogRef}
      className="qf-modal"
      aria-labelledby={id}
      aria-describedby={description ? `${id}-description` : undefined}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="qf-modal-panel">
        <header className="qf-modal-header">
          <div className="min-w-0">
            <h2 id={id}>{title}</h2>
            {description && <p id={`${id}-description`}>{description}</p>}
          </div>
          <button type="button" className="qf-drawer-close" onClick={onClose} aria-label={t("drawer.close")}>
            <svg aria-hidden="true" className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </header>
        <div className="qf-modal-body">{children}</div>
        {footer && <footer className="qf-modal-footer">{footer}</footer>}
      </div>
    </dialog>
  );
}
