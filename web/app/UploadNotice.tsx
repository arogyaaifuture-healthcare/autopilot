"use client";
import { useEffect, useState } from "react";
import { api } from "./api";

// Shown until the operator sets YOUTUBE_AUDIT_PASSED=true: YouTube locks uploads from apps it has not yet audited.
export default function UploadNotice() {
  const [locked, setLocked] = useState(false);
  useEffect(() => { api<{ uploads_locked_private: boolean }>("/me").then((m) => setLocked(m.uploads_locked_private)).catch(() => undefined); }, []);
  if (!locked) return null;
  return <div className="err" role="note" style={{ borderColor: "var(--warn)", background: "rgba(255,184,77,.12)", color: "#ffe2b8" }}>
    <b>YouTube uploads stay private for now.</b> YouTube is still reviewing our app. Until it approves us, videos uploaded from here are locked as private, even if you choose Public. To publish today, download the video and upload it on YouTube yourself.
  </div>;
}
