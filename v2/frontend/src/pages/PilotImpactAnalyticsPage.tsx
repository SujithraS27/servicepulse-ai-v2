import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  BarChart2,
  BookOpen,
  CheckCircle2,
  Database,
  Filter,
  Info,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from "recharts";

interface ImpactBanner {
  title: string;
  body: string;
}

interface ImpactSummaryResponse {
  banner: ImpactBanner;
  filters: {
    dealership_id: number | null;
    window_start: string | null;
    window_end: string | null;
    as_of_date: string;
    maturity_days: number;
    outcome_source: string;
  };
  population: {
    assignment_source: string;
    selection_rule: string;
    total_eligible_population: number;
    policy_population: number;
    holdout_population: number;
    mature_policy_population: number;
    mature_holdout_population: number;
    assignment_ratio: string;
    customers_with_available_outcomes: number;
    customers_without_mature_outcomes: number;
    observation_window: string;
  };
  kpis: {
    sufficient_data: boolean;
    status_message: string;
    p_value_exploratory: number | null;
    policy_population: number;
    holdout_population: number;
    mature_policy_population: number;
    mature_holdout_population: number;
    policy_completed_count: number;
    holdout_completed_count: number;
    policy_completion_rate_pct: number | null;
    holdout_completion_rate_pct: number | null;
    observed_diff_pp: number | null;
    relative_diff_pct: number | null;
    estimated_incremental_completions: number | null;
    matched_outcome_coverage_pct: number;
    stage_counts_matched: Record<string, number>;
    exclusions: Record<string, number>;
  };
  net_contribution: {
    available: boolean;
    attribution_defensible?: boolean;
    label: string;
    descriptive_invoice_context?: {
      available: boolean;
      total_linked_invoice_value: number | null;
      policy_descriptive_invoice_total: number | null;
      holdout_descriptive_invoice_total: number | null;
      linked_completed_ros_count: number;
      note: string;
    };
    policy_linked_invoice_total: number | null;
    holdout_linked_invoice_total: number | null;
    linked_completed_ros_count: number;
    revenue_source: string;
    cost_assumptions: string;
    deduplication_logic: string;
    attribution_window: string;
    value_type: string;
  };
}

interface WeeklyRow {
  week: string;
  dealership_id: number;
  dealership_name: string;
  policy_customers: number;
  holdout_customers: number;
  policy_completions: number;
  holdout_completions: number;
  policy_completion_rate_pct: number | null;
  holdout_completion_rate_pct: number | null;
  difference_pp: number | null;
  data_coverage_pct: number;
}

interface GuardrailMetric {
  count: number | null;
  status: "zero_observed" | "violation_detected" | "not_measured" | "no_available_data" | "observed";
  cap_per_dealership_day?: number;
  note?: string;
}

interface GuardrailsResponse {
  guardrails: {
    opt_out_count: number | null;
    opt_out_denominator: number;
    opt_out_rate_pct: number | null;
    opt_out_status: "observed" | "no_available_data";
    opt_out_source_label: string;
    baseline_opt_out_count: number;
    sandbox_opt_out_count: number;
    global_baseline_safety_context?: {
      baseline_opt_out_count: number;
      baseline_cohort_size: number;
      baseline_opt_out_rate_pct: number;
      label: string;
    };
    contact_eligibility_violations: GuardrailMetric;
    sleeping_dog_attempts: GuardrailMetric;
    missing_consent_attempts: GuardrailMetric;
    advisor_cap_violations: GuardrailMetric;
    quarantined_outcome_count: GuardrailMetric;
    unmatched_outcome_count: GuardrailMetric;
    live_complaint_rate: GuardrailMetric;
    data_quality_warnings: string[];
  };
}

interface MethodologyItem {
  kpi_name: string;
  data_source: string;
  calculation: string;
  time_window: string;
  population: string;
  exclusions: string;
  source_type: string;
}

interface MethodologyResponse {
  matching_rules: string[];
  items: MethodologyItem[];
}

const DEALERSHIPS = [
  { id: "", label: "All Dealerships (5)" },
  { id: "1", label: "Dealership 1" },
  { id: "2", label: "Dealership 2" },
  { id: "3", label: "Dealership 3" },
  { id: "4", label: "Dealership 4" },
  { id: "5", label: "Dealership 5" },
];

