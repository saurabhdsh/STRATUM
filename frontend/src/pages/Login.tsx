import { useState } from "react";
import { api, auth, ApiError } from "../api/client";
import { Button, Field, inputCls } from "../components/ui";

export function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string>();
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(undefined);
    try {
      const r = await api.post<{ access_token: string }>("/api/v1/auth/login", {}, { email, password });
      auth.set(r.access_token);
      location.assign("/");
    } catch (x) {
      setErr(x instanceof ApiError ? x.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="flex h-full items-center justify-center">
      <form onSubmit={submit} className="w-80 space-y-4 rounded-lg border border-line bg-panel p-6">
        <div>
          <h1 className="text-lg font-semibold">STRATUM <span className="text-accent">AI</span></h1>
          <p className="text-xs text-muted">Account Growth & Revenue Intelligence</p>
        </div>
        <Field label="Email"><input className={inputCls} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Password"><input className={inputCls} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {err && <div role="alert" className="text-xs text-absent">{err}</div>}
        <Button type="submit" variant="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
        <p className="text-[11px] text-muted">Enterprise SSO is not configured; local accounts are used.</p>
      </form>
    </main>
  );
}
