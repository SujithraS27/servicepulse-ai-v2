import React, { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, ClipboardList, RotateCcw } from "lucide-react";
import { api } from "../api/client";
import { Badge, Card, ErrorState, LoadingState } from "../components/ui";

interface AdvisorOption {
  advisor_id: number;
  dealership_id: number;
  name: string;
  experience_years: number;
}

interface WorklistItem {
  customer_id: number;
  customer_name: string;
  dealership_id: number;
  dealership_name: string;
  recommended_action: string;
  display_action: string;
  segment: string;
  risk_category: string;
  consent_channels: string;
  simulated_net_value: number;
  never_offered_manager_review: string;
  advisor_review_tag: string;
  contact_allowed: boolean;
  block_reason: string;
  workflow_status: string;
  assigned_advisor_id: number | null;
  assigned_advisor_name: string;
  advisor_note: string;
  updated_at: string | null;
}

interface WorklistResponse {
  disclosure: string;
  view_mode: "eligible" | "non_contact_review";
  total: number;
  page: number;
  page_size: number;
  summary: {
    eligible_contact_count: number;
    non_contact_never_offered_review_count: number;
    never_offered_in_eligible_count: number;
    declined_job_advisor_review_count: number;
    assigned_count: number;
    unassigned_count: number;
    advisor_daily_capacity: number;
    status_counts: Record<string, number>;
  };
  advisors: AdvisorOption[];
  valid_statuses: string[];
  items: WorklistItem[];
}

