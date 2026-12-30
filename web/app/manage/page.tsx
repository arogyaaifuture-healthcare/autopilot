"use client";
import { useCallback, useEffect, useState } from "react";
import { API, api, pollJob } from "../api";

/* eslint-disable @typescript-eslint/no-explicit-any */
const KINDS: [string, string, string][] = [
  ["question", "Questions", "A short answer in your voice"],
  ["praise", "Praise", "A short thank-you"],
  ["correction", "Corrections", "Someone says you got something wrong. Never sent without you."],
  ["spam", "Spam and scams", "Held for review on YouTube, so viewers do not see it"],
];
const LEVELS: [string, string][] = [["off", "Off"], ["ask", "Ask me"], ["auto", "Automatic"]];
const small = { width: "auto" } as const;
const VOICE = "Who I am talking to: \nHow I talk: \nWords I use: \nWords I never use: \nWhat I will not claim: \nMy format: ";
const VIDEO_LEVELS: [string, string][] = [["off", "Off"], ["ask", "Ask me"], ["auto", "Automatic"]];

function Report({ r }: { r: any }) {
  const list = (x: any) => (Array.isArray(x) ? x : []);
  return (
    <div className="line" style={{ display: "block" }}>
      <div className="credit">The one thing to fix now</div>
      <p><b>{String(r.fix ?? "")}</b></p><p className="hint">{String(r.why ?? "")}</p>
      <ul>{list(r.steps).map((s: any, i: number) => <li key={i}>{String(s)}</li>)}</ul>
      {list(r.working).length > 0 && <><div className="credit">Already working, keep it</div><ul>{list(r.working).map((s: any, i: number) => <li key={i}>{String(s)}</li>)}</ul></>}
      {r.not_yet && <p className="hint">Not yet: {String(r.not_yet)}</p>}
      {list(r.plan).length > 0 && <><div className="credit">This week</div><ul>{list(r.plan).map((p: any, i: number) => <li key={i}><b>{p.day}</b> · {p.format}: {p.title} <span className="credit">{p.promise}</span></li>)}</ul></>}
      {list(r.ideas).length > 0 && <><div className="credit">Ideas from your viewers&apos; questions</div><ul>{list(r.ideas).map((s: any, i: number) => <li key={i}>{String(s)}</li>)}</ul></>}
      {list(r.retention).length > 0 && <><div className="credit">Where viewers left (recent videos)</div><ul>{list(r.retention).map((v: any, i: number) => <li key={i}>{v.title}: lost {v.hook_leak}% in the opening ({v.verdict})</li>)}</ul></>}
      {r.cannot_tell && <p className="hint">Not visible in the data: {String(r.cannot_tell)}</p>}
    </div>
  );
}

