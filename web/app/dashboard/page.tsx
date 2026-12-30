"use client";
import { useEffect, useState } from "react";
import { api, signOut } from "../api";
import BuyCredits from "./BuyCredits";
import { APP_NAME } from "../brand";

type Item = { step: string; provider: string; paid: boolean; credits: number; note: string; verified: boolean };
type Plan = { total_credits: number; items: Item[]; disclaimer: string };
type Me = { name: string; email: string | null; credits: number; is_admin?: boolean; connected: { provider: string; name: string }[] };
const LANGS: [string, string][] = [["en", "English"], ["hi", "हिन्दी"], ["bn", "বাংলা"], ["pa", "ਪੰਜਾਬੀ"], ["ta", "தமிழ்"], ["te", "తెలుగు"], ["mr", "मराठी"], ["gu", "ગુજરાતી"], ["kn", "ಕನ್ನಡ"], ["ml", "മലയാളം"]];

export default function Dashboard() {
  const [me, setMe] = useState<Me | null>(null);
  const [minutes, setMinutes] = useState(8);
  const [language, setLanguage] = useState("hi");
  const [mode, setMode] = useState("balanced");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => { api<Me>("/me").then(setMe).catch(() => (window.location.href = "/")); }, []);
  useEffect(() => {
    const t = setTimeout(() => api<Plan>("/cost-preview", { minutes, language, mode }).then(setPlan).catch((e) => setMsg(e.message)), 200);
    return () => clearTimeout(t);
  }, [minutes, language, mode]);

  if (!me) return <p className="sub">Loading…</p>;
  return (
    <div className="dash">
      <div className="row"><div className="brand"><span className="logo" />{APP_NAME}</div>
        <a className="btn primary mini" href="/studio">Open Studio →</a>
        {me.is_admin && <a className="btn mini" href="/admin">Admin</a>}
        <div className="credit">Hi {me.name || me.email || "creator"} · <b>{me.credits}</b> credits <button className="btn mini" style={{ width: "auto", marginLeft: 8 }} onClick={signOut}>Sign out</button></div></div>
      <section className="card">
        <h2>New video</h2><p className="hint">See exactly what each step costs before anything runs.</p>
        <div className="stack">
          <label>Length: {minutes} min (max 30)<input type="range" min={1} max={30} value={minutes} onChange={(e) => setMinutes(+e.target.value)} /></label>
          <label>Language<select value={language} onChange={(e) => setLanguage(e.target.value)}>{LANGS.map(([c, n]) => <option key={c} value={c}>{n}</option>)}</select></label>
          <div className="seg" role="group" aria-label="Quality mode">{[["free", "Free"], ["balanced", "Balanced"], ["best", "Best"]].map(([k, n]) => <button key={k} aria-pressed={mode === k} onClick={() => setMode(k)}>{n}</button>)}</div>
        </div>
        {plan && <div style={{ marginTop: 18 }}>
          {plan.items.map((i) => <div className="line" key={i.step}><div><b style={{ textTransform: "capitalize" }}>{i.step}</b> · {i.provider}{i.note && <small>{i.note}</small>}</div>
            <div><span className={`chip ${i.paid ? "paid" : "free"}`}>{i.paid ? `PAID · ${i.credits}` : "FREE"}</span></div></div>)}
          <div className="row" style={{ marginTop: 16 }}><div><div className="credit">Total</div><div className="total">{plan.total_credits} credits</div></div>
            <a className="btn primary" style={{ width: "auto", padding: "14px 28px" }} href="/studio">Start in Studio →</a></div>
          <p className="trust">{plan.disclaimer}</p>
        </div>}
        {msg && <div className="err" style={{ marginTop: 12 }} role="status">{msg}</div>}
      </section>
      <BuyCredits onDone={() => api<Me>("/me").then(setMe)} />
    </div>
  );
}
