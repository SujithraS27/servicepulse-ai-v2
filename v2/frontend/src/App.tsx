import { Suspense, lazy, useEffect, useState } from "react";
import {
  LayoutDashboard,
  Users,
  ShieldAlert,
  Wrench,
  Layers,
  Target,
  Sliders,
  FlaskConical,
  BarChart3,
  Activity,
  ClipboardCheck,
  Gauge,
} from "lucide-react";
import { api } from "./api/client";
import type { HealthResponse } from "./types/api";
import { LoadingState } from "./components/ui";

const OverviewPage = lazy(() => import("./pages/OverviewPage").then((m) => ({ default: m.OverviewPage })));
const CustomerIntelligencePage = lazy(() =>
  import("./pages/CustomerIntelligencePage").then((m) => ({ default: m.CustomerIntelligencePage }))
);
const ChurnIntelligencePage = lazy(() =>
  import("./pages/ChurnIntelligencePage").then((m) => ({ default: m.ChurnIntelligencePage }))
);
const WalletGapPage = lazy(() => import("./pages/WalletGapPage").then((m) => ({ default: m.WalletGapPage })));
const SegmentsPage = lazy(() => import("./pages/SegmentsPage").then((m) => ({ default: m.SegmentsPage })));
const RecommendationsPage = lazy(() =>
  import("./pages/RecommendationsPage").then((m) => ({ default: m.RecommendationsPage }))
);
const SimulatorPage = lazy(() => import("./pages/SimulatorPage").then((m) => ({ default: m.SimulatorPage })));
const ExperimentsPage = lazy(() => import("./pages/ExperimentsPage").then((m) => ({ default: m.ExperimentsPage })));
const ModelPerformancePage = lazy(() =>
  import("./pages/ModelPerformancePage").then((m) => ({ default: m.ModelPerformancePage }))
);
const GovernancePage = lazy(() => import("./pages/GovernancePage").then((m) => ({ default: m.GovernancePage })));
const PilotDesignPage = lazy(() => import("./pages/PilotDesignPage").then((m) => ({ default: m.PilotDesignPage })));
const PhaseAPage = lazy(() => import("./pages/PhaseAPage").then((m) => ({ default: m.PhaseAPage })));

type NavKey =
  | "overview"
  | "customers"
  | "churn"
  | "wallet-gap"
  | "segments"
  | "recommendations"
  | "simulator"
  | "experiments"
  | "model-performance"
  | "governance"
  | "pilot-design"
  | "phase-a";

const NAV_ITEMS: { key: NavKey; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: "overview", label: "Overview", icon: LayoutDashboard },
  { key: "customers", label: "Customers", icon: Users },
  { key: "churn", label: "Churn Intelligence", icon: ShieldAlert },
  { key: "wallet-gap", label: "Wallet Gap Analysis", icon: Wrench },
  { key: "segments", label: "Customer Segments", icon: Layers },
  { key: "recommendations", label: "Win-Back Recommendations", icon: Target },
  { key: "simulator", label: "What-If Simulator", icon: Sliders },
  { key: "experiments", label: "Experiment Analytics", icon: FlaskConical },
  { key: "model-performance", label: "Model Performance", icon: BarChart3 },
  { key: "governance", label: "Data Quality & Risks", icon: Activity },
  { key: "pilot-design", label: "Pilot Design", icon: ClipboardCheck },
  { key: "phase-a", label: "KPIs, Timing & Playbook", icon: Gauge },
];

