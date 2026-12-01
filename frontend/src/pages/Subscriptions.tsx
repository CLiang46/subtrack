import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { post } from "../api";
import { Empty, Table, money, useReport } from "../ui";

export default function Subscriptions() {
  const { data: rep, isLoading } = useReport();
  const [cancel, setCancel] = useState<string[]>([]);
  const sim = useMutation({ mutationFn: (c: string[]) => post("/analytics/simulate", { cancel: c }) });
  if (isLoading) return <p className="muted">Loading…</p>;
  if (rep.empty) return <Empty />;
  const toggle = (m: string) => {
    const next = cancel.includes(m) ? cancel.filter((x) => x !== m) : [...cancel, m];
    setCancel(next);
    sim.mutate(next);
  };
  return (
    <>
      <h2>Subscriptions</h2>
      <section className="card">
        <Table rows={rep.subscriptions} cols={[
          ["merchant", "Merchant"], ["category", "Category"], ["period", "Billing"],
          ["amount", "Price", money], ["annual_cost", "Per year", money], ["next_charge", "Next charge"],
          ["price_hike_pct", "Price change", (v) => (v ? `${v > 0 ? "+" : ""}${v}%` : "-")],
          ["active", "Status", (v) => (v ? "Active" : "Lapsed")],
          ["merchant", "What if I cancel?", (m, r) => r.active && (
            <input type="checkbox" aria-label={`Cancel ${m}`} checked={cancel.includes(m)} onChange={() => toggle(m)} />
          )],
        ]} />
      </section>
      <section className="card">
        <h3>Cancellation simulator</h3>
        {cancel.length === 0 ? <p className="muted">Tick subscriptions above to see what you would save.</p> : sim.data && (
          <div className="kpis">
            <div className="kpi good"><span className="muted small">Per month</span><strong>{money(sim.data.monthly)}</strong></div>
            <div className="kpi good"><span className="muted small">Per year</span><strong>{money(sim.data.annual)}</strong></div>
            <div className="kpi good"><span className="muted small">Over 5 years</span><strong>{money(sim.data.five_year)}</strong></div>
          </div>
        )}
      </section>
    </>
  );
}
