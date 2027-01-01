import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Forecast, Summary } from '../lib/api';
import { money, shortDate } from '../lib/format';

const axis = { tick: { fontSize: 11, fill: 'var(--text-secondary)' }, axisLine: false, tickLine: false } as const;
type Tip<T> = { active?: boolean; payload?: readonly { payload?: T }[] };

function TipBox({ title, rows }: { title: string; rows: [string, string, string?][] }) {
  return (
    <div className="chart-tip">
      <div className="muted">{title}</div>
      {rows.map(([name, value, color]) => (
        <div key={name} className="row"><span className="key" style={{ background: color ?? 'transparent' }} /><strong>{value}</strong><span className="muted">{name}</span></div>
      ))}
    </div>
  );
}

export function TrendChart({ trend }: { trend: Summary['trend'] }) {
  return (
    <>
      <div className="legend"><span><i style={{ background: 'var(--series-1)' }} />Income</span><span><i style={{ background: 'var(--series-2)' }} />Expenses</span></div>
      <ResponsiveContainer width="100%" height={210}>
        <BarChart data={trend} barGap={2} barCategoryGap="28%" margin={{ left: 0, right: 0, top: 6, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--border-light)" />
          <XAxis dataKey="month" {...axis} />
          <YAxis {...axis} width={52} tickFormatter={v => money(v, true)} />
          <Tooltip cursor={{ fill: 'var(--bg-hover)' }} content={({ active, payload }: Tip<Summary['trend'][number]>) => {
            const p = payload?.[0]?.payload;
            return active && p ? <TipBox title={p.month} rows={[['Income', money(p.income), 'var(--series-1)'], ['Expenses', money(p.expenses), 'var(--series-2)']]} /> : null;
          }} />
          <Bar dataKey="income" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
          <Bar dataKey="expenses" fill="var(--series-2)" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </>
  );
}

export function ForecastChart({ forecast, height = 260 }: { forecast: Forecast; height?: number }) {
  const data = forecast.points.map(p => ({ ...p, band: [p.low, p.high] }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={data} margin={{ left: 0, right: 8, top: 6, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--border-light)" />
        <XAxis dataKey="date" {...axis} tickFormatter={shortDate} minTickGap={36} />
        <YAxis {...axis} width={58} domain={['auto', 'auto']} tickFormatter={v => money(v, true)} />
        {forecast.points.some(p => p.low < 0) && <ReferenceLine y={0} stroke="var(--red)" strokeDasharray="4 4" />}
        <Tooltip cursor={{ stroke: 'var(--text-muted)' }} content={({ active, payload }: Tip<Forecast['points'][number]>) => {
          const p = payload?.[0]?.payload;
          return active && p ? <TipBox title={shortDate(p.date)} rows={[
            ['expected balance', money(Math.round(p.balance)), 'var(--series-1)'], ['likely range', `${money(Math.round(p.low))} to ${money(Math.round(p.high))}`],
            ['going out', money(Math.round(p.expenses))], ...(p.income ? [['coming in', money(p.income)] as [string, string]] : []),
          ]} /> : null;
        }} />
        <Area dataKey="band" stroke="none" fill="var(--series-1)" fillOpacity={0.15} activeDot={false} isAnimationActive={false} />
        <Line dataKey="balance" stroke="var(--series-1)" strokeWidth={2} dot={false} activeDot={{ r: 4, stroke: 'var(--bg-card)', strokeWidth: 2 }} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

/** Ranked bars with the value printed on each row, so nothing depends on colour or hover. */
export function CategoryBars({ rows }: { rows: Summary['category_breakdown'] }) {
  const total = rows.reduce((a, r) => a + r.amount, 0);
  const max = Math.max(...rows.map(r => r.amount));
  return (
    <div className="cat-bars">
      {rows.map(r => (
        <div key={r.category}>
          <div className="row between"><span>{r.category}</span><span><strong>{money(r.amount)}</strong> <span className="muted">{Math.round(r.amount / total * 100)}%</span></span></div>
          <div className="track"><div style={{ width: `${r.amount / max * 100}%` }} /></div>
        </div>
      ))}
    </div>
  );
}
