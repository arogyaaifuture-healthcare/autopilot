"use client";
import { useCallback, useEffect, useState } from "react";
import { API, api, signOut } from "../api";
import { APP_NAME } from "../brand";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Me = { email: string | null; email_verified: boolean; connected: { id: string; provider: string; name: string }[] };
const ERRORS: Record<string, string> = {
  youtube_other_account: "To allow uploads, choose a channel from a Google account you have already connected.",
  instagram_other_account: "You already have a different Instagram account connected. Disconnect it first, then connect the new one.",
  youtube_failed: "We couldn't connect YouTube. Please try again.", instagram_failed: "We couldn't connect Instagram. It needs a Business or Creator account.",
  youtube_denied: "YouTube connection was cancelled.", instagram_denied: "Instagram connection was cancelled.",
};
const NAME: Record<string, string> = { google: "YouTube (Google)", instagram: "Instagram" };

export default function Settings() {
  const [me, setMe] = useState<Me | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [confirm, setConfirm] = useState("");
  const [mergeToken, setMergeToken] = useState<string | null>(null);
  const [newEmail, setNewEmail] = useState("");
  const [keys, setKeys] = useState<any[]>([]);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const load = useCallback(() => { api<Me>("/me").then(setMe).catch(() => (window.location.href = "/")); api<any[]>("/account/keys").then(setKeys).catch(() => undefined); }, []);
  useEffect(() => {
    load();
    const q = new URLSearchParams(window.location.search);
    if (q.get("error")) setMsg(ERRORS[q.get("error")!] ?? "Something went wrong. Please try again.");
    if (q.get("merge")) setMergeToken(q.get("merge"));
  }, [load]);
  const run = async (fn: () => Promise<unknown>, ok: string) => { setMsg(null); try { await fn(); setMsg(ok); load(); } catch (e) { setMsg((e as Error).message); } };
  if (!me) return <p className="sub">Loading…</p>;
  const has = (p: string) => me.connected.some((c) => c.provider === p);
  return (
    <div className="dash">
      <div className="row"><div className="brand"><span className="logo" />Account</div><a className="btn mini" style={{ width: "auto" }} href="/studio">← Studio</a></div>
      {msg && <div className="err" role="status">{msg}</div>}

      {mergeToken && <section className="card" style={{ borderColor: "var(--accent2)" }}><h2>Merge accounts?</h2>
        <p className="hint">The account you just connected already exists in {APP_NAME} as a separate account (for example you signed up with Instagram earlier). Merging moves its videos, scripts, credits and connections into this account, then removes the duplicate.</p>
        <div className="row"><button className="btn mini" style={{ width: "auto" }} onClick={() => { setMergeToken(null); window.history.replaceState({}, "", "/settings"); }}>Not now</button>
          <button className="btn primary mini" style={{ width: "auto" }} onClick={() => run(async () => { await api("/auth/merge", { token: mergeToken }); setMergeToken(null); window.history.replaceState({}, "", "/settings"); }, "Accounts merged.")}>Yes, merge them</button></div></section>}

      <section className="card"><h2>Email</h2>
        {me.email ? <><p className="hint">{me.email} {me.email_verified ? "· confirmed ✓" : "· not confirmed"}</p>
          {!me.email_verified && <button className="btn mini" style={{ width: "auto" }} onClick={() => run(() => api("/auth/verify/resend", {}), "Confirmation email sent.")}>Resend confirmation</button>}</>
          : <><p className="hint">You signed in with a social account, so we have no email for you yet. Add one to receive Autopilot reports and to recover your account.</p>
            <div className="stack"><input type="email" placeholder="you@example.com" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
              <button className="btn primary mini" style={{ width: "auto" }} disabled={!newEmail} onClick={() => run(() => api("/auth/add-email", { email: newEmail }), "Check your inbox to confirm the email.")}>Add email</button></div></>}
      </section>

      <section className="card"><h2>Connected accounts</h2>
        <p className="hint">One {APP_NAME} account can connect your YouTube and Instagram even if they use different email addresses.</p>
        {me.connected.map((c) => (
          <div className="line" key={c.id}><div><b>{NAME[c.provider]}</b><small>{c.name || "Connected"}</small></div>
            <button className="btn mini" style={{ width: "auto" }} onClick={() => run(() => api(`/auth/disconnect/${c.provider}?account_id=${c.id}`, {}), "Disconnected.")}>Disconnect</button></div>))}
        <div className="row" style={{ marginTop: 10 }}>
          <a className="btn primary mini" style={{ width: "auto" }} href={`${API}/auth/google/start`}>{has("google") ? "Add another YouTube channel" : "Connect YouTube"}</a>
          {!has("instagram") && <a className="btn primary mini" style={{ width: "auto" }} href={`${API}/auth/instagram/start`}>Connect Instagram</a>}</div>
        {has("google") && has("instagram") && <p className="trust" style={{ textAlign: "left" }}>Both are connected to this one account.</p>}
      </section>

      <section className="card"><h2>Your own API keys (optional)</h2>
        <p className="hint">Bring your own key and that step costs you 0 credits: you pay the provider directly. Keys are stored encrypted.</p>
        {keys.map((k) => <div className="line" key={k.provider}><div><b>{k.label}</b><small>{k.connected ? `Connected ${k.masked}` : `Using ${APP_NAME}'s`}</small></div>
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            {k.connected ? <button className="btn mini" style={{ width: "auto" }} onClick={() => run(() => fetch(`${API}/account/keys/${k.provider}`, { method: "DELETE", credentials: "include" }), "Key removed.")}>Remove</button>
              : <><input style={{ width: 150, padding: 8 }} placeholder="Paste key" type="password" value={draft[k.provider] ?? ""} onChange={(e) => setDraft({ ...draft, [k.provider]: e.target.value })} />
                <button className="btn mini" style={{ width: "auto" }} disabled={(draft[k.provider] ?? "").length < 8} onClick={() => run(async () => { await fetch(`${API}/account/keys/${k.provider}`, { method: "PUT", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: draft[k.provider] }) }).then(async (r) => { if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Could not save"); }); setDraft({ ...draft, [k.provider]: "" }); }, "Key saved.")}>Save</button></>}</div></div>)}
      </section>

      <section className="card"><h2>Delete account</h2>
        <p className="hint">Permanently deletes your account, videos, scripts, automations and credits. This can't be undone.</p>
        <div className="stack"><input aria-label="Type DELETE to confirm" placeholder="Type DELETE" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          <button className="btn" disabled={confirm !== "DELETE"} onClick={() => run(async () => { await api("/auth/delete-account", { confirm }); window.location.href = "/"; }, "")}>Delete my account</button></div></section>
      <button className="btn" onClick={signOut}>Sign out</button>
    </div>
  );
}
