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
import { Card, ErrorState, LoadingState, StatCard } from "../components/ui";
import { fmtInt, fmtUsd } from "../utils/format";

interface OverviewData {
  kpis: {
    total_customers: number;
    high_risk_customers: number;
    predicted_revenue_at_risk: number;
    potential_recoverable_revenue: number;
    simulated_won_back_customers: number;
    service_completion_rate: number;
    simulated_skip_rate?: number;
  };
  churn_risk_distribution: { bin: string; count: number }[];
  monthly_churn_trends: { month: string; windows: number; observed_skip_rate: number; predicted_risk: number }[];
  service_category_leakage: { category: string; label: string; gap_customers: number; gap_share: number }[];
  retention_funnel: { stage: string; count: number }[];
  scaled_1000_funnel?: { stage: string; actual_count: number; scaled_per_1000: number }[];
  scaled_1000_label?: string;
  recovery_by_action: { action: string; label: string; customers: number; total_sim_net_value: number }[];
  segment_distribution: { segment: string; count: number; share: number }[];
  simulated_disclaimer: string;
}

const SEG_COLORS = ["#22d3ee", "#2dd4bf", "#64748b", "#f59e0b"];

export const OverviewPage: React.FC = () => {
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);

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
          value={fmtUsd(kpis.potential_recoverable_revenue, 0)}
          sublabel="Override-3 uplift policy"
          icon={<TrendingUp className="h-4 w-4 text-cyan-400" />}
          simulated
        />
        <StatCard
          label="Sim. Won-Back (Expected)"
          value={fmtInt(kpis.simulated_won_back_customers)}
          sublabel="Full pop. expected completions*"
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
        Synthetic data has ~70% skip base rate, so the &gt;65% band is large (66.6%). Deck funnel (20%) is an illustrative example; real bands must be recalibrated in the pilot. *Headline won-back ({fmtInt(kpis.simulated_won_back_customers)} full-population expected) differs from 5-Policy Replay (888 on 24,737 test windows) and Closed Loop (743.4 ± 144.0 5-seed mean across 90% policy arms).
      </p>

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
      </div>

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