export function App() {
  const [activeNav, setActiveNav] = useState<NavKey>("overview");
  const [demoRole, setDemoRole] = useState<"manager" | "advisor">("manager");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthStatus, setHealthStatus] = useState<"connecting" | "ready" | "error">("connecting");
  const [healthError, setHealthError] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timerId: number | undefined;
    const startedAt = Date.now();
    const MAX_WAIT_MS = 90_000;
    const RETRY_MS = 3_000;

    setHealthStatus("connecting");
    setHealthError(null);

    const pollHealth = () => {
      api
        .health()
        .then((res) => {
          if (cancelled) return;
          if (res?.status === "ok") {
            setHealth(res);
            setHealthStatus("ready");
            setHealthError(null);
          } else {
            scheduleNext("Backend returned non-OK health status.");
          }
        })
        .catch((err) => {
          if (cancelled) return;
          scheduleNext(err instanceof Error ? err.message : "Unable to reach API");
        });
    };

    const scheduleNext = (reason: string) => {
      const elapsed = Date.now() - startedAt;
      if (elapsed >= MAX_WAIT_MS) {
        setHealth(null);
        setHealthStatus("error");
        setHealthError(`Backend did not respond within 90s (${reason}).`);
        return;
      }
      timerId = window.setTimeout(pollHealth, RETRY_MS);
    };

    pollHealth();

    return () => {
      cancelled = true;
      if (timerId !== undefined) window.clearTimeout(timerId);
    };
  }, [retryToken]);

  const renderPage = () => {
    switch (activeNav) {
      case "overview":
        return <OverviewPage role={demoRole} />;
      case "customers":
        return <CustomerIntelligencePage />;
      case "churn":
        return <ChurnIntelligencePage />;
      case "wallet-gap":
        return <WalletGapPage />;
      case "segments":
        return <SegmentsPage />;
      case "recommendations":
        return <RecommendationsPage role={demoRole} />;
      case "simulator":
        return <SimulatorPage />;
      case "experiments":
        return <ExperimentsPage />;
      case "model-performance":
        return <ModelPerformancePage />;
      case "governance":
        return <GovernancePage />;
      case "pilot-design":
        return <PilotDesignPage />;
      case "phase-a":
        return <PhaseAPage />;
    }
  };

  return (
    <div className="min-h-screen bg-navy-950 text-slate-100 flex flex-col lg:flex-row">
      {/* Sidebar */}
      <aside className="lg:w-64 shrink-0 border-b lg:border-b-0 lg:border-r border-navy-700/80 bg-navy-900/95 flex flex-col">
        <div className="px-5 py-4 border-b border-navy-700/80 flex items-center gap-2.5">
          <div className="rounded-lg bg-cyan-500/15 p-1.5 border border-cyan-500/30">
            <Activity className="h-5 w-5 text-cyan-400" />
          </div>
          <div>
            <div className="font-semibold tracking-tight text-slate-50 leading-tight">ServicePulse AI</div>
            <div className="text-[11px] text-cyan-300 font-medium">V2 Dealership Intelligence</div>
          </div>
        </div>

        <nav className="flex-1 p-3 flex lg:flex-col gap-1 overflow-x-auto" aria-label="Primary Navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeNav === item.key;
            return (
              <button
                key={item.key}
                onClick={() => setActiveNav(item.key)}
                className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium whitespace-nowrap transition-colors ${
                  active
                    ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                    : "text-slate-300 hover:bg-navy-800 hover:text-slate-100 border border-transparent"
                }`}
              >
                <Icon className={`h-4 w-4 shrink-0 ${active ? "text-cyan-400" : "text-slate-400"}`} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="hidden lg:block p-4 border-t border-navy-700/80 text-[11px] text-slate-400 space-y-1.5">
          <div className="flex items-center gap-1.5">
            <span
              className={`h-2 w-2 rounded-full shrink-0 ${
                healthStatus === "ready"
                  ? "bg-emerald-400"
                  : healthStatus === "error"
                  ? "bg-rose-400"
                  : "bg-amber-400 animate-pulse"
              }`}
            />
            <span className={healthStatus === "error" ? "text-rose-300 font-medium" : ""}>
              {healthStatus === "ready" && health
                ? `${health.customers_count.toLocaleString("en-US")} Customers Ready`
                : healthStatus === "error"
                ? "API Connection Timed Out"
                : "Waking the server... (~30-90s on cold start)"}
            </span>
          </div>
          {healthStatus === "error" && (
            <div className="space-y-1 text-[10px] text-rose-300/90">
              <p>{healthError ?? "Backend unreachable after 90 seconds."}</p>
              <button
                type="button"
                onClick={() => setRetryToken((t) => t + 1)}
                className="rounded border border-rose-400/40 bg-rose-500/15 px-2 py-0.5 text-[10px] font-medium text-rose-200 hover:bg-rose-500/25"
              >
                Retry Health Check
              </button>
            </div>
          )}
          <p className="text-slate-500">Synthetic V2 Data · Simulation Only</p>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 p-5 lg:p-7 max-w-[1600px] w-full mx-auto space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/35 bg-amber-950/20 px-4 py-2 text-xs text-amber-200">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold uppercase tracking-wider text-amber-300">
              Simulated Demo Environment
            </span>
            <span className="text-slate-300">
              Synthetic V2 dealership data · Counterfactual model &amp; policy outputs are simulated estimates, not real dealer outcomes.
            </span>
          </div>
          <div className="flex items-center gap-2" role="group" aria-label="Demo role switcher">
            <span className="text-[11px] text-slate-400">Demo roles; real RBAC is roadmap:</span>
            <div className="inline-flex rounded border border-navy-600 bg-navy-900 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setDemoRole("manager")}
                className={`rounded px-2 py-0.5 font-medium transition-colors ${
                  demoRole === "manager" ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Manager
              </button>
              <button
                type="button"
                onClick={() => setDemoRole("advisor")}
                className={`rounded px-2 py-0.5 font-medium transition-colors ${
                  demoRole === "advisor" ? "bg-teal-500/20 text-teal-200" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Advisor
              </button>
            </div>
          </div>
        </div>
        {healthStatus === "connecting" && (
          <div className="rounded-lg border border-cyan-500/30 bg-cyan-950/20 px-4 py-2 text-xs text-cyan-200 flex items-center justify-between gap-2">
            <span>Waking the server... Polling backend health for up to 90s during cold start.</span>
          </div>
        )}
        <Suspense fallback={<LoadingState message="Loading module..." />}>
          {renderPage()}
        </Suspense>
      </main>
    </div>
  );
}

export default App;
