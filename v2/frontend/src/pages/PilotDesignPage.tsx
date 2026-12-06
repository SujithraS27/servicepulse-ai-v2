import React, { useEffect, useState } from "react";
import { ClipboardCheck } from "lucide-react";
import { api } from "../api/client";
import { Badge, Card, ErrorState, LoadingState } from "../components/ui";
import { fmtInt } from "../utils/format";

interface BalanceRow {
  group: string;
  total_n: number;
  treatment_n: number;
  holdout_n: number;
  treatment_pct: number;
  holdout_pct: number;
}

interface SampleSizeResult {
  baseline_rate: number;
  target_rate: number;
  mde_pp: number;
  alpha: number;
  power: number;
  treatment_share: number;
  holdout_share: number;
  allocation_ratio_r: number;
  treatment_n: number;
  holdout_n: number;
  total_n: number;
  formula_name: string;
}

interface PilotDesignData {
  disclosure: string;
  sample_size: SampleSizeResult;
  benchmarks: {
    plus_3pp: SampleSizeResult;
    plus_5pp: SampleSizeResult;
    per_dealership_n?: number;
    n_dealerships?: number;
    single_dealer_achievable_mde_pp?: number;
    discrepancy_note: string;
  };
  randomisation_preview: {
    seed: number;
    read_only_note: string;
    total_customers: number;
    treatment_n: number;
    holdout_n: number;
    treatment_pct: number;
    holdout_pct: number;
    by_dealership: BalanceRow[];
    by_risk_tier: BalanceRow[];
    by_segment: BalanceRow[];
  };
  readiness_checklist: {
    item: string;
    synthetic_status: string;
    real_dealer_status: string;
    note: string;
  }[];
  stop_rules: {
    rule_id: string;
    label: string;
    threshold_value: number;
    unit: string;
    status: string;
    action: string;
  }[];
}