export const PilotControlRoomPage: React.FC = () => {
  const [viewMode, setViewMode] = useState<"eligible" | "non_contact_review">("eligible");
  const [dealershipId, setDealershipId] = useState<string>("all");
  const [actionFilter, setActionFilter] = useState<string>("all");
  const [reviewFilter, setReviewFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [search, setSearch] = useState<string>("");
  const [page, setPage] = useState<number>(1);

  const [data, setData] = useState<WorklistResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [draftEdits, setDraftEdits] = useState<Record<number, { status: string; advisorId: string; note: string }>>({});

  const load = () => {
    setError(null);
    const qs = new URLSearchParams({
      view_mode: viewMode,
      page: String(page),
      page_size: "12",
    });
    if (dealershipId !== "all") qs.set("dealership_id", dealershipId);
    if (actionFilter !== "all") qs.set("action", actionFilter);
    if (reviewFilter !== "all") qs.set("review_filter", reviewFilter);
    if (statusFilter !== "all" && viewMode === "eligible") qs.set("workflow_status", statusFilter);
    if (search.trim()) qs.set("search", search.trim());

    api
      .get<WorklistResponse>(`/pilot-control-room/worklist?${qs.toString()}`)
      .then((res) => {
        setData(res);
        const initDrafts: Record<number, { status: string; advisorId: string; note: string }> = {};
        for (const it of res.items) {
          initDrafts[it.customer_id] = {
            status: it.workflow_status,
            advisorId: it.assigned_advisor_id ? String(it.assigned_advisor_id) : "",
            note: it.advisor_note || "",
          };
        }
        setDraftEdits(initDrafts);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Error"));
  };

  useEffect(() => {
    load();
  }, [viewMode, dealershipId, actionFilter, reviewFilter, statusFilter, page]);

  const handleSave = async (item: WorklistItem) => {
    const draft = draftEdits[item.customer_id];
    if (!draft) return;
    setSavingId(item.customer_id);
    setToast(null);
    try {
      await api.post(`/pilot-control-room/worklist/${item.customer_id}/status`, {
        workflow_status: draft.status,
        assigned_advisor_id: draft.advisorId ? Number(draft.advisorId) : null,
        advisor_note: draft.note,
      });
      setToast(`Saved sandbox state for Customer #${item.customer_id} (no real message or CRM task created).`);
      load();
    } catch (e) {
      setToast(e instanceof Error ? e.message : "Update blocked");
    } finally {
      setSavingId(null);
    }
  };

  const handleReset = async () => {
    const confirmed = window.confirm(
      "Reset all sandboxed Advisor Worklist statuses, assignments, and notes back to Pending? Original database records will not be affected."
    );
    if (!confirmed) return;
    setToast(null);
    try {
      await api.post("/pilot-control-room/worklist/reset", {});
      setToast("Sandbox worklist state reset to Pending defaults.");
      setPage(1);
      load();
    } catch (e) {
      setToast(e instanceof Error ? e.message : "Reset failed");
    }
  };

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <LoadingState message="Loading sandboxed Advisor Worklist..." />;

  const totalPages = Math.max(1, Math.ceil(data.total / 12));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-50 flex items-center gap-2">
            <ClipboardList className="h-5 w-5 text-cyan-400" /> Pilot Control Room — Advisor Worklist
          </h1>
          <p className="text-sm text-amber-300 mt-0.5">{data.disclosure}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="cyan">Checkpoint 1 · Synthetic Data</Badge>
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20"
          >
            <RotateCcw className="h-3.5 w-3.5" /> Reset Sandbox
          </button>
        </div>
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
        <div className="rounded-lg bg-navy-900/80 border border-navy-700/60 p-3">
          <div className="text-slate-400 uppercase text-[11px]">Eligible Contact Queue</div>
          <div className="text-lg font-mono font-semibold text-cyan-300 mt-1">
            {data.summary.eligible_contact_count.toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-400">Cap: {data.summary.advisor_daily_capacity} calls/day/dealer</div>
        </div>
        <div className="rounded-lg bg-navy-900/80 border border-navy-700/60 p-3">
          <div className="text-slate-400 uppercase text-[11px]">Assigned / Unassigned</div>
          <div className="text-lg font-mono font-semibold text-slate-100 mt-1">
            {data.summary.assigned_count.toLocaleString()} / {data.summary.unassigned_count.toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-400">Dealership-scoped advisors</div>
        </div>
        <div className="rounded-lg bg-navy-900/80 border border-navy-700/60 p-3">
          <div className="text-slate-400 uppercase text-[11px]">Never-Offered (Eligible)</div>
          <div className="text-lg font-mono font-semibold text-amber-300 mt-1">
            {data.summary.never_offered_in_eligible_count.toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-400">Tagged Manager review</div>
        </div>
        <div className="rounded-lg bg-navy-900/80 border border-navy-700/60 p-3">
          <div className="text-slate-400 uppercase text-[11px]">Never-Offered (Blocked)</div>
          <div className="text-lg font-mono font-semibold text-rose-300 mt-1">
            {data.summary.non_contact_never_offered_review_count.toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-400">Review-only; contact blocked</div>
        </div>
        <div className="rounded-lg bg-navy-900/80 border border-navy-700/60 p-3">
          <div className="text-slate-400 uppercase text-[11px]">Declined Jobs (Eligible)</div>
          <div className="text-lg font-mono font-semibold text-teal-300 mt-1">
            {data.summary.declined_job_advisor_review_count.toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-400">Tagged Advisor review</div>
        </div>
      </div>

      {/* View Mode Tabs & Filters */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex gap-2 text-xs">
            <button
              type="button"
              onClick={() => {
                setViewMode("eligible");
                setPage(1);
              }}
              className={`rounded-lg border px-3 py-1.5 font-medium ${
                viewMode === "eligible"
                  ? "border-cyan-400 bg-cyan-500/15 text-cyan-200"
                  : "border-navy-600 bg-navy-950 text-slate-300"
              }`}
            >
              Eligible Contact Worklist ({data.summary.eligible_contact_count.toLocaleString()})
            </button>
            <button
              type="button"
              onClick={() => {
                setViewMode("non_contact_review");
                setPage(1);
              }}
              className={`rounded-lg border px-3 py-1.5 font-medium ${
                viewMode === "non_contact_review"
                  ? "border-amber-400 bg-amber-500/15 text-amber-200"
                  : "border-navy-600 bg-navy-950 text-slate-300"
              }`}
            >
              Non-Contact Manager Review ({data.summary.non_contact_never_offered_review_count.toLocaleString()})
            </button>
          </div>
          {toast && <div className="text-xs text-cyan-300">{toast}</div>}
        </div>

        <div className="flex flex-wrap gap-2 text-xs">
          <select
            value={dealershipId}
            onChange={(e) => {
              setDealershipId(e.target.value);
              setPage(1);
            }}
            className="rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 text-slate-200"
          >
            <option value="all">All Dealerships</option>
            <option value="1">Apex Metro Motors</option>
            <option value="2">Harborview Auto Care</option>
            <option value="3">Summit Valley Service</option>
            <option value="4">Crestline Automotive</option>
            <option value="5">Central Park Dealership</option>
          </select>

          <select
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value);
              setPage(1);
            }}
            className="rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 text-slate-200"
          >
            <option value="all">All Actions</option>
            <option value="proof_flex_slot">Proof + Flexible Slot</option>
            <option value="discount">Discount ($25)</option>
            <option value="reminder">Reminder Only</option>
            <option value="advisor_call">Advisor Call</option>
          </select>

          <select
            value={reviewFilter}
            onChange={(e) => {
              setReviewFilter(e.target.value);
              setPage(1);
            }}
            className="rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 text-slate-200"
          >
            <option value="all">All Review Tags</option>
            <option value="never_offered">Never offered → Manager</option>
            <option value="declined_job">Declined job → Advisor review</option>
          </select>

          {viewMode === "eligible" && (
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 text-slate-200"
            >
              <option value="all">All Sandbox Statuses</option>
              {data.valid_statuses.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          )}

          <div className="flex gap-1.5 ml-auto">
            <input
              type="text"
              placeholder="Search ID or name..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 text-slate-200"
            />
            <button
              type="button"
              onClick={() => {
                setPage(1);
                load();
              }}
              className="rounded border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-cyan-200 hover:bg-cyan-500/25"
            >
              Filter
            </button>
          </div>
        </div>
      </Card>

      {/* Worklist Table */}
      <Card className="overflow-hidden">
        <div className="table-wrapper" tabIndex={0} role="region" aria-label="Pilot Advisor Worklist Table">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-navy-600 uppercase text-slate-400">
              <tr>
                <th className="px-3 py-2.5">Customer &amp; Dealership</th>
                <th className="px-3 py-2.5">Action / Sim. NV</th>
                <th className="px-3 py-2.5">Consent</th>
                <th className="px-3 py-2.5">Review Routing Tags</th>
                <th className="px-3 py-2.5">Advisor (Same Dealer)</th>
                <th className="px-3 py-2.5">Sandbox Workflow</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-navy-700/60">
              {data.items.map((item) => {
                const dealerAdvisors = data.advisors.filter((a) => a.dealership_id === item.dealership_id);
                const draft = draftEdits[item.customer_id] || {
                  status: item.workflow_status,
                  advisorId: item.assigned_advisor_id ? String(item.assigned_advisor_id) : "",
                  note: item.advisor_note || "",
                };
                return (
                  <tr key={item.customer_id} className="hover:bg-navy-800/40 align-top">
                    <td className="px-3 py-2.5">
                      <div className="font-medium text-slate-100">{item.customer_name}</div>
                      <div className="text-[11px] text-slate-400">
                        #{item.customer_id} · {item.dealership_name}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {item.segment} · Risk: {item.risk_category}
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge variant={item.contact_allowed ? "teal" : "high"}>{item.display_action}</Badge>
                      <div className="font-mono text-slate-200 mt-1">${item.simulated_net_value.toFixed(2)}</div>
                    </td>
                    <td className="px-3 py-2.5 text-slate-300">{item.consent_channels}</td>
                    <td className="px-3 py-2.5 space-y-1">
                      {item.never_offered_manager_review && (
                        <div className="rounded bg-amber-500/10 border border-amber-500/30 px-2 py-0.5 text-[11px] text-amber-300">
                          {item.never_offered_manager_review}
                        </div>
                      )}
                      {item.advisor_review_tag && (
                        <div className="rounded bg-cyan-500/10 border border-cyan-500/30 px-2 py-0.5 text-[11px] text-cyan-300">
                          {item.advisor_review_tag}
                        </div>
                      )}
                      {!item.never_offered_manager_review && !item.advisor_review_tag && (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      {item.contact_allowed ? (
                        <select
                          value={draft.advisorId}
                          onChange={(e) =>
                            setDraftEdits((prev) => ({
                              ...prev,
                              [item.customer_id]: { ...draft, advisorId: e.target.value },
                            }))
                          }
                          className="rounded border border-navy-600 bg-navy-950 px-2 py-1 text-slate-200"
                        >
                          <option value="">Unassigned</option>
                          {dealerAdvisors.map((a) => (
                            <option key={a.advisor_id} value={String(a.advisor_id)}>
                              {a.name}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="text-slate-400">Unassigned (Contact Blocked)</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      {item.contact_allowed ? (
                        <div className="flex flex-col gap-1.5">
                          <div className="flex items-center gap-1.5">
                            <select
                              value={draft.status}
                              onChange={(e) =>
                                setDraftEdits((prev) => ({
                                  ...prev,
                                  [item.customer_id]: { ...draft, status: e.target.value },
                                }))
                              }
                              className="rounded border border-navy-600 bg-navy-950 px-2 py-1 text-slate-200"
                            >
                              {data.valid_statuses.map((s) => (
                                <option key={s} value={s}>
                                  {s}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              disabled={savingId === item.customer_id}
                              onClick={() => handleSave(item)}
                              className="rounded bg-cyan-500/20 border border-cyan-500/40 px-2.5 py-1 text-cyan-200 hover:bg-cyan-500/30 disabled:opacity-40"
                            >
                              {savingId === item.customer_id ? "Saving..." : "Save"}
                            </button>
                          </div>
                          <input
                            type="text"
                            placeholder="Sandbox note..."
                            value={draft.note}
                            onChange={(e) =>
                              setDraftEdits((prev) => ({
                                ...prev,
                                [item.customer_id]: { ...draft, note: e.target.value },
                              }))
                            }
                            className="rounded border border-navy-700 bg-navy-950 px-2 py-1 text-[11px] text-slate-300"
                          />
                        </div>
                      ) : (
                        <div className="space-y-1">
                          <Badge variant="high">Blocked (Review Only)</Badge>
                          <div className="text-[11px] text-rose-300">{item.block_reason}</div>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="flex items-center justify-between px-4 py-3 border-t border-navy-700/60 text-xs text-slate-400">
          <span>
            Showing page {data.page} of {totalPages} ({data.total.toLocaleString()} records)
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded border border-navy-600 px-2.5 py-1 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" /> Prev
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="inline-flex items-center gap-1 rounded border border-navy-600 px-2.5 py-1 disabled:opacity-40"
            >
              Next <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </Card>
    </div>
  );
};
