import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Empty, Kpi, Table, money, useReport } from "../ui";

const COLORS = ["#2f81f7", "#3fb950", "#d29922", "#f85149", "#a371f7", "#db61a2", "#39c5cf", "#8b949e"];

function pivot(rows: { month: string; category: string; amount: number }[]) {
  const by: Record<string, Record<string, any>> = {};
  const cats = new Set<string>();
  for (const r of rows) {
    cats.add(r.category);
    by[r.month] ??= { month: r.month };
    by[r.month][r.category] = +((by[r.month][r.category] ?? 0) + r.amount).toFixed(2);
  }
  return { data: Object.values(by).sort((a, b) => a.month.localeCompare(b.month)), cats: [...cats] };
}

export default function Dashboard() {
  const { data: rep, isLoading, error } = useReport(30);
  const spend = useMemo(() => (rep && !rep.empty ? pivot(rep.monthly_spend) : null), [rep]);
  const forecast = useMemo(() => {
    if (!rep || rep.empty) return [];
    const by: Record<string, number> = {};
    for (const f of rep.forecast) by[f.month] = +((by[f.month] ?? 0) + f.amount).toFixed(2);
    return Object.entries(by).map(([month, amount]) => ({ month, amount }));
  }, [rep]);

  if (isLoading) return <p className="muted">Loading…</p>;
  if (error) return <p className="error">{(error as Error).message}</p>;
  if (rep.empty) return <Empty />;
  const k = rep.kpis;
  return (
    <>
      <h2>Overview <span className="muted small">as of {rep.as_of}</span></h2>
      <div className="kpis">
        <Kpi label="Active subscriptions" value={k.active} />
        <Kpi label="Monthly cost" value={money(k.monthly_cost)} tone={k.over_budget > 0 ? "bad" : undefined} />
        <Kpi label="Budget" value={money(k.budget)} />
        <Kpi label="Potential savings / yr" value={money(k.potential_savings)} tone="good" />
        <Kpi label="Health score" value={`${k.health}/100`} />
      </div>
      {rep.price_alerts.map((a: string) => <p key={a} className="alert">⚠ {a}</p>)}
      <div className="grid2">
        <section className="card">
          <h3>Monthly spend by category</h3>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={spend!.data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#30363d" />
              <XAxis dataKey="month" stroke="#8b949e" /><YAxis stroke="#8b949e" />
              <Tooltip contentStyle={{ background: "#161b22", border: "1px solid #30363d" }} /><Legend />
              {spend!.cats.map((c, i) => <Bar key={c} dataKey={c} stackId="a" fill={COLORS[i % COLORS.length]} />)}
            </BarChart>
          </ResponsiveContainer>
        </section>
        <section className="card">
          <h3>12-month recurring forecast</h3>
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={forecast}>
              <CartesianGrid strokeDasharray="3 3" stroke="#30363d" />
              <XAxis dataKey="month" stroke="#8b949e" /><YAxis stroke="#8b949e" />
              <Tooltip contentStyle={{ background: "#161b22", border: "1px solid #30363d" }} />
              <Line dataKey="amount" stroke="#2f81f7" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </section>
      </div>
      <div className="grid2">
        <section className="card">
          <h3>Upcoming renewals (30 days)</h3>
          {rep.renewals.length ? <Table rows={rep.renewals} cols={[["merchant", "Merchant"], ["next_charge", "Date"], ["amount", "Amount", money], ["days_until", "In (days)"]]} /> : <p className="muted">Nothing due.</p>}
        </section>
        <section className="card">
          <h3>Savings insights</h3>
          {rep.insights.length ? <ul>{rep.insights.map((t: any, i: number) => <li key={i}>{t.tip} <b className="good">{money(t.est_savings)}/yr</b></li>)}</ul> : <p className="muted">No issues found.</p>}
        </section>
      </div>
      {rep.anomalies.length > 0 && (
        <section className="card">
          <h3>Unusual charges</h3>
          <Table rows={rep.anomalies} cols={[["date", "Date"], ["description", "Description"], ["category", "Category"], ["amount", "Amount", money]]} />
        </section>
      )}
    </>
  );
}
