import React, { useEffect, useState } from "react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from "recharts";
import { api } from "../api/client";
import { Badge, Card, ErrorState, LoadingState } from "../components/ui";
import { fmtInt } from "../utils/format";

interface WalletGapSummary {
  total_customers: number;
  inference_note: string;
  categories: {
    category: string;
    label: string;
    due_interval_months: number;
    due_interval_km: number | null;
    completed_with_dealership: number;
    declined: number;
    potentially_serviced_elsewhere: number;
    never_offered: number;
    unknown: number;
    gap_rate: number;
    confidence_label: string;
    confidence_counts?: { High: number; Medium: number; Low: number };
    confidence_rule?: string;
  }[];
}

export const WalletGapPage: React.FC = () => {
  const [data, setData] = useState<WalletGapSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setError(null);
    api.get<WalletGapSummary>("/wallet-gap").then(setData).catch((e) => setError(e instanceof Error ? e.message : "Error"));
  };

  useEffect(() => {
    load();
  }, []);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <LoadingState message="Analyzing service-category wallet gaps..." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-50">Wallet Gap Analysis</h1>
        <p className="text-sm text-slate-400">{data.inference_note}</p>
      </div>

      <Card className="p-5">
        <h2 className="text-sm font-semibold text-slate-200 mb-4">Service Category State Breakdown ({fmtInt(data.total_customers)} Customers)</h2>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.categories}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="label" stroke="#94a3b8" fontSize={11} />
              <YAxis stroke="#94a3b8" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: "#0a1124", borderColor: "#233258", color: "#f1f5f9" }} />
              <Legend />
              <Bar dataKey="completed_with_dealership" name="Completed w/ Dealership" stackId="a" fill="#14b8a6" />
              <Bar dataKey="declined" name="Declined" stackId="a" fill="#fb7185" />
              <Bar dataKey="potentially_serviced_elsewhere" name="Possibly serviced elsewhere (inferred, Low confidence)" stackId="a" fill="#f59e0b" />
              <Bar dataKey="never_offered" name="Never Offered" stackId="a" fill="#475569" />
              <Bar dataKey="unknown" name="Unknown" stackId="a" fill="#334155" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {data.categories.map((cat) => (
          <Card key={cat.category} className="p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-semibold text-slate-100">{cat.label}</h3>
                <p className="text-[11px] text-slate-400">
                  Due: {cat.due_interval_months} mo{cat.due_interval_km ? ` / ${fmtInt(cat.due_interval_km)} km` : ""}
                </p>
              </div>
              <Badge variant="cyan">{(cat.gap_rate * 100).toFixed(1)}% Gap Rate</Badge>
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs text-slate-300">
              <div className="rounded bg-navy-950/70 p-2">
                <span className="text-slate-400">Completed Here</span>
                <p className="font-mono text-teal-300">{fmtInt(cat.completed_with_dealership)}</p>
              </div>
              <div className="rounded bg-navy-950/70 p-2">
                <span className="text-slate-400">Declined</span>
                <p className="font-mono text-rose-300">{fmtInt(cat.declined)}</p>
              </div>
              <div className="rounded bg-navy-950/70 p-2" title={cat.confidence_rule}>
                <span className="text-slate-400">Possibly serviced elsewhere (inferred)</span>
                <p className="font-mono text-amber-300">{fmtInt(cat.potentially_serviced_elsewhere)}</p>
                {cat.confidence_counts && (
                  <p className="text-[10px] text-slate-400 mt-0.5 font-mono">
                    High {fmtInt(cat.confidence_counts.High)} · Med {fmtInt(cat.confidence_counts.Medium)} · Low {fmtInt(cat.confidence_counts.Low)}
                  </p>
                )}
              </div>
              <div className="rounded bg-navy-950/70 p-2">
                <span className="text-slate-400">Never Offered / Unknown</span>
                <p className="font-mono text-slate-200">
                  {fmtInt(cat.never_offered)} / {fmtInt(cat.unknown)}
                </p>
              </div>
            </div>
            <p className="text-[11px] text-slate-400" title={cat.confidence_rule}>
              Modal confidence: <span className="font-semibold text-amber-300">{cat.confidence_label}</span>
              {" · "}Sum: {fmtInt(cat.completed_with_dealership + cat.declined + cat.potentially_serviced_elsewhere + cat.never_offered + cat.unknown)}
            </p>
          </Card>
        ))}
      </div>
    </div>
  );
};