function StatusPill({ status, count }: { status: GuardrailMetric["status"]; count: number | null }) {
  if (status === "violation_detected") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/20 px-2.5 py-0.5 text-xs font-medium text-rose-200 border border-rose-500/40">
        <AlertTriangle className="h-3 w-3" /> {count} Violation(s)
      </span>
    );
  }
  if (status === "zero_observed") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-300 border border-emerald-500/30">
        <CheckCircle2 className="h-3 w-3" /> 0 (Zero observed)
      </span>
    );
  }
  if (status === "not_measured") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-slate-700/60 px-2.5 py-0.5 text-xs font-medium text-slate-300 border border-slate-600">
        Not measured
      </span>
    );
  }
  if (status === "no_available_data") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-200 border border-amber-500/30">
        No available data
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-cyan-500/15 px-2.5 py-0.5 text-xs font-medium text-cyan-200 border border-cyan-500/30">
      {count ?? 0} Observed
    </span>
  );
}

export function PilotImpactAnalyticsPage() {
  const [outcomeSource, setOutcomeSource] = useState<"sandbox_only" | "synthetic_baseline_and_sandbox">(
    "sandbox_only"
  );
  const [dealershipId, setDealershipId] = useState<string>("");
  const [windowStart, setWindowStart] = useState<string>("");
  const [windowEnd, setWindowEnd] = useState<string>("");

  const [summary, setSummary] = useState<ImpactSummaryResponse | null>(null);
  const [weekly, setWeekly] = useState<WeeklyRow[]>([]);
  const [guardrails, setGuardrails] = useState<GuardrailsResponse["guardrails"] | null>(null);
  const [methodology, setMethodology] = useState<MethodologyResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>("");

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams({ outcome_source: outcomeSource });
      if (dealershipId) qs.set("dealership_id", dealershipId);
      if (windowStart) qs.set("window_start", windowStart);
      if (windowEnd) qs.set("window_end", windowEnd);
      const q = qs.toString();

      const [rSum, rWek, rGrd, rMeth] = await Promise.all([
        fetch(`/api/v2/pilot-control-room/impact/summary?${q}`),
        fetch(`/api/v2/pilot-control-room/impact/weekly?${q}`),
        fetch(`/api/v2/pilot-control-room/impact/guardrails?${q}`),
        fetch(`/api/v2/pilot-control-room/impact/methodology?outcome_source=${encodeURIComponent(outcomeSource)}`),
      ]);
      if (!rSum.ok) throw new Error((await rSum.json().catch(() => ({}))).detail || `HTTP ${rSum.status}`);
      if (!rWek.ok) throw new Error(`Weekly HTTP ${rWek.status}`);
      if (!rGrd.ok) throw new Error(`Guardrails HTTP ${rGrd.status}`);
      if (!rMeth.ok) throw new Error(`Methodology HTTP ${rMeth.status}`);

      const dSum: ImpactSummaryResponse = await rSum.json();
      const dWek: { weekly: WeeklyRow[] } = await rWek.json();
      const dGrd: GuardrailsResponse = await rGrd.json();
      const dMeth: MethodologyResponse = await rMeth.json();

      setSummary(dSum);
      setWeekly(dWek.weekly || []);
      setGuardrails(dGrd.guardrails);
      setMethodology(dMeth);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to load Pilot Impact Analytics");
    } finally {
      setLoading(false);
    }
  }, [outcomeSource, dealershipId, windowStart, windowEnd]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const k = summary?.kpis;
  const pop = summary?.population;
  const nc = summary?.net_contribution;

  const hasChartData =
    !!k &&
    k.policy_completion_rate_pct !== null &&
    k.holdout_completion_rate_pct !== null &&
    pop !== undefined &&
    pop.customers_with_available_outcomes > 0;

  const comparisonChartData = hasChartData
    ? [
        {
          arm: `Policy (90%, n=${k.mature_policy_population.toLocaleString()})`,
          completionRatePct: k.policy_completion_rate_pct,
          completed: k.policy_completed_count,
        },
        {
          arm: `Holdout (10%, n=${k.mature_holdout_population.toLocaleString()})`,
          completionRatePct: k.holdout_completion_rate_pct,
          completed: k.holdout_completed_count,
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      {/* Permanent Synthetic Demo Banner */}
      <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5 text-amber-200">
          <AlertTriangle className="h-5 w-5 shrink-0 text-amber-400 mt-0.5" />
          <div>
            <p className="text-sm font-semibold">DEMO ONLY · SYNTHETIC PILOT ANALYTICS</p>
            <p className="text-xs text-amber-200/90 mt-0.5">
              Policy versus holdout comparisons use synthetic data and simulated pilot outcomes. Results are not
              measured dealership performance or proven causal impact.
            </p>
          </div>
        </div>
        <button
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh Analytics
        </button>
      </div>

      {/* Header & Filters */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Pilot Impact Analytics</h1>
          <p className="text-sm text-slate-400 mt-1">
            Weekly dealership pilot story comparing the 90% Policy group against the 10% Holdout baseline.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-navy-700/80 bg-navy-900/70 p-3">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Filter className="h-3.5 w-3.5" /> Filters:
          </div>
          <select
            aria-label="Outcome source"
            value={outcomeSource}
            onChange={(e) =>
              setOutcomeSource(e.target.value as "sandbox_only" | "synthetic_baseline_and_sandbox")
            }
            className="rounded-lg border border-navy-700 bg-navy-950 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="sandbox_only">Sandbox Uploaded Outcomes Only</option>
            <option value="synthetic_baseline_and_sandbox">Synthetic Baseline ROs + Sandbox</option>
          </select>

          <select
            aria-label="Dealership filter"
            value={dealershipId}
            onChange={(e) => setDealershipId(e.target.value)}
            className="rounded-lg border border-navy-700 bg-navy-950 px-2.5 py-1.5 text-xs text-slate-100"
          >
            {DEALERSHIPS.map((d) => (
              <option key={d.id || "all"} value={d.id}>
                {d.label}
              </option>
            ))}
          </select>

          <input
            type="date"
            aria-label="Window start"
            value={windowStart}
            onChange={(e) => setWindowStart(e.target.value)}
            className="rounded-lg border border-navy-700 bg-navy-950 px-2 py-1.5 text-xs text-slate-100"
          />
          <input
            type="date"
            aria-label="Window end"
            value={windowEnd}
            onChange={(e) => setWindowEnd(e.target.value)}
            className="rounded-lg border border-navy-700 bg-navy-950 px-2 py-1.5 text-xs text-slate-100"
          />
          {(dealershipId || windowStart || windowEnd) && (
            <button
              onClick={() => {
                setDealershipId("");
                setWindowStart("");
                setWindowEnd("");
              }}
              className="text-xs text-cyan-300 hover:underline"
            >
              Reset
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200">
          {error}
        </div>
      )}

      {loading && !summary ? (
        <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-8 text-center text-sm text-slate-400">
          Loading synthetic pilot analytics...
        </div>
      ) : (
        summary &&
        k &&
        pop &&
        nc &&
        guardrails && (
          <>
            {/* 1. Executive Summary & Experiment Population */}
            <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <TrendingUp className="h-5 w-5 text-cyan-400" />
                  <h2 className="text-base font-semibold text-white">Executive Summary & Experiment Population</h2>
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-medium border ${
                    k.sufficient_data
                      ? "bg-cyan-500/15 text-cyan-200 border-cyan-500/30"
                      : "bg-amber-500/15 text-amber-200 border-amber-500/30"
                  }`}
                >
                  {k.sufficient_data ? "Synthetic Comparison Available" : "Insufficient Data for Comparison"}
                </span>
              </div>

              {!k.sufficient_data && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200 flex items-center gap-2">
                  <Info className="h-4 w-4 shrink-0 text-amber-400" />
                  <span>{k.status_message}</span>
                </div>
              )}

              <p className="text-xs text-slate-300 leading-relaxed">
                <strong>Assignment Source:</strong> {pop.assignment_source}. {pop.selection_rule}{" "}
                <strong>Observation Window:</strong> {pop.observation_window}.{" "}
                {k.sufficient_data && (
                  <span className="text-cyan-200">
                    Observed synthetic completion-rate difference:{" "}
                    {k.observed_diff_pp !== null ? `${k.observed_diff_pp >= 0 ? "+" : ""}${k.observed_diff_pp} pp` : "N/A"}{" "}
                    ({k.status_message}).
                  </span>
                )}
              </p>

              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3">
                  <div className="text-slate-400">Eligible Population</div>
                  <div className="text-base font-bold text-white mt-0.5">
                    {pop.total_eligible_population.toLocaleString()}
                  </div>
                </div>
                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3">
                  <div className="text-slate-400">Policy / Holdout Split</div>
                  <div className="text-base font-bold text-white mt-0.5">{pop.assignment_ratio}</div>
                </div>
                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3">
                  <div className="text-slate-400">Policy Group</div>
                  <div className="text-base font-bold text-cyan-300 mt-0.5">
                    {pop.policy_population.toLocaleString()}
                  </div>
                </div>
                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3">
                  <div className="text-slate-400">Holdout Group</div>
                  <div className="text-base font-bold text-slate-200 mt-0.5">
                    {pop.holdout_population.toLocaleString()}
                  </div>
                </div>
                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3">
                  <div className="text-slate-400">With Available Outcomes</div>
                  <div className="text-base font-bold text-emerald-300 mt-0.5">
                    {pop.customers_with_available_outcomes.toLocaleString()}
                  </div>
                </div>
                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3">
                  <div className="text-slate-400">Immature (Excluded)</div>
                  <div className="text-base font-bold text-amber-300 mt-0.5">
                    {pop.customers_without_mature_outcomes.toLocaleString()}
                  </div>
                </div>
              </div>
            </div>

            {/* 2. Eight Core KPI Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-4" title="Customers assigned to the 90% Policy arm">
                <div className="text-xs text-slate-400">Policy Population</div>
                <div className="text-2xl font-bold text-white mt-1">{k.policy_population.toLocaleString()}</div>
                <div className="text-xs text-slate-400 mt-1">
                  Mature denominator: {k.mature_policy_population.toLocaleString()}
                </div>
              </div>

              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-4" title="Customers assigned to the 10% Holdout arm">
                <div className="text-xs text-slate-400">Holdout Population</div>
                <div className="text-2xl font-bold text-white mt-1">{k.holdout_population.toLocaleString()}</div>
                <div className="text-xs text-slate-400 mt-1">
                  Mature denominator: {k.mature_holdout_population.toLocaleString()}
                </div>
              </div>

              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-4" title="Completed policy customers / Mature policy customers">
                <div className="text-xs text-slate-400">Policy Completion Rate</div>
                <div className="text-2xl font-bold text-cyan-300 mt-1">
                  {k.policy_completion_rate_pct !== null ? `${k.policy_completion_rate_pct}%` : "No data"}
                </div>
                <div className="text-xs text-slate-400 mt-1">
                  {k.policy_completed_count.toLocaleString()} / {k.mature_policy_population.toLocaleString()} completed
                </div>
              </div>

              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-4" title="Completed holdout customers / Mature holdout customers">
                <div className="text-xs text-slate-400">Holdout Completion Rate</div>
                <div className="text-2xl font-bold text-slate-200 mt-1">
                  {k.holdout_completion_rate_pct !== null ? `${k.holdout_completion_rate_pct}%` : "No data"}
                </div>
                <div className="text-xs text-slate-400 mt-1">
                  {k.holdout_completed_count.toLocaleString()} / {k.mature_holdout_population.toLocaleString()} completed
                </div>
              </div>

              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-4" title="Policy completion rate minus Holdout completion rate (not proven causal uplift)">
                <div className="text-xs text-slate-400">Observed Synthetic Completion-Rate Difference</div>
                <div className="text-2xl font-bold text-white mt-1">
                  {k.observed_diff_pp !== null ? `${k.observed_diff_pp >= 0 ? "+" : ""}${k.observed_diff_pp} pp` : "Insufficient data"}
                </div>
                <div className="text-xs text-slate-400 mt-1">Percentage points (Policy − Holdout)</div>
              </div>

              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-4" title="Relative difference vs holdout rate where holdout rate > 0">
                <div className="text-xs text-slate-400">Relative Completion-Rate Difference</div>
                <div className="text-2xl font-bold text-white mt-1">
                  {k.relative_diff_pct !== null ? `${k.relative_diff_pct >= 0 ? "+" : ""}${k.relative_diff_pct}%` : "N/A"}
                </div>
                <div className="text-xs text-slate-400 mt-1">Relative to holdout completion rate</div>
              </div>

              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-4" title="Absolute difference × Mature policy population">
                <div className="text-xs text-slate-400">Estimated Incremental Completions vs Holdout</div>
                <div className="text-2xl font-bold text-emerald-300 mt-1">
                  {k.estimated_incremental_completions !== null
                    ? `${k.estimated_incremental_completions >= 0 ? "+" : ""}${k.estimated_incremental_completions}`
                    : "Not available"}
                </div>
                <div className="text-xs text-slate-400 mt-1">Synthetic estimate (not proven uplift)</div>
              </div>

              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-4" title="Share of eligible population with matched outcome records">
                <div className="text-xs text-slate-400">Matched Outcome Coverage</div>
                <div className="text-2xl font-bold text-white mt-1">{k.matched_outcome_coverage_pct}%</div>
                <div className="text-xs text-slate-400 mt-1">
                  Stage counts: B {k.stage_counts_matched.booked ?? 0} · A {k.stage_counts_matched.attended ?? 0} · C{" "}
                  {k.stage_counts_matched.completed ?? 0}
                </div>
              </div>
            </div>

            {/* 3. Policy vs Holdout Chart & Net Contribution */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              <div className="lg:col-span-2 rounded-xl border border-navy-700/80 bg-navy-900/60 p-5">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <BarChart2 className="h-5 w-5 text-cyan-400" />
                    <h2 className="text-base font-semibold text-white">Policy vs. Holdout Completion Rate</h2>
                  </div>
                  <span className="text-xs text-slate-400">Only 'completed' outcomes counted</span>
                </div>

                {!hasChartData ? (
                  <div className="h-56 rounded-lg border border-dashed border-navy-700 bg-navy-950/50 flex flex-col items-center justify-center text-center p-6">
                    <Info className="h-6 w-6 text-slate-400 mb-2" />
                    <p className="text-sm font-medium text-slate-200">No matched outcomes available yet</p>
                    <p className="text-xs text-slate-400 mt-1 max-w-md">
                      Upload synthetic outcomes in <strong>Pilot: Outcome Upload</strong> or switch the source filter to{" "}
                      <strong>Synthetic Baseline ROs + Sandbox</strong> to inspect completion-rate comparisons.
                    </p>
                  </div>
                ) : (
                  <div className="h-60">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={comparisonChartData} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="arm" stroke="#94a3b8" tick={{ fontSize: 12 }} />
                        <YAxis stroke="#94a3b8" tick={{ fontSize: 12 }} unit="%" />
                        <RechartsTooltip
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            borderColor: "#334155",
                            color: "#f8fafc",
                            fontSize: "12px",
                          }}
                        />
                        <Legend />
                        <Bar dataKey="completionRatePct" name="Completion Rate (%)" fill="#22d3ee" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-5 flex flex-col justify-between space-y-3">
                <div>
                  <div className="flex items-center gap-2 mb-2">
                    <Database className="h-5 w-5 text-cyan-400" />
                    <h2 className="text-base font-semibold text-white">Estimated Net Contribution</h2>
                  </div>
                  <p className="text-sm font-semibold text-amber-300">{nc.label}</p>
                  {nc.descriptive_invoice_context?.available && (
                    <div className="mt-3 rounded-lg border border-navy-800 bg-navy-950/70 p-2.5 space-y-1 text-xs text-slate-300">
                      <div className="font-semibold text-cyan-200">
                        Descriptive synthetic invoice total: $
                        {nc.descriptive_invoice_context.total_linked_invoice_value?.toLocaleString()}
                      </div>
                      <div>
                        Policy ROs: ${nc.descriptive_invoice_context.policy_descriptive_invoice_total?.toLocaleString()} ·
                        Holdout ROs: ${nc.descriptive_invoice_context.holdout_descriptive_invoice_total?.toLocaleString()}
                      </div>
                      <div>
                        Linked completed ROs: {nc.descriptive_invoice_context.linked_completed_ros_count.toLocaleString()}
                      </div>
                      <div className="text-[11px] text-slate-400">{nc.descriptive_invoice_context.note}</div>
                    </div>
                  )}
                </div>

                <div className="space-y-1.5 border-t border-navy-800 pt-3 text-xs text-slate-400">
                  <div>
                    <strong className="text-slate-300">Source:</strong> {nc.revenue_source}
                  </div>
                  <div>
                    <strong className="text-slate-300">Cost assumptions:</strong> {nc.cost_assumptions}
                  </div>
                  <div>
                    <strong className="text-slate-300">Deduplication:</strong> {nc.deduplication_logic}
                  </div>
                  <div>
                    <strong className="text-slate-300">Attribution:</strong> {nc.attribution_window}
                  </div>
                </div>
              </div>
            </div>

            {/* 4. Weekly Dealership View */}
            <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-white">Weekly Dealership Breakdown</h2>
                <span className="text-xs text-slate-400">
                  {weekly.length} dated week-dealership bucket(s) observed
                </span>
              </div>

              {weekly.length === 0 ? (
                <div className="rounded-lg border border-dashed border-navy-700 bg-navy-950/50 p-6 text-center text-xs text-slate-400">
                  No dated completed outcomes available for weekly trend aggregation. Artificial trends are not generated.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-navy-700 text-slate-400">
                      <tr>
                        <th className="py-2 pr-3">Week</th>
                        <th className="py-2 pr-3">Dealership</th>
                        <th className="py-2 pr-3">Policy N</th>
                        <th className="py-2 pr-3">Holdout N</th>
                        <th className="py-2 pr-3">Policy Comp.</th>
                        <th className="py-2 pr-3">Holdout Comp.</th>
                        <th className="py-2 pr-3">Policy Rate</th>
                        <th className="py-2 pr-3">Holdout Rate</th>
                        <th className="py-2 pr-3">Diff (pp)</th>
                        <th className="py-2">Coverage</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-800/80 text-slate-200">
                      {weekly.slice(0, 25).map((row) => (
                        <tr key={`${row.week}-${row.dealership_id}`}>
                          <td className="py-2 pr-3 font-mono">{row.week}</td>
                          <td className="py-2 pr-3">{row.dealership_name}</td>
                          <td className="py-2 pr-3">{row.policy_customers.toLocaleString()}</td>
                          <td className="py-2 pr-3">{row.holdout_customers.toLocaleString()}</td>
                          <td className="py-2 pr-3">{row.policy_completions}</td>
                          <td className="py-2 pr-3">{row.holdout_completions}</td>
                          <td className="py-2 pr-3">
                            {row.policy_completion_rate_pct !== null ? `${row.policy_completion_rate_pct}%` : "—"}
                          </td>
                          <td className="py-2 pr-3">
                            {row.holdout_completion_rate_pct !== null ? `${row.holdout_completion_rate_pct}%` : "—"}
                          </td>
                          <td className="py-2 pr-3">
                            {row.difference_pp !== null ? `${row.difference_pp >= 0 ? "+" : ""}${row.difference_pp} pp` : "—"}
                          </td>
                          <td className="py-2">{row.data_coverage_pct}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* 5. Guardrail Panel */}
            <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-5 space-y-4">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-5 w-5 text-emerald-400" />
                <h2 className="text-base font-semibold text-white">Guardrail & Safety Panel</h2>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3 flex flex-col justify-between gap-2">
                  <div className="text-slate-400">Opt-Out Count & Rate</div>
                  {guardrails.opt_out_status === "no_available_data" || guardrails.opt_out_count === null ? (
                    <StatusPill status="no_available_data" count={null} />
                  ) : (
                    <div className="text-sm font-semibold text-white">
                      {guardrails.opt_out_count.toLocaleString()} / {guardrails.opt_out_denominator.toLocaleString()} (
                      {guardrails.opt_out_rate_pct}%)
                    </div>
                  )}
                  <div className="text-[11px] text-slate-400">{guardrails.opt_out_source_label}</div>
                </div>

                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3 flex flex-col justify-between gap-2">
                  <div className="text-slate-400">Contact Eligibility Violations</div>
                  <StatusPill
                    status={guardrails.contact_eligibility_violations.status}
                    count={guardrails.contact_eligibility_violations.count}
                  />
                </div>

                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3 flex flex-col justify-between gap-2">
                  <div className="text-slate-400">Sleeping Dog Attempts</div>
                  <StatusPill
                    status={guardrails.sleeping_dog_attempts.status}
                    count={guardrails.sleeping_dog_attempts.count}
                  />
                </div>

                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3 flex flex-col justify-between gap-2">
                  <div className="text-slate-400">Missing-Consent Attempts</div>
                  <StatusPill
                    status={guardrails.missing_consent_attempts.status}
                    count={guardrails.missing_consent_attempts.count}
                  />
                </div>

                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3 flex flex-col justify-between gap-2">
                  <div className="text-slate-400">
                    Advisor Call-Cap Violations ({guardrails.advisor_cap_violations.cap_per_dealership_day}/day)
                  </div>
                  <StatusPill
                    status={guardrails.advisor_cap_violations.status}
                    count={guardrails.advisor_cap_violations.count}
                  />
                </div>

                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3 flex flex-col justify-between gap-2">
                  <div className="text-slate-400">Quarantined Outcomes</div>
                  <StatusPill
                    status={guardrails.quarantined_outcome_count.status}
                    count={guardrails.quarantined_outcome_count.count}
                  />
                </div>

                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3 flex flex-col justify-between gap-2">
                  <div className="text-slate-400">Unmatched Outcomes</div>
                  <StatusPill
                    status={guardrails.unmatched_outcome_count.status}
                    count={guardrails.unmatched_outcome_count.count}
                  />
                </div>

                <div className="rounded-lg bg-navy-950/70 border border-navy-800 p-3 flex flex-col justify-between gap-2">
                  <div className="text-slate-400">Live Dealership Complaint Rate</div>
                  <StatusPill
                    status={guardrails.live_complaint_rate.status}
                    count={guardrails.live_complaint_rate.count}
                  />
                </div>
              </div>

              {guardrails.global_baseline_safety_context && (
                <div className="rounded-lg border border-navy-700/80 bg-navy-950/60 px-3 py-2 text-xs text-slate-300 flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <strong className="text-slate-200">Global Baseline Safety Context:</strong>{" "}
                    {guardrails.global_baseline_safety_context.baseline_opt_out_count.toLocaleString()} /{" "}
                    {guardrails.global_baseline_safety_context.baseline_cohort_size.toLocaleString()} (
                    {guardrails.global_baseline_safety_context.baseline_opt_out_rate_pct}%) pre-pilot cohort opt-outs
                  </span>
                  <span className="text-[11px] text-slate-400">
                    Excluded from sandbox-only totals
                  </span>
                </div>
              )}

              {guardrails.data_quality_warnings.length > 0 && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 space-y-1">
                  <div className="text-xs font-semibold text-amber-200">Data-Quality Warnings & Limitations</div>
                  <ul className="list-disc pl-5 text-xs text-amber-200/90 space-y-0.5">
                    {guardrails.data_quality_warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {/* 6. Data Source Transparency & Methodology */}
            {methodology && (
              <div className="rounded-xl border border-navy-700/80 bg-navy-900/60 p-5 space-y-4">
                <div className="flex items-center gap-2">
                  <BookOpen className="h-5 w-5 text-cyan-400" />
                  <h2 className="text-base font-semibold text-white">Data Source Transparency & Methodology</h2>
                </div>

                <div>
                  <h3 className="text-xs font-semibold text-slate-300 uppercase tracking-wide mb-2">
                    Outcome Matching & Deduplication Rules
                  </h3>
                  <ul className="list-disc pl-5 text-xs text-slate-300 space-y-1">
                    {methodology.matching_rules.map((rule, i) => (
                      <li key={i}>{rule}</li>
                    ))}
                  </ul>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-navy-700 text-slate-400">
                      <tr>
                        <th className="py-2 pr-3">KPI</th>
                        <th className="py-2 pr-3">Data Source</th>
                        <th className="py-2 pr-3">Calculation</th>
                        <th className="py-2 pr-3">Time Window</th>
                        <th className="py-2 pr-3">Population</th>
                        <th className="py-2 pr-3">Exclusions</th>
                        <th className="py-2">Origin</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-800/80 text-slate-300">
                      {methodology.items.map((item) => (
                        <tr key={item.kpi_name}>
                          <td className="py-2 pr-3 font-medium text-white">{item.kpi_name}</td>
                          <td className="py-2 pr-3">{item.data_source}</td>
                          <td className="py-2 pr-3">{item.calculation}</td>
                          <td className="py-2 pr-3">{item.time_window}</td>
                          <td className="py-2 pr-3">{item.population}</td>
                          <td className="py-2 pr-3">{item.exclusions}</td>
                          <td className="py-2 font-mono text-[11px] text-cyan-300">{item.source_type}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )
      )}
    </div>
  );
}
