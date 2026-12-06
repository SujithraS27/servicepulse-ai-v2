import React from "react";
import type { CustomerDetailResponse } from "../types/api";
import { fmtUsd } from "../utils/format";
import { Badge } from "./ui";

interface Props {
  detail: CustomerDetailResponse;
  selectionMode?: "uplift" | "rule_based";
  selectedReasonOverride?: string;
  selectedDisplayActionOverride?: string;
}

export const WhyActionPanel: React.FC<Props> = ({
  detail,
  selectionMode = "uplift",
  selectedReasonOverride,
  selectedDisplayActionOverride,
}) => {
  const comps = detail.action_comparisons ?? [];
  const chosen = comps.find((c) => c.action === detail.recommendation.recommended_action) ?? comps[0];
  const margin = 120.0;
  const shownActionLabel = selectedDisplayActionOverride ?? detail.recommendation.display_action;

  return (
    <div className="rounded-lg border border-navy-600/80 bg-navy-950/70 p-4 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-navy-700/70 pb-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-semibold uppercase tracking-wider text-cyan-300">
            Why This Action? — {shownActionLabel}
          </h3>
          <Badge variant={selectionMode === "rule_based" ? "medium" : "cyan"}>
            {selectionMode === "rule_based" ? "Selected by: Rule-based table" : "Selected by: Uplift engine"}
          </Badge>
          {detail.recommendation.recommended_action === "proof_flex_slot" && selectionMode === "uplift" && (
            <Badge variant="medium">Provisional</Badge>
          )}
        </div>
        {detail.segment_borderline ? (
          <Badge variant="medium">{detail.segment_confidence ?? "Borderline — low assignment certainty"}</Badge>
        ) : (
          <Badge variant="teal">{detail.segment_confidence ?? "Clear margin from threshold"}</Badge>
        )}
      </div>

      {/* A. Churn Risk */}
      <div className="space-y-1">
        <div className="font-semibold text-slate-200">
          A. Churn Risk: {(detail.churn_probability * 100).toFixed(1)}% ({detail.risk_category})
        </div>
        <p className="text-slate-400">
          Top CatBoost TreeSHAP signals:{" "}
          {detail.top_risk_factors
            .slice(0, 3)
            .map((f) => {
              const sv = (f as { shap_value?: number | null }).shap_value;
              const svTxt = sv !== undefined && sv !== null ? ` (${sv >= 0 ? "+" : ""}${sv.toFixed(3)})` : "";
              return `${f.label}${svTxt}`;
            })
            .join(", ")}
        </p>
      </div>

      {/* B. Treatment Uplift */}
      <div className="space-y-1">
        <div className="font-semibold text-slate-200">
          B. Treatment Uplift vs. Reminder (distinct from churn probability)
        </div>
        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          {comps.map((c) => {
            const up = (c.p_book_action - c.p_book_reminder) * 100;
            return (
              <div key={c.action} className="flex items-center justify-between rounded bg-navy-900/80 px-2.5 py-1 border border-navy-700/50">
                <span className={c.action === detail.recommendation.recommended_action ? "text-cyan-300 font-medium" : "text-slate-300"}>
                  {c.display_action}
                </span>
                <span className="font-mono text-slate-200">
                  {up >= 0 ? "+" : ""}{up.toFixed(1)} pp · {fmtUsd(c.expected_net_incremental_value)}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {/* C. Exact Financial Calculation */}
      {chosen && (
        <div className="space-y-1 pt-1 border-t border-navy-700/70">
          <div className="font-semibold text-slate-200">C. Financial Calculation (Backend Net-Value Engine)</div>
          <div className="rounded bg-navy-900/90 p-2.5 font-mono text-[11px] text-slate-200 overflow-x-auto">
            {detail.recommendation.recommended_action === "none" ? (
              <span>
                All contact suppressed ({detail.recommendation.eligibility_reason}) → Net Value = $0.00
              </span>
            ) : (
              <span>
                ({chosen.p_book_action.toFixed(4)} × {chosen.attend_rate.toFixed(2)} × (${margin.toFixed(0)} − ${chosen.discount_cost.toFixed(0)}))
                {" − "}
                ({chosen.p_book_reminder.toFixed(4)} × {chosen.attend_rate.toFixed(2)} × ${margin.toFixed(0)})
                {" − "}
                ${chosen.contact_cost.toFixed(2)}
                {" = "}
                <strong className="text-cyan-300">{fmtUsd(chosen.expected_net_incremental_value)}</strong>
              </span>
            )}
          </div>
          <p className="text-[11px] text-slate-400">
            Eligibility &amp; constraints: {detail.recommendation.eligibility_reason} (Segment: {detail.segment}, threshold margin{" "}
            {((detail.segment_threshold_margin ?? 0) * 100).toFixed(2)} pp).
          </p>
        </div>
      )}

      {/* D. Explanatory Signal-to-Action Context (heuristic; does not override uplift/guardrails) */}
      {detail.playbook_signal && (
        <div className="space-y-1 pt-1 border-t border-navy-700/70">
          <div className="font-semibold text-slate-200">D. Explanatory Signal-to-Action Context (Non-Overriding Heuristic)</div>
          <p className="text-[11px] text-slate-300">
            Signal: <strong className="text-cyan-300">{detail.playbook_signal.signal_label}</strong>
            {detail.playbook_signal.has_signal ? ` (${detail.playbook_signal.evidence})` : ""} →{" "}
            <span className="text-slate-100">{detail.playbook_signal.associated_action}</span>
          </p>
          {selectionMode === "rule_based" ? (
            <p className="text-[11px] text-amber-200/95">
              <span className="font-medium text-slate-300">Selected by: Rule-based table:</span>{" "}
              <span className="font-mono">
                {selectedReasonOverride ?? `Rule-based action: ${shownActionLabel} (guardrails & NV <= $0 fallback enforced)`}
              </span>
            </p>
          ) : (
            detail.playbook_signal.precedence_reason && (
              <p className="text-[11px] text-cyan-200/90">
                <span className="font-medium text-slate-300">Playbook suggests → Net-value engine decides:</span>{" "}
                <span className="font-mono">{detail.playbook_signal.precedence_reason}</span>
              </p>
            )
          )}
          {detail.declined_jobs.length > 0 && (() => {
            const firstDeclined = detail.declined_jobs[0];
            const photoUrl = firstDeclined?.inspection_photo_url ?? detail.playbook_signal?.inspection_photo_url;
            return (
              <div className="mt-2 rounded-lg border border-amber-500/35 bg-navy-900/90 p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-100">Re-offer with inspection photo</span>
                  <Badge variant="medium">Demo placeholder; real photos come from the DMS/inspection tool</Badge>
                </div>
                {photoUrl ? (
                  <div className="space-y-1.5">
                    <img
                      src={photoUrl}
                      alt={`Demo placeholder inspection for ${firstDeclined.description}`}
                      className="max-h-28 rounded border border-navy-600/80 bg-navy-950 object-contain"
                    />
                    <p className="text-[11px] text-slate-300">
                      Declined item: <span className="text-slate-100">{firstDeclined.description}</span> (${firstDeclined.quoted_price.toFixed(0)}). Uses Discount / Reminder fallback until real DMS photos are attached.
                    </p>
                  </div>
                ) : (
                  <p className="text-[11px] text-amber-300">
                    No inspection photo stored for declined item ({firstDeclined.description}) — using $25 Discount / Reminder fallback.
                  </p>
                )}
              </div>
            );
          })()}
          {detail.playbook_signal.inspection_photo_note && (
            <p className="text-[11px] text-amber-300">{detail.playbook_signal.inspection_photo_note}</p>
          )}
          {(detail.playbook_signal.signal_key === "likely_serviced_elsewhere" ||
            (detail.wallet_gap_likely_elsewhere && detail.wallet_gap_likely_elsewhere.length > 0)) && (
            <div className="mt-2 rounded-lg border border-cyan-500/30 bg-navy-900/80 p-2.5 text-[11px] space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-cyan-300">
                  Wallet Gap Note: Possibly serviced elsewhere (inferred, Low confidence) → Advisor pre-brief with proof (no accusation)
                </span>
                <Badge variant="muted">Low-confidence inference</Badge>
              </div>
              <p className="text-slate-300">
                Categories due with missing dealership history:{" "}
                <span className="text-slate-100">
                  {(detail.wallet_gap_likely_elsewhere ?? []).join(", ") || detail.playbook_signal.evidence}
                </span>
                . Treat strictly as an internal inference to offer proof of value — never accuse the customer of visiting an outside garage; does not override the net-value engine.
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
