import { useEffect, useRef, useState } from 'react';
import { ScanLine, Trash2, Upload } from 'lucide-react';
import { api, type Receipt } from '../lib/api';
import { message, money, shortDate, todayISO } from '../lib/format';
import { ActionForm, Empty, Field, Loading, PageHeader, useLoad, useToast } from '../lib/ui';
import { CategorySelect } from './TransactionForm';

const SAMPLE = `FreshMart Supermarket
Invoice No : FM/24-25/0815/1267
Invoice Date : 15-08-2026 11:34 AM
1 Aashirvaad Atta 5kg 11010010 1 275.00 275.00
2 Amul Taaza Milk 1L 0401 2 64.00 128.00
3 India Gate Basmati Rice 1kg 10063020 1 140.00 140.00
4 Fortune Sunflower Oil 1L 15121100 1 149.00 149.00
5 Nescafe Classic 50g 21011100 1 115.00 115.00
CGST (2.5%) ₹20.18
SGST (2.5%) ₹20.18
Amount Payable ₹847.36`;

export default function ReceiptScannerView() {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState('');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [dragging, setDragging] = useState(false);
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const { data: history, error: historyError, reload } = useLoad(api.receipts);

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  const choose = (f?: File) => {
    if (!f) return;
    setError('');
    if (!f.type.startsWith('image/') && f.type !== 'application/pdf') return setError('Choose a photo or a PDF.');
    if (f.size > 8 * 1024 * 1024) return setError('Files can be up to 8 MB.');
    setFile(f);
    setText('');
    setPreview(f.type.startsWith('image/') ? URL.createObjectURL(f) : '');
  };
  const scan = async () => {
    setBusy(true);
    setError('');
    setReceipt(null);
    try { setReceipt(await api.scanReceipt(text.trim() ? { text } : { file: file! })); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  };
  const reset = () => { setReceipt(null); setFile(null); setPreview(''); setText(''); };

  return (
    <>
      <PageHeader title="Receipt scanner" subtitle="Scan, check the details, then save it as an expense" />
      <div className="scanner-layout">
        <div className="stack">
          <button type="button" className={`upload-zone ${dragging || file ? 'active' : ''}`} onClick={() => input.current?.click()}
            onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)}
            onDrop={e => { e.preventDefault(); setDragging(false); choose(e.dataTransfer.files[0]); }}>
            {preview ? <img src={preview} alt="Selected receipt" /> : <Upload size={28} aria-hidden />}
            <strong>{file ? file.name : 'Choose a receipt or drop it here'}</strong><span className="hint">JPG, PNG, WebP or PDF, up to 8 MB</span>
          </button>
          <input ref={input} type="file" accept="image/*,application/pdf" hidden onChange={e => { choose(e.target.files?.[0]); e.target.value = ''; }} />
          <div className="card">
            <div className="card-header"><h2 className="card-title">Or paste the text</h2><button className="card-action" onClick={() => { setText(SAMPLE); setFile(null); setPreview(''); }}>Use a sample</button></div>
            <textarea className="form-input mono" aria-label="Receipt text" rows={6} maxLength={20000} value={text} onChange={e => { setText(e.target.value); setFile(null); setPreview(''); }} />
          </div>
          {error && <div className="notice bad" role="alert">{error}</div>}
          <button className="btn btn-primary" disabled={busy || (!file && !text.trim())} onClick={scan}>{busy ? <><span className="spinner small" /> Reading…</> : <><ScanLine size={15} /> Scan receipt</>}</button>
        </div>

        <div className="stack">
          {receipt ? <Review key={receipt.id} receipt={receipt} onDone={() => { toast('Saved to your transactions'); reset(); }} /> : (
            <section className="card">
              <div className="card-header"><h2 className="card-title">Recent scans</h2></div>
              {!history ? <Loading error={historyError} retry={reload} /> : history.length ? history.map(r => (
                <div key={r.id} className="list-row">
                  <div className="grow"><strong>{r.parsed.merchant}</strong><div className="hint">{shortDate(r.created_at)} · {r.parsed.items.length} items</div></div><strong>{money(r.parsed.total)}</strong>
                  {r.status === 'saved' ? <span className="badge ok">Saved</span> : <button className="btn btn-secondary small" onClick={() => setReceipt(r)}>Review</button>}
                  <button className="icon-btn" aria-label={`Delete scan from ${r.parsed.merchant}`} onClick={() => api.deleteReceipt(r.id).catch(e => toast(message(e), 'error'))}><Trash2 size={14} /></button>
                </div>
              )) : <Empty icon="🧾" title="No scans yet">Scanned receipts wait here until you save them.</Empty>}
            </section>
          )}
        </div>
      </div>
    </>
  );
}

function Review({ receipt, onDone }: { receipt: Receipt; onDone: () => void }) {
  const p = receipt.parsed;
  const { data: categories } = useLoad(api.categories);
  const [form, setForm] = useState({ merchant: p.merchant, amount: p.total ? String(p.total) : '', date: p.date, category: p.category });
  const set = (patch: Partial<typeof form>) => setForm(f => ({ ...f, ...patch }));
  const category = categories?.find(c => c.name === form.category)?.id ?? '';
  return (
    <section className="card">
      <div className="card-header"><h2 className="card-title">Check the details</h2></div>
      {!!p.warnings.length && <div className="notice warn">{p.warnings.map(w => <div key={w}>{w}</div>)}</div>}
      <ActionForm submit="Save expense" disabled={!categories} onSubmit={async () => {
        await api.confirmReceipt(receipt.id, { merchant: form.merchant, amount: Number(form.amount), transaction_type: 'expense', category_id: category || undefined, transaction_date: form.date });
        onDone();
      }}>
        <div className="form-row">
          <Field label="Merchant"><input className="form-input" required maxLength={200} value={form.merchant} onChange={e => set({ merchant: e.target.value })} /></Field>
          <Field label="Total" hint={p.tax ? `Includes ${money(p.tax)} tax` : undefined}><input className="form-input" required type="number" min="0.01" step="0.01" value={form.amount} onChange={e => set({ amount: e.target.value })} /></Field>
        </div>
        <div className="form-row">
          <Field label="Date"><input className="form-input" required type="date" max={todayISO()} value={form.date} onChange={e => set({ date: e.target.value })} /></Field>
          <Field label="Category"><CategorySelect categories={categories ?? []} value={category} onChange={id => set({ category: categories?.find(c => c.id === id)?.name ?? 'Other' })} /></Field>
        </div>
        {!!p.items.length && (
          <div className="table-wrap"><table>
            <thead><tr><th>Item</th><th className="num">Qty</th><th className="num">Price</th></tr></thead>
            <tbody>{p.items.map((i, n) => <tr key={n}><td>{i.name}</td><td className="num">{i.quantity}</td><td className="num">{money(i.total_price)}</td></tr>)}</tbody>
          </table></div>
        )}
        <details><summary className="hint">Text that was read</summary><pre className="raw">{receipt.raw_text}</pre></details>
      </ActionForm>
    </section>
  );
}
