"use client";
import { useState } from "react";
import { api, pollJob } from "../api";

/* eslint-disable @typescript-eslint/no-explicit-any */
const small = { width: "auto" } as const;

function Source({ label, value, onChange, accept }: { label: string; value: string; onChange: (v: string) => void; accept: string }) {
  return (
    <label>{label}
      <input type="file" accept={accept} onChange={(e) => e.target.files?.[0]?.text().then(onChange)} />
      <textarea rows={5} value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

function Tool({ title, hint, button, run, children, show }: { title: string; hint: string; button: string; run: (progress: (p: number) => void) => Promise<any>; children: React.ReactNode; show: (r: any) => React.ReactNode }) {
  const [out, setOut] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  async function go() {
    setErr(null); setOut(null); setBusy(0);
    try { setOut(await run(setBusy)); }
    catch (e) { if ((e as any).status === 401) window.location.href = "/"; setErr((e as Error).message); }
    setBusy(null);
  }
  return (
    <section className="card">
      <h2>{title}</h2><p className="hint">{hint}</p>
      <div className="stack">
        {children}
        <button className="btn primary mini" style={small} disabled={busy !== null} onClick={go}>{busy !== null ? "Working…" : button}</button>
        {err && <div className="err">{err}</div>}
        {out && <div className="line" style={{ display: "block" }}>{show(out)}</div>}
      </div>
    </section>
  );
}

export default function Tools() {
  const [transcript, setTranscript] = useState("");
  const [curve, setCurve] = useState("");
  const [minutes, setMinutes] = useState("");
  const [titles, setTitles] = useState("");
  const [thumb, setThumb] = useState("");
  const [handles, setHandles] = useState("");
  return (
    <div className="dash">
      <div className="row"><div className="brand"><span className="logo" />Creator tools</div><a className="btn mini" style={small} href="/manage">← Channel manager</a></div>
      <section className="card"><h2>Your transcript</h2><p className="hint">An SRT or VTT subtitle file of your recording. Used by the three tools below.</p>
        <Source label="Upload or paste" value={transcript} onChange={setTranscript} accept=".srt,.vtt,.json,.txt" /></section>
      <Tool title="Cut list" hint="Dead air, filler and restarted sentences, with times. It lists the cuts; you make them in your editor. Free." button="List the cuts"
        run={() => api("/tools/transcript", { transcript })}
        show={(r) => <><p><b>{r.edit.cuts.length} cuts, {r.edit.removed}s removed, {r.edit.result}s left</b></p><ul>{r.edit.cuts.map((c: any, i: number) => <li key={i}>{c.kind} {c.start.toFixed(2)}s to {c.end.toFixed(2)}s <span className="credit">{c.why}</span></li>)}</ul></>}>
        {null}
      </Tool>
      <Tool title="Chapters" hint="Chapter times from your pauses. Rewrite each name in your own words before pasting. Free." button="Make chapters"
        run={() => api("/tools/transcript", { transcript })}
        show={(r) => <>{!r.chapters.valid && <p className="err">YouTube needs at least 3 chapters of 10 seconds each.</p>}<pre style={{ whiteSpace: "pre-wrap" }}>{r.chapters.text}</pre></>}>
        {null}
      </Tool>
      <Tool title="Shorts inside a long video" hint="Finds moments that work on their own, with a new first line. 2 credits." button="Find Shorts"
        run={async (p) => { const j = await api<{ id: string }>("/tools/shorts", { transcript }); return pollJob(j.id, p); }}
        show={(r) => <ul>{r.shorts.map((s: any, i: number) => <li key={i}><b>{s.start} to {s.end}</b> ({s.seconds}s): {s.first_line}<div className="credit">On screen: {s.on_screen} · Loop: {s.loop} · {s.why}</div></li>)}</ul>}>
        {null}
      </Tool>
      <Tool title="Where viewers leave" hint="In YouTube Studio: a video > Analytics > Engagement > Audience retention > download. Free." button="Read the retention file"
        run={() => api("/tools/retention", { csv: curve, duration: minutes ? Number(minutes) * 60 : null, transcript })}
        show={(r) => <><p><b>Opening: {r.hook_leak}% lost ({r.hook})</b></p><ul>{r.cliffs.map((c: any, i: number) => <li key={i}>-{c.lost}% at {c.at_seconds !== null ? `${c.at_seconds}s` : `${c.position}%`} <span className="credit">{c.said}</span></li>)}</ul></>}>
        <Source label="Retention file (CSV)" value={curve} onChange={setCurve} accept=".csv,.txt" />
        <label>Video length in minutes<input type="number" min={0} step="0.1" value={minutes} onChange={(e) => setMinutes(e.target.value)} /></label>
      </Tool>
      <Tool title="Title check" hint="One title per line. Scores length and wording (made for English titles). Free." button="Check titles"
        run={() => api("/tools/titles", { titles: titles.split("\n").filter((t) => t.trim()).slice(0, 20), thumbnail: thumb })}
        show={(r) => <ul>{r.titles.map((t: any, i: number) => <li key={i}><b>{t.score}</b> · {t.title}<div className="credit">{[t.formula, ...t.notes].join(" · ")}</div></li>)}</ul>}>
        <label>Titles<textarea rows={4} value={titles} onChange={(e) => setTitles(e.target.value)} /></label>
        <label>Thumbnail words<input value={thumb} onChange={(e) => setThumb(e.target.value)} /></label>
      </Tool>
      <Tool title="What is working in your niche" hint="Name up to 5 channels. Videos are ranked by how far each beat its own channel's usual views. Free." button="Compare"
        run={() => api("/tools/competitors", { handles: handles.split(/[\s,]+/).filter(Boolean).slice(0, 5) })}
        show={(r) => <>{r.videos.length === 0 && <p className="hint">Nothing stood out.</p>}<ul>{r.videos.map((v: any, i: number) => <li key={i}><b>{v.multiple}x</b> <a href={v.url} target="_blank" rel="noreferrer">{v.title}</a><div className="credit">{v.channel} · {v.views.toLocaleString()} views · usual {v.median.toLocaleString()} · {v.formula}</div></li>)}</ul>{r.not_found.length > 0 && <p className="hint">Not found: {r.not_found.join(", ")}</p>}</>}>
        <label>Channel handles<input value={handles} placeholder="@first @second" onChange={(e) => setHandles(e.target.value)} /></label>
      </Tool>
    </div>
  );
}
