import { useState } from 'react';
import { api } from '../lib/api';
import { longDate, money, shortDate } from '../lib/format';
import { Empty, Loading, PageHeader, Stat, useLoad } from '../lib/ui';
import { ForecastChart } from './Charts';

export default function AnalyticsView() {
  const [days, setDays] = useState(30);
  const { data: f, error, reload } = useLoad(() => api.forecast(days), `${days}`);
  const recurring = useLoad(api.recurring);
  const anomalies = useLoad(api.anomalies);
  const bills = recurring.data?.filter(r => r.type === 'expense') ?? [];

  return (
    <>
      <PageHeader title="Analytics" subtitle="What's coming up, and what stands out">
        <div className="card-tabs">{[30, 60, 90].map(d => <button key={d} aria-pressed={days === d} className={`card-tab ${days === d ? 'active' : ''}`} onClick={() => setDays(d)}>{d} days</button>)}</div>
      </PageHeader>
      {!f ? <Loading error={error} retry={reload} /> : (
        <>
          <div className="stats-grid three">
            <Stat label="Balance today" value={money(Math.round(f.starting_balance))} />
            <Stat label={`Expected by ${shortDate(f.points.at(-1)!.date)}`} value={money(Math.round(f.ending_balance))} note={`${money(Math.round(f.points.at(-1)!.low))} to ${money(Math.round(f.points.at(-1)!.high))}`} />
            <Stat label="Lowest point" value={money(Math.round(f.lowest_balance))} note={`Around ${shortDate(f.lowest_date)}`} tone={f.lowest_balance < 0 ? 'bad' : undefined} />
          </div>
          <section className="card">
            <div className="card-header"><h2 className="card-title">Projected balance</h2></div>
            <ForecastChart forecast={f} />
            <p className="hint" style={{ marginTop: 10 }}>
              The shaded area covers roughly 80% of likely outcomes. {f.method === 'regression' && f.backtest
                ? `Regular bills and income are placed on their expected dates; other spending comes from a regression on ${f.history_days} days of history. Tested on the last ${f.backtest.holdout_days} days, it was off by ${money(Math.round(f.backtest.regression_mae))} a day on average, against ${money(Math.round(f.backtest.average_mae))} for a plain average.`
                : f.backtest ? 'Other spending uses your daily average, which predicted your last two weeks better than the regression did.'
                : 'Other spending uses your daily average. After six weeks of history a regression model is tried as well.'}
            </p>
            <details><summary className="hint">Show as a table</summary>
              <div className="table-wrap"><table><thead><tr><th>Date</th><th className="num">In</th><th className="num">Out</th><th className="num">Balance</th></tr></thead>
                <tbody>{f.points.map(p => <tr key={p.date}><td>{shortDate(p.date)}</td><td className="num">{p.income ? money(p.income) : '–'}</td><td className="num">{money(Math.round(p.expenses))}</td><td className="num">{money(Math.round(p.balance))}</td></tr>)}</tbody></table></div>
            </details>
          </section>
        </>
      )}
      <div className="dashboard-grid" style={{ marginTop: 16 }}>
        <section className="card">
          <div className="card-header"><h2 className="card-title">Recurring payments</h2>{!!bills.length && <span className="muted">{money(Math.round(bills.reduce((a, r) => a + r.monthly_cost, 0)))} a month</span>}</div>
          {!recurring.data ? <Loading error={recurring.error} retry={recurring.reload} /> : bills.length ? bills.map(r => (
            <div key={r.merchant} className="list-row"><div className="grow"><strong>{r.merchant}</strong><div className="hint">{r.category} · {r.frequency} · next around {shortDate(r.next_date)}</div></div><strong>{money(r.amount)}</strong></div>
          )) : <Empty icon="🔄" title="None found yet">A payment shows up here after three similar charges at a steady interval.</Empty>}
        </section>
        <section className="card">
          <div className="card-header"><h2 className="card-title">Unusual spending</h2><span className="muted">Last 90 days</span></div>
          {!anomalies.data ? <Loading error={anomalies.error} retry={anomalies.reload} /> : anomalies.data.length ? anomalies.data.map(a => (
            <div key={a.transaction_id} className="list-row"><div className="grow"><strong>{a.merchant}</strong><div className="hint">{longDate(a.date)} · {a.times_typical}× your typical {a.category} expense ({money(Math.round(a.typical))})</div></div><strong>{money(a.amount)}</strong></div>
          )) : <Empty icon="✅" title="Nothing stands out">Expenses far above your usual for a category appear here.</Empty>}
        </section>
      </div>
    </>
  );
}
