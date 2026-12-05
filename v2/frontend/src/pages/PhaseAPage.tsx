import React, { useEffect, useState } from "react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import { ChevronLeft, ChevronRight, Clock, Gauge, GitBranch } from "lucide-react";
import { api } from "../api/client";
import { Badge, Card, ErrorState, LoadingState } from "../components/ui";
import { fmtInt } from "../utils/format";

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

export const PhaseAPage: React.FC = () => {
  const [kpis, setKpis] = useState<KpisResponse | null>(null);
  const [timing, setTiming] = useState<TimingResponse | null>(null);
  const [playbook, setPlaybook] = useState<PlaybookResponse | null>(null);
  const [customerIdInput, setCustomerIdInput] = useState("2312");
  const [signalFilter, setSignalFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);

  const loadAll = () => {
    setError(null);
    const cid = Number(customerIdInput) || 2312;
    Promise.all([
      api.get<KpisResponse>("/phase-a/kpis"),
      api.get<TimingResponse>(`/phase-a/contact-timing?customer_id=${cid}`),
      api.get<PlaybookResponse>(`/phase-a/playbook?signal=${encodeURIComponent(signalFilter)}&page=${page}&page_size=10`),
    ])
      .then(([k, t, p]) => {
        setKpis(k);
        setTiming(t);
        setPlaybook(p);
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
            <div className="text-xl font-mono font-semibold text-cyan-300">{kpis.wallet_share.mean_wallet_share_pct}%</div>
            <div className="text-slate-300 font-mono">
              {fmtInt(kpis.wallet_share.numerator_completed_categories)} / {fmtInt(kpis.wallet_share.denominator_due_categories)} due categories ({kpis.wallet_share.aggregate_ratio_pct}%)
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
          <Badge variant="cyan">{fmtInt(timing.total_reminder_window_pairs)} reminder-window pairs</Badge>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="space-y-3">
            <div className="text-xs font-semibold text-slate-200">Population Skip &amp; Completion Rates by Days-to-Due Bucket (Synthetic data)</div>
            {timing.total_reminder_window_pairs === 0 ? (
              <div className="h-48 flex items-center justify-center rounded-lg border border-dashed border-amber-500/40 bg-navy-950/60 p-4 text-center">
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-amber-300">Planned pilot metric. Not measured in this submission.</p>
                  <p className="text-xs text-slate-400">
                    Raw reminder-window pairing tables (target_windows, reminders) are omitted from the compact 8-table submission DB.
                  </p>
                </div>
              </div>
            ) : (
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
            )}
            <div className="table-wrapper">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-navy-600 uppercase text-slate-400">
                  <tr>
                    <th className="px-2 py-1.5">Bucket</th>
                    <th className="px-2 py-1.5 text-right">Sample n</th>
                    <th className="px-2 py-1.5 text-right">Comp %</th>
                    <th className="px-2 py-1.5 text-right">Skip %</th>
                    <th className="px-2 py-1.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-700/60">
                  {timing.population_buckets.map((b) => (
                    <tr key={b.bucket}>
                      <td className="px-2 py-1.5 text-slate-200">{b.bucket}</td>
                      <td className="px-2 py-1.5 text-right font-mono text-slate-300">{fmtInt(b.sample_size)}</td>
                      <td className="px-2 py-1.5 text-right font-mono text-teal-300">
                        {b.completion_rate_pct !== null ? `${b.completion_rate_pct}%` : "—"}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono text-amber-300">
                        {b.skip_rate_pct !== null ? `${b.skip_rate_pct}%` : "—"}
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
              <div className="text-xs font-semibold text-slate-200 mb-2">
                Illustrative Contact Window by Uplift Segment ({timing.segment_label})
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

        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          {[
            { sig: "Price surprise", act: "Manager Call (Advisor Call arm)", note: "completed_line_price_surprise_rate > 0" },
            { sig: "Service delay", act: "Manager Call (Advisor Call arm)", note: "ro_delay_rate >= 0.50 or dealership_avg_delay_14d >= 0.40" },
            { sig: "Repeat cancellations", act: "One-Tap Rescheduling (Proof + Flex Slot)", note: "cancellation_rate >= 0.25 or no-show/reschedule" },
            {
              sig: "Declined work + inspection evidence",
              act: "Re-offer w/ inspection photos (Roadmap — no photos stored; $25 Discount fallback)",
              note: "declined_job_value_total > 0",
            },
          ].map((m) => (
            <div key={m.sig} className="rounded-lg border border-navy-700/70 bg-navy-950/75 p-2.5 space-y-1">
              <div className="font-semibold text-cyan-300">{m.sig}</div>
              <div className="text-slate-100">{m.act}</div>
              <div className="text-[11px] font-mono text-slate-400">{m.note}</div>
            </div>
          ))}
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
    </div>
  );
};
