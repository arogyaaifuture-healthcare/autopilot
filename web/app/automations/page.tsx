"use client";
import { useCallback, useEffect, useState } from "react";
import { API, api } from "../api";

/* eslint-disable @typescript-eslint/no-explicit-any */
const PRESETS: Record<string, any> = {
  Gmail: { imap_host: "imap.gmail.com", imap_port: 993, smtp_host: "smtp.gmail.com", smtp_port: 587 },
  Outlook: { imap_host: "outlook.office365.com", imap_port: 993, smtp_host: "smtp.office365.com", smtp_port: 587 },
  Zoho: { imap_host: "imap.zoho.com", imap_port: 993, smtp_host: "smtp.zoho.com", smtp_port: 587 },
};
const BLANK = { name: "Inbox assistant", ...PRESETS.Gmail, username: "", password: "", instructions: "", signature: "", mode: "approve", poll_minutes: 5, max_per_day: 30, enabled: false };

function Box({ initial, onSaved }: { initial: any; onSaved: () => void }) {
  const [a, setA] = useState<any>({ ...initial, password: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [logs, setLogs] = useState<any[] | null>(null);
  const set = (k: string, v: any) => setA((x: any) => ({ ...x, [k]: v }));
  async function save(enabled: boolean) {
    setMsg(null);
    try {
      const url = `${API}/automation/email${a.id ? `/${a.id}` : ""}`;
      const r = await fetch(url, { method: a.id ? "PUT" : "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...a, password: a.password || null, enabled }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || "Could not save");
      setMsg(enabled ? "Assistant is ON. It only answers mail that arrives from now on." : "Saved."); onSaved();
    } catch (e) { setMsg((e as Error).message); }
  }
  return (
    <section className="card">
      <div className="row"><div><h2>{a.id ? a.name : "Connect a mailbox"}</h2><p className="hint">The assistant reads new mail, writes a reply in the sender's language using your instructions, and asks you here, emails you the draft, or sends it.</p></div>
        {a.id && <span className={`chip ${a.enabled ? "free" : "paid"}`}>{a.enabled ? "ON" : "OFF"}</span>}</div>
      <div className="stack">
        {!a.id && <div className="steps">{Object.keys(PRESETS).map((k) => <button key={k} className="pill" style={{ cursor: "pointer", color: "var(--ink)" }} onClick={() => setA({ ...a, ...PRESETS[k] })}>{k}</button>)}</div>}
        <div className="grid2"><label>Incoming server (IMAP)<input value={a.imap_host} onChange={(e) => set("imap_host", e.target.value)} /></label><label>Port<input type="number" value={a.imap_port} onChange={(e) => set("imap_port", +e.target.value)} /></label>
          <label>Outgoing server (SMTP)<input value={a.smtp_host} onChange={(e) => set("smtp_host", e.target.value)} /></label><label>Port<input type="number" value={a.smtp_port} onChange={(e) => set("smtp_port", +e.target.value)} /></label></div>
        <label>Email address (login)<input value={a.username} onChange={(e) => set("username", e.target.value)} autoComplete="off" /></label>
        <label>App password {a.id && "(leave empty to keep the saved one)"}<input type="password" value={a.password} onChange={(e) => set("password", e.target.value)} autoComplete="new-password" /></label>
        <p className="trust" style={{ textAlign: "left", margin: 0 }}>Use an <b>app password</b>, not your normal password (Gmail: Google Account → Security → App passwords). It is stored encrypted.</p>
        <label>What should the assistant do? (tone, rules, facts it may use)<textarea style={{ minHeight: 140 }} value={a.instructions} onChange={(e) => set("instructions", e.target.value)} placeholder={"Example: I'm Priya, a tech creator. Be warm and brief. For sponsorship requests say I'm open and ask for budget and deliverables. Never promise dates or prices."} /></label>
        <label>Signature<input value={a.signature} onChange={(e) => set("signature", e.target.value)} placeholder="Priya" /></label>
        <div className="seg" style={{ gridTemplateColumns: "1fr 1fr 1fr" }}><button aria-pressed={a.mode === "approve"} onClick={() => set("mode", "approve")}>✋ Ask me here</button><button aria-pressed={a.mode === "draft"} onClick={() => set("mode", "draft")}>✉ Email me the draft</button><button aria-pressed={a.mode === "send"} onClick={() => set("mode", "send")}>⚡ Send automatically</button></div>
        <div className="grid2"><label>Check every {a.poll_minutes} min<input type="range" min={1} max={60} value={a.poll_minutes} onChange={(e) => set("poll_minutes", +e.target.value)} /></label>
          <label>Max replies per day<input type="number" min={1} max={200} value={a.max_per_day} onChange={(e) => set("max_per_day", +e.target.value)} /></label></div>
        <p className="trust" style={{ textAlign: "left", margin: 0 }}>Never answers automated mail, newsletters or no-reply senders, never replies twice to the same person in a day, and never touches mail that arrived before you switched it on. Each AI reply costs 1 credit.</p>
        {a.last_error && <div className="err">{a.last_error}</div>}
        {msg && <div className="err" role="status">{msg}</div>}
        <div className="row"><button className="btn mini" style={{ width: "auto" }} onClick={() => save(a.enabled)}>Save</button>
          <div style={{ display: "flex", gap: 8 }}>
            {a.id && <button className="btn mini" style={{ width: "auto" }} onClick={async () => setLogs(await api(`/automation/email/${a.id}/logs`))}>Activity</button>}
            {a.id && <button className="btn mini" style={{ width: "auto" }} onClick={async () => { await fetch(`${API}/automation/email/${a.id}`, { method: "DELETE", credentials: "include" }); onSaved(); }}>Delete</button>}
            <button className="btn primary mini" style={{ width: "auto" }} onClick={() => { set("enabled", !a.enabled); save(!a.enabled); }}>{a.enabled ? "Turn off" : "Test & turn on"}</button></div></div>
      </div>
      {logs && <div style={{ marginTop: 16 }}><div className="credit">Recent activity</div>{logs.length === 0 && <p className="hint">Nothing yet.</p>}
        {logs.map((l, i) => <details key={i} className="line" style={{ display: "block" }}><summary style={{ cursor: "pointer" }}><b>{l.action}</b> · {l.from} · {l.subject}{l.reason ? ` (${l.reason})` : ""}</summary>{l.reply && <pre style={{ whiteSpace: "pre-wrap", color: "var(--mute)", fontFamily: "inherit" }}>{l.reply}</pre>}</details>)}</div>}
    </section>
  );
}

export default function Automations() {
  const [list, setList] = useState<any[] | null>(null);
  const load = useCallback(() => { api<any[]>("/automation/email").then(setList).catch(() => (window.location.href = "/")); }, []);
  useEffect(() => { load(); }, [load]);
  if (!list) return <p className="sub">Loading…</p>;
  return (
    <div className="dash">
      <div className="row"><div className="brand"><span className="logo" />Inbox assistant</div><a className="btn mini" style={{ width: "auto" }} href="/studio">← Studio</a></div>
      {list.map((a) => <Box key={a.id + String(a.enabled)} initial={a} onSaved={load} />)}
      {list.length < 3 && <Box key={`n${list.length}`} initial={BLANK} onSaved={load} />}
    </div>
  );
}
