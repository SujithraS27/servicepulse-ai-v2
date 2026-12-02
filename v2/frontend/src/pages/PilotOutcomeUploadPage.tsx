import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, RotateCcw, Upload } from "lucide-react";
import { api } from "../api/client";
import { Badge, Card } from "../components/ui";

interface ValidationResponse {
  disclosure: string;
  filename: string;
  total_rows: number;
  valid_count: number;
  quarantined_count: number;
  valid_records_preview: {
    row_number: number;
    customer_id: number;
    vehicle_id: number;
    outcome_date: string;
    outcome_status: string;
    channel: string;
    dealership_id: number;
    advisor_id: number | null;
    notes: string;
  }[];
  quarantined_records: {
    row_number: number;
    record_identifier: string;
    validation_error: string;
    reason: string;
  }[];
  kpi_preview: {
    preview_disclaimer: string;
    existing_baseline: {
      total_customers: number;
      baseline_opted_out_customers: number;
      baseline_opt_out_rate_pct: number;
      prior_sandbox_outcomes_count: number;
    };
    uploaded_synthetic_outcomes: {
      total_uploaded_rows: number;
      valid_record_count: number;
      quarantined_record_count: number;
      booked_count: number;
      attended_count: number;
      completed_count: number;
      opted_out_count: number;
      outcome_distribution: Record<string, number>;
    };
    projected_sandbox_totals: {
      projected_sandbox_outcomes_count: number;
      projected_opted_out_customers: number;
      projected_opt_out_rate_pct: number;
    };
  };
}

interface ImportResponse {
  disclosure: string;
  batch_id: string;
  filename: string;
  imported_at: string;
  status: string;
  total_rows: number;
  accepted_count: number;
  quarantined_count: number;
  sandbox_only: boolean;
}

interface HistoryBatch {
  batch_id: string;
  filename: string;
  imported_at: string;
  total_rows: number;
  accepted_count: number;
  quarantined_count: number;
  status: string;
  is_synthetic_demo: boolean;
}

interface BatchDetail {
  batch_id: string;
  filename: string;
  file_sha256: string;
  imported_at: string;
  total_rows: number;
  accepted_count: number;
  quarantined_count: number;
  status: string;
  quarantined_records: {
    row_number: number;
    record_identifier: string;
    validation_error: string;
    reason: string;
  }[];
}

