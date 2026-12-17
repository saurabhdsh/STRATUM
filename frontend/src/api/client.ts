import type { paths } from "./schema";

/** Every path used by the UI must exist in the backend OpenAPI contract (compile-time check). */
export type ApiPath = keyof paths;

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown, public correlationId?: string) {
    super(message);
  }
}

const TOKEN_KEY = "stratum.token";
export const auth = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

type Params = Record<string, string | number | boolean | undefined | null>;

export function url(path: ApiPath, pathParams: Record<string, string> = {}, query?: Params): string {
  let p = path as string;
  for (const [k, v] of Object.entries(pathParams)) p = p.replace(`{${k}}`, encodeURIComponent(v));
  if (/{\w+}/.test(p)) throw new Error(`Missing path parameter in ${p}`);
  const qs = query ? Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join("&") : "";
  return qs ? `${p}?${qs}` : p;
}

async function request<T>(method: string, u: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  const t = auth.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  const res = await fetch(u, { method, headers, body: payload });
  if (res.status === 401) { auth.clear(); if (!location.pathname.startsWith("/login")) location.assign("/login"); }
  if (!res.ok) {
    let err: { error?: { code?: string; message?: string; details?: unknown; correlation_id?: string }; detail?: unknown } = {};
    try { err = await res.json(); } catch { /* non-JSON error */ }
    throw new ApiError(res.status, err.error?.code ?? "http_error", err.error?.message ?? `Request failed (${res.status})`, err.error?.details ?? err.detail,
      err.error?.correlation_id ?? res.headers.get("x-correlation-id") ?? undefined);
  }
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") ?? "";
  return (ct.includes("json") ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T = any>(path: ApiPath, p?: Record<string, string>, q?: Params) => request<T>("GET", url(path, p, q)),
  post: <T = any>(path: ApiPath, p?: Record<string, string>, body?: unknown, q?: Params) => request<T>("POST", url(path, p, q), body ?? {}),
  put: <T = any>(path: ApiPath, p?: Record<string, string>, body?: unknown) => request<T>("PUT", url(path, p), body ?? {}),
  patch: <T = any>(path: ApiPath, p?: Record<string, string>, body?: unknown) => request<T>("PATCH", url(path, p), body ?? {}),
  del: <T = any>(path: ApiPath, p?: Record<string, string>) => request<T>("DELETE", url(path, p)),
  /** Authenticated file download (exports enforce the same permissions server-side). */
  async download(path: ApiPath, p: Record<string, string>, filename: string, q?: Params) {
    const res = await fetch(url(path, p, q), { headers: { Authorization: `Bearer ${auth.get() ?? ""}` } });
    if (!res.ok) throw new ApiError(res.status, "download_failed", `Download failed (${res.status})`);
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    URL.revokeObjectURL(a.href);
  },
};