export const PilotDesignPage: React.FC = () => {
  const [baselineRate, setBaselineRate] = useState(0.337);
  const [mdePp, setMdePp] = useState(3.0);
  const [alpha, setAlpha] = useState(0.05);
  const [power, setPower] = useState(0.8);
  const [treatmentShare, setTreatmentShare] = useState(0.9);
  const [seed, setSeed] = useState(42);
  const [optOutStopPp, setOptOutStopPp] = useState(1.0);
  const [complaintMultStop, setComplaintMultStop] = useState(2.0);
  const [advisorCapStop, setAdvisorCapStop] = useState(20);
  const [minNetContribStop, setMinNetContribStop] = useState(0.0);

  const [data, setData] = useState<PilotDesignData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setError(null);
    const qs = new URLSearchParams({
      baseline_rate: String(baselineRate),
      mde_pp: String(mdePp),
      alpha: String(alpha),
      power: String(power),
      treatment_share: String(treatmentShare),
      seed: String(seed),
      opt_out_stop_pp: String(optOutStopPp),
      complaint_mult_stop: String(complaintMultStop),
      advisor_cap_stop: String(advisorCapStop),
      min_net_contrib_stop: String(minNetContribStop),
    });
    api
      .get<PilotDesignData>(`/pilot-design?${qs.toString()}`)
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Error"));
  };

  useEffect(() => {
    load();
  }, [baselineRate, mdePp, alpha, power, treatmentShare, seed, optOutStopPp, complaintMultStop, advisorCapStop, minNetContribStop]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <LoadingState message="Loading pilot design calculator & readiness..." />;

  return (
    <div className="space-y-6 text-[15px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold text-slate-50 flex items-center gap-2">
            <ClipboardCheck className="h-5 w-5 text-cyan-400" /> Pilot Design &amp; Readiness (90:10 Holdout)
          </h1>
          <p className="text-base text-amber-300 mt-0.5">{data.disclosure}</p>
        </div>
        <Badge variant="medium">Read-Only Planning Tool · No Live Assignments</Badge>
      </div>

      {/* 1. Sample-Size Calculator */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-100">
            Two-Proportion Unequal-Allocation Sample-Size Calculator ({Math.round(treatmentShare * 100)}% Treatment / {Math.round((1 - treatmentShare) * 100)}% Holdout)
          </h2>
          <Badge variant="cyan">r = {data.sample_size.allocation_ratio_r}:1 Allocation</Badge>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-sm">
          <label className="space-y-1">
            <span className="text-slate-400 block">Allocation Ratio</span>
            <select
              value={String(treatmentShare)}
              onChange={(e) => setTreatmentShare(Number(e.target.value) || 0.9)}
              className="w-full rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 font-mono text-slate-100"
            >
              <option value="0.9">90:10 Holdout</option>
              <option value="0.8">80:20 Holdout</option>
              <option value="0.75">75:25 Holdout</option>
              <option value="0.5">50:50 Balanced</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Baseline Rate (p₀)</span>
            <input
              type="number"
              step="0.01"
              min="0.05"
              max="0.90"
              value={baselineRate}
              onChange={(e) => setBaselineRate(Number(e.target.value) || 0.337)}
              className="w-full rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 font-mono text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Min. Detectable Effect (+pp)</span>
            <input
              type="number"
              step="0.5"
              min="1.0"
              max="25.0"
              value={mdePp}
              onChange={(e) => setMdePp(Number(e.target.value) || 3.0)}
              className="w-full rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 font-mono text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Two-Sided α</span>
            <input
              type="number"
              step="0.01"
              min="0.01"
              max="0.20"
              value={alpha}
              onChange={(e) => setAlpha(Number(e.target.value) || 0.05)}
              className="w-full rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 font-mono text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Power (1 − β)</span>
            <input
              type="number"
              step="0.05"
              min="0.50"
              max="0.99"
              value={power}
              onChange={(e) => setPower(Number(e.target.value) || 0.8)}
              className="w-full rounded border border-navy-600 bg-navy-950 px-2.5 py-1.5 font-mono text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="rounded-lg bg-navy-950/70 border border-navy-700/60 p-3">
            <div className="text-xs uppercase text-slate-400">Treatment Group ({Math.round(treatmentShare * 100)}%)</div>
            <div className="text-2xl font-mono font-semibold text-cyan-300 mt-1">
              {fmtInt(data.sample_size.treatment_n)}
            </div>
          </div>
          <div className="rounded-lg bg-navy-950/70 border border-navy-700/60 p-3">
            <div className="text-xs uppercase text-slate-400">Holdout Group ({Math.round((1 - treatmentShare) * 100)}%)</div>
            <div className="text-2xl font-mono font-semibold text-teal-300 mt-1">
              {fmtInt(data.sample_size.holdout_n)}
            </div>
          </div>
          <div className="rounded-lg bg-navy-950/70 border border-navy-700/60 p-3">
            <div className="text-xs uppercase text-slate-400">Total Required Sample</div>
            <div className="text-2xl font-mono font-semibold text-slate-100 mt-1">
              {fmtInt(data.sample_size.total_n)}
            </div>
          </div>
        </div>

        <div className="rounded-lg border border-cyan-500/30 bg-cyan-950/20 px-3.5 py-2.5 text-sm text-slate-200">
          <span className="font-semibold text-cyan-300">Recommended Rollout Path:</span> Run shadow mode in one dealership with holdout, then multi-store pooling to detect +3 pp.
        </div>

        <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3 text-sm text-slate-300 space-y-1">
          <div>
            <strong>Primary Endpoint:</strong> service completion within 30 days after the due date.
          </div>
          <div>
            <strong>Formula:</strong> {data.sample_size.formula_name}.
          </div>
          <div>
            <strong>Reference Benchmarks (p₀={data.sample_size.baseline_rate.toFixed(3)}, α={data.sample_size.alpha}, power={data.sample_size.power}):</strong>{" "}
            +3 pp requires <span className="font-mono text-cyan-300">{fmtInt(data.benchmarks.plus_3pp.total_n)}</span> ({fmtInt(data.benchmarks.plus_3pp.treatment_n)} treat / {fmtInt(data.benchmarks.plus_3pp.holdout_n)} holdout); +5 pp requires <span className="font-mono text-cyan-300">{fmtInt(data.benchmarks.plus_5pp.total_n)}</span> ({fmtInt(data.benchmarks.plus_5pp.treatment_n)} treat / {fmtInt(data.benchmarks.plus_5pp.holdout_n)} holdout).
          </div>
          <div className="text-amber-300">
            <strong>Single-Dealership Constraint:</strong> Per-dealership customers ≈{" "}
            <span className="font-mono">{fmtInt(data.benchmarks.per_dealership_n ?? 5000)}</span> ({fmtInt(data.randomisation_preview.total_customers)} / {data.benchmarks.n_dealerships ?? 5}). For +3 pp this requires{" "}
            <span className="font-mono">{fmtInt(data.benchmarks.plus_3pp.total_n)}</span>; use all {data.benchmarks.n_dealerships ?? 5} dealerships or a larger MDE. With 1 dealership (~{fmtInt(data.benchmarks.per_dealership_n ?? 5000)} customers, 90:10 split, p₀={data.sample_size.baseline_rate.toFixed(3)}, α={data.sample_size.alpha}, power={data.sample_size.power}), the achievable MDE is{" "}
            <span className="font-mono font-semibold">+{(data.benchmarks.single_dealer_achievable_mde_pp ?? 6.4).toFixed(2)} pp</span>.
          </div>
          <div className="text-slate-400">{data.benchmarks.discrepancy_note}</div>
        </div>
      </Card>

      {/* 2. Deterministic 90:10 Randomisation Balance Preview */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-100">Deterministic 90:10 Randomisation Balance Preview</h2>
            <p className="text-sm text-slate-400">{data.randomisation_preview.read_only_note}</p>
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-300">
            <span>Seed:</span>
            <input
              type="number"
              min="0"
              value={seed}
              onChange={(e) => setSeed(Number(e.target.value) || 0)}
              className="w-20 rounded border border-navy-600 bg-navy-950 px-2 py-1 font-mono text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
          <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3">
            <div className="text-slate-400">Preview Pool</div>
            <div className="font-mono text-lg text-slate-100">{fmtInt(data.randomisation_preview.total_customers)}</div>
          </div>
          <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3">
            <div className="text-slate-400">Simulated Treatment ({data.randomisation_preview.treatment_pct}%)</div>
            <div className="font-mono text-lg text-cyan-300">{fmtInt(data.randomisation_preview.treatment_n)}</div>
          </div>
          <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3">
            <div className="text-slate-400">Simulated Holdout ({data.randomisation_preview.holdout_pct}%)</div>
            <div className="font-mono text-lg text-teal-300">{fmtInt(data.randomisation_preview.holdout_n)}</div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {[
            { title: "By Dealership", rows: data.randomisation_preview.by_dealership },
            { title: "By Risk Tier", rows: data.randomisation_preview.by_risk_tier },
            { title: "By Customer Segment", rows: data.randomisation_preview.by_segment },
          ].map((grp) => (
            <div key={grp.title} className="rounded border border-navy-700/60 bg-navy-950/50 p-3">
              <div className="text-sm font-semibold text-slate-200 mb-2">{grp.title}</div>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-navy-700 text-slate-400">
                  <tr>
                    <th className="py-1">Group</th>
                    <th className="py-1 text-right">Treat</th>
                    <th className="py-1 text-right">Holdout</th>
                    <th className="py-1 text-right">Split %</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-800/70">
                  {grp.rows.map((r) => (
                    <tr key={r.group}>
                      <td className="py-1 text-slate-200">{r.group}</td>
                      <td className="py-1 text-right font-mono text-cyan-300">{fmtInt(r.treatment_n)}</td>
                      <td className="py-1 text-right font-mono text-teal-300">{fmtInt(r.holdout_n)}</td>
                      <td className="py-1 text-right font-mono text-slate-300">
                        {r.treatment_pct.toFixed(1)}/{r.holdout_pct.toFixed(1)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </div>

        <p className="text-sm text-slate-300">
          Randomisation occurs after baseline eligibility and consent checks. Sleeping Dog suppression is applied within the treatment arm; consent restrictions apply to both arms.
        </p>
      </Card>

      {/* 3. Readiness Checklist & 4. Configurable Proposed Stop Rules */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card className="p-5 space-y-3">
          <h2 className="text-base font-semibold text-slate-100">
            Pilot Readiness Checklist (Synthetic Prototype vs. Real Dealership Integration)
          </h2>
          <div className="space-y-2 text-sm">
            {data.readiness_checklist.map((item) => (
              <div key={item.item} className="rounded bg-navy-950/70 border border-navy-700/60 p-3 space-y-1">
                <div className="font-semibold text-slate-100">{item.item}</div>
                <div className="flex flex-wrap gap-2">
                  <Badge variant="teal">{item.synthetic_status}</Badge>
                  <Badge variant="medium">{item.real_dealer_status}</Badge>
                </div>
                <p className="text-slate-400">{item.note}</p>
              </div>
            ))}
          </div>
        </Card>

        <Card className="p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-slate-100">Configurable Stop-Rule Thresholds</h2>
            <Badge variant="medium">Proposed (Unvalidated)</Badge>
          </div>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <label className="space-y-1">
              <span className="text-slate-400 block">Opt-Out Spike (+pp)</span>
              <input
                type="number"
                step="0.5"
                min="0.5"
                max="10"
                value={optOutStopPp}
                onChange={(e) => setOptOutStopPp(Number(e.target.value) || 1.0)}
                className="w-full rounded border border-navy-600 bg-navy-950 px-2 py-1 font-mono text-slate-100"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400 block">Complaint Multiplier (x)</span>
              <input
                type="number"
                step="0.5"
                min="1.5"
                max="10"
                value={complaintMultStop}
                onChange={(e) => setComplaintMultStop(Number(e.target.value) || 2.0)}
                className="w-full rounded border border-navy-600 bg-navy-950 px-2 py-1 font-mono text-slate-100"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400 block">Advisor Call Cap (/day)</span>
              <input
                type="number"
                step="1"
                min="1"
                max="100"
                value={advisorCapStop}
                onChange={(e) => setAdvisorCapStop(Number(e.target.value) || 20)}
                className="w-full rounded border border-navy-600 bg-navy-950 px-2 py-1 font-mono text-slate-100"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400 block">Min 14d Net Contrib ($)</span>
              <input
                type="number"
                step="100"
                value={minNetContribStop}
                onChange={(e) => setMinNetContribStop(Number(e.target.value) || 0)}
                className="w-full rounded border border-navy-600 bg-navy-950 px-2 py-1 font-mono text-slate-100"
              />
            </label>
          </div>
          <div className="space-y-2 text-sm">
            {data.stop_rules.map((rule) => (
              <div key={rule.rule_id} className="rounded bg-navy-950/70 border border-navy-700/60 p-2.5 flex items-start justify-between gap-2">
                <div>
                  <div className="font-semibold text-slate-100">{rule.label}</div>
                  <div className="text-slate-400">{rule.action}</div>
                </div>
                <div className="text-right shrink-0">
                  <div className="font-mono text-cyan-300">
                    {rule.threshold_value} {rule.unit}
                  </div>
                  <div className="text-xs text-amber-300">{rule.status}</div>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
};
