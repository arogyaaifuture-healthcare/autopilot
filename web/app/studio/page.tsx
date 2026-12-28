"use client";
import { useCallback, useEffect, useState } from "react";
import { API, api, put, signOut } from "../api";
import VideoStep from "./VideoStep";
import ChannelPicker from "../ChannelPicker";
import PublishStep from "./PublishStep";
import { APP_NAME } from "../brand";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Me = { name: string; email: string | null; email_verified: boolean; credits: number; connected: { provider: string }[] };
const LANGS: [string, string][] = [["en", "English"], ["hi", "हिन्दी"], ["bn", "বাংলা"], ["pa", "ਪੰਜਾਬੀ"], ["ta", "தமிழ்"], ["te", "తెలుగు"], ["mr", "मराठी"], ["gu", "ગુજરાતી"], ["kn", "ಕನ್ನಡ"], ["ml", "മലയാളം"]];

async function runJob(id: string, onProgress: (p: number) => void): Promise<any> {
  for (;;) {
    const j: any = await api(`/jobs/${id}`);
    onProgress(j.progress ?? 0);
    if (j.status === "done") return j.result;
    if (j.status === "failed") throw new Error(j.error || "Failed");
    await new Promise((r) => setTimeout(r, 2000));
  }
}

export default function Studio() {
  const [me, setMe] = useState<Me | null>(null);
  const [step, setStep] = useState(0);
  const [channel, setChannel] = useState<any>(null);
  const [topics, setTopics] = useState<any[]>([]);
  const [topicId, setTopicId] = useState("");
  const [minutes, setMinutes] = useState(8);
  const [language, setLanguage] = useState("hi");
  const [script, setScript] = useState<any>(null);
  const [myScripts, setMyScripts] = useState<any[]>([]);
  const [myVideos, setMyVideos] = useState<any[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [prog, setProg] = useState(0);
  const [err, setErr] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [m, c, t, s, vs]: any[] = await Promise.all([api("/me"), api("/studio/channel"), api("/studio/topics"), api("/studio/scripts"), api("/studio/videos")]);
    setMe(m); setChannel(c.profile); setTopics(t); setMyScripts(s); setMyVideos(vs);
  }, []);
  useEffect(() => { refresh().catch(() => (window.location.href = "/")); }, [refresh]);

  async function task(label: string, start: () => Promise<any>, after?: (r: any) => Promise<void> | void) {
    setErr(null); setBusy(label); setProg(0);
    try {
      const s = await start();
      if (s.id) { const r = await runJob(s.id, setProg); await after?.(r); }
      await refresh();
    } catch (e) { setErr((e as Error).message); }
    setBusy(null);
  }

  const hasYT = me?.connected.some((c) => c.provider === "google");
  const hasIG = me?.connected.some((c) => c.provider === "instagram");
  const approved = topics.filter((t) => t.status === "approved");
  if (!me) return <p className="sub">Loading your studio…</p>;
  const aud = channel?.audience?.age_gender as { age: string; gender: string; pct: number }[] | undefined;

  return (
    <div className="dash">
      <div className="row"><div className="brand"><span className="logo" />{APP_NAME} Studio</div><div className="row"><div className="credit"><b>{me.credits}</b> credits</div><a className="btn mini" style={{ width: "auto" }} href="/dashboard">Buy credits</a><a className="btn mini" style={{ width: "auto" }} href="/autopilot">Autopilot</a><a className="btn mini" style={{ width: "auto" }} href="/manage">Manage</a><a className="btn mini" style={{ width: "auto" }} href="/automations">Inbox</a><a className="btn mini" style={{ width: "auto" }} href="/settings">Account</a><button className="btn mini" style={{ width: "auto" }} onClick={signOut}>Sign out</button></div></div>
      <div className="stepper" role="tablist">
        {["1 · Channel", "2 · Topics", "3 · Script", "4 · Video", "5 · Publish"].map((n, i) => (
          <button key={n} aria-current={step === i ? "step" : undefined} disabled={(i === 1 && !channel) || (i === 2 && !approved.length) || (i === 3 && !myScripts.some((s) => s.status === "approved")) || (i === 4 && !myVideos.length)} onClick={() => setStep(i)}>{n}</button>
        ))}
      </div>
      {!me.email_verified && me.email && <div className="err">Confirm your email to start creating videos. <a style={{ color: "#fff" }} href="/settings">Resend the confirmation</a></div>}
      {err && <div className="err" role="alert">{err}</div>}
      {busy && <div className="card"><b>{busy}…</b><div className="progress"><i style={{ width: `${Math.max(prog, 8)}%` }} className="shimmer" /></div><p className="hint">This can take a minute. You can leave this page open.</p></div>}

      {step === 0 && !busy && (
        <section className="card">
          <h2>Your channel</h2>
          {hasYT && <ChannelPicker onChange={() => { setScript(null); setTopicId(""); refresh(); }} />}
          {(!hasYT || !hasIG) && <><p className="hint">Connect your channel so we can learn your style and audience. We only read data. Nothing is posted without your approval.</p>
            <div className="stack">{!hasYT && <a className="btn primary" href={`${API}/auth/google/start`}>▶ Connect YouTube</a>}{!hasIG && <a className="btn" href={`${API}/auth/instagram/start`}>◎ Connect Instagram</a>}</div></>}
          {(hasYT || hasIG) && !channel && <div className="stack" style={{ marginTop: 12 }}><p className="hint">We'll read your recent posts (free, takes about a minute).</p>
            {hasYT && <button className="btn primary" onClick={() => task("Analysing your YouTube channel", () => api("/studio/channel/analyze?platform=youtube", {}))}>Analyse my YouTube channel</button>}
            {hasIG && <button className="btn" onClick={() => task("Analysing your Instagram account", () => api("/studio/channel/analyze?platform=instagram", {}))}>Analyse my Instagram account</button>}</div>}
          {channel && <div className="stack">
            <div className="row"><div><b>{channel.channel.title}</b><div className="credit">{channel.channel.subscribers.toLocaleString()} {channel.platform === "instagram" ? "followers" : "subscribers"} · {channel.metrics.video_count} {channel.platform === "instagram" ? "posts" : "videos"} analysed</div></div>
              <button className="btn mini" onClick={() => task("Re-analysing", () => api(`/studio/channel/analyze?platform=${channel.platform || "youtube"}`, {}))}>Refresh</button></div>
            <p className="sub" style={{ fontSize: 15 }}><b>{channel.insight.niche}.</b> {channel.insight.content_style}</p>
            <div className="steps">{[`${channel.metrics.uploads_per_week}/week`, `median ${channel.metrics.median_views.toLocaleString()} ${channel.platform === "instagram" ? "interactions" : "views"}`, ...(channel.platform === "instagram" ? [] : [`${channel.metrics.median_minutes} min typical`])].map((x) => <span className="pill" key={x}>{x}</span>)}</div>
            {aud?.length ? <div><div className="credit">Audience (last 90 days)</div><div className="bar" aria-label="Audience age split">{aud.map((a, i) => <span key={i} style={{ height: `${Math.min(100, a.pct * 3)}%` }} title={`${a.age} ${a.gender}: ${a.pct}%`} />)}</div></div>
              : <div className="err">Audience data isn't available yet. {channel.needs_analytics_scope && <a style={{ color: "#fff" }} href={`${API}/auth/google/start`}>Reconnect YouTube</a>} to allow analytics access, or it may need more channel views.</div>}
            <div><div className="credit">What works</div><ul>{(channel.insight.what_works || []).map((w: string) => <li key={w}>{w}</li>)}</ul></div>
            <button className="btn primary" onClick={() => setStep(1)}>Find topics →</button></div>}
        </section>
      )}

      {step === 1 && !busy && (
        <section className="card">
          <div className="row"><div><h2>Topic ideas</h2><p className="hint">Based on your channel and what's trending in your audience's region. Virality can't be guaranteed.</p></div>
            <button className="btn primary mini" onClick={() => task("Researching trends", () => api("/studio/topics/generate", { count: 8 }))}>{topics.length ? "More ideas · 2 credits" : "Find topics · 2 credits"}</button></div>
          {topics[0]?.trend_data === false && <div className="err" style={{ marginBottom: 12 }}>Live trend data wasn't available this time, so these ideas are based on your channel history only.</div>}
          <div className="grid2">{topics.map((t) => (
            <article className="topic" data-s={t.status} key={t.id}>
              <span className="score">{t.virality_score}/100 potential · {t.suggested_minutes} min</span><h3>{t.title}</h3><p>{t.angle}</p><p><b>Why now:</b> {t.why_now}</p>
              {t.risks && <p>⚠ {t.risks}</p>}
              <div className="row"><button className="btn mini" onClick={async () => { await api(`/studio/topics/${t.id}/reject`, {}); refresh(); }}>Skip</button>
                <button className="btn primary mini" onClick={async () => { await api(`/studio/topics/${t.id}/approve`, {}); setTopicId(t.id); setMinutes(Math.min(30, t.suggested_minutes || 8)); refresh(); }}>{t.status === "approved" ? "✓ Approved" : "Approve"}</button></div>
            </article>))}</div>
          {approved.length > 0 && <button className="btn primary" style={{ marginTop: 16 }} onClick={() => { setTopicId(topicId || approved[0].id); setStep(2); }}>Write script →</button>}
        </section>
      )}

      {step === 2 && !busy && (
        <section className="card">
          <h2>Script</h2>
          {!script && myScripts.length > 0 && <div style={{ marginBottom: 14 }}><div className="credit">Your earlier scripts</div><div className="steps">{myScripts.map((s) => <button key={s.id} className="pill" style={{ cursor: "pointer", color: "var(--ink)" }} onClick={async () => setScript(await api(`/studio/scripts/${s.id}`))}>{s.title || "Untitled"} · {s.minutes}m · {s.status}</button>)}</div></div>}
          {!script && <div className="stack">
            <label>Topic<select value={topicId || approved[0]?.id} onChange={(e) => setTopicId(e.target.value)}>{approved.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select></label>
            <label>Length: {minutes} min (max 30)<input type="range" min={1} max={30} value={minutes} onChange={(e) => setMinutes(+e.target.value)} /></label>
            <label>Language<select value={language} onChange={(e) => setLanguage(e.target.value)}>{LANGS.map(([c, n]) => <option key={c} value={c}>{n}</option>)}</select></label>
            <button className="btn primary" onClick={() => task("Writing your script", () => api("/studio/scripts", { topic_id: topicId || approved[0].id, minutes, language }), async (r) => setScript(await api(`/studio/scripts/${r.script_id}`)))}>Write script · {minutes} credits (paid)</button>
            <p className="trust">Uses a premium AI writer. Credits are refunded automatically if it fails.</p></div>}
          {script && <div>
            <div className="row"><b>{script.title}</b><span className="pill">≈ {Math.round(script.est_total_seconds / 60)} of {script.minutes} min</span></div>
            {script.scenes.map((s: any, i: number) => (
              <div className="scene" key={s.n}><small>{s.section} · {s.est_seconds}s</small>
                <textarea aria-label={`Scene ${s.n} narration`} value={s.narration} disabled={script.status === "approved"} onChange={(e) => { const sc = [...script.scenes]; sc[i] = { ...s, narration: e.target.value }; setScript({ ...script, scenes: sc }); }} />
                <small>🎬 {s.visual_hint}</small></div>))}
            {script.claims_to_verify?.length > 0 && <div className="err" style={{ marginTop: 12 }}><b>Please fact-check before publishing:</b><ul>{script.claims_to_verify.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></div>}
            <p className="trust">{script.disclosure_note}</p>
            {script.status !== "approved" ? <button className="btn primary" onClick={() => task("Saving your edits", async () => { await put(`/studio/scripts/${script.id}`, script.scenes.map((s: any) => ({ n: s.n, narration: s.narration, visual_hint: s.visual_hint }))); await api(`/studio/scripts/${script.id}/approve`, {}); setScript({ ...script, status: "approved" }); return {}; })}>Approve script</button>
              : <div className="err" style={{ borderColor: "var(--ok)", background: "rgba(46,230,166,.1)", color: "#bff7e3" }}>✓ Script approved.</div>}
            {script.status === "approved" && <button className="btn primary" style={{ marginTop: 12 }} onClick={() => { refresh(); setStep(3); }}>Make the video →</button>}
          </div>}
        </section>
      )}
      {step === 3 && !busy && <VideoStep scripts={myScripts.filter((s) => s.status === "approved")} onChanged={refresh} onNext={() => setStep(4)} />}
      {step === 4 && !busy && <PublishStep onChanged={refresh} />}
    </div>
  );
}
