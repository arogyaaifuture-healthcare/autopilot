"use client";
import { useCallback, useEffect, useState } from "react";
import { API, api } from "../api";
import UploadNotice from "../UploadNotice";
import type { Channel } from "../ChannelPicker";

/* eslint-disable @typescript-eslint/no-explicit-any */
const TZ = ["Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "Europe/Berlin", "America/New_York", "America/Chicago", "America/Los_Angeles", "Australia/Sydney", "UTC"];
const LANGS: [string, string][] = [["en", "English"], ["hi", "हिन्दी"], ["bn", "বাংলা"], ["pa", "ਪੰਜਾਬੀ"], ["ta", "தமிழ்"], ["te", "తెలుగు"], ["mr", "मराठी"], ["gu", "ગુજરાતી"], ["kn", "ಕನ್ನಡ"], ["ml", "മലയാളം"]];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const BLANK = { name: "My channel", tz: "Asia/Kolkata", start_time: "07:00", publish_time: "08:00", days: [0, 1, 2, 3, 4, 5, 6], enabled: false,
  config: { language: "hi", minutes: 8, content: "long", approval: false, channel_id: "", format: "landscape", resolution: 1080, targets: ["youtube"], privacy: "public", max_credits_per_run: 100, music_mood: "calm", style: "cinematic",
    voice_provider: "auto", voice_id: "", mode: "balanced", ai_fallback: false, ai_clips: 0, topic_strategy: "top_score", notify_email: true, platform: null } };

function Editor({ initial, onSaved }: { initial: any; onSaved: () => void }) {
  const [p, setP] = useState<any>(initial);
  const [msg, setMsg] = useState<string | null>(null);
  const [ready, setReady] = useState<any[]>(initial.readiness ?? []);
  const set = (k: string, v: any) => setP((x: any) => ({ ...x, [k]: v }));
  const cfg = (k: string, v: any) => setP((x: any) => ({ ...x, config: { ...x.config, [k]: v } }));
  const c = p.config;
  const content: string = c.content ?? (c.format === "portrait" ? "shorts" : "long");
  const [channels, setChannels] = useState<Channel[]>([]);
  useEffect(() => { api<Channel[]>("/studio/channels").then(setChannels).catch(() => undefined); }, []);
  const chooseContent = (k: string) => setP((x: any) => ({ ...x, config: { ...x.config, content: k, format: k === "shorts" ? "portrait" : "landscape",
    targets: k === "long" ? x.config.targets.filter((t: string) => t !== "instagram") : x.config.targets } }));
  async function review(id: string, action: "approve" | "reject") {
    try { await api(`/automation/runs/${id}/${action}`, {}); setMsg(action === "approve" ? "Approved. Publishing now or at your chosen time." : "Not publishing this one."); onSaved(); }
    catch (e) { setMsg((e as Error).message); }
  }
  useEffect(() => { const t = setTimeout(() => api<any[]>("/automation/autopilot/readiness", { ...p, publish_time: p.publish_time || null }).then(setReady).catch(() => undefined), 300); return () => clearTimeout(t); }, [JSON.stringify(c.targets), c.platform, c.channel_id, c.max_credits_per_run]); // eslint-disable-line react-hooks/exhaustive-deps
  const body = (enabled: boolean) => ({ name: p.name, tz: p.tz, start_time: p.start_time, publish_time: p.publish_time || null, days: p.days, config: c, enabled });
  async function save(enabled: boolean) {
    setMsg(null);
    try {
      if (p.id) await fetch(`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/automation/autopilot/${p.id}`, { method: "PUT", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body(enabled)) }).then(async (r) => { if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Could not save"); });
      else await api("/automation/autopilot", body(enabled));
      setMsg(enabled ? "Autopilot is ON." : "Saved."); onSaved();
    } catch (e) { setMsg((e as Error).message); }
  }
  const toggleTarget = (t: string) => cfg("targets", c.targets.includes(t) ? c.targets.filter((x: string) => x !== t) : [...c.targets, t]);
  const pill = (on: boolean, label: string, click: () => void) => <button key={label} aria-pressed={on} className="pill" style={{ cursor: "pointer", color: "var(--ink)", borderColor: on ? "var(--accent2)" : undefined, background: on ? "rgba(124,92,255,.25)" : undefined }} onClick={click}>{label}</button>;
  return (
    <section className="card">
      <div className="row"><div><h2>{p.id ? p.name : "Create your Autopilot"}</h2><p className="hint">Every run: analyse your channel → pick a trending topic → write → make the video → title &amp; thumbnail → publish → email you a report. No clicks, unless you turn on approval.</p></div>
        {p.id && <span className={`chip ${p.enabled ? "free" : "paid"}`}>{p.enabled ? "ON" : "OFF"}</span>}</div>
      <div className="stack">
        {channels.length > 0 && <label>YouTube channel<select value={c.channel_id ?? ""} onChange={(e) => cfg("channel_id", e.target.value)}>
          <option value="">Whichever is selected in Studio</option>{channels.filter((x) => x.channel_id).map((x) => <option key={x.id} value={x.channel_id}>{x.title}</option>)}</select></label>}
        <label>What to make<select value={content} onChange={(e) => chooseContent(e.target.value)}><option value="long">Long video (16:9)</option><option value="shorts">Short (9:16, up to 3 min)</option><option value="both">Both: long video + 1 min Short</option></select></label>
        <label>Name<input value={p.name} onChange={(e) => set("name", e.target.value)} /></label>
        <div className="grid2"><label>Start at (local time)<input type="time" value={p.start_time} onChange={(e) => set("start_time", e.target.value)} /></label>
          <label>Go live at (optional)<input type="time" value={p.publish_time ?? ""} onChange={(e) => set("publish_time", e.target.value)} /></label></div>
        <label>Timezone<select value={p.tz} onChange={(e) => set("tz", e.target.value)}>{[...new Set([p.tz, ...TZ])].map((z) => <option key={z}>{z}</option>)}</select></label>
        <div><div className="credit">Days</div><div className="steps">{DAYS.map((d, i) => pill(p.days.includes(i), d, () => set("days", p.days.includes(i) ? p.days.filter((x: number) => x !== i) : [...p.days, i].sort())))}</div></div>
        <div className="grid2"><label>Language<select value={c.language} onChange={(e) => cfg("language", e.target.value)}>{LANGS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></label>
          <label>Length: {c.minutes} min<input type="range" min={1} max={30} value={c.minutes} onChange={(e) => cfg("minutes", +e.target.value)} /></label></div>
        <div><div className="credit">Publish to</div><div className="steps">{pill(c.targets.includes("youtube"), "YouTube", () => toggleTarget("youtube"))}{pill(c.targets.includes("instagram"), "Instagram Reels (Shorts only)", () => { if (content === "long") chooseContent("shorts"); toggleTarget("instagram"); })}</div></div>
        <div className="grid2"><label>Visibility<select value={c.privacy} onChange={(e) => cfg("privacy", e.target.value)}><option value="public">Public</option><option value="unlisted">Unlisted</option><option value="private">Private</option></select></label>
          <label>Analyse<select value={c.platform ?? ""} onChange={(e) => cfg("platform", e.target.value || null)}><option value="">Automatic</option><option value="youtube">My YouTube channel</option><option value="instagram">My Instagram account</option></select></label></div>
        <div className="grid2"><label>Voice<select value={c.voice_provider} onChange={(e) => cfg("voice_provider", e.target.value)}><option value="auto">Auto (best value)</option><option value="elevenlabs">ElevenLabs</option><option value="sarvam">Sarvam</option><option value="google">Google</option></select></label>
          <label>Voice ID (optional)<input value={c.voice_id} onChange={(e) => cfg("voice_id", e.target.value)} placeholder="Default voice" /></label></div>
        <div className="grid2"><label>Music<select value={c.music_mood} onChange={(e) => cfg("music_mood", e.target.value)}>{[["off", "None"], ["calm", "Calm"], ["uplift", "Uplifting"], ["dark", "Dark"], ["library", "My tracks"]].map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></label>
          <label>Look<select value={c.style} onChange={(e) => cfg("style", e.target.value)}><option value="cinematic">Cinematic</option><option value="clean">Clean</option></select></label></div>
        <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: "auto" }} checked={c.ai_fallback} onChange={(e) => cfg("ai_fallback", e.target.checked)} />Generate AI images when no free footage is found</label>
        <label>AI video clips per run: {c.ai_clips}<input type="range" min={0} max={10} value={c.ai_clips} onChange={(e) => cfg("ai_clips", +e.target.value)} /></label>
        <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: "auto" }} checked={!!c.approval} onChange={(e) => cfg("approval", e.target.checked)} />Ask me to approve before publishing</label>
        <label>Credit budget per run<input type="number" min={1} value={c.max_credits_per_run} onChange={(e) => cfg("max_credits_per_run", +e.target.value)} /></label>
        <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: "auto" }} checked={c.notify_email} onChange={(e) => cfg("notify_email", e.target.checked)} />Email me a report after every run</label>
        {ready.length > 0 && <div><div className="credit">Before you switch it on</div>{ready.map((r) => <div className="line" key={r.label}><div>{r.ok ? "✅" : "⬜"} {r.label}</div>{!r.ok && <a className="btn mini" style={{ width: "auto" }} href={r.fix}>Fix</a>}</div>)}</div>}
        {msg && <div className="err" role="status">{msg}</div>}
        <div className="row"><button className="btn mini" style={{ width: "auto" }} onClick={() => save(p.enabled || false)}>Save</button>
          <div style={{ display: "flex", gap: 8 }}>
            {p.id && <button className="btn mini" style={{ width: "auto" }} onClick={async () => { try { await api(`/automation/autopilot/${p.id}/run-now`, {}); setMsg("Started. Watch the progress below."); onSaved(); } catch (e) { setMsg((e as Error).message); } }}>Run now (test)</button>}
            <button className="btn primary mini" style={{ width: "auto" }} onClick={() => { set("enabled", !p.enabled); save(!p.enabled); }}>{p.enabled ? "Turn off" : "Turn on"}</button></div></div>
      </div>
      {p.runs?.length > 0 && <div style={{ marginTop: 20 }}><div className="credit">Recent runs</div>{p.runs.map((r: any) => (
        <details key={r.id} className="line" style={{ display: "block" }}><summary style={{ cursor: "pointer" }}>{new Date(r.scheduled_for).toLocaleString()} · <b>{r.status}</b> · {r.credits_spent} credits{r.error ? ` · ${r.error}` : ""}</summary>
          {r.status === "review" && <div className="stack" style={{ marginTop: 8 }}>
            {(r.result?.pieces || []).map((v: any) => <video key={v.video_id} controls crossOrigin="use-credentials" style={{ width: "100%", maxHeight: 420 }} src={`${API}/studio/videos/${v.video_id}/file`} />)}
            {r.result?.claims_to_verify > 0 && <div className="err">Some claims could not be verified. Check the script in Studio before approving.</div>}
            <div className="row"><button className="btn mini" style={{ width: "auto" }} onClick={() => review(r.id, "reject")}>Don&apos;t publish</button>
              <button className="btn primary mini" style={{ width: "auto" }} onClick={() => review(r.id, "approve")}>Approve and publish</button></div></div>}
          {r.status === "waiting" && <button className="btn mini" style={{ width: "auto", marginTop: 8 }} onClick={() => review(r.id, "reject")}>Cancel scheduled post</button>}
          <div style={{ marginTop: 8 }}>{(r.steps || []).map((s: any, i: number) => <div key={i} className="credit">{s.status === "done" ? "✓" : s.status === "skipped" ? "–" : "…"} {s.step}{s.detail ? `: ${s.detail}` : ""}</div>)}
            {r.result?.youtube && <div className="credit">YouTube: <a style={{ color: "#fff" }} href={r.result.youtube} target="_blank" rel="noreferrer">{r.result.youtube}</a></div>}
            {r.result?.instagram && <div className="credit">Instagram: <a style={{ color: "#fff" }} href={r.result.instagram} target="_blank" rel="noreferrer">{r.result.instagram}</a></div>}</div></details>))}</div>}
    </section>
  );
}

export default function Autopilot() {
  const [plans, setPlans] = useState<any[] | null>(null);
  const load = useCallback(() => { api<any[]>("/automation/autopilot").then(setPlans).catch(() => (window.location.href = "/")); }, []);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);
  if (!plans) return <p className="sub">Loading…</p>;
  return (
    <div className="dash">
      <div className="row"><div className="brand"><span className="logo" />Autopilot</div><a className="btn mini" style={{ width: "auto" }} href="/studio">← Studio</a></div>
      <UploadNotice />
      {plans.map((p) => <Editor key={p.id + (p.enabled ? "1" : "0")} initial={p} onSaved={load} />)}
      {plans.length < 3 && <Editor key={`new${plans.length}`} initial={{ ...BLANK, name: plans.length ? `Plan ${plans.length + 1}` : BLANK.name }} onSaved={load} />}
    </div>
  );
}
