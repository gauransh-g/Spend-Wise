import { createContext, useCallback, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { message } from './format';

// ── Toasts ──
const ToastContext = createContext<(text: string, kind?: 'ok' | 'error') => void>(() => {});
// eslint-disable-next-line react/only-export-components
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ text: string; kind: string; id: number } | null>(null);
  const show = useCallback((text: string, kind = 'ok') => setToast({ text, kind, id: Date.now() }), []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), toast.kind === 'error' ? 6000 : 3000);
    return () => clearTimeout(t);
  }, [toast]);
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div role="status" aria-live="polite">{toast && <div key={toast.id} className={`toast ${toast.kind}`}>{toast.text}</div>}</div>
    </ToastContext.Provider>
  );
}

// ── Loading data ──
/** Runs `load` when `key` changes and whenever data changes anywhere in the app. Only the latest response counts. */
// eslint-disable-next-line react/only-export-components
export function useLoad<T>(load: () => Promise<T>, key = '') {
  const [state, setState] = useState<{ data?: T; error?: string; key?: string }>({});
  const latest = useRef(load);
  const run = useRef(0);
  useEffect(() => { latest.current = load; });
  const reload = useCallback(() => {
    const id = ++run.current;
    latest.current().then(
      data => { if (id === run.current) setState({ data, key }); },
      e => { if (id === run.current) setState(s => ({ ...s, error: message(e), key })); },
    );
  }, [key]);
  useEffect(() => {
    reload();
    window.addEventListener('sw:data-changed', reload);
    return () => { run.current++; window.removeEventListener('sw:data-changed', reload); };
  }, [reload]);
  return { ...state, loading: state.key !== key, reload };
}

export function Loading({ error, retry }: { error?: string; retry?: () => void }) {
  if (error) {
    return (
      <div className="card empty-state" role="alert">
        <div className="empty-state-title">{error}</div>
        {retry && <button className="btn btn-secondary" style={{ marginTop: 12 }} onClick={retry}>Try again</button>}
      </div>
    );
  }
  return <div className="empty-state" aria-busy="true"><span className="spinner" style={{ width: 26, height: 26 }} /><span className="sr-only">Loading</span></div>;
}

export function Empty({ icon, title, children }: { icon: string; title: string; children?: ReactNode }) {
  return (
    <div className="empty-state">
      <div className="empty-state-icon" aria-hidden>{icon}</div>
      <div className="empty-state-title">{title}</div>
      <div className="empty-state-sub">{children}</div>
    </div>
  );
}

// ── Layout ──
export function PageHeader({ title, subtitle, children }: { title: string; subtitle: string; children?: ReactNode }) {
  return (
    <div className="page-header row between wrap">
      <div><h1 className="page-greeting">{title}</h1><p className="page-subtitle">{subtitle}</p></div>
      {children && <div className="row">{children}</div>}
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="form-group"><span className="form-label">{label}</span>{children}{hint && <span className="hint">{hint}</span>}</label>;
}

export function Stat({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: 'good' | 'bad' }) {
  return (
    <div className="stat-card">
      <div className="stat-card-label">{label}</div>
      <div className={`stat-card-value ${tone ?? ''}`}>{value}</div>
      {note && <div className="hint">{note}</div>}
    </div>
  );
}

// ── Dialogs ──
export function Modal({ title, onClose, wide, children }: { title: string; onClose: () => void; wide?: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    if (!dialog.open) dialog.showModal(); // native dialog: traps focus and closes on Escape
  }, []);
  return (
    <dialog ref={ref} className={`modal ${wide ? 'wide' : ''}`} aria-label={title}
      onCancel={e => { if (e.target === ref.current) { e.preventDefault(); onClose(); } }}
      onMouseDown={e => { if (e.target === ref.current) onClose(); }}>
      <div className="modal-body"><div className="modal-title">{title}</div>{children}</div>
    </dialog>
  );
}

/** A form that shows a busy state while `onSubmit` runs, and its error if it fails. */
export function ActionForm({ submit, onSubmit, onCancel, danger, disabled, children }: {
  submit: string; onSubmit: () => Promise<unknown>; onCancel?: () => void; danger?: boolean; disabled?: boolean; children?: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const handle = async (e: FormEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (busy) return;
    setBusy(true);
    setError('');
    try { await onSubmit(); } catch (err) { setError(message(err)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={handle}>
      {children}
      {error && <div className="notice bad" role="alert">{error}</div>}
      <div className="modal-actions">
        {onCancel && <button type="button" className="btn btn-secondary" onClick={onCancel}>Cancel</button>}
        <button className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`} disabled={busy || disabled}>
          {busy && <span className="spinner small" />}{submit}
        </button>
      </div>
    </form>
  );
}

export function Confirm({ title, text, submit, onConfirm, onClose }: {
  title: string; text: string; submit: string; onConfirm: () => Promise<unknown>; onClose: () => void;
}) {
  return (
    <Modal title={title} onClose={onClose}>
      <ActionForm submit={submit} danger onCancel={onClose} onSubmit={async () => { await onConfirm(); onClose(); }}><p className="muted">{text}</p></ActionForm>
    </Modal>
  );
}
