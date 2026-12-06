import React, { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Download } from "lucide-react";
import { api } from "../api/client";
import type { CustomerDetailResponse } from "../types/api";
import { Badge, Card, ErrorState, LoadingState } from "../components/ui";
import { WhyActionPanel } from "../components/WhyActionPanel";
import { fmtInt, fmtUsd } from "../utils/format";

interface RecommendationsData {
  selection_mode?: "uplift" | "rule_based";
  decision_source?: string;
  rule_reminder_fallback_count?: number;
  blocked_by_frequency_cap?: number;
  prior_contact_history_label?: string;
  frequency_cap_settings?: { max_contacts_30d: number; min_gap_days: number };
  value_breakdown?: {
    validated_arms_only_nv: number;
    provisional_arm_nv: number;
    advisor_call_nv: number;
    including_provisional_nv: number;
    provisional_share_pct: number;
  };
  action_summary: { action: string; display_action: string; count: number; total_sim_net_value: number }[];
  total: number;
  page: number;
  page_size: number;
  simulated_note: string;
  items: {
    customer_id: number;
    vehicle_id?: number;
    name: string;
    dealership_name: string;
    churn_probability: number;
    risk_category?: string;
    segment: string;
    selection_mode?: "uplift" | "rule_based";
    decision_source?: string;
    recommended_action: string;
    display_action: string;
    eligible: boolean;
    eligibility_reason?: string;
    frequency_cap_blocked?: boolean;
    consent_summary: string;
    p_book_action: number;
    p_book_reminder: number;
    expected_attendance_rate: number;
    incremental_completions: number;
    expected_contribution: number;
    contact_cost: number;
    discount_cost: number;
    estimated_incremental_net_value: number;
  }[];
}

