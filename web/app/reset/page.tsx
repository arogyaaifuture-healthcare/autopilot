"use client";
import { useState } from "react";
import { api } from "../api";

export default function Reset() {
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const token = new URLSearchParams(window.location.search).get("token") || "";
    try { await api("/auth/reset", { token, password: String(new FormData(e.currentTarget).get("password")) }); window.location.href = "/dashboard"; }
    catch (x) { setErr((x as Error).message); }
  }
  return (
    <section className="card" style={{ maxWidth: 420, width: "100%" }}>
      <h2>Choose a new password</h2>
      <form className="stack" onSubmit={submit}>
        <label>New password<input name="password" type="password" required minLength={8} autoComplete="new-password" placeholder="At least 8 characters" /></label>
        {err && <div className="err" role="alert">{err} <a href="/forgot" style={{ color: "#fff" }}>Request a new link</a></div>}
        <button className="btn primary">Save and sign in</button>
      </form>
    </section>
  );
}
