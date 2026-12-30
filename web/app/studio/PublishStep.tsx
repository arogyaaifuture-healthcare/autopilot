"use client";
import { useCallback, useEffect, useState } from "react";
import { API, api, pollJob } from "../api";
import UploadNotice from "../UploadNotice";

/* eslint-disable @typescript-eslint/no-explicit-any */
const CATEGORIES: [string, string][] = [["27", "Education"], ["28", "Science & Technology"], ["24", "Entertainment"], ["22", "People & Blogs"], ["26", "How-to & Style"], ["25", "News & Politics"]];

export default function PublishStep({ onChanged }: { onChanged: () => void }) {
  const [videos, setVideos] = useState<any[]>([]);
  const [vid, setVid] = useState("");
  const [yt, setYt] = useState<{ connected: boolean; can_upload: boolean } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [prog, setProg] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [tags, setTags] = useState("");
  const [hooks, setHooks] = useState<string[]>(["", "", ""]);
  const [aiThumb, setAiThumb] = useState(false);
  const [thumb, setThumb] = useState<string>("");
  const [privacy, setPrivacy] = useState("private");
  const [when, setWhen] = useState("");
  const [category, setCategory] = useState("27");
  const [synthetic, setSynthetic] = useState(true);
  const [kids, setKids] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [ig, setIg] = useState<{ connected: boolean; can_publish: boolean; username: string | null } | null>(null);
  const [caption, setCaption] = useState("");
  const [igConfirm, setIgConfirm] = useState(false);

  const load = useCallback(async (keep?: string) => {
    const v: any[] = await api("/studio/videos");
    setVideos(v);
    const id = keep || (v[0]?.id ?? "");
    setVid((cur) => cur || id);
    return v;
  }, []);
  useEffect(() => { load().catch(() => undefined); api<any>("/studio/youtube/status").then(setYt).catch(() => undefined); api<any>("/studio/instagram/status").then(setIg).catch(() => undefined); }, [load]);

  const cur = videos.find((v) => v.id === vid);
  useEffect(() => {   // when SEO arrives (or the video changes) prefill the editable fields
    if (!cur) return;
    setTitle(cur.seo?.titles?.[0]?.text ?? cur.title ?? "");
    setDesc(cur.seo?.description ?? "");
    setTags((cur.seo?.tags ?? []).join(", "));
    setHooks(cur.seo?.thumbnail_hooks ?? ["", "", ""]);
    setThumb(cur.thumbnails?.[0] ?? "");
    setConfirm(false); setIgConfirm(false);
    setCaption(`${cur.seo?.titles?.[0]?.text ?? cur.title ?? ""}\n\n${(cur.seo?.hashtags ?? []).join(" ")}`.trim());
  }, [cur?.id, cur?.seo, cur?.thumbnails?.length]); // eslint-disable-line react-hooks/exhaustive-deps

  async function task(label: string, start: () => Promise<any>) {
    setErr(null); setBusy(label); setProg(0);
    try { const s = await start(); if (s.id) await pollJob(s.id, setProg); await load(vid); onChanged(); }
    catch (e) { setErr((e as Error).message); }
    setBusy(null);
  }
  const publish = () => task("Uploading to YouTube", () => api(`/studio/videos/${vid}/upload`, {
    title, description: desc, tags: tags.split(",").map((t) => t.trim()).filter(Boolean), privacy, publish_at: when ? new Date(when).toISOString() : null,
    category_id: category, synthetic, made_for_kids: kids, thumbnail: thumb || null,
  })).then(() => setConfirm(false));

  const publishIg = () => task("Posting to Instagram", () => api(`/studio/videos/${vid}/instagram`, { caption, share_to_feed: true })).then(() => setIgConfirm(false));
  if (!videos.length) return <section className="card"><h2>Publish</h2><p className="hint">Create a video first.</p></section>;
  return (
    <div className="stack">
      {videos.length > 1 && <label>Video<select value={vid} onChange={(e) => setVid(e.target.value)}>{videos.map((v) => <option key={v.id} value={v.id}>{v.title} · {Math.round(v.duration)}s</option>)}</select></label>}
      {busy && <div className="card"><b>{busy}…</b><div className="progress"><i className="shimmer" style={{ width: `${Math.max(prog, 8)}%` }} /></div></div>}
      {err && <div className="err" role="alert">{err}</div>}
      <UploadNotice />
      {cur?.files_removed && <div className="err">This video&apos;s file was deleted to free space, so it can&apos;t be published again. Make the video again if you need it.</div>}

      <section className="card">
        <div className="row"><div><h2>1 · Title, description &amp; tags</h2><p className="hint">Written in the video's language. Chapters and credits are added for you.</p></div>
          <button className="btn primary mini" style={{ width: "auto" }} disabled={!!busy} onClick={() => task("Writing your title and description", () => api(`/studio/videos/${vid}/seo`, {}))}>{cur?.seo ? "Regenerate · 1 credit" : "Generate · 1 credit"}</button></div>
        {cur?.seo && <div className="stack">
          <div><div className="credit">Title options (tap to use)</div><div className="steps">{cur.seo.titles.map((t: any) => <button key={t.text} className="pill" title={t.angle} style={{ cursor: "pointer", color: "var(--ink)", textAlign: "left" }} onClick={() => setTitle(t.text)}>{t.text}</button>)}</div></div>
          <label>Title ({title.length}/100)<input value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} /></label>
          <label>Description<textarea style={{ minHeight: 220 }} value={desc} onChange={(e) => setDesc(e.target.value)} /></label>
          <label>Tags (comma separated)<input value={tags} onChange={(e) => setTags(e.target.value)} /></label>
          {cur.seo.pinned_comment && <p className="trust" style={{ textAlign: "left" }}>Suggested pinned comment: {cur.seo.pinned_comment}</p>}
        </div>}
      </section>

      <section className="card">
        <h2>2 · Thumbnail</h2>
        {cur?.format !== "landscape" ? <p className="hint">Shorts and Reels use a frame from the video, so no custom thumbnail is needed.</p> : <>
          <p className="hint">Three free designs from your video's frames{cur?.seo ? "" : " (generate the title first for suggested hooks)"}. Optionally add one AI-made background.</p>
          <div className="stack">{[0, 1, 2].map((i) => <label key={i}>Hook {i + 1}<input value={hooks[i] ?? ""} maxLength={40} onChange={(e) => setHooks(hooks.map((h, k) => (k === i ? e.target.value : h)))} placeholder="Max 4 words" /></label>)}
            <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: "auto" }} checked={aiThumb} onChange={(e) => setAiThumb(e.target.checked)} />Add one AI-generated background variant (paid)</label>
            <button className="btn mini" style={{ width: "auto" }} disabled={!!busy} onClick={() => task("Designing thumbnails", () => api(`/studio/videos/${vid}/thumbnails`, { hooks: hooks.filter(Boolean), ai: aiThumb }))}>{cur?.thumbnails?.length ? "Redo thumbnails" : "Make thumbnails"}</button></div>
          {cur?.thumbnails?.length > 0 && <div className="grid2" style={{ marginTop: 14 }}>{cur.thumbnails.map((t: string, i: number) => (
            <button key={t} aria-pressed={thumb === t} onClick={() => setThumb(t)} style={{ border: thumb === t ? "2px solid var(--ok)" : "1px solid var(--line)", borderRadius: 12, padding: 0, overflow: "hidden", background: "none", cursor: "pointer" }}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={`${API}/studio/videos/${vid}/thumb/${i}?v=${cur.thumbnails.length}`} crossOrigin="use-credentials" alt={`Thumbnail option ${i + 1}`} style={{ width: "100%", display: "block" }} /></button>))}</div>}
        </>}
      </section>

      <section className="card">
        <h2>3 · Publish to YouTube</h2>
        {cur?.youtube && <div className="err" style={{ borderColor: "var(--ok)", background: "rgba(46,230,166,.1)", color: "#bff7e3", marginBottom: 12 }}>✓ Uploaded ({cur.youtube.privacy}{cur.youtube.publish_at ? `, scheduled for ${new Date(cur.youtube.publish_at).toLocaleString()}` : ""}). <a style={{ color: "#fff" }} href={cur.youtube.url} target="_blank" rel="noreferrer">{cur.youtube.url}</a></div>}
        {yt && !yt.connected && <a className="btn primary" href={`${API}/auth/google/start`}>▶ Connect YouTube</a>}
        {yt?.connected && !yt.can_upload && <><p className="hint">To upload, YouTube needs your one-time permission. We ask only now, and only for uploading.</p><a className="btn primary" href={`${API}/auth/google/upload/start`}>Allow uploads</a></>}
        {yt?.can_upload && <div className="stack">
          <label>Visibility<select value={privacy} onChange={(e) => setPrivacy(e.target.value)}><option value="private">Private (recommended: review first)</option><option value="unlisted">Unlisted</option><option value="public">Public</option></select></label>
          <label>Schedule (optional, uploads as private then goes live)<input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></label>
          <label>Category<select value={category} onChange={(e) => setCategory(e.target.value)}>{CATEGORIES.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></label>
          <label style={{ display: "flex", gap: 10, alignItems: "flex-start" }}><input type="checkbox" style={{ width: "auto", marginTop: 3 }} checked={synthetic} onChange={(e) => setSynthetic(e.target.checked)} /><span>This video contains realistic AI-generated voice or visuals (YouTube asks creators to disclose this)</span></label>
          <label style={{ display: "flex", gap: 10, alignItems: "flex-start" }}><input type="checkbox" style={{ width: "auto", marginTop: 3 }} checked={kids} onChange={(e) => setKids(e.target.checked)} /><span>This video is made for kids</span></label>
          {!confirm ? <button className="btn primary" disabled={!!busy || !title} onClick={() => setConfirm(true)}>Review &amp; publish</button>
            : <div className="err" style={{ borderColor: "var(--accent2)", background: "rgba(124,92,255,.12)", color: "#e6defc" }}><b>Upload “{title}” as {when ? "scheduled" : privacy}?</b> Nothing is posted until you confirm.
              <div className="row" style={{ marginTop: 10 }}><button className="btn mini" style={{ width: "auto" }} onClick={() => setConfirm(false)}>Go back</button><button className="btn primary mini" style={{ width: "auto" }} disabled={!!busy} onClick={publish}>Yes, upload now</button></div></div>}
          <p className="trust" style={{ textAlign: "left" }}>Custom thumbnails may need a verified YouTube channel.</p>
        </div>}
      </section>

      {cur?.format === "portrait" && <section className="card">
        <h2>4 · Post as an Instagram Reel</h2>
        {cur?.instagram && <div className="err" style={{ borderColor: "var(--ok)", background: "rgba(46,230,166,.1)", color: "#bff7e3", marginBottom: 12 }}>✓ Posted. <a style={{ color: "#fff" }} href={cur.instagram.permalink} target="_blank" rel="noreferrer">{cur.instagram.permalink}</a></div>}
        {ig && !ig.connected && <a className="btn primary" href={`${API}/auth/instagram/start`}>◎ Connect Instagram</a>}
        {ig?.connected && !ig.can_publish && <><p className="hint">Reconnect Instagram and allow publishing.</p><a className="btn primary" href={`${API}/auth/instagram/start`}>Reconnect Instagram</a></>}
        {ig?.can_publish && <div className="stack">
          <p className="hint">Posting as @{ig.username}. Needs a Business or Creator account.</p>
          <label>Caption ({caption.length}/2200)<textarea value={caption} maxLength={2200} onChange={(e) => setCaption(e.target.value)} /></label>
          {!igConfirm ? <button className="btn primary" disabled={!!busy} onClick={() => setIgConfirm(true)}>Review &amp; post</button>
            : <div className="err" style={{ borderColor: "var(--accent2)", background: "rgba(124,92,255,.12)", color: "#e6defc" }}><b>Post this Reel to @{ig.username}?</b> Nothing is posted until you confirm.
              <div className="row" style={{ marginTop: 10 }}><button className="btn mini" style={{ width: "auto" }} onClick={() => setIgConfirm(false)}>Go back</button><button className="btn primary mini" style={{ width: "auto" }} disabled={!!busy} onClick={publishIg}>Yes, post now</button></div></div>}
        </div>}
      </section>}
    </div>
  );
}
