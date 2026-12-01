import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, del, post, put, upload } from "../api";
import { useAuth } from "../auth";

function Msg({ m }: { m: { ok?: string; err?: string } }) {
  return m.err ? <p className="error" role="alert">{m.err}</p> : m.ok ? <p className="good">{m.ok}</p> : null;
}

function useAction<T>(fn: (v: T) => Promise<string | void>, after?: () => void) {
  const [m, setM] = useState<{ ok?: string; err?: string }>({});
  const run = async (v: T) => {
    try { setM({ ok: (await fn(v)) || "Done" }); after?.(); } catch (e) { setM({ err: (e as Error).message }); }
  };
  return [m, run] as const;
}

function Import() {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [m, run] = useAction(async (f: File) => {
    const r = await upload("/transactions/import", f);
    return `Imported ${r.imported} new rows (${r.duplicates} duplicates skipped).`;
  }, () => qc.invalidateQueries({ queryKey: ["report"] }));
  return (
    <section className="card">
      <h3>Import transactions</h3>
      <p className="muted">CSV with date, description, amount. Rows are encrypted before they are stored.</p>
      <input type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <button disabled={!file} onClick={() => file && run(file)}>Import</button>
      <button className="ghost" onClick={async () => { await del("/transactions"); qc.invalidateQueries({ queryKey: ["report"] }); }}>Delete all data</button>
      <Msg m={m} />
    </section>
  );
}

function Budget() {
  const qc = useQueryClient();
  const b = useQuery({ queryKey: ["budget"], queryFn: () => api("/budget") });
  const [val, setVal] = useState<string>("");
  const [m, run] = useAction(async (v: number) => { await put("/budget", { budget: v }); return "Saved."; },
    () => { qc.invalidateQueries({ queryKey: ["budget"] }); qc.invalidateQueries({ queryKey: ["report"] }); });
  return (
    <section className="card">
      <h3>Monthly budget</h3>
      <input type="number" min={0} value={val || b.data?.budget || ""} onChange={(e) => setVal(e.target.value)} aria-label="Monthly budget" />
      <button onClick={() => run(Number(val || b.data?.budget || 0))}>Save</button>
      <Msg m={m} />
    </section>
  );
}

function Mfa() {
  const me = useQuery({ queryKey: ["me"], queryFn: () => api("/auth/me") });
  const qc = useQueryClient();
  const [setup, setSetup] = useState<any>(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [codes, setCodes] = useState<string[]>([]);
  const [m, run] = useAction(async (kind: "start" | "enable" | "disable") => {
    if (kind === "start") setSetup(await post("/auth/mfa/setup"));
    if (kind === "enable") { setCodes((await post("/auth/mfa/enable", { secret: setup.secret, code })).codes); setSetup(null); }
    if (kind === "disable") { await post("/auth/mfa/disable", { password: pw }); setCodes([]); }
  }, () => qc.invalidateQueries({ queryKey: ["me"] }));
  return (
    <section className="card">
      <h3>Two-factor authentication</h3>
      {me.data?.mfa_enabled ? (
        <>
          <p className="good">Enabled.</p>
          <input type="password" placeholder="Password to disable" value={pw} onChange={(e) => setPw(e.target.value)} />
          <button className="ghost" onClick={() => run("disable")}>Disable</button>
        </>
      ) : setup ? (
        <>
          <div className="qr" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
          <p className="muted small">Scan, or enter this key manually: <code>{setup.secret}</code></p>
          <input placeholder="6-digit code" value={code} onChange={(e) => setCode(e.target.value)} />
          <button onClick={() => run("enable")}>Verify and enable</button>
        </>
      ) : <button onClick={() => run("start")}>Set up</button>}
      {codes.length > 0 && (
        <div className="alert"><b>Save these recovery codes now; they are shown once.</b><pre>{codes.join("\n")}</pre></div>
      )}
      <Msg m={m} />
    </section>
  );
}

function Keys() {
  const qc = useQueryClient();
  const keys = useQuery({ queryKey: ["keys"], queryFn: () => api("/auth/api-keys") });
  const [created, setCreated] = useState("");
  const create = useMutation({
    mutationFn: () => post("/auth/api-keys", { name: "key" }),
    onSuccess: (k) => { setCreated(k.key); qc.invalidateQueries({ queryKey: ["keys"] }); },
  });
  return (
    <section className="card">
      <h3>API keys</h3>
      <p className="muted">Use as <code>Authorization: Bearer sk_…</code> against the API (docs at /docs).</p>
      {created && <div className="alert">Copy now, shown once: <code>{created}</code></div>}
      <ul>
        {keys.data?.map((k: any) => (
          <li key={k.id}><code>{k.prefix}…</code> {k.name}{" "}
            <button className="link" onClick={async () => { await del(`/auth/api-keys/${k.id}`); qc.invalidateQueries({ queryKey: ["keys"] }); }}>revoke</button></li>
        ))}
      </ul>
      <button onClick={() => create.mutate()}>Create key</button>
    </section>
  );
}

function Password() {
  const { signOut } = useAuth();
  const [oldPw, setOld] = useState("");
  const [newPw, setNew] = useState("");
  const [m, run] = useAction(async () => { await post("/auth/password", { old_password: oldPw, new_password: newPw }); await signOut(); });
  return (
    <section className="card">
      <h3>Change password</h3>
      <p className="muted">Your data key is re-wrapped; nothing is lost. All other sessions are signed out.</p>
      <input type="password" placeholder="Current password" value={oldPw} onChange={(e) => setOld(e.target.value)} />
      <input type="password" placeholder="New password" value={newPw} onChange={(e) => setNew(e.target.value)} />
      <button onClick={() => run(undefined)}>Change</button>
      <Msg m={m} />
    </section>
  );
}

function Danger() {
  const { signOut } = useAuth();
  const [pw, setPw] = useState("");
  const [m, run] = useAction(async () => { await post("/auth/delete-account", { password: pw }); await signOut(); });
  return (
    <section className="card danger">
      <h3>Delete account</h3>
      <input type="password" placeholder="Password" value={pw} onChange={(e) => setPw(e.target.value)} />
      <button onClick={() => window.confirm("Permanently delete your account and data?") && run(undefined)}>Delete account</button>
      <Msg m={m} />
    </section>
  );
}

export default function Settings() {
  return (
    <>
      <h2>Settings</h2>
      <Import /><Budget /><Mfa /><Keys /><Password /><Danger />
    </>
  );
}
