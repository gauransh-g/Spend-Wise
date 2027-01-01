import { useState } from 'react';
import { api, type Category, type Transaction, type TxType } from '../lib/api';
import { todayISO } from '../lib/format';
import { ActionForm, Field, Modal, useLoad, useToast } from '../lib/ui';

export function CategorySelect({ value, onChange, categories, auto }: {
  value: string; onChange: (id: string) => void; categories: Category[]; auto?: boolean;
}) {
  return (
    <select className="form-select" value={value} onChange={e => onChange(e.target.value)}>
      {auto && <option value="">Detect automatically</option>}
      {categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
    </select>
  );
}

export default function TransactionForm({ edit, onClose }: { edit?: Transaction; onClose: () => void }) {
  const toast = useToast();
  const { data: categories = [] } = useLoad(api.categories);
  const [form, setForm] = useState({
    merchant: edit?.merchant ?? '', amount: edit ? String(edit.amount) : '', transaction_type: edit?.transaction_type ?? 'expense' as TxType,
    category_id: edit?.category_id ?? '', description: edit?.description ?? '', transaction_date: edit?.transaction_date ?? todayISO(),
  });
  const set = (patch: Partial<typeof form>) => setForm(f => ({ ...f, ...patch }));

  const save = async () => {
    const tx = await api.saveTransaction({
      ...form, amount: Number(form.amount), category_id: form.category_id || undefined, description: form.description || undefined,
    }, edit?.id);
    toast(edit ? 'Transaction updated' : `Saved under ${tx.category_name}`);
    onClose();
  };

  return (
    <Modal title={edit ? 'Edit transaction' : 'Add transaction'} onClose={onClose}>
      <ActionForm submit="Save" onSubmit={save} onCancel={onClose}>
        <div className="card-tabs block">
          {(['expense', 'income'] as const).map(t => (
            <button key={t} type="button" aria-pressed={form.transaction_type === t} className={`card-tab ${form.transaction_type === t ? 'active' : ''}`}
              onClick={() => set({ transaction_type: t, category_id: '' })}>{t === 'expense' ? 'Expense' : 'Income'}</button>
          ))}
        </div>
        <div className="form-row">
          <Field label={form.transaction_type === 'income' ? 'From' : 'Merchant'}>
            <input className="form-input" required maxLength={200} autoFocus placeholder="e.g. Swiggy" value={form.merchant} onChange={e => set({ merchant: e.target.value })} />
          </Field>
          <Field label="Amount">
            <input className="form-input" required type="number" inputMode="decimal" min="0.01" step="0.01" value={form.amount} onChange={e => set({ amount: e.target.value })} />
          </Field>
        </div>
        <div className="form-row">
          <Field label="Category"><CategorySelect auto categories={categories} value={form.category_id} onChange={category_id => set({ category_id })} /></Field>
          <Field label="Date">
            <input className="form-input" required type="date" max={todayISO()} value={form.transaction_date} onChange={e => set({ transaction_date: e.target.value })} />
          </Field>
        </div>
        <Field label="Note (optional)"><input className="form-input" maxLength={1000} value={form.description} onChange={e => set({ description: e.target.value })} /></Field>
      </ActionForm>
    </Modal>
  );
}
