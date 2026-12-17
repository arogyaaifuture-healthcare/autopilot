"use client";
import { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [state, setState] = useState<"working" | "ok" | "bad">("working");
  useEffect(() => {
    const token = new URLSearchParams(window.location.search).get("token") || "";
    api("/auth/verify", { token }).then(() => setState("ok")).catch(() => setState("bad"));
  }, []);
  return (
    <section className="card" style={{ maxWidth: 420, width: "100%", textAlign: "center" }}>
      {state === "working" && <h2>Confirming your email…</h2>}
      {state === "ok" && <><h2>Email confirmed ✓</h2><p className="hint">You can now create videos.</p><a className="btn primary" href="/studio">Open Studio</a></>}
      {state === "bad" && <><h2>Link expired</h2><p className="hint">Sign in and use "Resend confirmation" on your dashboard.</p><a className="btn" href="/">Sign in</a></>}
    </section>
  );
}
