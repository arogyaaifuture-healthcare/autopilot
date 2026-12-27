"use client";
import { useEffect, useState } from "react";
import { api } from "../api";
import { APP_NAME } from "../brand";

type Pack = { id: string; label: string; credits: number; inr_paise: number; usd: string };
type Packs = { packs: Pack[]; razorpay: boolean; paypal: boolean };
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

const KEY = "paypalOrder";
const remember = (v: string) => { try { sessionStorage.setItem(KEY, v); } catch { /* private window */ } };
const recall = () => { try { return sessionStorage.getItem(KEY); } catch { return null; } };
const forget = () => { try { sessionStorage.removeItem(KEY); } catch { /* private window */ } };

export default function BuyCredits({ onDone }: { onDone: () => void }) {
  const [data, setData] = useState<Packs | null>(null);
  const [inIndia, setInIndia] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    api<Packs>("/billing/packs").then(setData).catch(() => undefined);
    setInIndia(["Asia/Kolkata", "Asia/Calcutta"].includes(Intl.DateTimeFormat().resolvedOptions().timeZone));
    // Coming back from PayPal. The order id is kept until PayPal gives a final answer, so a reload can retry.
    const q = new URLSearchParams(window.location.search);
    const state = q.get("paypal"), token = q.get("token");
    if (state) window.history.replaceState(null, "", window.location.pathname);
    if (state === "cancel") { forget(); setMsg("Payment cancelled. You have not been charged."); return; }
    const order = state === "return" && token ? token : recall();
    if (!order) return;
    remember(order);
    setInIndia(false);
    setMsg("Confirming your payment…");
    api<{ pending?: boolean }>("/billing/paypal/capture", { order_id: order })
      .then((r) => {
        if (r.pending) { setMsg("PayPal is still processing this payment. Credits are added as soon as it clears."); return; }
        forget(); setMsg("Payment received. Your credits have been added."); onDone();
      })
      .catch((e) => {
        const text = (e as Error).message;
        if (/not been charged|not found/i.test(text)) forget();
        setMsg(text);
      });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return null;

  async function pay(pack: string) {
    setMsg(null);
    try {
      if (!inIndia) {
        const r = await api<{ paypal: { url: string } }>("/billing/checkout", { pack, provider: "paypal" });
        window.location.assign(r.paypal.url);
        return;
      }
      const r: any = await api("/billing/checkout", { pack }); // eslint-disable-line @typescript-eslint/no-explicit-any
      if (!(await loadRazorpay()) || !window.Razorpay) throw new Error("Could not load the payment window");
      new window.Razorpay({ key: r.razorpay.key, order_id: r.razorpay.order_id, amount: r.razorpay.amount, currency: r.razorpay.currency,
        name: APP_NAME, method: { upi: true, card: false, netbanking: false, wallet: false, emi: false, paylater: false },
        handler: () => { setMsg("Payment received. Your credits appear in a few seconds."); setTimeout(onDone, 4000); } }).open();
    } catch (e) { setMsg((e as Error).message); }
  }

  const ready = inIndia ? data.razorpay : data.paypal;
  return (
    <section className="card">
      <h2>Buy credits</h2><p className="hint">{inIndia ? "Pay by UPI." : "Pay with PayPal, in US dollars."} Credits are added after the payment is confirmed. Unused credits never expire.</p>
      <div className="seg" role="group" aria-label="Where you pay from" style={{ gridTemplateColumns: "repeat(2,1fr)", marginBottom: 12 }}>
        <button aria-pressed={inIndia} onClick={() => setInIndia(true)}>India (UPI)</button>
        <button aria-pressed={!inIndia} onClick={() => setInIndia(false)}>Outside India (PayPal)</button></div>
      <div className="grid2">{data.packs.map((p) => (
        <article className="topic" key={p.id}><h3>{p.label}</h3><p>{p.credits} credits</p>
          {ready && <button className="btn primary mini" style={{ width: "100%" }} onClick={() => pay(p.id)}>{inIndia ? `UPI · ₹${(p.inr_paise / 100).toFixed(0)}` : `PayPal · $${p.usd}`}</button>}
        </article>))}</div>
      {!ready && <p className="trust">This payment method isn&apos;t set up on this server yet.</p>}
      {msg && <div className="err" style={{ marginTop: 12 }} role="status">{msg}</div>}
    </section>
  );
}