function Channel({ initial, batch, onSaved }: { initial: any; batch: string; onSaved: () => void }) {
  const [c, setC] = useState<any>(initial);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  async function save(enabled: boolean) {
    setMsg(null);
    try {
      await api(`/manage/channels/${c.channel_id}`, { enabled, modes: c.modes, voice: c.voice, daily_limit: c.daily_limit, video_mode: c.video_mode, weekly_report: c.weekly_report });
      setC({ ...c, enabled });
      setMsg(enabled && !c.enabled ? "On. Only comments posted from now on are handled." : "Saved."); onSaved();
    } catch (e) { setMsg((e as Error).message); }
  }
  async function check() {
    setMsg(null); setBusy(0);
    try {
      const j = await api<{ id: string }>(`/manage/channels/${c.channel_id}/check`, {});
      const audit = await pollJob(j.id, setBusy);
      setC((x: any) => ({ ...x, audit }));
    } catch (e) { setMsg((e as Error).message); }
    setBusy(null);
  }
  return (
    <section className="card">
      <div className="row"><div><h2>{c.title}</h2><p className="hint">Choose what is handled for you, and what waits for your approval.</p></div>
        <span className={`chip ${c.enabled ? "free" : "paid"}`}>COMMENTS {c.enabled ? "ON" : "OFF"}</span></div>
      <div className="stack">
        {!c.can_manage && <><p className="hint" style={{ margin: 0 }}>To answer comments or change video text, YouTube needs one more permission for this channel. Pick the same channel on Google&apos;s screen.</p>
          <a className="btn primary" href={`${API}/auth/google/comments/start`}>Allow channel management</a></>}
        {KINDS.map(([key, label, hint]) => (
          <div key={key}><div><b>{label}</b> <span className="credit">{hint}</span></div>
            <div className="seg" style={{ gridTemplateColumns: "1fr 1fr 1fr" }} role="group" aria-label={label}>
              {LEVELS.filter(([v]) => !(key === "correction" && v === "auto")).map(([v, name]) =>
                <button key={v} aria-pressed={c.modes[key] === v} onClick={() => setC({ ...c, modes: { ...c.modes, [key]: v } })}>{name}</button>)}
            </div></div>
        ))}
        <label>Your voice (how you talk, words you use, what you never claim)
          <textarea value={c.voice} maxLength={3000} onChange={(e) => setC({ ...c, voice: e.target.value })} placeholder="Example: Friendly Hinglish, short sentences. Call viewers 'dosto'. Never promise returns or give medical advice." /></label>
        {!c.voice && <button className="btn mini" style={small} onClick={() => setC({ ...c, voice: VOICE })}>Start from a template</button>}
        <label>Most replies and holds per day<input type="number" min={1} max={50} value={c.daily_limit} onChange={(e) => setC({ ...c, daily_limit: +e.target.value })} /></label>
        <p className="trust" style={{ textAlign: "left", margin: 0 }}>Reading new comments costs {batch}. A reply with a link or a phone number always waits for you, even on Automatic. Provocations are never answered.</p>
        <div><div><b>Title and description of new uploads</b> <span className="credit">Uploads from the last 14 days that were not made here. 1 credit each.</span></div>
          <div className="seg" style={{ gridTemplateColumns: "1fr 1fr 1fr" }} role="group" aria-label="Title and description of new uploads">
            {VIDEO_LEVELS.map(([v, name]) => <button key={v} aria-pressed={c.video_mode === v} onClick={() => setC({ ...c, video_mode: v })}>{name}</button>)}
          </div>
          <span className="credit">Automatic updates the description and tags. A new title always waits for you.</span></div>
        <label style={{ display: "flex", gap: 8, alignItems: "center" }}><input type="checkbox" style={small} checked={c.weekly_report} onChange={(e) => setC({ ...c, weekly_report: e.target.checked })} />
          Weekly report: the one thing to fix, and a plan for the week (1 credit)</label>
        {c.last_error && <div className="err">{c.last_error}</div>}
        {c.manage_error && <div className="err">{c.manage_error}</div>}
        {msg && <div className="err" role="status">{msg}</div>}
        <div className="row"><button className="btn mini" style={small} onClick={() => save(c.enabled)}>Save</button>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn mini" style={small} disabled={busy !== null} onClick={check}>{busy !== null ? `Working… ${busy}%` : "Report now"}</button>
            {c.can_manage && <button className="btn primary mini" style={small} onClick={() => save(!c.enabled)}>{c.enabled ? "Turn comments off" : "Turn comments on"}</button>}
          </div></div>
        {c.audit && <Report r={c.audit} />}
      </div>
    </section>
  );
}

function Waiting({ title, meta, quote, reply, editable, action, onDone, path }: { title: string; meta: string; quote: string; reply: string; editable: boolean; action: string; onDone: () => void; path: string }) {
  const [text, setText] = useState(reply);
  const [err, setErr] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  async function act(what: "approve" | "reject") {
    setErr(null); setSending(true);
    try { await api(`${path}/${what}`, what === "approve" ? { reply: editable ? text : null } : {}); onDone(); }
    catch (e) { setErr((e as Error).message); setSending(false); }
  }
  return (
    <div className="line" style={{ display: "block" }}>
      <div><b>{title}</b> <span className="credit">{meta}</span></div>
      <p style={{ whiteSpace: "pre-wrap" }}>{quote}</p>
      {editable && <textarea aria-label="Reply" value={text} onChange={(e) => setText(e.target.value)} />}
      {err && <div className="err">{err}</div>}
      <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
        <button className="btn primary mini" style={small} disabled={sending} onClick={() => act("approve")}>{action}</button>
        <button className="btn mini" style={small} disabled={sending} onClick={() => act("reject")}>Ignore</button>
      </div>
    </div>
  );
}

