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
  const [discountMode, setDiscountMode] = useState<"flat" | "percent">("flat");
  const [discountCost, setDiscountCost] = useState<number>(25);
  const [discountPct, setDiscountPct] = useState<number>(10);
  const [orderValue, setOrderValue] = useState<number>(250);
  const [attendRate, setAttendRate] = useState<number>(0.8);
  const [margin, setMargin] = useState<number>(120);
  const [isDeckPreset, setIsDeckPreset] = useState<boolean>(false);
  const [res, setRes] = useState<SimulatorResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const effectiveDiscountCost =
    discountMode === "percent" ? Number(((discountPct / 100) * orderValue).toFixed(2)) : discountCost;

  const buildDeckExampleResponse = (): SimulatorResponse => {
    const pRem = 0.35;
    const discLabel =
      discountMode === "percent"
        ? `${discountPct}% Discount ($${effectiveDiscountCost.toFixed(0)} on $${orderValue.toFixed(0)})`
        : `Discount ($${effectiveDiscountCost.toFixed(0)})`;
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
        display_action: discLabel,
        p: 0.58,
        dCost: effectiveDiscountCost,
        cCost: 0,
        note: "Illustrative slide-4 scenario (P(book)=58%, illustrative booking probabilities from deck slide 4)",
      },
      {
        action: "advisor_call",
        display_action: "Advisor Call (prototype extension, not in deck)",
        p: 0.48,
        dCost: 0,
        cCost: 8,
        note: "Prototype extension, not in deck (extra illustrative booking probability 48%)",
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
      customer_name: "Slide 4 hypothetical (Risk 72% High · Declined Front Brakes at 30,000 km · Price-Sensitive)",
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
        discount_mode: discountMode,
        discount_cost: discountMode === "flat" && action === "discount" ? discountCost : undefined,
        discount_pct: discountMode === "percent" && action === "discount" ? discountPct : undefined,
        order_value: orderValue,
        attend_rate: attendRate,
        service_margin: margin,
      })
      .then(setRes)
      .catch((e) => setError(e instanceof Error ? e.message : "Simulation failed"))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (isDeckPreset || customerId > 0) runSim();
  }, [isDeckPreset, customerId, action, discountMode, discountCost, discountPct, orderValue, attendRate, margin]);

  const deckDiscArm = res?.all_actions.find((a) => a.action === "discount");
  const deckProofArm = res?.all_actions.find((a) => a.action === "proof_flex_slot");

  return (
    <div className="space-y-6 text-[15px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold text-slate-50">What-If Intervention Simulator</h1>
          <p className="text-base text-slate-400">
            Evaluate Override-3 incremental net value across all 4 interventions. Booking probability is simulated by the T-learner and is not causal proof.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setIsDeckPreset(true);
            setAction("proof_flex_slot");
            setDiscountMode("percent");
            setDiscountPct(10);
            setOrderValue(250);
            setDiscountCost(25);
            setAttendRate(0.8);
            setMargin(120);
          }}
          className={`rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors ${
            isDeckPreset
              ? "border-amber-400 bg-amber-500/15 text-amber-200"
              : "border-cyan-500/40 bg-cyan-500/10 text-cyan-300 hover:bg-cyan-500/20"
          }`}
        >
          Slide 4 hypothetical
        </button>
      </div>

      <Card className="p-5 space-y-4">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-6">
          <div>
            <label className="block text-sm text-slate-400 mb-1">Customer</label>
            <select
              value={customerId}
              onChange={(e) => {
                setIsDeckPreset(false);
                setDiscountMode("flat");
                setDiscountCost(25);
                setCustomerId(Number(e.target.value));
              }}
              className="w-full truncate rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-base text-slate-100"
            >
              {candidates.map((c) => (
                <option key={c.customer_id} value={c.customer_id}>
                  #{c.customer_id} — {c.name} ({(c.churn_probability * 100).toFixed(0)}%)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-sm text-slate-400 mb-1">Intervention</label>
            <select
              value={action}
              onChange={(e) => setAction(e.target.value)}
              className="w-full rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-base text-slate-100"
            >
              <option value="reminder">Reminder Only</option>
              <option value="proof_flex_slot">Proof + Flexible Slot</option>
              <option value="discount">Discount</option>
              <option value="advisor_call">Advisor Call</option>
            </select>
          </div>
          <div>
            <label className="block text-sm text-slate-400 mb-1">Discount Type</label>
            <select
              value={discountMode}
              disabled={!isDeckPreset && action !== "discount"}
              onChange={(e) => setDiscountMode(e.target.value === "percent" ? "percent" : "flat")}
              className="w-full rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-base text-slate-100 disabled:opacity-40"
            >
              <option value="flat">Flat ($25 default)</option>
              <option value="percent">% of Order ($250 base)</option>
            </select>
          </div>
          {discountMode === "percent" ? (
            <div>
              <label className="block text-sm text-slate-400 mb-1">
                Discount % (= ${effectiveDiscountCost.toFixed(0)} on ${orderValue})
              </label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={discountPct}
                  disabled={!isDeckPreset && action !== "discount"}
                  onChange={(e) => setDiscountPct(Number(e.target.value))}
                  className="w-1/2 rounded-lg border border-navy-600 bg-navy-950 px-2 py-2 text-base text-slate-100 disabled:opacity-40"
                />
                <input
                  type="number"
                  min={50}
                  max={2000}
                  value={orderValue}
                  disabled={!isDeckPreset && action !== "discount"}
                  onChange={(e) => setOrderValue(Number(e.target.value))}
                  title="Repair Order Value ($)"
                  className="w-1/2 rounded-lg border border-navy-600 bg-navy-950 px-2 py-2 text-base text-slate-100 disabled:opacity-40"
                />
              </div>
            </div>
          ) : (
            <div>
              <label className="block text-sm text-slate-400 mb-1">
                Discount Amount ($){isDeckPreset ? " · $25 discount" : ""}
              </label>
              <input
                type="number"
                min={0}
                max={200}
                value={discountCost}
                disabled={!isDeckPreset && action !== "discount"}
                onChange={(e) => setDiscountCost(Number(e.target.value))}
                className="w-full rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-base text-slate-100 disabled:opacity-40"
              />
            </div>
          )}
          <div>
            <label className="block text-sm text-slate-400 mb-1">Expected Attendance ({(attendRate * 100).toFixed(0)}%)</label>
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
            <label className="block text-sm text-slate-400 mb-1">Service Margin ($)</label>
            <input
              type="number"
              min={20}
              max={1000}
              value={margin}
              onChange={(e) => setMargin(Number(e.target.value))}
              className="w-full rounded-lg border border-navy-600 bg-navy-950 px-3 py-2 text-base text-slate-100"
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
              <div className="text-base font-medium text-slate-100">
                Customer: <span className="text-cyan-300">{res.customer_name}</span> · Selected:{" "}
                <span className="text-teal-300">{res.selected_result.display_action}</span>
              </div>
              <Badge variant="cyan">{res.simulated_label}</Badge>
            </div>
            <p className="mt-2 font-mono text-sm text-slate-400">Formula: {res.formula}</p>
            {isDeckPreset && deckDiscArm && deckProofArm && (
              <div className="mt-2 rounded border border-amber-500/40 bg-amber-950/25 p-2.5 text-sm text-amber-100 space-y-1">
                <p className="font-semibold text-teal-300">
                  Slide 4 Conclusion: Discount books the most ({(deckDiscArm.p_book_action * 100).toFixed(0)}% vs. {(deckProofArm.p_book_action * 100).toFixed(0)}%), but {deckProofArm.expected_net_incremental_value >= deckDiscArm.expected_net_incremental_value ? "Proof + Flexible Slot wins on net value" : "current inputs favor Discount"} ({fmtUsd(deckProofArm.expected_net_incremental_value)} vs. {fmtUsd(deckDiscArm.expected_net_incremental_value)}).
                </p>
                <p className="text-amber-200/90">
                  Using illustrative booking probabilities from deck slide 4 (Reminder 35%, Proof+Slot 52%, {discountMode === "percent" ? `${discountPct}% discount ($${effectiveDiscountCost.toFixed(0)} on $${orderValue})` : `$${discountCost} discount`} 58%) plus Advisor Call (48% — prototype extension, not in deck). Deck scenario is illustrative; model evidence for Proof + Flexible Slot is not yet distinguishable from zero.
                </p>
              </div>
            )}
          </Card>

          <div className="rounded-lg border border-amber-500/45 bg-amber-950/30 px-4 py-3 text-base font-medium text-amber-200">
            Deck example uses illustrative booking probabilities. The model&apos;s own estimate for this arm is not yet distinguishable from zero.
          </div>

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
                  <div className="space-y-1 text-sm text-slate-300 pt-2 border-t border-navy-700/60">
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
                  <p className="text-xs text-slate-400 pt-1">{a.eligibility_reason}</p>
                  {a.action === "proof_flex_slot" && (
                    <p className="text-xs text-amber-200/90 leading-snug">
                      Deck scenario is illustrative; model evidence for this arm is not yet distinguishable from zero (Qini AUQC -3.00 ± 9.39).
                    </p>
                  )}
                </Card>
              );
            })}
          </div>

          {(() => {
            const proofArm = res.all_actions.find((a) => a.action === "proof_flex_slot");
            const discArm = res.all_actions.find((a) => a.action === "discount");
            if (!proofArm || !discArm) return null;
            const pProof = proofArm.p_book_action;
            const pDisc = discArm.p_book_action;
            const att = proofArm.attend_rate;
            const dCost = discArm.discount_cost;
            const cProof = proofArm.contact_cost;
            const cDisc = discArm.contact_cost;
            const contactCutoff = (pProof - pDisc) * att * margin + pDisc * att * dCost + cDisc;
            const marginSlope = (pDisc - pProof) * att;
            let marginText = "";
            if (marginSlope > 1e-6) {
              const marginCutoff = (pDisc * att * dCost + cDisc - cProof) / marginSlope;
              marginText =
                marginCutoff > 0
                  ? `Proof + Flexible Slot stays ahead of the discount while service margin is below ${fmtUsd(marginCutoff)}.`
                  : `At current inputs, Discount leads Proof + Flexible Slot across positive service margins (break-even margin ${fmtUsd(marginCutoff)}).`;
            } else if (marginSlope < -1e-6) {
              const marginFloor = (cProof - cDisc - pDisc * att * dCost) / (-marginSlope);
              marginText = `Proof + Flexible Slot stays ahead of the discount while service margin is above ${fmtUsd(Math.max(0, marginFloor))}.`;
            } else {
              marginText = "Proof + Flexible Slot and Discount have equal margin slope at these booking probabilities.";
            }
            const contactText =
              contactCutoff > 0
                ? `Proof + Flexible Slot stays ahead of the discount while contact cost is below ${fmtUsd(contactCutoff)}.`
                : `At current model probabilities, Proof + Flexible Slot trails the discount even near $0 contact cost (break-even contact cost ${fmtUsd(contactCutoff)}).`;
            return (
              <Card className="p-4 border-cyan-500/30 bg-navy-900/80 space-y-1 text-base text-slate-200">
                <div>{contactText}</div>
                <div className="text-slate-300">{marginText}</div>
              </Card>
            );
          })()}
        </div>
      ) : null}
    </div>
  );
};
