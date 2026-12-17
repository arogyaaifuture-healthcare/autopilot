export const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    method: body === undefined ? "GET" : "POST",
    credentials: "include",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.detail || "Something went wrong"), { status: res.status });
  return data as T;
}

export async function put<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${API}${path}`, { method: "PUT", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Could not save");
  return data as T;
}

export async function signOut() {
  await api("/auth/logout", {}).catch(() => undefined);
  window.location.href = "/";
}

export async function pollJob(id: string, onProgress: (p: number) => void): Promise<Record<string, unknown>> {
  for (;;) {
    const j = await api<{ status: string; progress: number; error: string | null; result: Record<string, unknown> }>(`/jobs/${id}`);
    onProgress(j.progress ?? 0);
    if (j.status === "done") return j.result;
    if (j.status === "failed") throw new Error(j.error || "Something went wrong");
    await new Promise((r) => setTimeout(r, 2500));
  }
}
