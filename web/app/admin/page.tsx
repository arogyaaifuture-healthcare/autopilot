"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

/* eslint-disable @typescript-eslint/no-explicit-any */
const when = (s: string) => new Date(s).toLocaleString();

export default function Admin() {
  const [o, setO] = useState<any>(null);
  const [users, setUsers] = useState<any[]>([]);
  const [pays, setPays] = useState<any[]>([]);
  const [fails, setFails] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<{ id: string; delta: string; note: string; request: string } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const loadUsers = useCallback((term: string) => api<any[]>(`/admin/users?q=${encodeURIComponent(term)}`).then(setUsers), []);
  const load = useCallback(() => Promise.all([api("/admin/overview").then(setO), api<any[]>("/admin/payments").then(setPays), api<any[]>("/admin/failures").then(setFails)]), []);
  useEffect(() => { load().then(() => loadUsers("")).catch(() => (window.location.href = "/dashboard")); }, [load, loadUsers]);

  async function save() {
    if (!edit) return;
    setSaving(true); setMsg(null);
    try {
      await api(`/admin/users/${edit.id}/credits`, { delta: Math.trunc(Number(edit.delta)), note: edit.note, request_id: edit.request });
      setEdit(null); setMsg("Credits updated."); await loadUsers(q);
    } catch (e) { setMsg((e as Error).message); }
    setSaving(false);
  }

  if (!o) return <p className="sub">Loading…</p>;
  const stats: [string, string | number][] = [["Users", o.users], ["New (7 days)", o.new_users_7d], ["Videos", o.videos], ["Waiting", o.queued], ["Running", o.running], ["Failed (24 h)", o.failed_24h], ["Purchases (30 days)", o.purchases_30d], ["Disk used", `${o.disk_percent}%`]];
  return (
    <div className="dash">
      <div className="row"><div className="brand"><span className="logo" />Admin</div><a className="btn mini" style={{ width: "auto" }} href="/dashboard">← Dashboard</a></div>
      {o.problems.map((p: string) => <div className="err" key={p} style={{ whiteSpace: "pre-line" }}>{p}</div>)}
      {msg && <div className="err" role="status" style={msg === "Credits updated." ? { borderColor: "var(--ok)", background: "rgba(46,230,166,.1)", color: "#bff7e3" } : undefined}>{msg}</div>}
      <section className="card"><div className="grid2" style={{ gridTemplateColumns: "repeat(auto-fill,minmax(130px,1fr))" }}>{stats.map(([k, v]) => <div key={k}><div className="credit">{k}</div><div className="total">{v}</div></div>)}</div></section>

      <section className="card"><h2>Users</h2><p className="hint">Newest 50. Search by email or name.</p>
        <form className="row" onSubmit={(e) => { e.preventDefault(); loadUsers(q).catch((x) => setMsg(x.message)); }}><input style={{ flex: 1, width: "auto" }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" aria-label="Search users" /><button className="btn mini">Search</button></form>
        {users.map((u) => <div key={u.id}>
          <div className="line"><div><b>{u.email || u.name || u.id}</b><small>Joined {when(u.created_at)}</small></div>
            <div className="row"><span className="credit"><b>{u.credits}</b> credits</span><button className="btn mini" onClick={() => setEdit({ id: u.id, delta: "", note: "", request: crypto.randomUUID() })}>Change</button></div></div>
          {edit?.id === u.id && edit && <div className="stack" style={{ padding: "12px 0" }}>
            <label>Credits to add (use a minus sign to remove)<input type="number" value={edit.delta} onChange={(e) => setEdit({ ...edit, delta: e.target.value })} /></label>
            <label>Reason<input maxLength={30} value={edit.note} onChange={(e) => setEdit({ ...edit, note: e.target.value })} placeholder="e.g. refund, goodwill" /></label>
            <div className="row"><button className="btn mini" onClick={() => setEdit(null)}>Cancel</button><button className="btn primary mini" style={{ width: "auto" }} disabled={saving || !Math.trunc(Number(edit.delta)) || edit.note.trim().length < 3} onClick={save}>Save</button></div></div>}
        </div>)}
      </section>

      <section className="card"><h2>Payments</h2>
        {!pays.length && <p className="hint">No purchases yet.</p>}
        {pays.map((p) => <div className="line" key={p.reference}><div><b>{p.email}</b><small>{when(p.when)} · {p.reference}</small></div><div>{p.price} · {p.credits} credits</div></div>)}
      </section>

      <section className="card"><h2>Failed jobs</h2>
        {!fails.length && <p className="hint">Nothing has failed.</p>}
        {fails.map((f) => <div className="line" key={f.id}><div><b>{f.kind.replaceAll("_", " ")}</b><small>{when(f.when)} · {f.email}</small><small>{f.error}</small></div></div>)}
      </section>
    </div>
  );
}
