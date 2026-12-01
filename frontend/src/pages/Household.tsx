import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { post } from "../api";
import { Empty, Table, money, useReport } from "../ui";

export default function Household() {
  const { data: rep, isLoading } = useReport();
  const [members, setMembers] = useState("Alex, Sam");
  const [shared, setShared] = useState<Record<string, boolean>>({});
  const [payer, setPayer] = useState<Record<string, string>>({});
  const split = useMutation({ mutationFn: (b: any) => post("/household/split", b) });
  if (isLoading) return <p className="muted">Loading…</p>;
  if (rep.empty) return <Empty />;
  const people = members.split(",").map((m) => m.trim()).filter(Boolean);
  const active = rep.subscriptions.filter((s: any) => s.active);

  function run() {
    const assignments: Record<string, string[]> = {};
    const payers: Record<string, string> = {};
    for (const s of active) if (shared[s.merchant]) {
      assignments[s.merchant] = people;
      payers[s.merchant] = payer[s.merchant] ?? people[0];
    }
    split.mutate({ assignments, payers });
  }

  return (
    <>
      <h2>Household split</h2>
      <section className="card">
        <label>Members (comma separated)<input value={members} onChange={(e) => setMembers(e.target.value)} /></label>
        <Table rows={active} cols={[
          ["merchant", "Subscription"], ["amount", "Price", money],
          ["merchant", "Shared equally", (m) => <input type="checkbox" aria-label={`Share ${m}`} checked={!!shared[m]} onChange={(e) => setShared({ ...shared, [m]: e.target.checked })} />],
          ["merchant", "Paid by", (m) => (
            <select value={payer[m] ?? people[0]} onChange={(e) => setPayer({ ...payer, [m]: e.target.value })}>
              {people.map((p) => <option key={p}>{p}</option>)}
            </select>
          )],
        ]} />
        <button onClick={run} disabled={split.isPending}>Calculate</button>
      </section>
      {split.data && (
        <section className="card">
          <h3>Who owes whom</h3>
          {split.data.settlements.length === 0 ? <p>All settled.</p> : (
            <ul>{split.data.settlements.map(([a, b, amt]: [string, string, number], i: number) => <li key={i}><b>{a}</b> pays <b>{b}</b> {money(amt)} per month</li>)}</ul>
          )}
        </section>
      )}
    </>
  );
}
