import { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export const money = (n: number | null | undefined) =>
  n == null ? "-" : n.toLocaleString("en-US", { style: "currency", currency: "USD" });

export function useReport(days = 30) {
  return useQuery({ queryKey: ["report", days], queryFn: () => api(`/analytics/report?days=${days}`) });
}

export function Kpi({ label, value, tone }: { label: string; value: ReactNode; tone?: "bad" | "good" }) {
  return (
    <div className={`kpi ${tone ?? ""}`}>
      <span className="muted small">{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

export function Empty() {
  return (
    <div className="card">
      <h2>No data yet</h2>
      <p className="muted">Import a bank-statement CSV in Settings (columns: date, description, amount) to see your subscriptions.</p>
    </div>
  );
}

export function Table({ rows, cols }: { rows: Record<string, any>[]; cols: [string, string, ((v: any, r: any) => ReactNode)?][] }) {
  return (
    <div className="scroll">
      <table>
        <thead><tr>{cols.map(([k, h]) => <th key={k}>{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{cols.map(([k, , f]) => <td key={k}>{f ? f(r[k], r) : String(r[k] ?? "")}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
