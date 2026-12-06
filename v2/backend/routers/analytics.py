"""Analytics, Wallet-Gap, Segments, Recommendations, Simulator, Experiments & Model Performance routers."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import PlainTextResponse, Response

from v2.backend.schemas import (
    BatchScoreRequest,
    FrequencyCapRequest,
    OutcomeRecordRequest,
    SimulatorRequest,
    SimulatorResponse,
)
from v2.backend.services.analytics_service import (
    get_churn_intelligence,
    get_executive_overview,
    get_experiment_analytics,
    get_model_performance,
    get_recommendations_queue,
    get_sample_messy_csv,
    get_segments_summary,
    get_wallet_gap_summary,
    replay_messy_csv,
    run_what_if_simulation,
)

router = APIRouter(prefix="/api/v2", tags=["Analytics & Intelligence"])


@router.get("/overview")
def executive_overview() -> Dict[str, Any]:
    return get_executive_overview()


@router.get("/churn-intelligence")
def churn_intelligence() -> Dict[str, Any]:
    return get_churn_intelligence()


@router.get("/wallet-gap")
def wallet_gap() -> Dict[str, Any]:
    return get_wallet_gap_summary()


@router.get("/segments")
def customer_segments() -> Dict[str, Any]:
    return get_segments_summary()


from v2.backend.services.worklist_service import get_recommendations_worklist_csv


@router.get("/recommendations")
def winback_recommendations(
    action: Optional[str] = Query(default=None),
    risk_category: Optional[str] = None,
    segment: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
    max_contacts_30d: Optional[int] = Query(default=None, ge=0, le=50),
    min_gap_days: Optional[int] = Query(default=None, ge=0, le=90),
) -> Dict[str, Any]:
    return get_recommendations_queue(
        action=action,
        risk_category=risk_category,
        segment=segment,
        page=page,
        page_size=page_size,
        max_contacts_30d=max_contacts_30d,
        min_gap_days=min_gap_days,
    )


@router.get("/recommendations/worklist.csv", response_class=PlainTextResponse)
def winback_worklist_csv(
    action: Optional[str] = Query(default=None),
    risk_category: Optional[str] = None,
    segment: Optional[str] = None,
    max_contacts_30d: Optional[int] = Query(default=None, ge=0, le=50),
    min_gap_days: Optional[int] = Query(default=None, ge=0, le=90),
) -> PlainTextResponse:
    """Additive CSV worklist export preserving all consent, eligibility, Sleeping Dog, and capacity gates."""
    csv_text = get_recommendations_worklist_csv(
        action=action,
        risk_category=risk_category,
        segment=segment,
        max_contacts_30d=max_contacts_30d,
        min_gap_days=min_gap_days,
    )
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="winback_worklist.csv"'},
    )


@router.post("/simulator/what-if", response_model=SimulatorResponse)
def simulator_what_if(req: SimulatorRequest) -> SimulatorResponse:
    res = run_what_if_simulation(req)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Customer {req.customer_id} not found")
    return SimulatorResponse(**res)


from v2.closed_loop.service import get_closed_loop_summary
from v2.backend.services.pilot_service import get_pilot_design_summary
from v2.backend.services.phase_a_service import (
    get_phase_a_contact_timing,
    get_phase_a_kpis,
    get_phase_a_playbook,
)
from v2.backend.services.integrations_service import (
    evaluate_logged_outcomes,
    list_worklist_tasks,
    record_outcome_and_evaluate,
    score_batch,
)
from v2.backend.services.frequency_cap_service import (
    get_frequency_cap_settings,
    update_frequency_cap_settings,
)


@router.get("/experiments")
def experiment_analytics() -> Dict[str, Any]:
    return get_experiment_analytics()


@router.get("/closed-loop")
def closed_loop_simulation() -> Dict[str, Any]:
    """Additive endpoint returning precomputed 5-seed simulated closed-loop results."""
    return get_closed_loop_summary()


@router.get("/pilot-design")
def pilot_design(
    baseline_rate: float = Query(default=0.337, ge=0.01, le=0.95),
    mde_pp: float = Query(default=3.0, ge=0.5, le=40.0),
    alpha: float = Query(default=0.05, ge=0.001, le=0.25),
    power: float = Query(default=0.80, ge=0.50, le=0.99),
    seed: int = Query(default=42, ge=0),
    opt_out_stop_pp: float = Query(default=1.0, ge=0.1, le=20.0),
    complaint_mult_stop: float = Query(default=2.0, ge=1.1, le=10.0),
    advisor_cap_stop: int = Query(default=20, ge=1, le=200),
    min_net_contrib_stop: float = Query(default=0.0),
) -> Dict[str, Any]:
    """Additive read-only endpoint for Pilot Design sample size, readiness, 90:10 balance, and proposed stop rules."""
    return get_pilot_design_summary(
        baseline_rate=baseline_rate,
        mde_pp=mde_pp,
        alpha=alpha,
        power=power,
        seed=seed,
        opt_out_stop_pp=opt_out_stop_pp,
        complaint_mult_stop=complaint_mult_stop,
        advisor_cap_stop=advisor_cap_stop,
        min_net_contrib_stop=min_net_contrib_stop,
    )


@router.get("/phase-a/kpis")
def phase_a_kpis() -> Dict[str, Any]:
    """Additive synthetic-data KPI panel endpoint."""
    return get_phase_a_kpis()


@router.get("/phase-a/contact-timing")
def phase_a_contact_timing(customer_id: Optional[int] = Query(default=None, ge=1)) -> Dict[str, Any]:
    """Additive time-safe Contact-Timing View endpoint."""
    return get_phase_a_contact_timing(customer_id=customer_id)


@router.get("/phase-a/playbook")
def phase_a_playbook(
    signal: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=50),
) -> Dict[str, Any]:
    """Additive Signal-to-Action Playbook endpoint (never overrides net-value decisions)."""
    return get_phase_a_playbook(signal=signal, page=page, page_size=page_size)


@router.get("/model-performance")
def model_performance() -> Dict[str, Any]:
    return get_model_performance()


@router.get("/data-quality/sample-csv", response_class=PlainTextResponse)
def sample_messy_csv() -> str:
    return get_sample_messy_csv()


@router.post("/data-quality/replay")
def data_quality_replay(payload: Dict[str, str] = Body(...)) -> Dict[str, Any]:
    csv_text = payload.get("csv_text", "")
    if not csv_text.strip():
        raise HTTPException(status_code=422, detail="csv_text is required")
    try:
        return replay_messy_csv(csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


_PHOTO_LABELS = {
    "oil_filters": ("Oil & Filter Service", "Inspection Diagram Placeholder"),
    "brakes": ("Brakes — Pad & Rotor Wear", "Inspection Diagram Placeholder"),
    "tyres": ("Tyres — Tread & Alignment", "Inspection Diagram Placeholder"),
    "battery": ("Battery — Health & Terminal Test", "Inspection Diagram Placeholder"),
    "ac_service": ("AC / HVAC Inspection", "Inspection Diagram Placeholder"),
    "belts_hoses": ("Belts & Cooling Hoses", "Inspection Diagram Placeholder"),
}


@router.get("/demo/inspection-photo/{category}.svg")
def demo_inspection_photo(category: str) -> Response:
    """Serve clearly labeled synthetic placeholder inspection SVG per service category."""
    if category not in _PHOTO_LABELS:
        raise HTTPException(status_code=404, detail=f"No placeholder inspection photo for category: {category}")
    title, subtitle = _PHOTO_LABELS[category]
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="360" height="140" viewBox="0 0 360 140">'
        '<rect width="360" height="140" rx="8" fill="#0f172a" stroke="#f59e0b" stroke-width="2" stroke-dasharray="6 4"/>'
        '<circle cx="48" cy="70" r="24" fill="#1e293b" stroke="#22d3ee" stroke-width="2"/>'
        '<path d="M38 70 L45 77 L60 62" fill="none" stroke="#22d3ee" stroke-width="2.5" stroke-linecap="round"/>'
        f'<text x="86" y="44" fill="#fbbf24" font-family="sans-serif" font-size="11" font-weight="bold">DEMO PLACEHOLDER · NO REAL DMS PHOTO</text>'
        f'<text x="86" y="70" fill="#f8fafc" font-family="sans-serif" font-size="14" font-weight="bold">{title}</text>'
        f'<text x="86" y="92" fill="#94a3b8" font-family="sans-serif" font-size="11">{subtitle} ({category})</text>'
        '<text x="86" y="114" fill="#64748b" font-family="sans-serif" font-size="10">Runtime uses $25 Discount / Reminder fallback</text>'
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml")


@router.post("/score/batch")
def score_batch_endpoint(payload: BatchScoreRequest) -> Dict[str, Any]:
    """Batch scoring over explicit customer_ids or customers due within N days."""
    return score_batch(
        customer_ids=payload.customer_ids,
        due_within_days=payload.due_within_days,
        reference_date=payload.reference_date,
        limit=payload.limit,
        max_contacts_30d=payload.max_contacts_30d,
        min_gap_days=payload.min_gap_days,
    )


@router.get("/guardrails/frequency-cap")
def get_frequency_cap_endpoint() -> Dict[str, int]:
    """Read configurable per-channel 30-day & min-gap frequency cap settings."""
    return get_frequency_cap_settings()


@router.post("/guardrails/frequency-cap")
def update_frequency_cap_endpoint(payload: FrequencyCapRequest) -> Dict[str, int]:
    """Persist configurable per-channel 30-day & min-gap frequency cap settings."""
    return update_frequency_cap_settings(
        max_contacts_30d=payload.max_contacts_30d,
        min_gap_days=payload.min_gap_days,
    )


@router.get("/worklist/tasks")
def worklist_tasks_endpoint(
    action: Optional[str] = Query(default=None),
    risk_category: Optional[str] = Query(default=None),
    segment: Optional[str] = Query(default=None),
    assigned_role: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    max_contacts_30d: Optional[int] = Query(default=None, ge=0, le=50),
    min_gap_days: Optional[int] = Query(default=None, ge=0, le=90),
) -> Dict[str, Any]:
    """CRM-style task objects respecting canonical consent, Sleeping Dog, and capacity guardrails."""
    return list_worklist_tasks(
        action=action,
        risk_category=risk_category,
        segment=segment,
        assigned_role=assigned_role,
        page=page,
        page_size=page_size,
        max_contacts_30d=max_contacts_30d,
        min_gap_days=min_gap_days,
    )


@router.post("/outcomes")
def record_outcome_endpoint(payload: OutcomeRecordRequest) -> Dict[str, Any]:
    """Store outreach outcome into separate writable SQLite DB and summarize via closed-loop evaluator."""
    res = record_outcome_and_evaluate(
        customer_id=payload.customer_id,
        action=payload.action,
        outcome=payload.outcome,
        ts=payload.ts,
    )
    if res is None:
        raise HTTPException(status_code=404, detail=f"Customer {payload.customer_id} not found")
    return res


@router.get("/outcomes/summary")
def outcomes_summary_endpoint() -> Dict[str, Any]:
    """Inspect sandbox outcome log summary without writing to read-only V2 DB."""
    return evaluate_logged_outcomes()