function VideoText({ t, onDone }: { t: any; onDone: () => void }) {
  const [title, setTitle] = useState<string>(t.new.title);
  const [description, setDescription] = useState<string>(t.new.description);
  const [err, setErr] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  async function act(what: "approve" | "reject") {
    setErr(null); setSending(true);
    try { await api(`/manage/videos/${t.id}/${what}`, what === "approve" ? { title, description } : {}); onDone(); }
    catch (e) { setErr((e as Error).message); setSending(false); }
  }
  return (
    <div className="line" style={{ display: "block" }}>
      <div><b>New text for a video</b> <a className="credit" href={`https://www.youtube.com/watch?v=${t.video_id}`} target="_blank" rel="noreferrer">{t.old.title}</a></div>
      <label>Title<input value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} /></label>
      <label>Description<textarea rows={6} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
      <details><summary className="credit" style={{ cursor: "pointer" }}>Show what is there now</summary><p className="hint" style={{ whiteSpace: "pre-wrap" }}>{t.old.description}</p></details>
      {(err || t.error) && <div className="err">{err || t.error}</div>}
      <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
        <button className="btn primary mini" style={small} disabled={sending} onClick={() => act("approve")}>Update on YouTube</button>
        <button className="btn mini" style={small} disabled={sending} onClick={() => act("reject")}>Ignore</button>
      </div>
    </div>
  );
}

export default function Manage() {
  const [data, setData] = useState<any | null>(null);
  const [inbox, setInbox] = useState<any | null>(null);
  const loadInbox = useCallback(() => { api("/manage/inbox").then(setInbox).catch(() => undefined); }, []);
  const load = useCallback(() => { api("/manage").then(setData).catch((e) => { if (e.status === 401) window.location.href = "/"; }); }, []);
  useEffect(() => { load(); loadInbox(); const t = setInterval(loadInbox, 60000); return () => clearInterval(t); }, [load, loadInbox]);
  if (!data) return <p className="sub">Loading…</p>;
  const batch = `${data.batch_credits} credit per ${data.batch_size} comments`;
  const waiting = inbox ? inbox.comments.filter((x: any) => x.status === "pending" || x.status === "failed") : [];
  const handled = inbox ? inbox.comments.filter((x: any) => x.status === "done") : [];
  return (
    <div className="dash">
      <div className="row"><div className="brand"><span className="logo" />Channel manager</div><div style={{ display: "flex", gap: 8 }}><a className="btn mini" style={small} href="/tools">Creator tools</a><a className="btn mini" style={small} href="/studio">← Studio</a></div></div>
      <section className="card">
        <h2>Waiting for you</h2>
        <p className="hint">Nothing here is sent or hidden until you approve it.</p>
        <div className="stack">
          {inbox && inbox.videos_waiting > 0 && <a className="btn" href="/autopilot">{inbox.videos_waiting} video(s) waiting for review →</a>}
          {waiting.map((x: any) => <Waiting key={x.id + x.status} path={`/manage/comments/${x.id}`} title={x.author || "Viewer"}
            meta={`${x.category}${x.error ? ` · ${x.error}` : ""}`} quote={x.text} reply={x.reply} editable={x.action === "reply"}
            action={x.action === "reply" ? "Post reply" : "Hold on YouTube"} onDone={loadInbox} />)}
          {inbox && inbox.emails.map((m: any) => <Waiting key={m.id} path={`/manage/emails/${m.id}`} title={m.from} meta={`email · ${m.subject}`}
            quote={m.received} reply={m.reply} editable action="Send email" onDone={loadInbox} />)}
          {inbox && inbox.video_texts.map((t: any) => <VideoText key={t.id + t.old.title + t.old.description.length} t={t} onDone={loadInbox} />)}
          {inbox && waiting.length + inbox.emails.length + inbox.video_texts.length === 0 && <p className="hint">Nothing is waiting.</p>}
        </div>
      </section>
      {data.channels.length === 0 && <section className="card"><p className="hint">Connect a YouTube channel in Studio first.</p><a className="btn primary" href="/studio">Open Studio</a></section>}
      {data.channels.map((c: any) => <Channel key={c.channel_id} initial={c} batch={batch} onSaved={load} />)}
      <section className="card"><h2>Email</h2><p className="hint">Replies to your mailbox are set up separately: send automatically, ask you first, or save a draft.</p><a className="btn" href="/automations">Set up the inbox assistant</a></section>
      {handled.length > 0 && <section className="card"><h2>Done in the last 7 days</h2>
        {handled.map((x: any) => <details key={x.id} className="line" style={{ display: "block" }}><summary style={{ cursor: "pointer" }}><b>{x.action === "reply" ? "replied" : "held"}</b> · {x.author}</summary><p>{x.text}</p>{x.reply && <p className="hint">{x.reply}</p>}</details>)}</section>}
    </div>
  );
}
