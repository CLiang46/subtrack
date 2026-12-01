import { Empty, Kpi, Table, money, useReport } from "../ui";

export default function SavingsPlan() {
  const { data: rep, isLoading } = useReport();
  if (isLoading) return <p className="muted">Loading…</p>;
  if (rep.empty) return <Empty />;
  const plan: any[] = rep.savings_plan;
  const total = plan.reduce((s, p) => s + (p.annual_saving ?? 0), 0);
  return (
    <>
      <h2>Savings plan</h2>
      <div className="kpis">
        <Kpi label="Possible savings / yr" value={money(total)} tone="good" />
        <Kpi label="Services reviewed" value={plan.length} />
      </div>
      <section className="card">
        <Table rows={plan} cols={[
          ["merchant", "Service"], ["how", "How to cancel"], ["alternative", "Cheaper alternative"],
          ["alt_monthly", "Alt. / mo", money], ["annual_saving", "Saves / yr", money],
          ["cancel_url", "Link", (u) => u && <a href={u} target="_blank" rel="noreferrer noopener">Open</a>],
        ]} />
      </section>
    </>
  );
}
