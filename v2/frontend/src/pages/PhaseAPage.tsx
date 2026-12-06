import React, { useEffect, useState } from "react";
import { BarChart, Bar, LineChart, Line, Legend, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import { Check, ChevronLeft, ChevronRight, Clock, Copy, Gauge, GitBranch, Plug } from "lucide-react";
import { api } from "../api/client";
import { Badge, Card, ErrorState, LoadingState } from "../components/ui";
import { fmtInt, fmtPct } from "../utils/format";

interface KpisResponse {
  label: string;
  wallet_share: {
    label: string;
    mean_wallet_share_pct: number;
    aggregate_ratio_pct: number;
    numerator_completed_categories: number;
    denominator_due_categories: number;
    vehicles_with_due_categories: number;
    vehicles_with_zero_or_unknown_due: number;
    definition: string;
  };
  declined_work_conversion: {
    label: string;
    total_declined_lines: number;
    converted_180d: number;
    conversion_rate_180d_pct: number;
    converted_365d: number;
    conversion_rate_365d_pct: number;
    definition: string;
  };
  consent_coverage: {
    label: string;
    denominator_customers: number;
    channels: { channel: string; granted: number; denied: number; unknown: number; denominator: number; granted_pct: number }[];
    definition: string;
  };
  opt_out_rate: {
    label: string;
    opted_out_customers: number;
    denominator_customers: number;
    opt_out_rate_pct: number;
    per_channel_breakdown: string;
    definition: string;
  };
  satisfaction_and_complaints: {
    status: string;
    csat: string;
    complaint_rate: string;
  };
}

interface TimingResponse {
  population_buckets: {
    bucket: string;
    sample_size: number;
    skip_rate_pct: number | null;
    completion_rate_pct: number | null;
    status: string;
  }[];
  risk_curve_by_days_to_due?: {
    bucket: string;
    sample_size: number;
    predicted_skip_risk_pct: number | null;
    observed_skip_rate_pct: number | null;
    status: string;
  }[];
  risk_curve_note?: string;
  total_reminder_window_pairs: number;
  bucket_note: string;
  segment_windows: {
    segment: string;
    customer_count: number;
    lag_sample_size: number;
    observed_mean_response_delay_days: number | null;
    illustrative_contact_window: string;
  }[];
  segment_label: string;
  customer_timing: {
    customer_id: number;
    segment: string;
    has_verified_lag_feature: boolean;
    mean_response_delay_days: number | null;
    best_contact_window?: string;
    best_contact_date?: string;
    best_contact_source?: string;
    label: string;
    note: string;
  } | null;
}

interface PlaybookResponse {
  label: string;
  precedence_note: string;
  signal_definitions: {
    signal_key: string;
    signal_label: string;
    features: string;
    rule: string;
    playbook_action: string;
    associated_action?: string;
    deck_note: string;
  }[];
  signal_counts: Record<string, number>;
  total_tagged: number;
  total_all_tagged?: number;
  overridden_count?: number;
  overridden_share_pct?: number;
  page_overridden_count?: number;
  page: number;
  page_size: number;
  items: {
    customer_id: number;
    customer_name: string;
    segment: string;
    signal_key: string;
    supporting_signal: string;
    evidence: string;
    playbook_action: string;
    display_playbook_action: string;
    net_value_decision: string;
    display_net_value_decision: string;
    agrees_with_net_value: boolean;
    precedence_reason: string;
  }[];
}

interface OutcomesSummaryResponse {
  total_logged: number;
  completion_rate: number | null;
  by_outcome: Record<string, number>;
  by_action: Record<string, number>;
}

export const PhaseAPage: React.FC = () => {
  const [kpis, setKpis] = useState<KpisResponse | null>(null);
  const [timing, setTiming] = useState<TimingResponse | null>(null);
  const [playbook, setPlaybook] = useState<PlaybookResponse | null>(null);
  const [customerIdInput, setCustomerIdInput] = useState("2312");
  const [signalFilter, setSignalFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [copiedCurl, setCopiedCurl] = useState<string | null>(null);
  const [outcomeCid, setOutcomeCid] = useState("2312");
  const [outcomeAction, setOutcomeAction] = useState("proof_flex_slot");
  const [outcomeStatus, setOutcomeStatus] = useState("completed");
  const [outcomeSaving, setOutcomeSaving] = useState(false);
  const [outcomeNotice, setOutcomeNotice] = useState<string | null>(null);
  const [outcomeSummary, setOutcomeSummary] = useState<OutcomesSummaryResponse | null>(null);

  const originBase = typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8001";
  const curlExamples = [
    {
      key: "batch",
      title: "POST /api/v2/score/batch",
      desc: "Batch risk, segment, best action & net value by customer IDs or due window.",
      cmd: `curl -X POST "${originBase}/api/v2/score/batch" -H "Content-Type: application/json" -d '{"due_within_days": 14, "limit": 10}'`,
    },
    {
      key: "tasks",
      title: "GET /api/v2/worklist/tasks",
      desc: "CRM-style task objects with channel, reason & role (Never-offered gaps -> manager).",
      cmd: `curl "${originBase}/api/v2/worklist/tasks?page=1&page_size=10"`,
    },
    {
      key: "outcomes",
      title: "POST /api/v2/outcomes",
      desc: "Logs outreach outcomes to separate writable SQLite DB & updates closed-loop evaluator.",
      cmd: `curl -X POST "${originBase}/api/v2/outcomes" -H "Content-Type: application/json" -d '{"customer_id": 2312, "action": "proof_flex_slot", "outcome": "completed", "ts": "2025-06-20T14:30:00Z"}'`,
    },
  ];

  const copyCurl = (key: string, cmd: string) => {
    navigator.clipboard?.writeText(cmd).then(() => {
      setCopiedCurl(key);
      window.setTimeout(() => setCopiedCurl((cur) => (cur === key ? null : cur)), 2000);
    }).catch(() => {});
  };

  const loadAll = () => {
    setError(null);
    const cid = Number(customerIdInput) || 2312;
    Promise.all([
      api.get<KpisResponse>("/phase-a/kpis"),
      api.get<TimingResponse>(`/phase-a/contact-timing?customer_id=${cid}`),
      api.get<PlaybookResponse>(`/phase-a/playbook?signal=${encodeURIComponent(signalFilter)}&page=${page}&page_size=10`),
      api.get<OutcomesSummaryResponse>("/outcomes/summary").catch(() => null),
    ])
      .then(([k, t, p, s]) => {
        setKpis(k);
        setTiming(t);
        setPlaybook(p);
        if (s) setOutcomeSummary(s);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Error"));
  };

  useEffect(() => {
    loadAll();
  }, [signalFilter, page]);

  const lookupCustomerTiming = () => {
    const cid = Number(customerIdInput) || 2312;
    api.get<TimingResponse>(`/phase-a/contact-timing?customer_id=${cid}`).then(setTiming).catch(() => {});
  };

  const submitSimulatedOutcome = (e: React.FormEvent) => {
    e.preventDefault();
    const cid = Number(outcomeCid);
    if (!Number.isFinite(cid) || cid < 1) {
      setOutcomeNotice("Enter a valid numeric customer ID (>= 1).");
      return;
    }
    setOutcomeSaving(true);
    setOutcomeNotice(null);
    api
      .post<{ closed_loop_evaluation?: OutcomesSummaryResponse }>("/outcomes", {
        customer_id: cid,
        action: outcomeAction,
        outcome: outcomeStatus,
        ts: new Date().toISOString(),
      })
      .then((res) => {
        setOutcomeNotice(`Logged ${outcomeStatus} for Customer #${cid} (${outcomeAction}) in pilot_outcomes.db.`);
        if (res.closed_loop_evaluation) {
          setOutcomeSummary(res.closed_loop_evaluation);
        }
        return api.get<OutcomesSummaryResponse>("/outcomes/summary").then(setOutcomeSummary);
      })
      .catch((err) => {
        setOutcomeNotice(err instanceof Error ? err.message : "Failed to log simulated outcome");
      })
      .finally(() => setOutcomeSaving(false));
  };

  if (error) return <ErrorState message={error} onRetry={loadAll} />;
  if (!kpis || !timing || !playbook) return <LoadingState message="Loading Phase A KPIs, contact timing & playbook..." />;

  const totalPages = Math.max(1, Math.ceil(playbook.total_tagged / 10));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-50">Customer KPIs, Contact Timing &amp; Playbook</h1>
          <p className="text-sm text-amber-300">
            Synthetic data · Demo only — additive views built on existing point-in-time V2 features and cleaned SQLite records.
          </p>
        </div>
        <Badge variant="cyan">Phase A · Synthetic Data</Badge>
      </div>

      {/* SECTION 1: KPI PANEL */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
            <Gauge className="h-4 w-4 text-cyan-400" /> Operational KPI Panel
          </h2>
          <Badge variant="teal">{kpis.label}</Badge>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div className="rounded-lg bg-navy-950/70 border border-navy-700/60 p-3 space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-slate-400 uppercase text-[11px]">Wallet Share / Vehicle</span>
              <Badge variant="cyan">{kpis.wallet_share.label}</Badge>
            </div>
            <div className="text-base font-mono font-semibold text-cyan-300">
              Mean per vehicle: {kpis.wallet_share.mean_wallet_share_pct}%
            </div>
            <div className="text-slate-300 font-mono">
              Pooled categories: {kpis.wallet_share.aggregate_ratio_pct}% (
              {fmtInt(kpis.wallet_share.numerator_completed_categories)} / {fmtInt(kpis.wallet_share.denominator_due_categories)})
            </div>
            <p className="text-[11px] text-slate-400">{kpis.wallet_share.definition}</p>
          </div>

          <div className="rounded-lg bg-navy-950/70 border border-navy-700/60 p-3 space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-slate-400 uppercase text-[11px]">Declined-Work Conversion</span>
              <Badge variant="cyan">{kpis.declined_work_conversion.label}</Badge>
            </div>
            <div className="text-xl font-mono font-semibold text-teal-300">
              {kpis.declined_work_conversion.conversion_rate_180d_pct}% <span className="text-xs text-slate-400">(180d)</span>
            </div>
            <div className="text-slate-300 font-mono">
              {fmtInt(kpis.declined_work_conversion.converted_180d)} / {fmtInt(kpis.declined_work_conversion.total_declined_lines)} (180d) · {fmtInt(kpis.declined_work_conversion.converted_365d)} ({kpis.declined_work_conversion.conversion_rate_365d_pct}%, 365d)
            </div>
            <p className="text-[11px] text-slate-400">{kpis.declined_work_conversion.definition}</p>
          </div>

          <div className="rounded-lg bg-navy-950/70 border border-navy-700/60 p-3 space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-slate-400 uppercase text-[11px]">Customer Opt-Out Rate</span>
              <Badge variant="cyan">{kpis.opt_out_rate.label}</Badge>
            </div>
            <div className="text-xl font-mono font-semibold text-amber-300">{kpis.opt_out_rate.opt_out_rate_pct}%</div>
            <div className="text-slate-300 font-mono">
              {fmtInt(kpis.opt_out_rate.opted_out_customers)} / {fmtInt(kpis.opt_out_rate.denominator_customers)} customers
            </div>
            <div className="text-[11px] text-amber-300">Per-channel breakdown: {kpis.opt_out_rate.per_channel_breakdown}</div>
            <p className="text-[11px] text-slate-400">{kpis.opt_out_rate.definition}</p>
          </div>

          <div className="rounded-lg bg-navy-950/70 border border-navy-700/60 p-3 space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-slate-400 uppercase text-[11px]">Satisfaction &amp; Complaints</span>
              <Badge variant="medium">Pilot Only</Badge>
            </div>
            <div className="text-base font-semibold text-amber-300 mt-1">{kpis.satisfaction_and_complaints.status}</div>
            <div className="text-slate-400">CSAT: {kpis.satisfaction_and_complaints.csat}</div>
            <div className="text-slate-400">Complaints: {kpis.satisfaction_and_complaints.complaint_rate}</div>
          </div>
        </div>

        <div className="table-wrapper">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-navy-600 uppercase text-slate-400">
              <tr>
                <th className="px-3 py-2">Consent Channel ({kpis.consent_coverage.label})</th>
                <th className="px-3 py-2 text-right">Granted</th>
                <th className="px-3 py-2 text-right">Denied</th>
                <th className="px-3 py-2 text-right">Unknown</th>
                <th className="px-3 py-2 text-right">Denominator</th>
                <th className="px-3 py-2 text-right">Coverage %</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-navy-700/60">
              {kpis.consent_coverage.channels.map((ch) => (
                <tr key={ch.channel}>
                  <td className="px-3 py-2 font-medium text-slate-100">{ch.channel}</td>
                  <td className="px-3 py-2 text-right font-mono text-teal-300">{fmtInt(ch.granted)}</td>
                  <td className="px-3 py-2 text-right font-mono text-rose-300">{fmtInt(ch.denied)}</td>
                  <td className="px-3 py-2 text-right font-mono text-slate-400">{fmtInt(ch.unknown)}</td>
                  <td className="px-3 py-2 text-right font-mono text-slate-300">{fmtInt(ch.denominator)}</td>
                  <td className="px-3 py-2 text-right font-mono text-cyan-300">{ch.granted_pct}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-[11px] text-slate-400">
          Note: Wallet share is calculated per vehicle; the Wallet Gap Analysis page reports states per customer.
        </p>
      </Card>

      {/* SECTION 2: CONTACT-TIMING VIEW */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
              <Clock className="h-4 w-4 text-cyan-400" /> Contact-Timing View (Days-to-Due &amp; Lag History)
            </h2>
            <p className="text-xs text-amber-300 mt-0.5">{timing.segment_label}</p>
          </div>
          <Badge variant={timing.total_reminder_window_pairs === 0 ? "medium" : "cyan"}>
            {timing.total_reminder_window_pairs === 0
              ? "No real reminder logs yet"
              : `${fmtInt(timing.total_reminder_window_pairs)} reminder-window pairs`}
          </Badge>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-1.5 text-xs font-semibold text-slate-200">
              <span>Predicted Skip Risk vs. Days-to-Due (-30..+30 Days, Feature Store)</span>
              <Badge variant="medium">Method demo; to be tuned on real reminder logs</Badge>
            </div>
            {(timing.risk_curve_by_days_to_due?.length ?? 0) > 0 ? (
              <div className="space-y-1.5">
                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart
                      data={(timing.risk_curve_by_days_to_due ?? []).map((b) => ({
                        bucket: b.bucket,
                        predicted_risk: b.predicted_skip_risk_pct ?? 0,
                        observed_skip: b.observed_skip_rate_pct ?? 0,
                        n: b.sample_size,
                      }))}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="bucket" stroke="#94a3b8" fontSize={10} interval={0} />
                      <YAxis stroke="#94a3b8" fontSize={11} domain={[40, 80]} tickFormatter={(v) => `${v}%`} />
                      <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9", fontSize: 12 }} />
                      <Legend />
                      <Line type="monotone" dataKey="predicted_risk" name="Predicted Skip Risk %" stroke="#22d3ee" strokeWidth={2.5} dot={{ r: 3 }} />
                      <Line type="monotone" dataKey="observed_skip" name="Observed Sim. Skip %" stroke="#f59e0b" strokeWidth={2} strokeDasharray="4 4" dot={{ r: 3 }} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
                {timing.risk_curve_note && <p className="text-[11px] text-slate-400">{timing.risk_curve_note}</p>}
              </div>
            ) : timing.total_reminder_window_pairs > 0 ? (
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={timing.population_buckets.map((b) => ({
                      bucket: b.bucket,
                      completion: b.completion_rate_pct ?? 0,
                      skip: b.skip_rate_pct ?? 0,
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="bucket" stroke="#94a3b8" fontSize={10} interval={0} angle={-10} textAnchor="end" height={45} />
                    <YAxis stroke="#94a3b8" fontSize={11} domain={[0, 100]} tickFormatter={(v) => `${v}%`} />
                    <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9", fontSize: 12 }} />
                    <Bar dataKey="completion" name="Completion %" fill="#2dd4bf" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="skip" name="Skip %" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="text-xs text-amber-300">No days-to-due timing buckets available.</div>
            )}
            <div className="table-wrapper">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-navy-600 uppercase text-slate-400">
                  <tr>
                    <th className="px-2 py-1.5">Days-to-Due (-30..+30)</th>
                    <th className="px-2 py-1.5 text-right">Sample n</th>
                    <th className="px-2 py-1.5 text-right">Pred. Risk %</th>
                    <th className="px-2 py-1.5 text-right">Obs. Skip %</th>
                    <th className="px-2 py-1.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-700/60">
                  {(timing.risk_curve_by_days_to_due ?? []).map((b) => (
                    <tr key={b.bucket}>
                      <td className="px-2 py-1.5 text-slate-200">{b.bucket}</td>
                      <td className="px-2 py-1.5 text-right font-mono text-slate-300">{fmtInt(b.sample_size)}</td>
                      <td className="px-2 py-1.5 text-right font-mono text-cyan-300">
                        {b.predicted_skip_risk_pct !== null ? `${b.predicted_skip_risk_pct}%` : "—"}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono text-amber-300">
                        {b.observed_skip_rate_pct !== null ? `${b.observed_skip_rate_pct}%` : "—"}
                      </td>
                      <td className="px-2 py-1.5 text-slate-400">{b.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-[11px] text-slate-400">{timing.bucket_note}</p>
          </div>

          <div className="space-y-4">
            <div>
              <div className="flex flex-wrap items-center justify-between gap-1.5 text-xs font-semibold text-slate-200 mb-2">
                <span>Illustrative Contact Window by Uplift Segment ({timing.segment_label})</span>
                <Badge variant="medium">Method demo; to be tuned on real reminder logs</Badge>
              </div>
              <div className="table-wrapper">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-navy-600 uppercase text-slate-400">
                    <tr>
                      <th className="px-2 py-1.5">Segment</th>
                      <th className="px-2 py-1.5 text-right">Customers</th>
                      <th className="px-2 py-1.5 text-right">Obs. Lag (d)</th>
                      <th className="px-2 py-1.5">Illustrative Window</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-700/60">
                    {timing.segment_windows.map((s) => (
                      <tr key={s.segment}>
                        <td className="px-2 py-1.5 font-medium text-slate-100">{s.segment}</td>
                        <td className="px-2 py-1.5 text-right font-mono text-slate-300">{fmtInt(s.customer_count)}</td>
                        <td className="px-2 py-1.5 text-right font-mono text-cyan-300">
                          {s.observed_mean_response_delay_days !== null ? s.observed_mean_response_delay_days : "—"}
                        </td>
                        <td className="px-2 py-1.5 text-slate-300">{s.illustrative_contact_window}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] text-slate-400 mt-1.5">
                Note: Observed reminder-to-booking lag is ~1.5 days across every segment (1.48–1.52 d); the 7–21 day contact windows above are illustrative hypotheses to test during the pilot.
              </p>
            </div>

            <div className="rounded-lg bg-navy-950/70 border border-navy-700/60 p-3 space-y-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-slate-200">Per-Customer Reminder-to-Booking Lag Lookup</span>
                <div className="flex items-center gap-1.5">
                  <input
                    type="number"
                    min="1"
                    value={customerIdInput}
                    onChange={(e) => setCustomerIdInput(e.target.value)}
                    className="w-24 rounded border border-navy-600 bg-navy-900 px-2 py-1 font-mono text-slate-100"
                  />
                  <button
                    type="button"
                    onClick={lookupCustomerTiming}
                    className="rounded bg-cyan-500/20 border border-cyan-500/40 px-2.5 py-1 text-cyan-300 hover:bg-cyan-500/30"
                  >
                    Lookup
                  </button>
                </div>
              </div>
              {timing.customer_timing ? (
                <div className="space-y-1">
                  <div className="text-amber-300">{timing.customer_timing.label}</div>
                  <div className="text-slate-300">
                    Customer #{timing.customer_timing.customer_id} ({timing.customer_timing.segment}): {timing.customer_timing.note}
                  </div>
                  {timing.customer_timing.best_contact_window && (
                    <div className="text-cyan-300 font-mono text-[11px]">
                      Best Contact Window: {timing.customer_timing.best_contact_window}
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-slate-400">Customer not found.</div>
              )}
            </div>
          </div>
        </div>
      </Card>

      {/* SECTION 3: SIGNAL-TO-ACTION PLAYBOOK */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
              <GitBranch className="h-4 w-4 text-cyan-400" /> Explanatory Signal-to-Action Playbook
            </h2>
            <p className="text-xs text-amber-300 mt-0.5">
              {playbook.label} · {playbook.precedence_note}
            </p>
          </div>
          <Badge variant="cyan">{fmtInt(playbook.total_tagged)} tagged customers · heuristic signal tags; low thresholds; not findings</Badge>
        </div>

        <div className="rounded-lg border border-cyan-500/35 bg-cyan-950/20 px-4 py-2.5 text-xs text-slate-200 flex flex-wrap items-center justify-between gap-2">
          <span>
            The table explains the signal; the net-value engine decides. Advisor Call is usually overridden because of cost or missing call consent.
          </span>
          <Badge variant="medium">
            Overridden in {(playbook.overridden_share_pct ?? 0).toFixed(1)}% of tagged customers (
            {fmtInt(playbook.overridden_count ?? 0)} / {fmtInt(playbook.total_all_tagged ?? playbook.total_tagged)})
          </Badge>
        </div>

        {/* Task 7: Deck Signal -> Build Action Key Mapping Table + Task 6 Likely Elsewhere */}
        <div className="rounded-lg border border-navy-700/70 bg-navy-950/60 p-3.5 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-200">Deck Signal → Build Action Key Reference</span>
            <span className="text-[11px] text-amber-200/90">
              Note: &ldquo;Manager call&rdquo; is implemented as <code className="text-cyan-300">advisor_call</code>, and &ldquo;Flexible/evening slot&rdquo; as <code className="text-cyan-300">proof_flex_slot</code>.
            </span>
          </div>
          <div className="table-wrapper">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-navy-600 uppercase text-slate-400">
                <tr>
                  <th className="px-2.5 py-1.5">Deck Signal Row</th>
                  <th className="px-2.5 py-1.5">Action Key</th>
                  <th className="px-2.5 py-1.5">Deck Playbook Concept &amp; Safeguard</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-700/60">
                {[
                  { sig: "Convenience-sensitive", key: "proof_flex_slot", note: "Flexible / evening slot outreach (provisional arm; Qini ~ -3.00 ± 9.39)" },
                  { sig: "Price-sensitive", key: "discount", note: "Targeted $25 discount fallback when SMS/Email consent is active" },
                  { sig: "Price surprise / long delay", key: "advisor_call", note: "Manager call / advisor escalation (<=20/day dealership cap & Call consent)" },
                  { sig: "Repeat canceller", key: "proof_flex_slot", note: "One-tap rescheduling / flexible slot offer" },
                  { sig: "Declined job", key: "discount", note: "Re-offer with demo placeholder inspection photo preview; $25 Discount fallback" },
                  { sig: "Possibly serviced elsewhere (inferred, Low confidence)", key: "proof_flex_slot", note: "Advisor pre-brief with proof (no accusation) — inference only, never accusation" },
                  { sig: "Sleeping dog / opted out", key: "none", note: "Suppress all outreach (hard safety guardrail; cannot be overridden)" },
                ].map((row) => (
                  <tr key={row.sig}>
                    <td className="px-2.5 py-1.5 font-medium text-slate-100">{row.sig}</td>
                    <td className="px-2.5 py-1.5 font-mono text-cyan-300">{row.key}</td>
                    <td className="px-2.5 py-1.5 text-slate-300">{row.note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="flex flex-wrap gap-2 text-xs">
          <button
            type="button"
            onClick={() => {
              setPage(1);
              setSignalFilter("all");
            }}
            className={`rounded-lg border px-2.5 py-1 ${
              signalFilter === "all" ? "border-cyan-400 bg-cyan-500/15 text-cyan-200" : "border-navy-600 bg-navy-950 text-slate-300"
            }`}
          >
            All Signals
          </button>
          {playbook.signal_definitions.map((sd) => (
            <button
              key={sd.signal_key}
              type="button"
              onClick={() => {
                setPage(1);
                setSignalFilter(sd.signal_key);
              }}
              className={`rounded-lg border px-2.5 py-1 ${
                signalFilter === sd.signal_key ? "border-cyan-400 bg-cyan-500/15 text-cyan-200" : "border-navy-600 bg-navy-950 text-slate-300"
              }`}
              title={`${sd.features}: ${sd.rule}`}
            >
              {sd.signal_label} ({fmtInt(playbook.signal_counts[sd.signal_key] ?? 0)})
            </button>
          ))}
        </div>

        <div className="table-wrapper" tabIndex={0} role="region" aria-label="Signal-to-Action Playbook Table">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-navy-600 uppercase text-slate-400">
              <tr>
                <th className="px-3 py-2">Customer</th>
                <th className="px-3 py-2">Supporting signal</th>
                <th className="px-3 py-2">Evidence/reason</th>
                <th className="px-3 py-2">Playbook action</th>
                <th className="px-3 py-2">Net-value decision</th>
                <th className="px-3 py-2">Decision Precedence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-navy-700/60">
              {playbook.items.map((item) => (
                <tr key={item.customer_id} className="hover:bg-navy-800/50">
                  <td className="px-3 py-2">
                    <div className="font-medium text-slate-100">{item.customer_name}</div>
                    <div className="text-[11px] text-slate-400">#{item.customer_id} · {item.segment}</div>
                  </td>
                  <td className="px-3 py-2 font-medium text-cyan-300">{item.supporting_signal}</td>
                  <td className="px-3 py-2 font-mono text-slate-300">{item.evidence}</td>
                  <td className="px-3 py-2">
                    <Badge variant="medium">{item.display_playbook_action}</Badge>
                  </td>
                  <td className="px-3 py-2">
                    <Badge variant="teal">{item.display_net_value_decision}</Badge>
                  </td>
                  <td className="px-3 py-2 text-slate-300">{item.precedence_reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>
            Page {playbook.page} of {totalPages}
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

      {/* SECTION 4: SANDBOX INTEGRATIONS (TASK 4) */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
              <Plug className="h-4 w-4 text-cyan-400" /> Lightweight CRM, Batch &amp; Outcome Integrations
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Additive JSON integration endpoints reading from synthetic V2 stores; outcomes persist to a separate writable SQLite DB (<code className="text-cyan-300">pilot_outcomes.db</code>).
            </p>
          </div>
          <Badge variant="medium">mocked: not connected to a provider</Badge>
        </div>
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-3 text-xs">
          {curlExamples.map((ex) => (
            <div key={ex.key} className="rounded-lg border border-navy-700/70 bg-navy-950/75 p-3 space-y-2 flex flex-col justify-between">
              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-cyan-300">{ex.title}</span>
                  <button
                    type="button"
                    onClick={() => copyCurl(ex.key, ex.cmd)}
                    className="inline-flex items-center gap-1 rounded border border-navy-600 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-navy-800"
                  >
                    {copiedCurl === ex.key ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                    {copiedCurl === ex.key ? "Copied" : "Copy curl"}
                  </button>
                </div>
                <p className="text-[11px] text-slate-400">{ex.desc}</p>
              </div>
              <pre className="rounded bg-navy-900/90 p-2 font-mono text-[10px] text-slate-200 overflow-x-auto whitespace-pre-wrap break-all">
                {ex.cmd}
              </pre>
            </div>
          ))}
        </div>
        <p className="text-[11px] text-amber-300/90">
          Outbound SMS / email sending is mocked: not connected to a provider. Main clean V2 database stays strictly read-only.
        </p>

        {/* Compact Simulated Feedback Loop Form */}
        <div className="rounded-lg border border-cyan-500/30 bg-navy-950/80 p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="font-semibold text-cyan-300">Simulated feedback loop</span>
              <span className="text-slate-400 ml-2">
                Log a simulated post-outreach outcome and refresh the sandbox closed-loop evaluator.
              </span>
            </div>
            <Badge variant="medium">Sandbox SQLite only</Badge>
          </div>
          <form onSubmit={submitSimulatedOutcome} className="grid grid-cols-1 sm:grid-cols-4 gap-2 items-end">
            <label className="space-y-1">
              <span className="text-slate-400 block">Customer ID</span>
              <input
                type="number"
                min={1}
                value={outcomeCid}
                onChange={(e) => setOutcomeCid(e.target.value)}
                className="w-full rounded border border-navy-600 bg-navy-900 px-2.5 py-1.5 font-mono text-slate-100"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400 block">Action</span>
              <select
                value={outcomeAction}
                onChange={(e) => setOutcomeAction(e.target.value)}
                className="w-full rounded border border-navy-600 bg-navy-900 px-2.5 py-1.5 text-slate-100"
              >
                <option value="proof_flex_slot">Proof + Flexible Slot</option>
                <option value="discount">$25 Discount</option>
                <option value="advisor_call">Advisor Call</option>
                <option value="reminder">Plain Reminder</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-slate-400 block">Outcome</span>
              <select
                value={outcomeStatus}
                onChange={(e) => setOutcomeStatus(e.target.value)}
                className="w-full rounded border border-navy-600 bg-navy-900 px-2.5 py-1.5 text-slate-100"
              >
                <option value="booked">booked</option>
                <option value="completed">completed</option>
                <option value="redeemed">redeemed</option>
                <option value="no_show">no_show</option>
                <option value="opted_out">opted_out</option>
              </select>
            </label>
            <button
              type="submit"
              disabled={outcomeSaving}
              className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 font-medium text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
            >
              {outcomeSaving ? "Logging..." : "Log simulated outcome"}
            </button>
          </form>
          {outcomeNotice && <div className="text-emerald-300 font-mono text-[11px]">{outcomeNotice}</div>}
          {outcomeSummary && (
            <div className="flex flex-wrap items-center gap-3 pt-1 text-[11px] text-slate-300 border-t border-navy-700/60">
              <span>
                Logged events: <strong className="font-mono text-slate-100">{fmtInt(outcomeSummary.total_logged)}</strong>
              </span>
              <span>
                Completed/redeemed rate:{" "}
                <strong className="font-mono text-teal-300">
                  {outcomeSummary.total_logged > 0 && outcomeSummary.completion_rate !== null
                    ? fmtPct(outcomeSummary.completion_rate, 1)
                    : "No events yet"}
                </strong>
              </span>
              {Object.entries(outcomeSummary.by_outcome ?? {}).map(([k, v]) => (
                <Badge key={k} variant={k === "opted_out" ? "high" : "muted"}>
                  {k}: {v}
                </Badge>
              ))}
            </div>
          )}
        </div>
      </Card>
    </div>
  );
};
