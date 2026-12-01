export type Json = Record<string, any>;

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
export const setToken = (t: string | null) => { accessToken = t; };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  return fetch(`/api/v1${path}`, { ...init, headers, credentials: "same-origin" });
}

export async function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    const r = await fetch("/api/v1/auth/refresh", { method: "POST", credentials: "same-origin" });
    if (!r.ok) { accessToken = null; return false; }
    accessToken = (await r.json()).access_token;
    return true;
  })().finally(() => { refreshing = null; });
  return refreshing;
}

export async function api<T = any>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  let r = await raw(path, init);
  if (r.status === 401 && retry && accessToken && !path.startsWith("/auth/") && (await refreshSession())) {
    r = await raw(path, init);
  }
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    const d = body.detail;
    throw new ApiError(r.status, typeof d === "string" ? d : Array.isArray(d) ? d.map((x: Json) => x.msg).join("; ") : r.statusText);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}

export const post = <T = any>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
export const put = <T = any>(path: string, body: unknown) => api<T>(path, { method: "PUT", body: JSON.stringify(body) });
export const del = <T = any>(path: string) => api<T>(path, { method: "DELETE" });
export const upload = <T = any>(path: string, file: File) => {
  const f = new FormData();
  f.append("file", file);
  return api<T>(path, { method: "POST", body: f });
};
