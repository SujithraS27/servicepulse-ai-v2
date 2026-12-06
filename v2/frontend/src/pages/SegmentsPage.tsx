import React, { useEffect, useState } from "react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import { api } from "../api/client";
import { Badge, Card, ErrorState, LoadingState } from "../components/ui";
import { fmtInt, fmtUsd } from "../utils/format";

interface SegmentsData {
  methodology_note: string;
  segments: {
    segment: string;
    count: number;
    share: number;
    borderline_count?: number;
    borderline_share?: number;
    confidence_summary?: string;
    mean_churn_prob: number;
    mean_p_book_reminder: number;
    mean_best_uplift: number;
    mean_sim_net_value: number;
    top_action: string;
  }[];
  threshold_sensitivity: {
    uplift_threshold_pp: number;
    sure_thing_pbook_threshold_pct: number;
    Persuadables: number;
    "Sure Things": number;
    "Lost Causes": number;
    "Sleeping Dogs": number;
  }[];
}

export const SegmentsPage: React.FC = () => {
  const [data, setData] = useState<SegmentsData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setError(null);
    api.get<SegmentsData>("/segments").then(setData).catch((e) => setError(e instanceof Error ? e.message : "Error"));
  };

  useEffect(() => {
    load();
  }, []);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <LoadingState message="Loading uplift segments..." />;

  const totalCustomers = data.segments.reduce((acc, s) => acc + s.count, 0) || 25000;
  const strictestRow = (data.threshold_sensitivity ?? []).reduce<SegmentsData["threshold_sensitivity"][number] | null>(
    (best, row) => {
      if (!best) return row;
      if (row.uplift_threshold_pp !== best.uplift_threshold_pp) {
        return row.uplift_threshold_pp > best.uplift_threshold_pp ? row : best;
      }
      return row.sure_thing_pbook_threshold_pct > best.sure_thing_pbook_threshold_pct ? row : best;
    },
    null
  );
  const conservativeCount = (segName: "Persuadables" | "Sure Things" | "Lost Causes" | "Sleeping Dogs"): number | null => {
    if (!strictestRow) return null;
    const pct = strictestRow[segName];
    return Math.round((pct / 100) * totalCustomers);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-50">Customer Uplift Segments</h1>
          <p className="text-sm text-slate-400">{data.methodology_note}</p>
        </div>
        <Badge variant="cyan">Simulation-Based Uplift Segments</Badge>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {data.segments.map((s) => {
          const consCnt =
            s.segment === "Persuadables" ||
            s.segment === "Sure Things" ||
            s.segment === "Lost Causes" ||
            s.segment === "Sleeping Dogs"
              ? conservativeCount(s.segment)
              : null;
          const consPct = strictestRow && s.segment in strictestRow ? strictestRow[s.segment as keyof typeof strictestRow] : null;
          return (
            <Card key={s.segment} className="p-4 space-y-2">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold text-slate-100">{s.segment}</h2>
                <Badge variant="teal">{(s.share * 100).toFixed(1)}%</Badge>
              </div>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-2xl font-semibold text-cyan-300">{fmtInt(s.count)}</p>
                {s.segment === "Persuadables" && consCnt !== null && strictestRow && (
                  <span className="text-[11px] font-mono text-amber-300">
                    Conservative (&ge;{strictestRow.uplift_threshold_pp} pp): {fmtInt(consCnt)} ({Number(consPct).toFixed(1)}%)
                  </span>
                )}
              </div>
            <div className="space-y-1 text-xs text-slate-300 pt-1 border-t border-navy-700/60">
              <div className="flex justify-between">
                <span className="text-slate-400">Mean Churn Risk</span>
                <span className="font-mono">{(s.mean_churn_prob * 100).toFixed(1)}%</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Baseline P(book|rem)</span>
                <span className="font-mono">{(s.mean_p_book_reminder * 100).toFixed(1)}%</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Mean Best Uplift</span>
                <span className="font-mono text-emerald-300">{(s.mean_best_uplift * 100).toFixed(1)} pp</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Mean Sim. Net Value</span>
                <span className="font-mono text-cyan-300">{fmtUsd(s.mean_sim_net_value)}</span>
              </div>
              <div className="flex justify-between items-start gap-2">
                <span className="text-slate-400">Top Action</span>
                <div className="text-right">
                  <span className="font-medium text-slate-100">{s.top_action}</span>
                  {s.top_action.toLowerCase().includes("proof") && (
                    <div className="mt-1 flex flex-col items-end gap-1">
                      <Badge variant="medium">Provisional default arm</Badge>
                      <span className="text-[10px] leading-snug text-amber-200/90 max-w-[210px]">
                        Provisional default arm. Qini AUQC ~ -3.00 +/- 9.39, effect unproven; first arm the randomized pilot validates.
                      </span>
                    </div>
                  )}
                </div>
              </div>
              {s.borderline_count !== undefined && (
                <div className="flex justify-between pt-1 border-t border-navy-800/80">
                  <span className="text-slate-400">Borderline (±1.5 pp)</span>
                  <span className="font-mono text-amber-300">
                    {fmtInt(s.borderline_count)} ({((s.borderline_share ?? 0) * 100).toFixed(1)}%)
                  </span>
                </div>
              )}
            </div>
          </Card>
          );
        })}
      </div>

      {strictestRow && (
        <Card className="p-4 border-amber-500/35 space-y-1.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-amber-200">
              Conservative view (strictest threshold &ge;{strictestRow.uplift_threshold_pp} pp uplift, &ge;{strictestRow.sure_thing_pbook_threshold_pct}% baseline P(book)):
            </span>
            <span className="font-mono text-cyan-300">
              Persuadables {fmtInt(conservativeCount("Persuadables"))} ({strictestRow.Persuadables.toFixed(1)}%) · Sure Things{" "}
              {fmtInt(conservativeCount("Sure Things"))} ({strictestRow["Sure Things"].toFixed(1)}%) · Lost Causes{" "}
              {fmtInt(conservativeCount("Lost Causes"))} ({strictestRow["Lost Causes"].toFixed(1)}%) · Sleeping Dogs{" "}
              {fmtInt(conservativeCount("Sleeping Dogs"))} ({strictestRow["Sleeping Dogs"].toFixed(1)}%)
            </span>
          </div>
          <p className="text-amber-300/95">
            The synthetic simulator is optimistic; real shares must be recalibrated in the pilot.
          </p>
        </Card>
      )}

      <p className="text-xs text-amber-300/90 -mt-3">
        Segment shares are threshold-sensitive (see{" "}
        <a
          href="#segment-threshold-sensitivity"
          onClick={(e) => {
            e.preventDefault();
            document.getElementById("segment-threshold-sensitivity")?.scrollIntoView({ behavior: "smooth" });
          }}
          className="underline decoration-amber-300/70 hover:text-amber-200 font-medium"
        >
          Segment Threshold Sensitivity table below
        </a>
        ) and reflect simulator uplift assumptions, not observed behaviour. Share ranges 63.5%-87.2% depending on uplift
        threshold. Uplift evaluation uses simulator ground truth (circular); Proof + Flexible Slot has Qini AUQC near zero
        (-3.00 ± 9.39), so its effect is unproven pending a randomized pilot.
      </p>

      <Card className="p-5">
        <h2 className="text-sm font-semibold text-slate-200 mb-4">Mean Simulated Net Incremental Value by Segment ($)</h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.segments}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="segment" stroke="#94a3b8" fontSize={12} interval={0} />
              <YAxis stroke="#94a3b8" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9" }} />
              <Bar dataKey="mean_sim_net_value" name="Mean Sim. Net Value ($)" fill="#22d3ee" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>

      {data.threshold_sensitivity && data.threshold_sensitivity.length > 0 && (
        <div id="segment-threshold-sensitivity">
          <Card className="overflow-hidden">
          <div className="px-4 py-3 border-b border-navy-600/70">
            <h2 className="text-sm font-semibold text-slate-200">Segment Threshold Sensitivity (Share % of 25,000 Customers)</h2>
          </div>
          <div className="table-wrapper" tabIndex={0} role="region" aria-label="Segment Threshold Sensitivity">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-navy-600 uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">Uplift Threshold</th>
                  <th className="px-3 py-2.5">Sure Thing P(book) Thr</th>
                  <th className="px-3 py-2.5 text-right">Persuadables</th>
                  <th className="px-3 py-2.5 text-right">Sure Things</th>
                  <th className="px-3 py-2.5 text-right">Lost Causes</th>
                  <th className="px-4 py-2.5 text-right">Sleeping Dogs</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-700/60">
                {data.threshold_sensitivity.map((r, i) => (
                  <tr key={i} className="hover:bg-navy-800/50">
                    <td className="px-4 py-2 font-mono text-slate-200">&ge; {r.uplift_threshold_pp} pp</td>
                    <td className="px-3 py-2 font-mono text-slate-300">&ge; {r.sure_thing_pbook_threshold_pct}%</td>
                    <td className="px-3 py-2 text-right font-mono text-cyan-300">{r.Persuadables.toFixed(1)}%</td>
                    <td className="px-3 py-2 text-right font-mono text-teal-300">{r["Sure Things"].toFixed(1)}%</td>
                    <td className="px-3 py-2 text-right font-mono text-slate-300">{r["Lost Causes"].toFixed(1)}%</td>
                    <td className="px-4 py-2 text-right font-mono text-amber-300">{r["Sleeping Dogs"].toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </Card>
        </div>
      )}
    </div>
  );
};