export const PilotOutcomeUploadPage: React.FC = () => {
  const [csvText, setCsvText] = useState("");
  const [filename, setFilename] = useState("pilot_outcomes_sample_synthetic.csv");
  const [validation, setValidation] = useState<ValidationResponse | null>(null);
  const [importResult, setImportResult] = useState<ImportResponse | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [history, setHistory] = useState<HistoryBatch[]>([]);
  const [selectedBatch, setSelectedBatch] = useState<BatchDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const loadHistory = () => {
    api
      .get<{ batches: HistoryBatch[] }>("/pilot-control-room/outcomes/history")
      .then((res) => setHistory(res.batches))
      .catch(() => {});
  };

  useEffect(() => {
    loadHistory();
  }, []);

  const loadSample = async (includeInvalid: boolean) => {
    setError(null);
    setImportResult(null);
    setConfirmOpen(false);
    try {
      const res = await fetch(`/api/v2/pilot-control-room/outcomes/sample-csv?include_invalid=${includeInvalid}`);
      const txt = await res.text();
      setCsvText(txt);
      setFilename(includeInvalid ? "pilot_outcomes_sample_with_invalid.csv" : "pilot_outcomes_sample_synthetic.csv");
      setValidation(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load sample CSV");
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFilename(file.name);
    setValidation(null);
    setImportResult(null);
    setConfirmOpen(false);
    const reader = new FileReader();
    reader.onload = () => setCsvText(String(reader.result || ""));
    reader.readAsText(file);
  };

  const runValidate = async () => {
    setError(null);
    setImportResult(null);
    setConfirmOpen(false);
    setLoading(true);
    try {
      const res = await api.post<ValidationResponse>("/pilot-control-room/outcomes/validate", {
        csv_text: csvText,
        filename,
      });
      setValidation(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Validation failed");
    } finally {
      setLoading(false);
    }
  };

  const runConfirmedImport = async () => {
    setError(null);
    setLoading(true);
    try {
      const res = await api.post<ImportResponse>("/pilot-control-room/outcomes/import", {
        csv_text: csvText,
        filename,
      });
      setImportResult(res);
      setConfirmOpen(false);
      loadHistory();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Import failed");
    } finally {
      setLoading(false);
    }
  };

  const inspectBatch = async (batchId: string) => {
    try {
      const res = await api.get<BatchDetail>(`/pilot-control-room/outcomes/history/${encodeURIComponent(batchId)}`);
      setSelectedBatch(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load batch report");
    }
  };

  const handleReset = async () => {
    if (!window.confirm("Reset all sandboxed outcome imports, quarantine records, and batch history? Original database records will not be affected.")) {
      return;
    }
    setError(null);
    try {
      await api.post("/pilot-control-room/outcomes/reset", {});
      setValidation(null);
      setImportResult(null);
      setSelectedBatch(null);
      setConfirmOpen(false);
      loadHistory();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reset failed");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-50 flex items-center gap-2">
            <FileSpreadsheet className="h-5 w-5 text-cyan-400" /> Pilot Control Room — Outcome Upload
          </h1>
          <div className="mt-1 rounded border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-200">
            <strong>DEMO ONLY · SYNTHETIC DATA</strong> — This workflow simulates pilot outcome collection. No real CRM/DMS integration or customer outcomes are connected.
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="cyan">Checkpoint 2 · Sandbox Only</Badge>
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20"
          >
            <RotateCcw className="h-3.5 w-3.5" /> Reset Outcome Sandbox
          </button>
        </div>
      </div>

      {/* 1. Upload CSV */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">1. Upload Synthetic Outcome CSV</h2>
            <p className="text-xs text-slate-400">
              Required columns: <code className="text-cyan-300">customer_id, vehicle_id, outcome_date, outcome_status, dealership_id</code> · Optional: <code className="text-cyan-300">channel, advisor_id, notes</code>
            </p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <a
              href="/api/v2/pilot-control-room/outcomes/sample-csv"
              download="pilot_outcomes_sample_synthetic.csv"
              className="inline-flex items-center gap-1 rounded-lg border border-navy-600 bg-navy-950 px-3 py-1.5 text-slate-200 hover:bg-navy-800"
            >
              <Download className="h-3.5 w-3.5" /> Download Sample CSV
            </a>
            <button
              type="button"
              onClick={() => loadSample(true)}
              className="rounded-lg border border-navy-600 bg-navy-950 px-3 py-1.5 text-cyan-300 hover:bg-navy-800"
            >
              Load Sample (Valid + Invalid Rows)
            </button>
            <button
              type="button"
              onClick={runValidate}
              disabled={!csvText.trim() || loading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-1.5 font-semibold text-navy-950 hover:bg-cyan-400 disabled:opacity-40"
            >
              <Upload className="h-3.5 w-3.5" /> {loading ? "Validating..." : "Validate CSV"}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <input type="file" accept=".csv" onChange={handleFileChange} className="text-slate-300" />
          <span className="text-slate-400 font-mono">File: {filename}</span>
        </div>

        <textarea
          value={csvText}
          onChange={(e) => {
            setCsvText(e.target.value);
            setValidation(null);
            setConfirmOpen(false);
          }}
          rows={6}
          placeholder="Click 'Load Sample (Valid + Invalid Rows)' or upload a synthetic CSV..."
          className="w-full rounded-lg border border-navy-600 bg-navy-950 p-3 font-mono text-xs text-slate-200 focus:border-cyan-400 focus:outline-none"
        />

        {error && <div className="rounded border border-rose-500/40 bg-rose-950/30 p-2.5 text-xs text-rose-300">{error}</div>}
      </Card>

      {validation && (
        <>
          {/* 2. Validation Summary */}
          <Card className="p-5 space-y-4">
            <h2 className="text-sm font-semibold text-slate-100">2. Validation Summary</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3">
                <div className="text-slate-400 uppercase text-[11px]">Total Uploaded Rows</div>
                <div className="font-mono text-xl text-slate-100 mt-1">{validation.total_rows}</div>
              </div>
              <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3">
                <div className="text-slate-400 uppercase text-[11px]">Valid Records (Ready)</div>
                <div className="font-mono text-xl text-emerald-300 mt-1">{validation.valid_count}</div>
              </div>
              <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3">
                <div className="text-slate-400 uppercase text-[11px]">Quarantined Invalid Rows</div>
                <div className="font-mono text-xl text-rose-300 mt-1">{validation.quarantined_count}</div>
              </div>
            </div>
          </Card>

          {/* 3. Valid Records Preview & 4. Invalid Records Quarantine */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <Card className="p-5 space-y-3">
              <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-400" /> 3. Valid Records Preview ({validation.valid_count})
              </h2>
              <div className="table-wrapper">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-navy-600 uppercase text-slate-400">
                    <tr>
                      <th className="px-2 py-1.5">Row</th>
                      <th className="px-2 py-1.5">Cust / Veh</th>
                      <th className="px-2 py-1.5">Date</th>
                      <th className="px-2 py-1.5">Status</th>
                      <th className="px-2 py-1.5">Channel</th>
                      <th className="px-2 py-1.5">Dealer</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-700/60">
                    {validation.valid_records_preview.map((r) => (
                      <tr key={r.row_number}>
                        <td className="px-2 py-1.5 font-mono text-slate-400">{r.row_number}</td>
                        <td className="px-2 py-1.5 font-mono text-slate-100">
                          #{r.customer_id} / {r.vehicle_id}
                        </td>
                        <td className="px-2 py-1.5 font-mono text-slate-300">{r.outcome_date}</td>
                        <td className="px-2 py-1.5">
                          <Badge variant="teal">{r.outcome_status}</Badge>
                        </td>
                        <td className="px-2 py-1.5 text-slate-300">{r.channel}</td>
                        <td className="px-2 py-1.5 font-mono text-slate-300">{r.dealership_id}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>

            <Card className="p-5 space-y-3">
              <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 text-rose-400" /> 4. Invalid Records Quarantine ({validation.quarantined_count})
              </h2>
              {validation.quarantined_records.length === 0 ? (
                <div className="text-xs text-slate-400">No invalid rows in this CSV.</div>
              ) : (
                <div className="table-wrapper">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-navy-600 uppercase text-slate-400">
                      <tr>
                        <th className="px-2 py-1.5">Row</th>
                        <th className="px-2 py-1.5">Record ID</th>
                        <th className="px-2 py-1.5">Validation Error</th>
                        <th className="px-2 py-1.5">Quarantine Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-700/60">
                      {validation.quarantined_records.map((q) => (
                        <tr key={`${q.row_number}-${q.validation_error}`}>
                          <td className="px-2 py-1.5 font-mono text-slate-400">{q.row_number}</td>
                          <td className="px-2 py-1.5 font-mono text-slate-200">{q.record_identifier}</td>
                          <td className="px-2 py-1.5 text-rose-300">{q.validation_error}</td>
                          <td className="px-2 py-1.5 text-slate-300">{q.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>

          {/* 5. KPI Impact Preview */}
          <Card className="p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-100">5. KPI Impact Preview (Synthetic Demo Only)</h2>
              <Badge variant="medium">Not Measured Business Impact</Badge>
            </div>
            <p className="text-xs text-amber-300">{validation.kpi_preview.preview_disclaimer}</p>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
              <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3 space-y-1">
                <div className="font-semibold text-slate-200">Existing Baseline Metrics</div>
                <div>Customers: {validation.kpi_preview.existing_baseline.total_customers.toLocaleString()}</div>
                <div>
                  Baseline Opt-Outs: {validation.kpi_preview.existing_baseline.baseline_opted_out_customers.toLocaleString()} (
                  {validation.kpi_preview.existing_baseline.baseline_opt_out_rate_pct}%)
                </div>
                <div>Prior Sandbox Outcomes: {validation.kpi_preview.existing_baseline.prior_sandbox_outcomes_count}</div>
              </div>
              <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3 space-y-1">
                <div className="font-semibold text-cyan-300">Uploaded Synthetic Outcomes</div>
                <div>Booked: {validation.kpi_preview.uploaded_synthetic_outcomes.booked_count}</div>
                <div>Attended: {validation.kpi_preview.uploaded_synthetic_outcomes.attended_count}</div>
                <div>Completed: {validation.kpi_preview.uploaded_synthetic_outcomes.completed_count}</div>
                <div>Opted Out: {validation.kpi_preview.uploaded_synthetic_outcomes.opted_out_count}</div>
              </div>
              <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3 space-y-1">
                <div className="font-semibold text-teal-300">Projected Sandbox Totals</div>
                <div>
                  Total Sandbox Outcomes: {validation.kpi_preview.projected_sandbox_totals.projected_sandbox_outcomes_count}
                </div>
                <div>
                  Projected Opt-Outs: {validation.kpi_preview.projected_sandbox_totals.projected_opted_out_customers} (
                  {validation.kpi_preview.projected_sandbox_totals.projected_opt_out_rate_pct}%)
                </div>
              </div>
            </div>
          </Card>

          {/* 6. Explicit Confirmation */}
          <Card className="p-5 space-y-3">
            <h2 className="text-sm font-semibold text-slate-100">6. Explicit Sandbox Import Confirmation</h2>
            {!confirmOpen ? (
              <button
                type="button"
                onClick={() => setConfirmOpen(true)}
                className="rounded-lg bg-teal-500 px-4 py-2 text-xs font-semibold text-navy-950 hover:bg-teal-400"
              >
                Review &amp; Confirm Sandbox Import
              </button>
            ) : (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 space-y-3 text-xs">
                <div className="font-semibold text-amber-200">
                  Confirm Sandbox Import (Synthetic / Demo-Only Data — Original DB Untouched)
                </div>
                <div className="text-slate-200">
                  Total uploaded rows: <strong>{validation.total_rows}</strong> · Accepted rows to insert:{" "}
                  <strong className="text-emerald-300">{validation.valid_count}</strong> · Quarantined rows:{" "}
                  <strong className="text-rose-300">{validation.quarantined_count}</strong>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={loading}
                    onClick={runConfirmedImport}
                    className="rounded-lg bg-emerald-500 px-4 py-1.5 font-semibold text-navy-950 hover:bg-emerald-400 disabled:opacity-40"
                  >
                    {loading ? "Importing..." : "Confirm Import to Sandbox DB"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmOpen(false)}
                    className="rounded-lg border border-navy-600 px-3 py-1.5 text-slate-300"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {importResult && (
              <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-200">
                <strong>Import Committed to Sandbox:</strong> Batch <span className="font-mono">{importResult.batch_id}</span> · Accepted:{" "}
                <strong>{importResult.accepted_count}</strong> · Quarantined: <strong>{importResult.quarantined_count}</strong> · Status:{" "}
                <span className="font-mono">{importResult.status}</span>
              </div>
            )}
          </Card>
        </>
      )}

      {/* Import History */}
      <Card className="p-5 space-y-3">
        <h2 className="text-sm font-semibold text-slate-100">Sandbox Import History ({history.length})</h2>
        {history.length === 0 ? (
          <div className="text-xs text-slate-400">No sandbox batches imported yet.</div>
        ) : (
          <div className="table-wrapper">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-navy-600 uppercase text-slate-400">
                <tr>
                  <th className="px-3 py-2">Batch ID</th>
                  <th className="px-3 py-2">Filename</th>
                  <th className="px-3 py-2">Timestamp</th>
                  <th className="px-3 py-2 text-right">Accepted</th>
                  <th className="px-3 py-2 text-right">Quarantined</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Report</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-700/60">
                {history.map((b) => (
                  <tr key={b.batch_id}>
                    <td className="px-3 py-2 font-mono text-cyan-300">{b.batch_id}</td>
                    <td className="px-3 py-2 text-slate-200">{b.filename}</td>
                    <td className="px-3 py-2 font-mono text-slate-400">{b.imported_at.slice(0, 19).replace("T", " ")}</td>
                    <td className="px-3 py-2 text-right font-mono text-emerald-300">{b.accepted_count}</td>
                    <td className="px-3 py-2 text-right font-mono text-rose-300">{b.quarantined_count}</td>
                    <td className="px-3 py-2">
                      <Badge variant="teal">{b.status}</Badge>
                    </td>
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        onClick={() => inspectBatch(b.batch_id)}
                        className="rounded border border-cyan-500/40 px-2 py-0.5 text-cyan-300 hover:bg-cyan-500/15"
                      >
                        Inspect Report
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {selectedBatch && (
          <div className="rounded bg-navy-950/70 border border-navy-700/60 p-3 text-xs space-y-2">
            <div className="font-semibold text-slate-200">
              Batch Validation Report: <span className="font-mono text-cyan-300">{selectedBatch.batch_id}</span> ({selectedBatch.filename})
            </div>
            {selectedBatch.quarantined_records.length === 0 ? (
              <div className="text-slate-400">Zero quarantined rows in this batch.</div>
            ) : (
              <ul className="list-disc pl-5 text-rose-300 space-y-0.5">
                {selectedBatch.quarantined_records.map((q, idx) => (
                  <li key={idx}>
                    Row {q.row_number} ({q.record_identifier}): {q.reason}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Card>
    </div>
  );
};
