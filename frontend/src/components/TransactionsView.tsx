import { useDeferredValue, useRef, useState } from 'react';
import { Download, Pencil, Plus, Search, Trash2, Upload } from 'lucide-react';
import { api, type Transaction } from '../lib/api';
import { CATEGORY_ICON, longDate, message, money } from '../lib/format';
import { Confirm, Empty, Loading, Modal, PageHeader, Stat, useLoad, useToast } from '../lib/ui';
import TransactionForm from './TransactionForm';

const PAGE = 50;

export default function TransactionsView({ onAdd }: { onAdd: () => void }) {
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const [filters, setFilters] = useState({ search: '', transaction_type: '', category_id: '', start_date: '', end_date: '' });
  const [page, setPage] = useState(0);
  const [editing, setEditing] = useState<Transaction | null>(null);
  const [removing, setRemoving] = useState<Transaction | null>(null);
  const [importing, setImporting] = useState(false);
  const [report, setReport] = useState<Awaited<ReturnType<typeof api.importCsv>> | null>(null);
  const query = useDeferredValue(JSON.stringify({ ...filters, limit: PAGE, offset: page * PAGE }));
  const { data, error, reload } = useLoad(() => api.transactions(JSON.parse(query)), query);
  const { data: categories = [] } = useLoad(api.categories);
  const filter = (patch: Partial<typeof filters>) => { setFilters(f => ({ ...f, ...patch })); setPage(0); };
  const filtered = Object.values(filters).some(Boolean);

  const importFile = async (f?: File) => {
    if (!f) return;
    setImporting(true);
    try { setReport(await api.importCsv(f)); } catch (e) { toast(message(e), 'error'); } finally { setImporting(false); }
  };

  return (
    <>
      <PageHeader title="Transactions" subtitle="Everything in and out">
        <input ref={file} type="file" accept=".csv,text/csv" hidden onChange={e => { importFile(e.target.files?.[0]); e.target.value = ''; }} />
        <button className="btn btn-secondary" disabled={importing} onClick={() => file.current?.click()} title="Import a bank statement CSV">{importing ? <span className="spinner small" /> : <Upload size={14} />} Import</button>
        <button className="btn btn-secondary" onClick={() => api.exportCsv().catch(e => toast(message(e), 'error'))}><Download size={14} /> Export</button>
        <button className="btn btn-primary" onClick={onAdd}><Plus size={15} /> Add</button>
      </PageHeader>

      <div className="page-actions-bar">
        <div className="search-input-wrap"><Search size={14} /><input aria-label="Search transactions" placeholder="Search merchant or note" value={filters.search} onChange={e => filter({ search: e.target.value })} /></div>
        <select className="filter-select" aria-label="Type" value={filters.transaction_type} onChange={e => filter({ transaction_type: e.target.value })}>
          <option value="">All types</option><option value="expense">Expenses</option><option value="income">Income</option>
        </select>
        <select className="filter-select" aria-label="Category" value={filters.category_id} onChange={e => filter({ category_id: e.target.value })}>
          <option value="">All categories</option>{categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <input className="filter-select" type="date" aria-label="From date" value={filters.start_date} onChange={e => filter({ start_date: e.target.value })} />
        <input className="filter-select" type="date" aria-label="To date" value={filters.end_date} onChange={e => filter({ end_date: e.target.value })} />
        {filtered && <button className="btn btn-secondary" onClick={() => filter({ search: '', transaction_type: '', category_id: '', start_date: '', end_date: '' })}>Clear</button>}
      </div>

      {!data ? <Loading error={error} retry={reload} /> : (
        <>
          <div className="stats-grid three">
            <Stat label={filtered ? 'Matching income' : 'All income'} value={money(data.income)} /><Stat label={filtered ? 'Matching expenses' : 'All expenses'} value={money(data.expenses)} />
            <Stat label="Transactions" value={data.total} />
          </div>
          <div className="table-card">
            {data.items.length ? (
              <div className="table-wrap"><table>
                <thead><tr><th>Transaction</th><th>Category</th><th>Date</th><th className="num">Amount</th><th><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>{data.items.map(t => (
                  <tr key={t.id}>
                    <td><strong>{t.merchant}</strong>{t.description && <div className="hint">{t.description}</div>}</td>
                    <td><span className="badge neutral"><span aria-hidden>{CATEGORY_ICON[t.category_name] ?? '📦'}</span> {t.category_name}</span></td>
                    <td className="muted nowrap">{longDate(t.transaction_date)}</td>
                    <td className={`num nowrap ${t.transaction_type === 'income' ? 'good' : ''}`}><strong>{t.transaction_type === 'income' ? '+' : '−'}{money(t.amount)}</strong></td>
                    <td className="nowrap num">
                      <button className="icon-btn" aria-label={`Edit ${t.merchant}`} onClick={() => setEditing(t)}><Pencil size={14} /></button>
                      <button className="icon-btn" aria-label={`Delete ${t.merchant}`} onClick={() => setRemoving(t)}><Trash2 size={14} /></button>
                    </td>
                  </tr>
                ))}</tbody>
              </table></div>
            ) : <Empty icon={filtered ? '🔍' : '💳'} title={filtered ? 'Nothing matches these filters' : 'No transactions yet'}>{!filtered && 'Add one, scan a receipt, or import a bank statement.'}</Empty>}
          </div>
          {data.total > PAGE && (
            <div className="row between pager">
              <button className="btn btn-secondary" disabled={!page} onClick={() => setPage(p => p - 1)}>Previous</button>
              <span className="muted">{page * PAGE + 1}–{Math.min((page + 1) * PAGE, data.total)} of {data.total}</span>
              <button className="btn btn-secondary" disabled={(page + 1) * PAGE >= data.total} onClick={() => setPage(p => p + 1)}>Next</button>
            </div>
          )}
        </>
      )}
      {editing && <TransactionForm edit={editing} onClose={() => setEditing(null)} />}
      {removing && <Confirm title="Delete this transaction?" text={`${removing.merchant}, ${money(removing.amount)}. Your balance will be adjusted.`} submit="Delete"
        onConfirm={async () => {
          await api.deleteTransaction(removing.id);
          if (data?.items.length === 1 && page) setPage(p => p - 1);
          toast('Transaction deleted');
        }} onClose={() => setRemoving(null)} />}
      {report && (
        <Modal title="Import finished" onClose={() => setReport(null)}>
          <p>{report.imported} added{report.skipped ? `, ${report.skipped} already there` : ''}.</p>
          {!!report.errors.length && <div className="notice warn">{report.errors.map(e => <div key={e}>{e}</div>)}</div>}
          <div className="modal-actions"><button className="btn btn-primary" onClick={() => setReport(null)}>Done</button></div>
        </Modal>
      )}
    </>
  );
}
