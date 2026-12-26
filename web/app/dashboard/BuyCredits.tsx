"use client";
import { useEffect, useState } from "react";
import { api } from "../api";

type Pack = { id: string; label: string; credits: number; inr_paise: number };
declare global { interface Window { Razorpay?: new (o: Record<string, unknown>) => { open: () => void } } }

function loadRazorpay(): Promise<boolean> {
  return new Promise((ok) => {
    if (window.Razorpay) return ok(true);
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = () => ok(true); s.onerror = () => ok(false);
    document.body.appendChild(s);
  });
}

export default function BuyCredits({ onDone }: { onDone: () => void }) {
  const [data, setData] = useState<{ packs: Pack[]; razorpay: boolean } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { api<{ packs: Pack[]; razorpay: boolean }>("/billing/packs").then(setData).catch(() => undefined); }, []);
  if (!data) return null;

  async function pay(pack: string) {
    setMsg(null);
    try {
      const r: any = await api("/billing/checkout", { pack }); // eslint-disable-line @typescript-eslint/no-explicit-any
      if (!(await loadRazorpay()) || !window.Razorpay) throw new Error("Could not load the payment window");
      new window.Razorpay({ key: r.razorpay.key, order_id: r.razorpay.order_id, amount: r.razorpay.amount, currency: r.razorpay.currency,
        name: "CreatorFlow", method: { upi: true, card: false, netbanking: false, wallet: false, emi: false, paylater: false },
        handler: () => { setMsg("Payment received. Your credits appear in a few seconds."); setTimeout(onDone, 4000); } }).open();
    } catch (e) { setMsg((e as Error).message); }
  }

  return (
    <section className="card">
      <h2>Buy credits</h2><p className="hint">Pay by UPI. Credits are added after the payment is confirmed. Unused credits never expire.</p>
      <div className="grid2">{data.packs.map((p) => (
        <article className="topic" key={p.id}><h3>{p.label}</h3><p>{p.credits} credits</p>
          {data.razorpay && <button className="btn primary mini" style={{ width: "100%" }} onClick={() => pay(p.id)}>UPI · ₹{(p.inr_paise / 100).toFixed(0)}</button>}
        </article>))}</div>
      {!data.razorpay && <p className="trust">Payments aren't configured on this server yet.</p>}
      {msg && <div className="err" style={{ marginTop: 12 }} role="status">{msg}</div>}
    </section>
  );
}