export const RecommendationsPage: React.FC<{ role?: "manager" | "advisor" }> = ({ role = "manager" }) => {
  const [data, setData] = useState<RecommendationsData | null>(null);
  const [selectionMode, setSelectionMode] = useState<"uplift" | "rule_based">("uplift");
  const [actionFilter, setActionFilter] = useState("all");
  const [riskFilter, setRiskFilter] = useState("all");
  const [segmentFilter, setSegmentFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<CustomerDetailResponse | null>(null);
  const [capSaving, setCapSaving] = useState(false);

  const applyFrequencyCapPreset = (max30d: number, minGap: number) => {
    setCapSaving(true);
    api
      .post("/guardrails/frequency-cap", { max_contacts_30d: max30d, min_gap_days: minGap })
      .then(() => {
        setPage(1);
        load();
      })
      .catch(() => {})
      .finally(() => setCapSaving(false));
  };

  const load = () => {
    setError(null);
    const qs = new URLSearchParams({ page: String(page), page_size: "12", mode: selectionMode });
    if (actionFilter !== "all") qs.set("action", actionFilter);
    if (riskFilter !== "all") qs.set("risk_category", riskFilter);
    if (segmentFilter !== "all") qs.set("segment", segmentFilter);
    api
      .get<RecommendationsData>(`/recommendations?${qs.toString()}`)
      .then((res) => {
        setData(res);
        if (res.items.length > 0) {
          api.get<CustomerDetailResponse>(`/customers/${res.items[0].customer_id}`).then(setSelectedDetail).catch(() => {});
        } else {
          setSelectedDetail(null);
        }
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Error"));
  };

  useEffect(() => {
    load();
  }, [selectionMode, actionFilter, riskFilter, segmentFilter, page]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <LoadingState message="Loading win-back policy queue..." />;

  const totalPages = Math.max(1, Math.ceil(data.total / 12));
  const exportBlockedReason =
    data.total === 0
      ? "No matching records in current view."
      : actionFilter === "none"
        ? "Filtered to 'No Action' — suppressed rows are excluded from advisor worklists."
        : segmentFilter === "Sleeping Dogs"
          ? "Filtered to 'Sleeping Dogs' — all contact suppressed; CSV export contains 0 outreach rows."
          : null;

  const downloadWorklist = () => {
    const qsObj = new URLSearchParams({ mode: selectionMode });
    if (actionFilter !== "all") qsObj.set("action", actionFilter);
    if (riskFilter !== "all") qsObj.set("risk_category", riskFilter);
    if (segmentFilter !== "all") qsObj.set("segment", segmentFilter);
    const qs = qsObj.toString() ? `?${qsObj.toString()}` : "";
    const link = document.createElement("a");
    link.href = `/api/v2/recommendations/worklist.csv${qs}`;
    link.download = "winback_worklist.csv";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-50">Win-Back Recommendations</h1>
          <p className="text-sm text-slate-400">{data.simulated_note}</p>
          <p className="text-xs text-slate-400 mt-0.5">
            {role === "manager"
              ? "Manager view: aggregate Net Value & never-offered gap review tags enabled (Demo roles; real RBAC is roadmap · offline CSV handoff only)."
              : "Advisor view: eligible daily outreach actions only; switch to Manager role for aggregate Net Value & never-offered reviews (Demo roles; real RBAC is roadmap)."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-navy-600 bg-navy-900 p-0.5 text-xs" role="group" aria-label="Recommendation policy selector">
            <button
              type="button"
              onClick={() => {
                setPage(1);
                setSelectionMode("uplift");
              }}
              className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                selectionMode === "uplift" ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Uplift Net-Value (Primary)
            </button>
            <button
              type="button"
              onClick={() => {
                setPage(1);
                setSelectionMode("rule_based");
              }}
              className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                selectionMode === "rule_based" ? "bg-amber-500/20 text-amber-200" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Rule-Based (Deck Signal)
            </button>
          </div>
          <select
            aria-label="Filter worklist by risk tier"
            value={riskFilter}
            onChange={(e) => {
              setPage(1);
              setRiskFilter(e.target.value);
            }}
            className="rounded-lg border border-navy-600 bg-navy-900 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="all">All Risk Tiers</option>
            <option value="High">High Risk (&gt;65%)</option>
            <option value="Medium">Medium Risk (30–65%)</option>
            <option value="Low">Low Risk (&lt;30%)</option>
          </select>
          <select
            aria-label="Filter worklist by uplift segment"
            value={segmentFilter}
            onChange={(e) => {
              setPage(1);
              setSegmentFilter(e.target.value);
            }}
            className="rounded-lg border border-navy-600 bg-navy-900 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="all">All Segments</option>
            <option value="Persuadables">Persuadables</option>
            <option value="Sure Things">Sure Things</option>
            <option value="Lost Causes">Lost Causes</option>
            <option value="Sleeping Dogs">Sleeping Dogs</option>
          </select>
          <button
            type="button"
            onClick={downloadWorklist}
            disabled={exportBlockedReason !== null}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20 transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            title="Exports eligible, consent-compliant contact actions only (excludes none, Sleeping Dogs, opted-out, and >20/day advisor capacity; manager-review tags do not create CRM tasks)."
          >
            <Download className="h-3.5 w-3.5" /> Download worklist (CSV)
          </button>
          <Badge variant="cyan">{fmtInt(data.total)} matching records</Badge>
        </div>
      </div>

      {exportBlockedReason && (
        <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">
          {exportBlockedReason}
        </div>
      )}

      {/* Frequency-Cap Blocked Counter + Quick Preset Bar */}
      <Card className="p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-2.5">
          <Badge variant="high">
            Blocked by frequency cap: {fmtInt(data.blocked_by_frequency_cap ?? 0)}
          </Badge>
          <span className="text-slate-300">
            Active per-channel cap:{" "}
            <strong className="font-mono text-cyan-300">
              max {data.frequency_cap_settings?.max_contacts_30d ?? 2} / 30d
            </strong>
            , min gap{" "}
            <strong className="font-mono text-cyan-300">
              {data.frequency_cap_settings?.min_gap_days ?? 7}d
            </strong>
          </span>
          <Badge variant="muted">{data.prior_contact_history_label ?? "Synthetic prior-contact history (demo)"}</Badge>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={capSaving}
            onClick={() => applyFrequencyCapPreset(1, 14)}
            className="rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] text-amber-200 hover:bg-amber-500/20 disabled:opacity-50"
          >
            Test strict cap (1 / 14d)
          </button>
          <button
            type="button"
            disabled={capSaving}
            onClick={() => applyFrequencyCapPreset(2, 7)}
            className="rounded border border-navy-600 bg-navy-900 px-2.5 py-1 text-[11px] text-slate-300 hover:bg-navy-800 disabled:opacity-50"
          >
            Reset default (2 / 7d)
          </button>
        </div>
      </Card>

      {/* Validated vs. Provisional Arm Value Breakdown */}
      {selectionMode === "rule_based" && (data.rule_reminder_fallback_count ?? 0) > 0 && (
        <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">
          {fmtInt(data.rule_reminder_fallback_count ?? 0)} customers fell back to a reminder because the rule&apos;s action was blocked or had net value &lt;= 0.
        </div>
      )}
      {data.value_breakdown && (
        <Card className="p-4 space-y-2 border-amber-500/35">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="rounded-lg bg-navy-950/70 border border-emerald-500/30 px-3 py-2">
              <div className="text-[11px] uppercase text-emerald-300">Validated arms only (Discount + Reminder)</div>
              <div className="text-base font-mono font-semibold text-slate-100 mt-0.5">
                {role === "manager" ? fmtUsd(data.value_breakdown.validated_arms_only_nv, 0) : "Manager Only"}
              </div>
              <div className="text-[10px] text-slate-400">
                {role === "manager" ? `Advisor Call: ${fmtUsd(data.value_breakdown.advisor_call_nv, 0)}` : "Switch to Manager role"}
              </div>
            </div>
            <div className="rounded-lg bg-navy-950/70 border border-cyan-500/30 px-3 py-2">
              <div className="text-[11px] uppercase text-cyan-300">Including provisional arm</div>
              <div className="text-base font-mono font-semibold text-cyan-200 mt-0.5">
                {role === "manager" ? fmtUsd(data.value_breakdown.including_provisional_nv, 0) : "Manager Only"}
              </div>
              <div className="text-[10px] text-slate-400">
                {role === "manager" ? `Provisional arm: ${fmtUsd(data.value_breakdown.provisional_arm_nv, 0)}` : "Post-cap active queue sum"}
              </div>
            </div>
            <div className="rounded-lg bg-navy-950/70 border border-amber-500/30 px-3 py-2">
              <div className="text-[11px] uppercase text-amber-300">Provisional share %</div>
              <div className="text-base font-mono font-semibold text-amber-200 mt-0.5">
                {role === "manager" ? `${data.value_breakdown.provisional_share_pct.toFixed(1)}%` : "Manager Only"}
              </div>
              <div className="text-[10px] text-slate-400">Proof + Flexible Slot share</div>
            </div>
          </div>
          <p className="text-xs text-amber-200">
            Proof + Flexible Slot is shown as a pilot arm to be tested; its value is not yet distinguishable from zero.
          </p>
        </Card>
      )}

      {/* Action Summary Filter Cards */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {data.action_summary.map((a) => {
          const active = actionFilter === a.action;
          return (
            <button
              key={a.action}
              onClick={() => {
                setPage(1);
                setActionFilter(active ? "all" : a.action);
              }}
              className={`text-left rounded-xl border p-3.5 transition-colors ${
                active ? "border-cyan-400 bg-cyan-500/15" : "border-navy-600/70 bg-navy-900/80 hover:bg-navy-800"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="text-xs font-medium text-slate-400">{a.display_action}</div>
                {a.action === "proof_flex_slot" && <Badge variant="medium">Provisional</Badge>}
              </div>
              <div className="mt-1 text-xl font-semibold text-slate-50">{fmtInt(a.count)}</div>
              <div className="mt-1 text-xs font-mono text-teal-300">
                {role === "manager" ? `Sim. NV: ${fmtUsd(a.total_sim_net_value, 0)}` : "Manager only (aggregate NV)"}
              </div>
              {a.action === "proof_flex_slot" && (
                <p className="mt-1.5 text-[10px] leading-snug text-amber-200/90">
                  Provisional default arm (Qini AUQC ~ -3.00 +/- 9.39). Deck scenario is illustrative; model evidence for this arm is not yet distinguishable from zero. First arm the randomized pilot validates.
                </p>
              )}
            </button>
          );
        })}
      </div>

      <Card className="overflow-hidden">
        <div className="table-wrapper" tabIndex={0} role="region" aria-label="Win-Back Recommendations Table">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-navy-600 uppercase text-slate-400">
              <tr>
                <th className="px-4 py-3">Customer</th>
                <th className="px-3 py-3">Action</th>
                <th className="px-3 py-3">Consent</th>
                <th className="px-3 py-3 text-right">P(book|a)</th>
                <th className="px-3 py-3 text-right">Attend</th>
                <th className="px-3 py-3 text-right">Inc. Comp</th>
                <th className="px-3 py-3 text-right">Exp. Contrib</th>
                <th className="px-3 py-3 text-right">Contact / Disc</th>
                <th className="px-4 py-3 text-right">Sim. Net Value</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-navy-700/60">
              {data.items.map((r) => (
                <tr
                  key={r.customer_id}
                  onClick={() =>
                    api.get<CustomerDetailResponse>(`/customers/${r.customer_id}`).then(setSelectedDetail).catch(() => {})
                  }
                  className={`cursor-pointer transition-colors ${
                    selectedDetail?.customer_id === r.customer_id ? "bg-cyan-500/10" : "hover:bg-navy-800/50"
                  }`}
                >
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-slate-100">{r.name}</div>
                    <div className="text-[11px] text-slate-400">
                      #{r.customer_id} · {r.dealership_name} · {r.segment}
                    </div>
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant={r.frequency_cap_blocked ? "high" : "teal"}>{r.display_action}</Badge>
                      {r.recommended_action === "proof_flex_slot" && <Badge variant="medium">Provisional</Badge>}
                    </div>
                    <div className="mt-1 text-[10px] text-cyan-200/80">
                      {r.decision_source ?? (selectionMode === "rule_based" ? "Selected by: Rule-based table" : "Selected by: Uplift engine")}
                    </div>
                    {r.eligibility_reason && r.eligibility_reason.includes("Frequency cap reached") && (
                      <div className="mt-0.5 text-[10px] text-rose-300">{r.eligibility_reason}</div>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-slate-300">{r.consent_summary}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-slate-200">{(r.p_book_action * 100).toFixed(1)}%</td>
                  <td className="px-3 py-2.5 text-right font-mono text-slate-300">{(r.expected_attendance_rate * 100).toFixed(0)}%</td>
                  <td className="px-3 py-2.5 text-right font-mono text-emerald-300">+{r.incremental_completions.toFixed(3)}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-slate-200">{fmtUsd(r.expected_contribution)}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-amber-300">
                    ${r.contact_cost.toFixed(0)} / ${r.discount_cost.toFixed(0)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono font-semibold text-cyan-300">
                    {fmtUsd(r.estimated_incremental_net_value)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="flex items-center justify-between border-t border-navy-600/70 px-4 py-2.5 text-xs text-slate-400">
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex gap-2">
            <button
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="rounded border border-navy-600 px-2 py-1 hover:bg-navy-800 disabled:opacity-40"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="rounded border border-navy-600 px-2 py-1 hover:bg-navy-800 disabled:opacity-40"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </Card>

      {selectedDetail && (
        <Card className="p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100">
              Selected Customer Explanation: {selectedDetail.name} (#{selectedDetail.customer_id})
            </h2>
            <div className="flex items-center gap-2">
              {selectedDetail.declined_jobs.length > 0 && (
                <Badge variant="medium">Demo placeholder; real photos come from the DMS/inspection tool</Badge>
              )}
              <span className="text-xs text-slate-400">Click any row above to inspect</span>
            </div>
          </div>
          <WhyActionPanel
            detail={selectedDetail}
            selectionMode={selectionMode}
            selectedReasonOverride={
              data.items.find((it) => it.customer_id === selectedDetail.customer_id)?.eligibility_reason
            }
            selectedDisplayActionOverride={
              data.items.find((it) => it.customer_id === selectedDetail.customer_id)?.display_action
            }
          />
        </Card>
      )}
    </div>
  );
};
