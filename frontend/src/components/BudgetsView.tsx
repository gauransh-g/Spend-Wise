import { useState } from 'react';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { api, type Budget } from '../lib/api';
import { money } from '../lib/format';
import { ActionForm, Confirm, Empty, Field, Loading, Modal, PageHeader, Stat, useLoad, useToast } from '../lib/ui';
import { CategorySelect } from './TransactionForm';

export function BudgetBar({ budget: b }: { budget: Budget }) {
  const over = b.spent > b.amount_limit;
  const heading = !over && b.projected > b.amount_limit && new Date().getDate() >= 7;
  return (
    <div className="budget-bar">
      <div className="row between"><strong>{b.category_name}</strong><span>{money(b.spent)} <span className="muted">of {money(b.amount_limit)}</span></span></div>
      <div className="track" role="progressbar" aria-label={`${b.category_name} budget used`} aria-valuenow={Math.min(b.percentage, 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className={over ? 'bad' : heading ? 'warn' : ''} style={{ width: `${Math.min(b.percentage, 100)}%` }} />
      </div>
      <div className={`hint ${over ? 'bad' : ''}`}>
        {over ? `⚠ Over by ${money(b.spent - b.amount_limit)}` : heading ? `⚠ On pace for ${money(b.projected)}` : `${money(b.amount_limit - b.spent)} left`}
      </div>
    </div>
  );
}

export default function BudgetsView() {
  const toast = useToast();
  const { data: budgets, error, reload } = useLoad(api.budgets);
  const { data: categories = [] } = useLoad(api.categories);
  const [form, setForm] = useState<{ category_id: string; name?: string; limit: string } | null>(null);
  const [removing, setRemoving] = useState<Budget | null>(null);
  if (!budgets) return <Loading error={error} retry={reload} />;
  const available = categories.filter(c => c.name !== 'Income' && !budgets.some(b => b.category_id === c.id));
  const limit = budgets.reduce((a, b) => a + b.amount_limit, 0);
  const spent = budgets.reduce((a, b) => a + b.spent, 0);

  return (
    <>
      <PageHeader title="Budgets" subtitle="Monthly limits per category">
        <button className="btn btn-primary" disabled={!available.length} onClick={() => setForm({ category_id: available[0].id, limit: '' })}><Plus size={15} /> Add budget</button>
      </PageHeader>
      {budgets.length ? (
        <>
          <div className="stats-grid three">
            <Stat label="Total limit" value={money(limit)} /><Stat label="Spent" value={money(spent)} />
            <Stat label={spent > limit ? 'Over by' : 'Left'} value={money(Math.abs(limit - spent))} tone={spent > limit ? 'bad' : undefined} />
          </div>
          <div className="stack">
            {budgets.map(b => (
              <div key={b.id} className="card row">
                <div className="grow"><BudgetBar budget={b} /></div>
                <button className="icon-btn" aria-label={`Edit ${b.category_name} budget`} onClick={() => setForm({ category_id: b.category_id, name: b.category_name, limit: String(b.amount_limit) })}><Pencil size={15} /></button>
                <button className="icon-btn" aria-label={`Remove ${b.category_name} budget`} onClick={() => setRemoving(b)}><Trash2 size={15} /></button>
              </div>
            ))}
          </div>
        </>
      ) : <div className="card"><Empty icon="🎯" title="No budgets yet">Pick a category and a monthly limit to start tracking it.</Empty></div>}

      {form && (
        <Modal title={form.name ? `Edit ${form.name} budget` : 'Add budget'} onClose={() => setForm(null)}>
          <ActionForm submit="Save" onCancel={() => setForm(null)} onSubmit={async () => {
            await api.setBudget(form.category_id, Number(form.limit));
            toast('Budget saved');
            setForm(null);
          }}>
            {!form.name && <Field label="Category"><CategorySelect categories={available} value={form.category_id} onChange={category_id => setForm({ ...form, category_id })} /></Field>}
            <Field label="Monthly limit"><input className="form-input" type="number" required autoFocus min="1" step="0.01" value={form.limit} onChange={e => setForm({ ...form, limit: e.target.value })} /></Field>
          </ActionForm>
        </Modal>
      )}
      {removing && <Confirm title={`Remove the ${removing.category_name} budget?`} text="Your transactions aren't affected." submit="Remove"
        onConfirm={() => api.deleteBudget(removing.id)} onClose={() => setRemoving(null)} />}
    </>
  );
}
