import { useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { api, type User } from '../lib/api';
import { CATEGORY_ICON, money, shortDate } from '../lib/format';
import { Empty, Loading, PageHeader, Stat, useLoad } from '../lib/ui';
import { CategoryBars, ForecastChart, TrendChart } from './Charts';
import { BudgetBar } from './BudgetsView';

export default function DashboardView({ user }: { user: User }) {
  const [monthsAgo, setMonthsAgo] = useState(0);
  const [hidden, setHidden] = useState(false);
  const now = new Date();
  const shown = new Date(now.getFullYear(), now.getMonth() - monthsAgo, 1);
  const { data: s, error, reload } = useLoad(() => api.summary(shown.getMonth() + 1, shown.getFullYear()), `${monthsAgo}`);
  const recent = useLoad(() => api.transactions({ limit: 6 })).data;
  const insights = useLoad(api.insights).data;
  const budgets = useLoad(api.budgets).data;
  const groups = useLoad(api.groups).data;
  const forecast = useLoad(() => api.forecast(30)).data;
  if (!s) return <Loading error={error} retry={reload} />;
  const label = shown.toLocaleString('en-IN', { month: 'long' });

  return (
    <>
      <PageHeader title={`Welcome, ${user.full_name.split(' ')[0]}`} subtitle={`Your money in ${label} ${shown.getFullYear()}`}>
        <div className="card-tabs">
          {['This month', 'Last month'].map((t, i) => (
            <button key={t} aria-pressed={monthsAgo === i} className={`card-tab ${monthsAgo === i ? 'active' : ''}`} onClick={() => setMonthsAgo(i)}>{t}</button>
          ))}
        </div>
      </PageHeader>

      <div className="stats-grid">
        <Stat label="Current balance" note="Across your accounts" value={
          <span className="row">{hidden ? '••••••' : money(s.total_balance)}
            <button className="icon-btn" aria-label={hidden ? 'Show balance' : 'Hide balance'} onClick={() => setHidden(h => !h)}>{hidden ? <EyeOff size={15} /> : <Eye size={15} />}</button>
          </span>} />
        <Stat label="Income" value={money(s.income)} note={label} />
        <Stat label="Expenses" value={money(s.expenses)} note={label} />
        <Stat label="Savings rate" value={s.savings_rate === null ? '–' : `${s.savings_rate}%`} note={s.savings_rate === null ? 'No income recorded' : `${money(s.savings)} saved`}
          tone={s.savings_rate !== null && s.savings_rate < 0 ? 'bad' : undefined} />
      </div>

      {!!insights?.length && (
        <div className="insights">
          {insights.slice(0, 3).map(i => <div key={i.title} className={`notice ${i.severity === 'warning' ? 'warn' : i.severity === 'success' ? 'good' : ''}`}><strong>{i.title}</strong><div>{i.description}</div></div>)}
        </div>
      )}

      <div className="dashboard-grid">
        <section className="card">
          <div className="card-header"><h2 className="card-title">Spending by category</h2></div>
          {s.category_breakdown.length ? <CategoryBars rows={s.category_breakdown} /> : <Empty icon="🧾" title={`No spending in ${label}`}><a href="#/receipts">Scan a receipt</a> or add a transaction.</Empty>}
        </section>
        <section className="card">
          <div className="card-header"><h2 className="card-title">Income and expenses, six months</h2></div>
          <TrendChart trend={s.trend} />
        </section>
      </div>

      <div className="dashboard-grid">
        <section className="card">
          <div className="card-header"><h2 className="card-title">Balance, next 30 days</h2><a className="card-action" href="#/analytics">Details</a></div>
          {forecast ? <ForecastChart forecast={forecast} height={200} /> : <Loading />}
        </section>
        <section className="card">
          <div className="card-header"><h2 className="card-title">Budgets this month</h2><a className="card-action" href="#/budgets">View all</a></div>
          {budgets?.length ? budgets.slice(0, 4).map(b => <BudgetBar key={b.id} budget={b} />) : <Empty icon="🎯" title="No budgets yet"><a href="#/budgets">Set a limit</a> for a category.</Empty>}
        </section>
      </div>

      <div className="dashboard-grid">
        <section className="card">
          <div className="card-header"><h2 className="card-title">Recent transactions</h2><a className="card-action" href="#/transactions">View all</a></div>
          {recent?.items.length ? recent.items.map(t => (
            <div key={t.id} className="list-row">
              <span className="tile" aria-hidden>{CATEGORY_ICON[t.category_name] ?? '📦'}</span>
              <div className="grow"><strong>{t.merchant}</strong><div className="hint">{t.category_name} · {shortDate(t.transaction_date)}</div></div>
              <strong className={t.transaction_type === 'income' ? 'good' : ''}>{t.transaction_type === 'income' ? '+' : '−'}{money(t.amount)}</strong>
            </div>
          )) : <Empty icon="💳" title="No transactions yet" />}
        </section>
        <section className="card">
          <div className="card-header"><h2 className="card-title">Group balances</h2><a className="card-action" href="#/groups">View all</a></div>
          {groups?.length ? groups.slice(0, 5).map(g => (
            <a key={g.id} className="list-row" href={`#/groups?id=${g.id}`}>
              <div className="grow"><strong>{g.name}</strong><div className="hint">{g.member_count} members</div></div>
              <Owed amount={g.my_balance} />
            </a>
          )) : <Empty icon="👥" title="No groups yet"><a href="#/groups">Create one</a> to split costs.</Empty>}
        </section>
      </div>
    </>
  );
}

export function Owed({ amount }: { amount: number }) {
  if (!amount) return <span className="muted">Settled up</span>;
  return <span style={{ textAlign: 'right' }}><span className="hint">{amount > 0 ? 'You are owed' : 'You owe'}</span><br /><strong className={amount > 0 ? 'good' : 'bad'}>{money(Math.abs(amount))}</strong></span>;
}
