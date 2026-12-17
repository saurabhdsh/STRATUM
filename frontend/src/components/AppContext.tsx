import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

export type Me = { user: { id: string; email: string; full_name: string; role: string }; permissions: string[]; account_ids: string[]; sso: { configured: boolean; note: string } };
export type Account = { id: string; name: string; is_synthetic: boolean; reporting_currency: string; sub_industry?: string | null };

type Ctx = {
  me?: Me;
  accounts: Account[];
  accountId?: string;
  account?: Account;
  setAccountId: (id: string) => void;
  asOf?: string;
  setAsOf: (d?: string) => void;
  evidenceId?: string;
  openEvidence: (id?: string) => void;
  can: (perm: string) => boolean;
  askOpen: boolean;
  setAskOpen: (b: boolean) => void;
};

const AppCtx = createContext<Ctx | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/v1/auth/me") });
  const accts = useQuery({ queryKey: ["accounts"], queryFn: () => api.get<Account[]>("/api/v1/accounts"), enabled: !!me.data });
  const [accountId, setAccountIdState] = useState<string | undefined>(() => localStorage.getItem("stratum.account") ?? undefined);
  const [asOf, setAsOf] = useState<string>();
  const [evidenceId, openEvidence] = useState<string>();
  const [askOpen, setAskOpen] = useState(false);
  const accounts = accts.data ?? [];
  useEffect(() => {
    if (accounts.length && (!accountId || !accounts.some((a) => a.id === accountId))) setAccountIdState(accounts[0].id);
  }, [accounts, accountId]);
  const value = useMemo<Ctx>(() => ({
    me: me.data, accounts, accountId, account: accounts.find((a) => a.id === accountId),
    setAccountId: (id) => { localStorage.setItem("stratum.account", id); setAccountIdState(id); setAsOf(undefined); },
    asOf, setAsOf, evidenceId, openEvidence, askOpen, setAskOpen, can: (perm) => !!me.data?.permissions.includes(perm),
  }), [me.data, accounts, accountId, asOf, evidenceId, askOpen]);
  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>;
}

export function useApp() {
  const c = useContext(AppCtx);
  if (!c) throw new Error("useApp outside provider");
  return c;
}

/** Account-scoped path params helper. */
export function useAcct() {
  const { accountId } = useApp();
  return { accountId: accountId ?? "", p: { account_id: accountId ?? "" }, ready: !!accountId };
}
