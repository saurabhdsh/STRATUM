import { useState } from "react";
import { api, auth, ApiError } from "../api/client";

const inputClass =
  "w-full rounded-lg border border-[#e8e8ed] bg-white px-3 py-2.5 text-[14px] text-[#1d1d1f] placeholder-[#aeaeb2] outline-none transition focus:border-[#0071e3] focus:ring-2 focus:ring-[rgba(0,113,227,0.10)]";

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
    <div className="grid min-h-full bg-[#f5f5f7] lg:grid-cols-[38%_62%]">
      {/* Left panel — matches SEAL login layout */}
      <section className="relative hidden overflow-hidden bg-[#1d1d1f] lg:flex lg:flex-col lg:justify-between">
        <img
          src="/TCS-logo-white.svg"
          alt="TCS"
          className="w-auto object-contain"
          style={{ height: 140, maxWidth: 300, alignSelf: "flex-start", paddingLeft: 24 }}
        />
        <div className="px-12 pb-12">
          <div className="text-[15px] font-semibold uppercase tracking-[0.24em] text-white/40">STRATUM</div>
          <h1 className="mt-2 text-5xl font-semibold leading-tight text-white" style={{ letterSpacing: "-0.025em" }}>
            Account<br />Intelligence
          </h1>
          <p className="mt-4 text-[15px] text-white/50">From customer intelligence to revenue acceleration.</p>
        </div>
      </section>

      {/* Right panel */}
      <section className="flex items-center justify-center bg-white p-8">
        <form className="w-full max-w-[340px] space-y-5" onSubmit={submit}>
          <div className="mb-8 lg:hidden">
            <div className="text-[13px] font-semibold uppercase tracking-[0.2em] text-[#86868b]">STRATUM AI</div>
          </div>
          <div className="mb-8">
            <h2 className="text-[28px] font-semibold text-[#1d1d1f]" style={{ letterSpacing: "-0.022em" }}>
              Sign in
            </h2>
            <p className="mt-1 text-[14px] text-[#86868b]">Use your STRATUM email and password.</p>
          </div>
          <label className="block text-[13px]">
            <span className="mb-1.5 block font-medium text-[#86868b]">Email</span>
            <input
              className={inputClass}
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="e.g. you@company.com"
              aria-label="Email"
            />
          </label>
          <label className="block text-[13px]">
            <span className="mb-1.5 block font-medium text-[#86868b]">Password</span>
            <input
              className={inputClass}
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-label="Password"
            />
          </label>
          {err && <p role="alert" className="text-[13px] text-red-600">{err}</p>}
          <button
            type="submit"
            disabled={busy}
            className="inline-flex w-full items-center justify-center rounded-lg bg-[#0071e3] px-4 py-3 text-[13px] font-medium text-white transition-all hover:bg-[#0077ed] active:bg-[#0058ae] disabled:opacity-40"
          >
            {busy ? "Signing in…" : "Sign in"}
          </button>
          <p className="text-[12px] text-[#aeaeb2]">Enterprise SSO is not configured; local accounts are used.</p>
        </form>
      </section>
    </div>
  );
}
