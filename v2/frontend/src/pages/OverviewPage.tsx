import React, { useEffect, useState } from "react";
import {
  BarChart,
  Bar,
  LineChart,
  Line,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from "recharts";
import { Users, AlertTriangle, DollarSign, TrendingUp, CheckCircle, Sparkles } from "lucide-react";
import { api } from "../api/client";
import { Card, Badge, ErrorState, LoadingState, StatCard } from "../components/ui";
import { fmtInt, fmtUsd } from "../utils/format";

interface OverviewData {
  kpis: {
    total_customers: number;
    high_risk_customers: number;
    predicted_revenue_at_risk: number;
    potential_recoverable_revenue: number;
    validated_arms_only_nv?: number;
    provisional_arm_nv?: number;
    advisor_call_nv?: number;
    including_provisional_nv?: number;
    provisional_share_pct?: number;
    simulated_won_back_customers: number;
    closed_loop_won_back_mean?: number;
    closed_loop_won_back_std?: number;
    service_completion_rate: number;
    simulated_skip_rate?: number;
  };
  completion_comparison?: { metric: string; label: string; reason: string }[];
  churn_risk_distribution: { bin: string; count: number }[];
  monthly_churn_trends: { month: string; windows: number; observed_skip_rate: number; predicted_risk: number }[];
  service_category_leakage: { category: string; label: string; gap_customers: number; gap_share: number }[];
  retention_funnel: { stage: string; count: number }[];
  scaled_1000_funnel?: { stage: string; actual_count: number; scaled_per_1000: number }[];
  scaled_1000_label?: string;
  recovery_by_action: { action: string; label: string; customers: number; total_sim_net_value: number }[];
  segment_distribution: { segment: string; count: number; share: number }[];
  todays_worklist?: {
    customer_id: number;
    name: string;
    dealership_name: string;
    risk_category: string;
    churn_probability: number;
    wallet_gap_category: string;
    recommended_action: string;
    display_action: string;
    frequency_cap_blocked?: boolean;
    best_contact_window: string;
    estimated_incremental_net_value: number;
    reason: string;
  }[];
  simulated_disclaimer: string;
}

const SEG_COLORS = ["#22d3ee", "#2dd4bf", "#64748b", "#f59e0b"];

export const OverviewPage: React.FC<{ role?: "manager" | "advisor" }> = ({ role = "manager" }) => {
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [deckFlagPct, setDeckFlagPct] = useState(20);
  const [deckContactPct, setDeckContactPct] = useState(60);
  const [deckConvertPct, setDeckConvertPct] = useState(25);
  const [deckAttendPct, setDeckAttendPct] = useState(80);
  const [deckRoValue, setDeckRoValue] = useState(250);
  const [showHowWeDiffer, setShowHowWeDiffer] = useState(false);
  const [hideCapBlocked, setHideCapBlocked] = useState(false);

  const load = () => {
    setError(null);
    api
      .get<OverviewData>("/overview")
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load overview"));
  };

  useEffect(() => {
    load();
  }, []);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <LoadingState message="Loading executive overview..." />;

  const { kpis } = data;
  const skipRatePct = ((kpis.simulated_skip_rate ?? 0.6917) * 100).toFixed(1);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-50">Executive Overview</h1>
          <p className="text-sm text-slate-400">{data.simulated_disclaimer}</p>
        </div>
      </div>

      {/* Prominent Skip-Rate Realism Card (Task 1) */}
      <Card className="p-4 border-amber-500/40 bg-amber-950/20">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-1">
            <div className="text-xs font-semibold uppercase tracking-wider text-amber-300">
              Skip-Rate Realism &amp; Deck Calibration Note
            </div>
            <p className="text-sm text-slate-100 font-medium">
              Simulated skip rate is {skipRatePct}% vs the deck&apos;s illustrative 20% flagged; deck figures are targets, not outputs.
            </p>
            <p className="text-xs text-slate-300">
              Tier breakdown under the deck&apos;s 30/65 thresholds reflects this ~{skipRatePct}% synthetic skip base rate (66.6% High &gt;65%, 33.2% Medium 30–65%, 0.2% Low &lt;30%); real dealership risk bands must be recalibrated in the pilot.
            </p>
          </div>
        </div>
      </Card>

      {/* 6 KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6">
        <StatCard label="Total Customers" value={fmtInt(kpis.total_customers)} icon={<Users className="h-4 w-4" />} />
        <StatCard
          label="High-Risk Customers"
          value={fmtInt(kpis.high_risk_customers)}
          sublabel={`${((kpis.high_risk_customers / Math.max(1, kpis.total_customers)) * 100).toFixed(1)}% (>65% band)`}
          icon={<AlertTriangle className="h-4 w-4 text-rose-400" />}
        />
        <StatCard
          label="Revenue at Risk"
          value={fmtUsd(kpis.predicted_revenue_at_risk, 0)}
          sublabel="Risk-weighted invoice"
          icon={<DollarSign className="h-4 w-4 text-amber-400" />}
          simulated
        />
        <StatCard
          label="Recoverable Net Value"
          value={role === "manager" ? fmtUsd(kpis.potential_recoverable_revenue, 0) : "Manager Only"}
          sublabel={role === "manager" ? "Manager view · Override-3 policy" : "Switch to Manager role for aggregate NV"}
          icon={<TrendingUp className="h-4 w-4 text-cyan-400" />}
          simulated
        />
        <StatCard
          label="Sim. Won-Back (Headline)"
          value={`${(kpis.closed_loop_won_back_mean ?? 743.4).toFixed(1)} ± ${(kpis.closed_loop_won_back_std ?? 144.0).toFixed(1)}`}
          sublabel="closed-loop, 5-seed mean"
          icon={<Sparkles className="h-4 w-4 text-teal-400" />}
          simulated
        />
        <StatCard
          label="Service Completion"
          value={`${(kpis.service_completion_rate * 100).toFixed(1)}%`}
          sublabel="Observed mature windows"
          icon={<CheckCircle className="h-4 w-4 text-emerald-400" />}
        />
      </div>

      <p className="text-xs text-amber-300/90 -mt-3">
        Synthetic data has ~70% skip base rate, so the &gt;65% band is large (66.6%). Deck funnel (20%) is an illustrative example; real bands must be recalibrated in the pilot.
      </p>

      {data.completion_comparison && data.completion_comparison.length > 0 && (
        <Card className="p-4 space-y-2">
          <div className="text-xs font-semibold text-slate-200">
            Incremental Completions Scope Reconciliation (Why 743.4 ± 144.0 / 888 / {fmtInt(kpis.simulated_won_back_customers)} Differ)
          </div>
          <div className="table-wrapper">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-navy-600 text-[11px] uppercase text-slate-400">
                <tr>
                  <th className="py-1.5 pr-3">Scope Label</th>
                  <th className="py-1.5 px-3 text-right">Completions</th>
                  <th className="py-1.5 pl-3">Why This Scope Differs</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-700/60">
                {data.completion_comparison.map((row, idx) => (
                  <tr key={row.label} className={idx === 0 ? "bg-cyan-500/5" : ""}>
                    <td className="py-1.5 pr-3 font-medium text-slate-100">{row.label}</td>
                    <td className="py-1.5 px-3 text-right font-mono text-cyan-300">{row.metric}</td>
                    <td className="py-1.5 pl-3 text-slate-400">{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Validated vs. Provisional Arm Value Breakdown */}
      <Card className="p-4 space-y-2.5 border-amber-500/35">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div className="rounded-lg bg-navy-950/70 border border-emerald-500/30 p-3">
            <div className="text-[11px] uppercase text-emerald-300">Validated arms only (Discount + Reminder)</div>
            <div className="text-lg font-mono font-semibold text-slate-100 mt-0.5">
              {role === "manager" ? fmtUsd(kpis.validated_arms_only_nv ?? 0, 0) : "Manager Only"}
            </div>
            <div className="text-[11px] text-slate-400">
              {role === "manager" ? `Plus Advisor Call: ${fmtUsd(kpis.advisor_call_nv ?? 0, 0)}` : "Switch to Manager for portfolio sums"}
            </div>
          </div>
          <div className="rounded-lg bg-navy-950/70 border border-cyan-500/30 p-3">
            <div className="text-[11px] uppercase text-cyan-300">Including provisional arm</div>
            <div className="text-lg font-mono font-semibold text-cyan-200 mt-0.5">
              {role === "manager" ? fmtUsd(kpis.including_provisional_nv ?? kpis.potential_recoverable_revenue, 0) : "Manager Only"}
            </div>
            <div className="text-[11px] text-slate-400">
              {role === "manager"
                ? `Provisional arm alone: ${fmtUsd(kpis.provisional_arm_nv ?? 0, 0)}`
                : "Total existing recoverable NV"}
            </div>
          </div>
          <div className="rounded-lg bg-navy-950/70 border border-amber-500/30 p-3">
            <div className="text-[11px] uppercase text-amber-300">Provisional share %</div>
            <div className="text-lg font-mono font-semibold text-amber-200 mt-0.5">
              {role === "manager" ? `${(kpis.provisional_share_pct ?? 0).toFixed(1)}%` : "Manager Only"}
            </div>
            <div className="text-[11px] text-slate-400">From Proof + Flexible Slot (Qini -3.00 ± 9.39)</div>
          </div>
        </div>
        <p className="text-xs text-amber-200">
          Proof + Flexible Slot is shown as a pilot arm to be tested; its value is not yet distinguishable from zero.
        </p>
      </Card>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-200 mb-4">Churn-Risk Distribution (Calibrated P(skip))</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.churn_risk_distribution}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="bin" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9" }} />
                <Bar dataKey="count" fill="#06b6d4" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-200 mb-4">Monthly Churn Trends (Observed vs. Predicted)</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.monthly_churn_trends}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="month" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} domain={[0.5, 0.85]} />
                <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9" }} />
                <Legend />
                <Line type="monotone" dataKey="observed_skip_rate" name="Observed Skip Rate" stroke="#f59e0b" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="predicted_risk" name="Predicted Risk" stroke="#22d3ee" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-200 mb-1">Customers with a 180-Day Gap Flag, by Category</h2>
          <p className="text-xs text-slate-400 mb-3">
            Counts fixed 180-day binary no-completion flags (<span className="font-mono">cat_gap_*</span> = 1 when no shop completion occurred in the prior 180 days, so 24–48 mo categories read ~90%). Wallet Gap uses category-specific due intervals (6–48 mo) and therefore reports a distinct measure.
          </p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.service_category_leakage} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                <YAxis dataKey="label" type="category" stroke="#94a3b8" fontSize={11} width={115} />
                <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9" }} />
                <Bar dataKey="gap_customers" name="Customers w/ 180d Flag" fill="#2dd4bf" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-200 mb-4">Simulated Recovery by Recommended Action</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.recovery_by_action} margin={{ bottom: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="label" stroke="#94a3b8" fontSize={10} interval={0} angle={-12} textAnchor="end" />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9" }} />
                <Bar dataKey="total_sim_net_value" name="Sim. Net Value ($)" fill="#22d3ee" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-200 mb-4">Retention Funnel (Simulated Policy Flow)</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.retention_funnel} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                <YAxis dataKey="stage" type="category" stroke="#94a3b8" fontSize={11} width={170} />
                <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9" }} />
                <Bar dataKey="count" fill="#0891b2" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-200 mb-4">Customer Uplift Segment Distribution (Simulated)</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data.segment_distribution} dataKey="count" nameKey="segment" cx="50%" cy="50%" outerRadius={85} label>
                  {data.segment_distribution.map((_, idx) => (
                    <Cell key={idx} fill={SEG_COLORS[idx % SEG_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9" }} />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card className="p-5">
          <h2 className="text-sm font-semibold text-slate-200 mb-1">
            {data.scaled_1000_label ?? "Illustrative Population Breakdown (Scaled from 25,000 Customers)"}
          </h2>
          <p className="text-xs text-slate-400 mb-3">
            Separate population measures scaled per 1,000 customers — not sequential conversion stages (actual counts in parentheses).
          </p>
          <div className="space-y-2.5">
            {(data.scaled_1000_funnel ?? []).map((f) => {
              const pct = Math.max(4, Math.round((f.scaled_per_1000 / 1000) * 100));
              return (
                <div key={f.stage} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-200">{f.stage}</span>
                    <span className="font-mono text-cyan-300">
                      {fmtInt(f.scaled_per_1000)} / 1,000{" "}
                      <span className="text-slate-400">({fmtInt(f.actual_count)} actual)</span>
                    </span>
                  </div>
                  <div className="h-2 w-full rounded bg-navy-950">
                    <div className="h-2 rounded bg-gradient-to-r from-cyan-500 to-teal-400" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </Card>

        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
            <h2 className="text-sm font-semibold text-amber-200">
              Deck illustration (Editable Slide 5 Funnel · Not Simulator Output)
            </h2>
            <button
              type="button"
              onClick={() => {
                setDeckFlagPct(20);
                setDeckContactPct(60);
                setDeckConvertPct(25);
                setDeckAttendPct(80);
                setDeckRoValue(250);
              }}
              className="rounded border border-navy-700 bg-navy-950 px-2 py-0.5 text-[11px] text-slate-300 hover:border-cyan-500"
            >
              Reset 20/60/25/80/$250
            </button>
          </div>
          <p className="text-xs text-slate-400 mb-3">
            Synthetic dataset skip rate is ~{((data.kpis.simulated_skip_rate ?? 0.697) * 100).toFixed(1)}% (~70% baseline skip), vs. the deck&apos;s illustrative 20% flagged assumption below.
          </p>
          <div className="grid grid-cols-5 gap-1.5 mb-3 text-[11px]">
            <label className="space-y-0.5 text-slate-400">
              <span>Flag %</span>
              <input
                type="number"
                min={1}
                max={100}
                value={deckFlagPct}
                onChange={(e) => setDeckFlagPct(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
                className="w-full rounded border border-navy-700 bg-navy-950 px-1.5 py-1 font-mono text-slate-100"
              />
            </label>
            <label className="space-y-0.5 text-slate-400">
              <span>Contact %</span>
              <input
                type="number"
                min={1}
                max={100}
                value={deckContactPct}
                onChange={(e) => setDeckContactPct(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
                className="w-full rounded border border-navy-700 bg-navy-950 px-1.5 py-1 font-mono text-slate-100"
              />
            </label>
            <label className="space-y-0.5 text-slate-400">
              <span>Book %</span>
              <input
                type="number"
                min={1}
                max={100}
                value={deckConvertPct}
                onChange={(e) => setDeckConvertPct(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
                className="w-full rounded border border-navy-700 bg-navy-950 px-1.5 py-1 font-mono text-slate-100"
              />
            </label>
            <label className="space-y-0.5 text-slate-400">
              <span>Show %</span>
              <input
                type="number"
                min={1}
                max={100}
                value={deckAttendPct}
                onChange={(e) => setDeckAttendPct(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
                className="w-full rounded border border-navy-700 bg-navy-950 px-1.5 py-1 font-mono text-slate-100"
              />
            </label>
            <label className="space-y-0.5 text-slate-400">
              <span>Avg RO $</span>
              <input
                type="number"
                min={1}
                max={2000}
                value={deckRoValue}
                onChange={(e) => setDeckRoValue(Math.max(0, Number(e.target.value) || 0))}
                className="w-full rounded border border-navy-700 bg-navy-950 px-1.5 py-1 font-mono text-slate-100"
              />
            </label>
          </div>
          {(() => {
            const base = 1000;
            const flagged = Math.round(base * (deckFlagPct / 100));
            const contacted = Math.round(flagged * (deckContactPct / 100));
            const booked = Math.round(contacted * (deckConvertPct / 100));
            const completed = Math.round(booked * (deckAttendPct / 100));
            const grossRo = completed * deckRoValue;
            const stages = [
              { label: "Active customers", value: fmtInt(base), pct: 100 },
              { label: `Flagged (${deckFlagPct}%)`, value: fmtInt(flagged), pct: deckFlagPct },
              { label: `Contacted (${deckContactPct}%)`, value: fmtInt(contacted), pct: Math.round((contacted / base) * 100) },
              { label: `Booked (${deckConvertPct}%)`, value: fmtInt(booked), pct: Math.max(3, Math.round((booked / base) * 100)) },
              { label: `Completed (${deckAttendPct}%)`, value: fmtInt(completed), pct: Math.max(2, Math.round((completed / base) * 100)) },
            ];
            return (
              <div className="space-y-2">
                {stages.map((s) => (
                  <div key={s.label} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="text-slate-200">{s.label}</span>
                      <span className="font-mono text-amber-300">{s.value}</span>
                    </div>
                    <div className="h-1.5 w-full rounded bg-navy-950">
                      <div className="h-1.5 rounded bg-amber-400/80" style={{ width: `${Math.max(2, s.pct)}%` }} />
                    </div>
                  </div>
                ))}
                <div className="mt-2 rounded border border-amber-500/30 bg-amber-950/20 px-3 py-2 text-xs text-amber-200 flex flex-wrap items-center justify-between gap-2">
                  <span>
                    Gross RO revenue: <strong className="font-mono">{fmtUsd(grossRo)}</strong> ({fmtInt(completed)} × {fmtUsd(deckRoValue)})
                  </span>
                  <span className="text-[11px] text-amber-300/90">before incentive and operating costs. Not profit.</span>
                </div>
              </div>
            );
          })()}
        </Card>
      </div>

      {data.todays_worklist && data.todays_worklist.length > 0 && (
        <Card className="p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Today&apos;s Worklist (Top 10 Eligible Candidates)
              </h2>
              <p className="text-xs text-slate-400">
                Ranked by simulated Net Value with consent, Sleeping Dog suppression, 20/day advisor capacity, and frequency caps evaluated (Synthetic prior-contact history (demo)).
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={hideCapBlocked}
                  onChange={(e) => setHideCapBlocked(e.target.checked)}
                  className="rounded border-navy-600 bg-navy-900"
                />
                <span>Hide cap-blocked</span>
              </label>
              <Badge variant="cyan">Synthetic · Guardrails Active</Badge>
            </div>
          </div>
          <div className="table-wrapper">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-navy-600 uppercase text-slate-400">
                <tr>
                  <th className="py-2 pr-3">Customer</th>
                  <th className="py-2 px-3">Risk Band</th>
                  <th className="py-2 px-3">Wallet-Gap Category</th>
                  <th className="py-2 px-3">Recommended Action</th>
                  <th className="py-2 px-3">Best Contact Window</th>
                  <th className="py-2 px-3 text-right">Sim. Net Value</th>
                  <th className="py-2 pl-3">One-Line Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-700/60">
                {data.todays_worklist
                  .filter((w) => !(hideCapBlocked && w.frequency_cap_blocked))
                  .map((w) => (
                    <tr key={w.customer_id} className="hover:bg-navy-800/40">
                      <td className="py-2 pr-3 font-medium text-slate-100">
                        {w.name} <span className="text-slate-400 font-normal">(#{w.customer_id})</span>
                      </td>
                      <td className="py-2 px-3">
                        <Badge variant={w.risk_category === "High" ? "high" : w.risk_category === "Medium" ? "medium" : "low"}>
                          {w.risk_category} ({(w.churn_probability * 100).toFixed(0)}%)
                        </Badge>
                      </td>
                      <td className="py-2 px-3 text-slate-300">{w.wallet_gap_category}</td>
                      <td className="py-2 px-3">
                        <div className="flex items-center gap-1.5">
                          <Badge variant={w.frequency_cap_blocked ? "high" : "teal"}>{w.display_action}</Badge>
                          {w.recommended_action === "proof_flex_slot" && <Badge variant="medium">Provisional</Badge>}
                        </div>
                      </td>
                      <td className="py-2 px-3 font-mono text-[11px] text-slate-300">{w.best_contact_window}</td>
                      <td className="py-2 px-3 text-right font-mono font-semibold text-cyan-300">
                        {fmtUsd(w.estimated_incremental_net_value)}
                      </td>
                      <td className={`py-2 pl-3 ${w.frequency_cap_blocked ? "text-rose-300 font-medium" : "text-slate-400"}`}>
                        {w.reason}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <Card className="p-4 space-y-2 text-xs text-slate-300">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setShowHowWeDiffer((v) => !v)}
            className="text-left font-semibold text-cyan-300 hover:text-cyan-200 flex items-center gap-2"
          >
            <span>{showHowWeDiffer ? "▼" : "▶"} How we differ (Architecture vs. Generic Reminder Tools)</span>
          </button>
          <span className="text-[11px] text-amber-300">Competitor coverage to be validated.</span>
        </div>
        {showHowWeDiffer && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-navy-700/60">
            <div className="rounded bg-navy-950/70 p-3 space-y-1">
              <div className="font-semibold text-slate-200">Typical Rule-Based Scheduler</div>
              <p className="text-slate-400">
                Fixed mileage/time triggers send identical messages or discounts to everyone, often discounting Sure Things or irritating Sleeping Dogs without profit-level guardrails.
              </p>
            </div>
            <div className="rounded bg-navy-950/70 p-3 space-y-1">
              <div className="font-semibold text-cyan-300">ServicePulse AI V2 Approach</div>
              <p className="text-slate-300">
                Pairs calibrated skip-risk scoring with 5-arm incremental uplift &amp; Net Value selection, 6-category non-accusatory wallet-gap inference, and hard consent, Sleeping Dog, 20/day advisor capacity, and frequency caps (Competitor coverage to be validated).
              </p>
            </div>
          </div>
        )}
      </Card>

      <Card className="p-4 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
        <span>
          <strong className="text-cyan-300">Risk &amp; Operational KPI Coverage:</strong> High Risk displays customers with calibrated skip probability &gt;65% (Medium 30–65%, Low &lt;30%). Deck slide 5 funnel is illustrative; prototype figures come from the synthetic simulator.
        </span>
        <span className="text-slate-400">
          See <strong className="text-slate-200">KPIs, Timing &amp; Playbook</strong> for Wallet Share/Vehicle, Declined-Work Conversion, Opt-Out Guardrail &amp; Pilot-Only CSAT/Complaints.
        </span>
      </Card>
    </div>
  );
};
