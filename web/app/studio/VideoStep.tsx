"use client";
import { useCallback, useEffect, useState } from "react";
import { API, api, pollJob } from "../api";

/* eslint-disable @typescript-eslint/no-explicit-any */
type ScriptRow = { id: string; title: string | null; language: string; minutes: number };
const MOODS: [string, string][] = [["off", "No music"], ["calm", "Calm"], ["uplift", "Uplifting"], ["dark", "Dark"], ["library", "My licensed tracks"]];

export default function VideoStep({ scripts, onChanged, onNext }: { scripts: ScriptRow[]; onChanged: () => void; onNext: () => void }) {
  const [scriptId, setScriptId] = useState(scripts[0]?.id ?? "");
  const [format, setFormat] = useState<"landscape" | "portrait">("landscape");
  const [resolution, setResolution] = useState(1080);
  const [provider, setProvider] = useState("auto");
  const [voices, setVoices] = useState<any[]>([]);
  const [voiceId, setVoiceId] = useState("");
  const [mood, setMood] = useState("calm");
  const [style, setStyle] = useState("cinematic");
  const [ai, setAi] = useState(false);
  const [clips, setClips] = useState(0);
  const [plan, setPlan] = useState<any>(null);
  const [planErr, setPlanErr] = useState<string | null>(null);
  const [videos, setVideos] = useState<any[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [prog, setProg] = useState(0);
  const [err, setErr] = useState<string | null>(null);

  const body = { script_id: scriptId, format, resolution, voice_provider: provider, voice_id: voiceId, music_mood: mood, style, ai_fallback: ai, ai_clips: clips };
  const loadVideos = useCallback(async () => { const v: any[] = await api("/studio/videos"); setVideos(v); return v; }, []);
  useEffect(() => { loadVideos().then((v) => v[0] && setCurrent(v[0].id)).catch(() => undefined); }, [loadVideos]);
  useEffect(() => {
    if (!scriptId) return;
    setPlanErr(null);
    api("/studio/videos/cost", body).then(setPlan).catch((e) => { setPlan(null); setPlanErr(e.message); });
  }, [scriptId, format, resolution, provider, voiceId, mood, style, ai, clips]); // eslint-disable-line react-hooks/exhaustive-deps
  const vp = plan?.voice_provider;
  const vl = plan?.language;
  useEffect(() => { if (vp) { setVoiceId(""); api<any[]>(`/studio/voices?provider=${vp}&lang=${vl}`).then(setVoices).catch(() => setVoices([])); } }, [vp, vl]);

  async function create() {
    setErr(null); setBusy(true); setProg(0);
    try {
      const j: any = await api("/studio/videos", body);
      if (j.id) { const r: any = await pollJob(j.id, setProg); await loadVideos(); setCurrent(r.video_id); }
      onChanged();
    } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  }

  const cur = videos.find((v) => v.id === current);
  const voice = voices.find((v) => v.id === voiceId);
  const seg = (opts: [string, string][], val: string, set: (v: string) => void, label: string) => (
    <div className="seg" role="group" aria-label={label} style={{ gridTemplateColumns: `repeat(${opts.length},1fr)` }}>{opts.map(([k, n]) => <button key={k} aria-pressed={val === k} onClick={() => set(k)}>{n}</button>)}</div>);
  return (
    <section className="card">
      <h2>Create the video</h2>
      <p className="hint">Voice, footage, captions, music and effects are generated from your approved script.</p>
      {scripts.length === 0 ? <p className="hint">Approve a script first.</p> : (
        <div className="stack">
          <label>Script<select value={scriptId} onChange={(e) => setScriptId(e.target.value)}>{scripts.map((s) => <option key={s.id} value={s.id}>{s.title || "Untitled"} · {s.minutes} min</option>)}</select></label>
          {seg([["landscape", "▭ YouTube 16:9"], ["portrait", "▯ Shorts / Reels 9:16"]], format, (v) => setFormat(v as any), "Format")}
          {seg([["1080", "1080p"], ["720", "720p"]], String(resolution), (v) => setResolution(+v), "Resolution")}
          {seg([["cinematic", "🎬 Cinematic look"], ["clean", "Clean"]], style, setStyle, "Style")}
          <div className="credit">Voice</div>
          {seg([["auto", "Auto (best value)"], ["elevenlabs", "ElevenLabs"], ["sarvam", "Sarvam"], ["google", "Google"]], provider, setProvider, "Voice provider")}
          {voices.length > 0
            ? <label>Speaker<select value={voiceId} onChange={(e) => setVoiceId(e.target.value)}><option value="">Default</option>{voices.map((v) => <option key={v.id} value={v.id}>{v.name}{v.labels?.accent ? ` · ${v.labels.accent}` : ""}</option>)}</select></label>
            : <label>Voice ID<input value={voiceId} onChange={(e) => setVoiceId(e.target.value)} placeholder="Leave empty for the server default" /></label>}
          {voice?.preview_url && <audio controls src={voice.preview_url} style={{ width: "100%" }} />}
          <label>Background music<select value={mood} onChange={(e) => setMood(e.target.value)}>{MOODS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></label>
          <div className="credit">If no free footage is found for a scene</div>
          <label style={{ display: "flex", gap: 10, alignItems: "flex-start" }}><input type="checkbox" style={{ width: "auto", marginTop: 3 }} checked={ai} disabled={plan?.ai?.images_available === false} onChange={(e) => setAi(e.target.checked)} />
            <span>Generate an image with AI{plan?.ai?.images_available === false ? " (not set up on this server yet)" : ` (${plan?.ai?.credits_per_image ?? 0} credits each, only for scenes that need it)`}</span></label>
          <label>AI video clips for up to <b>{clips}</b> scenes ({plan?.ai?.credits_per_clip ?? 0} credits per {plan?.ai?.clip_seconds ?? 5}s clip){plan?.ai?.clips_available === false ? " (not set up on this server yet)" : ""}
            <input type="range" min={0} max={Math.min(plan?.ai?.scenes ?? 0, 40)} value={clips} disabled={plan?.ai?.clips_available === false} onChange={(e) => setClips(+e.target.value)} /></label>
          {plan?.visuals_order && <p className="trust" style={{ textAlign: "left", margin: 0 }}>Footage order: {plan.visuals_order.join(" → ")}. You only pay for what is actually generated; the rest is refunded.</p>}
          {planErr && <div className="err" role="alert">{planErr}</div>}
          {plan && <div>{plan.items.map((i: any) => <div className="line" key={i.step}><div><b style={{ textTransform: "capitalize" }}>{i.step}</b> · {i.provider}{i.note && <small>{i.note}</small>}</div>
            <span className={`chip ${i.paid ? "paid" : "free"}`}>{i.byok ? "YOUR KEY" : i.paid ? `PAID · ${i.credits}` : "FREE"}</span></div>)}
            {plan.ai.max_credits > 0 && <div className="line"><div><b>AI visuals</b> · up to<small>Reserved now, unused part refunded</small></div><span className="chip paid">PAID · ≤{plan.ai.max_credits}</span></div>}
            <div className="row" style={{ marginTop: 14 }}><div><div className="credit">Total (maximum)</div><div className="total">{plan.total_credits} credits</div></div>
              <button className="btn primary" style={{ width: "auto", padding: "14px 28px" }} disabled={busy} onClick={create}>{busy ? "Creating…" : "Create video"}</button></div></div>}
          {busy && <div><div className="progress"><i style={{ width: `${Math.max(prog, 6)}%` }} className="shimmer" /></div><p className="hint">{prog}% · This takes a few minutes. You can leave this page open. Credits are refunded if it fails.</p></div>}
          {err && <div className="err" role="alert">{err}</div>}
        </div>)}

      {cur && <div style={{ marginTop: 22 }}>
        <h2 style={{ fontSize: 18 }}>{cur.title}</h2>
        {cur.files_removed ? <div className="err">This video&apos;s file was deleted to free space. Its title and YouTube link are kept.</div> : <>
        <video key={cur.id} controls playsInline crossOrigin="use-credentials" poster={`${API}/studio/videos/${cur.id}/poster`} src={`${API}/studio/videos/${cur.id}/file`}
          style={{ width: "100%", maxHeight: 520, borderRadius: 14, background: "#000", marginTop: 8 }} />
        <div className="row" style={{ marginTop: 10 }}>
          <span className="credit">{cur.by_source && Object.keys(cur.by_source).length ? Object.entries(cur.by_source).map(([k, n]) => `${n}× ${k.replace(/_/g, " ")}`).join(", ") + " · " : ""}{Math.round(cur.duration)}s · {cur.format === "portrait" ? "9:16" : "16:9"} · {cur.resolution}p · {(cur.size_bytes / 1048576).toFixed(1)} MB</span>
          <span><a className="btn mini" style={{ width: "auto", display: "inline-flex" }} href={`${API}/studio/videos/${cur.id}/file`} download>Download MP4</a>{" "}
            <a className="btn mini" style={{ width: "auto", display: "inline-flex" }} href={`${API}/studio/videos/${cur.id}/captions`} download>Captions .srt</a></span></div>
        {cur.expires_at && <p className="trust">Kept until {new Date(cur.expires_at).toLocaleDateString()}. Download it if you want to keep it.</p>}
        </>}
        {cur.attributions?.length > 0 && <p className="trust">Stock footage from {[...new Set(cur.attributions.map((a: any) => a.source || "Pexels"))].join(" and ")}: {cur.attributions.slice(0, 8).map((a: any, i: number) => <span key={i}><a style={{ color: "var(--mute)" }} href={a.author_url || a.url} target="_blank" rel="noreferrer">{a.author || "video"}</a>{i < Math.min(cur.attributions.length, 8) - 1 ? ", " : ""}</span>)}</p>}
        <button className="btn primary" style={{ marginTop: 12 }} onClick={onNext}>Next: title, thumbnail &amp; publish →</button>
        <p className="trust">If your voice or visuals look realistic and are AI-generated, label the video as altered/synthetic when you upload it to YouTube.</p>
      </div>}
      {videos.length > 1 && <div style={{ marginTop: 14 }}><div className="credit">Your videos</div><div className="steps">{videos.map((v) => <button key={v.id} className="pill" style={{ cursor: "pointer", color: "var(--ink)" }} onClick={() => setCurrent(v.id)}>{v.title} · {Math.round(v.duration)}s</button>)}</div></div>}
    </section>
  );
}
