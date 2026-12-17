"use client";
import { useState } from "react";
import { api } from "../api";

export default function Forgot() {
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    try { await api("/auth/forgot", { email: String(new FormData(e.currentTarget).get("email")) }); setSent(true); }
    catch (x) { setErr((x as Error).message); }
  }
  return (
    <section className="card" style={{ maxWidth: 420, width: "100%" }}>
      <h2>Forgot your password?</h2>
      {sent ? <p className="hint">If an account exists for that email, a reset link is on its way. It expires in 30 minutes.</p> : <>
        <p className="hint">Enter your email and we'll send a reset link.</p>
        <form className="stack" onSubmit={submit}>
          <label>Email<input name="email" type="email" required autoComplete="email" /></label>
          {err && <div className="err" role="alert">{err}</div>}
          <button className="btn primary">Send reset link</button></form></>}
      <p className="trust"><a href="/" style={{ color: "var(--mute)" }}>← Back to sign in</a></p>
    </section>
  );
}
