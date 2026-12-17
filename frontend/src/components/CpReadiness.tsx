import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAcct } from "./AppContext";
import { Async, Badge, Card, Notice } from "./ui";

const CAT: Record<string, { label: string; cls: string }> = {
  pre_filled: { label: "Pre-filled", cls: "bg-[#dbeafe] text-[#1e40af] border border-[#93c5fd]" },
  automated: { label: "Automated", cls: "bg-[#d1fae5] text-[#065f46] border border-[#6ee7b7]" },
  required: { label: "Required", cls: "bg-[#ffedd5] text-[#9a3412] border border-[#fdba74]" },
};

const STATE: Record<string, string> = {
  ready: "ready",
  needs_action: "needs_action",
  waiting: "waiting",
  withheld: "withheld",
};

/** CP/PMO operating checklist from the whitespace-to-pipeline contract slide. */
export function CpReadiness() {
  const { accountId, p } = useAcct();
  const nav = useNavigate();
  const q = useQuery({
    queryKey: ["cp-readiness", accountId],
    queryFn: () => api.get<any>("/api/v1/accounts/{account_id}/reports/cp-readiness", p),
  });

  return (
    <Card
      title="What is pre-filled and what the CP / PMO provides"
      subtitle="CP effort is limited to validation and judgement. Live status from this account’s data."
    >
      <Async q={q}>
        {(d) => (
          <div className="space-y-3">
            <div className="flex flex-wrap gap-3 text-[11px]">
              <span className={`rounded px-2 py-0.5 font-medium ${CAT.pre_filled.cls}`}>Pre-filled — confirm/correct</span>
              <span className={`rounded px-2 py-0.5 font-medium ${CAT.automated.cls}`}>Automated — no CP action</span>
              <span className={`rounded px-2 py-0.5 font-medium ${CAT.required.cls}`}>Required — PMO/CP input</span>
              {d.summary?.required_open > 0 && (
                <Notice tone="warn">{d.summary.required_open} required item(s) still need CP/PMO action</Notice>
              )}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-left text-[13px]">
                <thead>
                  <tr className="border-b border-line text-[11px] uppercase tracking-wide text-muted">
                    <th className="py-2 pr-3 font-medium">Data item</th>
                    <th className="py-2 pr-3 font-medium">Source</th>
                    <th className="py-2 pr-3 font-medium">Status</th>
                    <th className="py-2 pr-3 font-medium">CP / PMO action</th>
                    <th className="py-2 font-medium">Account state</th>
                  </tr>
                </thead>
                <tbody>
                  {d.items.map((row: any) => {
                    const cat = CAT[row.category] ?? CAT.required;
                    return (
                      <tr key={row.key} className="border-b border-line/70 align-top">
                        <td className="py-2.5 pr-3 font-medium text-ink">
                          <button type="button" className="text-left hover:underline" onClick={() => nav(row.href)}>
                            {row.data_item}
                          </button>
                        </td>
                        <td className="py-2.5 pr-3 text-muted">{row.source}</td>
                        <td className="py-2.5 pr-3">
                          <span className={`inline-flex rounded px-1.5 py-0.5 text-[11px] font-medium ${cat.cls}`}>{cat.label}</span>
                        </td>
                        <td className="py-2.5 pr-3 text-muted">{row.cp_pmo_action}</td>
                        <td className="py-2.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge value={STATE[row.state] ?? row.state} />
                            <span className="text-[12px] text-muted">{row.detail}</span>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Async>
    </Card>
  );
}
