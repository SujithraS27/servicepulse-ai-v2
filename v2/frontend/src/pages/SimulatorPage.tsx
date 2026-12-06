import React, { useEffect, useState } from "react";
import { api } from "../api/client";
import type { CustomerListItem } from "../types/api";
import { Badge, Card, ErrorState, LoadingState } from "../components/ui";
import { fmtUsd } from "../utils/format";

interface SimActionComparison {
  action: string;
  display_action: string;
  eligible: boolean;
  eligibility_reason: string;
  p_book_action: number;
  p_book_reminder: number;
  attend_rate: number;
  incremental_completions: number;
  discount_cost: number;
  contact_cost: number;
  expected_net_incremental_value: number;
}

interface SimulatorResponse {
  customer_id: number;
  customer_name: string;
  selected_action: string;
  selected_result: SimActionComparison;
  all_actions: SimActionComparison[];
  formula: string;
  simulated_label: string;
}

export const SimulatorPage: React.FC = () => {
  const [candidates, setCandidates] = useState<CustomerListItem[]>([]);
  const [customerId, setCustomerId] = useState<number>(1);
  const [action, setAction] = useState<string>("proof_flex_slot");
  const [discountCost, setDiscountCost] = useState<number>(25);
  const [attendRate, setAttendRate] = useState<number>(0.8);
  const [margin, setMargin] = useState<number>(120);
  const [isDeckPreset, setIsDeckPreset] = useState<boolean>(false);
  const [res, setRes] = useState<SimulatorResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const buildDeckExampleResponse = (): SimulatorResponse => {
    const pRem = 0.35;
    const arms: { action: string; display_action: string; p: number; dCost: number; cCost: number; note: string }[] = [
      {
        action: "reminder",
        display_action: "Reminder Only",
        p: pRem,
        dCost: 0,
        cCost: 0,
        note: "Illustrative slide-4 scenario (P(book)=35%, illustrative booking probabilities from deck slide 4)",
      },
      {
        action: "proof_flex_slot",
        display_action: "Proof + Flexible Slot",
        p: 0.52,
        dCost: 0,
        cCost: 2,
        note: "Illustrative slide-4 scenario (P(book)=52%, illustrative booking probabilities from deck slide 4)",
      },
      {
        action: "discount",
        display_action: `Discount ($${discountCost})`,
        p: 0.58,
        dCost: discountCost,
        cCost: 0,
        note: "Illustrative slide-4 scenario (P(book)=58%, illustrative booking probabilities from deck slide 4)",
      },
      {
        action: "advisor_call",
        display_action: "Advisor Call (Extra Illustrative)",
        p: 0.48,
        dCost: 0,
        cCost: 8,
        note: "Extra illustrative value (not on deck slide 4; P(book)=48%)",
      },
    ];
    const all_actions: SimActionComparison[] = arms.map((arm) => {
      const nv = arm.p * attendRate * (margin - arm.dCost) - pRem * attendRate * margin - arm.cCost;
      return {
        action: arm.action,
        display_action: arm.display_action,
        eligible: true,
        eligibility_reason: arm.note,
        p_book_action: arm.p,
        p_book_reminder: pRem,
        attend_rate: attendRate,
        incremental_completions: Number(((arm.p - pRem) * attendRate).toFixed(4)),
        discount_cost: arm.dCost,
        contact_cost: arm.cCost,
        expected_net_incremental_value: Number(nv.toFixed(2)),
      };
    });
    const best = all_actions.reduce((a, b) =>
      b.expected_net_incremental_value > a.expected_net_incremental_value ? b : a
    );
    return {
      customer_id: 0,
      customer_name: "Slide 4 Hypothetical (Risk 72% · Declined Front Brakes · Price-Sensitive)",
      selected_action: best.action,
      selected_result: best,
      all_actions,
      formula: "NV(a) = P(book|a) × attend × (margin − discount) − P(book|reminder) × attend × margin − contact_cost",
      simulated_label: "Illustrative hypothetical, not a dataset customer",
    };
  };

  useEffect(() => {
    api
      .customers({ page: 1, page_size: 25, risk_category: "High" })
      .then((d) => {
        setCandidates(d.items);
        if (d.items.length > 0) setCustomerId(d.items[0].customer_id);
      })
      .catch(() => {});
  }, []);

  const runSim = () => {
    if (isDeckPreset) {
      setRes(buildDeckExampleResponse());
      return;
    }
    setLoading(true);
    setError(null);
    api
      .post<SimulatorResponse>("/simulator/what-if", {
        customer_id: customerId,
        action,
        discount_cost: action === "discount" ? discountCost : undefined,
        attend_rate: attendRate,
        service_margin: margin,
      })
      .then(setRes)
      .catch((e) => setError(e instanceof Error ? e.message : "Simulation failed"))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (isDeckPreset || customerId > 0) runSim();
  }, [isDeckPreset, customerId, action, discountCost, attendRate, margin]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-50">What-If Intervention Simulator</h1>
          <p className="text-sm text-slate-400">
            Evaluate Override-3 incremental net value across all 4 interventions. Booking probability is simulated by the T-learner and is not causal proof.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setIsDeckPreset(true);
            setAction("proof_flex_slot");
            setDiscountCost(25);
            setAttendRate(0.8);
            setMargin(120);
          }}
          className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
            isDeckPreset
              ? "border-amber-400 bg-amber-500/15 text-amber-200"
              : "border-cyan-500/40 bg-cyan-500/10 text-cyan-300 hover:bg-cyan-500/20"
          }`}
        >
          Deck example (illustrative)
        </button>
      </div>

      <Card className="p-5">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-5">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Customer</label>
            <select
              value={customerId}
              onChange={(e) => {
                setIsDeckPreset(false);
                setDiscountCost(25);
                setCustomerId(Number(e.target.value));
              }}
              className="w-full truncate rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-sm text-slate-100"
            >
              {candidates.map((c) => (
                <option key={c.customer_id} value={c.customer_id}>
                  #{c.customer_id} — {c.name} ({(c.churn_probability * 100).toFixed(0)}%)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Intervention</label>
            <select
              value={action}
              onChange={(e) => setAction(e.target.value)}
              className="w-full rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-sm text-slate-100"
            >
              <option value="reminder">Reminder Only</option>
              <option value="proof_flex_slot">Proof + Flexible Slot</option>
              <option value="discount">Discount</option>
              <option value="advisor_call">Advisor Call</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">
              Discount Amount ($){isDeckPreset ? " · $25 discount" : ""}
            </label>
            <input
              type="number"
              min={0}
              max={200}
              value={discountCost}
              disabled={!isDeckPreset && action !== "discount"}
              onChange={(e) => setDiscountCost(Number(e.target.value))}
              className="w-full rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-sm text-slate-100 disabled:opacity-40"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Expected Attendance ({(attendRate * 100).toFixed(0)}%)</label>
            <input
              type="range"
              min={0.4}
              max={1.0}
              step={0.05}
              value={attendRate}
              onChange={(e) => setAttendRate(Number(e.target.value))}
              className="w-full mt-2 accent-cyan-400"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Service Margin ($)</label>
            <input
              type="number"
              min={20}
              max={1000}
              value={margin}
              onChange={(e) => setMargin(Number(e.target.value))}
              className="w-full rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-sm text-slate-100"
            />
          </div>
        </div>
      </Card>

      {error ? (
        <ErrorState message={error} onRetry={runSim} />
      ) : loading && !res ? (
        <LoadingState message="Running simulation..." />
      ) : res ? (
        <div className="space-y-4">
          <Card className="p-4 border-cyan-500/30 bg-cyan-950/15">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-medium text-slate-100">
                Customer: <span className="text-cyan-300">{res.customer_name}</span> · Selected:{" "}
                <span className="text-teal-300">{res.selected_result.display_action}</span>
              </div>
              <Badge variant="cyan">{res.simulated_label}</Badge>
            </div>
            <p className="mt-2 font-mono text-xs text-slate-400">Formula: {res.formula}</p>
            {isDeckPreset && (
              <p className="mt-1.5 text-xs text-amber-200/90">
                Using illustrative booking probabilities from deck slide 4 (Reminder 35%, Proof+Slot 52%, Discount 58%) plus Advisor Call (48%, extra illustrative value); adjust Margin, $25 discount, and Attendance above to recompute net value live. Deck scenario is illustrative; model evidence for this arm is not yet distinguishable from zero.
              </p>
            )}
          </Card>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
            {res.all_actions.map((a) => {
              const isSel = a.action === res.selected_action;
              return (
                <Card key={a.action} className={`p-4 space-y-2 ${isSel ? "border-cyan-400 bg-navy-800/90" : ""}`}>
                  <div className="flex items-center justify-between gap-1.5">
                    <h3 className="font-semibold text-slate-100">{a.display_action}</h3>
                    <div className="flex items-center gap-1">
                      {a.action === "proof_flex_slot" && <Badge variant="medium">Provisional</Badge>}
                      <Badge variant={a.eligible ? "teal" : "high"}>{a.eligible ? "Eligible" : "Blocked"}</Badge>
                    </div>
                  </div>
                  <p className="text-2xl font-mono font-semibold text-cyan-300">
                    {fmtUsd(a.expected_net_incremental_value)}
                  </p>
                  <div className="space-y-1 text-xs text-slate-300 pt-2 border-t border-navy-700/60">
                    <div className="flex justify-between">
                      <span className="text-slate-400">
                        P(book | action){isDeckPreset ? " (slide 4)" : ""}
                      </span>
                      <span className="font-mono">{(a.p_book_action * 100).toFixed(1)}%</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Attend Rate</span>
                      <span className="font-mono">{(a.attend_rate * 100).toFixed(0)}%</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Inc. Completions</span>
                      <span className="font-mono">{a.incremental_completions.toFixed(4)}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-400">Discount / Contact</span>
                      <span className="font-mono">
                        ${a.discount_cost.toFixed(0)} / ${a.contact_cost.toFixed(0)}
                      </span>
                    </div>
                  </div>
                  <p className="text-[11px] text-slate-400 pt-1">{a.eligibility_reason}</p>
                  {a.action === "proof_flex_slot" && (
                    <p className="text-[11px] text-amber-200/90 leading-snug">
                      Deck scenario is illustrative; model evidence for this arm is not yet distinguishable from zero (Qini AUQC -3.00 ± 9.39).
                    </p>
                  )}
                </Card>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
};
