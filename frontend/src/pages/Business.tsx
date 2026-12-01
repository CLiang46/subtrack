import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { post, upload } from "../api";
import { Kpi, Table, money } from "../ui";

export default function Business() {
  const [file, setFile] = useState<File | null>(null);
  const run = useMutation({ mutationFn: () => (file ? upload("/business/analyze", file) : post("/business/analyze")) });
  const r = run.data;
  return (
    <>
      <h2>SaaS spend (business mode)</h2>
      <section className="card">
        <p className="muted">Upload a CSV with: tool, vendor_category, seats, active_users, price_per_seat_month, renewal_date. Leave empty to use the sample company.</p>
        <input type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <button onClick={() => run.mutate()} disabled={run.isPending}>Analyze</button>
        {run.error && <p className="error">{(run.error as Error).message}</p>}
      </section>
      {r && (
        <>
          <div className="kpis">
            <Kpi label="Monthly SaaS spend" value={money(r.total_monthly)} />
            <Kpi label="Wasted / month" value={money(r.wasted_monthly)} tone="bad" />
            <Kpi label="Wasted / year" value={money(r.wasted_annual)} tone="bad" />
            <Kpi label="Waste" value={`${r.waste_pct}%`} />
          </div>
          <section className="card">
            <Table rows={r.table} cols={[
              ["tool", "Tool"], ["seats", "Seats"], ["active_users", "Active"],
              ["utilization", "Utilization", (v) => `${Math.round(v * 100)}%`],
              ["wasted_monthly", "Wasted / mo", money], ["renewal_date", "Renews"], ["days_to_renewal", "In (days)"],
            ]} />
          </section>
          <section className="card">
            <h3>Overlapping tools</h3>
            {Object.keys(r.overlaps).length === 0 ? <p className="muted">None.</p> : (
              <ul>{Object.entries(r.overlaps).map(([k, v]) => <li key={k}><b>{k}</b>: {(v as string[]).join(", ")}</li>)}</ul>
            )}
          </section>
        </>
      )}
    </>
  );
}
