"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { API, api } from "./api";
import { APP_NAME } from "./brand";

const HeroScene = dynamic(() => import("./HeroScene"), { ssr: false });

const ERRORS: Record<string, string> = {
  youtube_denied: "YouTube sign-in was cancelled. No changes were made.",
  youtube_failed: "We couldn't complete YouTube sign-in. Please try again.",
  youtube_not_configured: "YouTube sign-in isn't set up yet on this server.",
  youtube_permissions: "YouTube permission was not granted. Reconnect and allow the YouTube and channel-access permissions.",
  instagram_denied: "Instagram sign-in was cancelled. No changes were made.",
  instagram_failed: "We couldn't complete Instagram sign-in. Instagram needs a Business or Creator account.",
  instagram_not_configured: "Instagram sign-in isn't set up yet on this server.",
};

export default function Home() {
  const [tab, setTab] = useState<"in" | "up">("up");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const e = new URLSearchParams(window.location.search).get("error");
    if (e) setError(ERRORS[e] ?? "Sign-in failed. Please try again.");
  }, []);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true); setError(null);
    try {
      await api(tab === "up" ? "/auth/register" : "/auth/login", {
        email: String(f.get("email")), password: String(f.get("password")), name: String(f.get("name") ?? ""),
      });
      window.location.href = "/dashboard";
    } catch (err) { setError((err as Error).message); setBusy(false); }
  }

  return (
    <div className="shell">
      <section>
        <div className="brand"><span className="logo" />{APP_NAME}</div>
        <h1>Your channel, <em>on autopilot.</em></h1>
        <HeroScene />
        <p className="sub">We study what your audience loves, find what's trending, write the script in your language, and make the video. You approve every step.</p>
        <div className="steps">{["Analyze channel", "Find trends", "Script", "Voice & video", "Publish"].map((s, i) => <span className="pill rise" style={{ animationDelay: `${i * 90}ms` }} key={s}>{i + 1} · {s}</span>)}</div>
      </section>

      <section className="card tilt" aria-labelledby="t">
        <h2 id="t">{tab === "up" ? "Start creating" : "Welcome back"}</h2>
        <p className="hint">{tab === "up" ? "Free credits included. No card needed." : "Sign in to continue."}</p>
        <div className="stack">
          <a className="btn primary" href={`${API}/auth/google/start`}>▶ Continue with YouTube</a>
          <a className="btn" href={`${API}/auth/instagram/start`}>◎ Continue with Instagram</a>
        </div>
        <div className="or">or use email</div>
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === "up"} onClick={() => setTab("up")}>Create account</button>
          <button role="tab" aria-selected={tab === "in"} onClick={() => setTab("in")}>Sign in</button>
        </div>
        <form className="stack" onSubmit={submit}>
          {tab === "up" && <label>Name<input name="name" autoComplete="name" placeholder="Your name" /></label>}
          <label>Email<input name="email" type="email" required autoComplete="email" placeholder="you@example.com" /></label>
          <label>Password<input name="password" type="password" required minLength={8} autoComplete={tab === "up" ? "new-password" : "current-password"} placeholder="At least 8 characters" /></label>
          {error && <div className="err" role="alert">{error}</div>}
          {tab === "in" && <a href="/forgot" style={{ color: "var(--mute)", fontSize: 13 }}>Forgot password?</a>}
          <button className="btn primary" disabled={busy}>{busy ? "Please wait…" : tab === "up" ? "Create account" : "Sign in"}</button>
        </form>
        <p className="trust">🔒 We only read your channel to learn your style. We never post anything without your approval. Instagram needs a Business or Creator account.</p>
      </section>
    </div>
  );
}
