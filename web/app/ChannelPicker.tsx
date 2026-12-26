"use client";
import { useEffect, useState } from "react";
import { API, api } from "./api";

export type Channel = { id: string; channel_id: string; title: string; selected: boolean; can_upload: boolean };

/** Choose which connected YouTube channel Studio works on, or connect another one. */
export default function ChannelPicker({ onChange }: { onChange: () => void }) {
  const [list, setList] = useState<Channel[]>([]);
  useEffect(() => { api<Channel[]>("/studio/channels").then(setList).catch(() => undefined); }, []);
  if (!list.length) return null;
  async function select(id: string) {
    await api(`/studio/channels/${id}/select`, {});
    setList(await api<Channel[]>("/studio/channels"));
    onChange();
  }
  return (
    <div className="stack" style={{ marginBottom: 12 }}>
      <label>YouTube channel<select value={list.find((c) => c.selected)?.id ?? ""} onChange={(e) => select(e.target.value)}>
        {list.map((c) => <option key={c.id} value={c.id}>{c.title || "Unnamed channel"}</option>)}</select></label>
      <a className="btn mini" style={{ width: "auto" }} href={`${API}/auth/google/start`}>+ Add another channel</a>
    </div>
  );
}
