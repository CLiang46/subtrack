import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Kpi, Table } from "../ui";

export default function Admin() {
  const stats = useQuery({ queryKey: ["admin-stats"], queryFn: () => api("/admin/stats") });
  const audit = useQuery({ queryKey: ["admin-audit"], queryFn: () => api("/admin/audit?limit=100") });
  return (
    <>
      <h2>Admin</h2>
      <p className="muted">Aggregate counts only: transaction contents are encrypted and unreadable to the server.</p>
      {stats.data && (
        <div className="kpis">
          {Object.entries(stats.data.users).map(([k, v]) => <Kpi key={k} label={k.replace(/_/g, " ")} value={String(v)} />)}
        </div>
      )}
      <section className="card">
        <h3>Audit log</h3>
        {audit.data && <Table rows={audit.data} cols={[["at", "Time"], ["event", "Event"], ["username", "User"], ["ip", "IP"]]} />}
      </section>
    </>
  );
}
