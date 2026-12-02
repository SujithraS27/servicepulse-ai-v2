"""Additive FastAPI router for Pilot Control Room — Checkpoint 1: Advisor Worklist."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from v2.backend.services.pilot_impact_service import (
    DEFAULT_AS_OF_DATE,
    DEFAULT_MATURITY_DAYS,
    get_impact_guardrails,
    get_impact_methodology,
    get_impact_summary,
    get_impact_weekly,
)
from v2.backend.services.pilot_outcome_service import (
    get_outcome_batch_detail,
    get_outcome_import_history,
    get_sample_outcomes_csv,
    import_outcomes_csv,
    reset_outcomes_sandbox,
    validate_outcomes_csv,
)
from v2.backend.services.pilot_worklist_service import (
    get_pilot_worklist,
    reset_pilot_worklist_sandbox,
    update_pilot_worklist_item,
)

router = APIRouter(prefix="/api/v2/pilot-control-room", tags=["Pilot Control Room (Demo Sandbox)"])


class WorklistStatusUpdateRequest(BaseModel):
    workflow_status: str = Field(..., min_length=1, max_length=40)
    assigned_advisor_id: Optional[int] = Field(default=None, ge=1)
    advisor_note: str = Field(default="", max_length=300)


@router.get("/worklist")
def pilot_worklist(
    view_mode: str = Query(default="eligible", pattern="^(eligible|non_contact_review)$"),
    dealership_id: Optional[int] = Query(default=None, ge=1, le=5),
    action: Optional[str] = Query(default=None),
    workflow_status: Optional[str] = Query(default=None),
    advisor_id: Optional[int] = Query(default=None, ge=1),
    review_filter: Optional[str] = Query(default=None, pattern="^(all|never_offered|declined_job)$"),
    search: Optional[str] = Query(default=None, max_length=80),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=50),
) -> Dict[str, Any]:
    return get_pilot_worklist(
        view_mode=view_mode,
        dealership_id=dealership_id,
        action=action,
        workflow_status=workflow_status,
        advisor_id=advisor_id,
        review_filter=review_filter,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.post("/worklist/{customer_id}/status")
def update_worklist_status(customer_id: int, req: WorklistStatusUpdateRequest) -> Dict[str, Any]:
    try:
        return update_pilot_worklist_item(
            customer_id=customer_id,
            workflow_status=req.workflow_status,
            assigned_advisor_id=req.assigned_advisor_id,
            advisor_note=req.advisor_note,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/worklist/reset")
def reset_worklist_sandbox() -> Dict[str, Any]:
    return reset_pilot_worklist_sandbox()


class OutcomeCsvRequest(BaseModel):
    csv_text: str = Field(..., min_length=1)
    filename: str = Field(default="uploaded_outcomes.csv", max_length=120)


@router.get("/outcomes/sample-csv", response_class=PlainTextResponse)
def outcomes_sample_csv(include_invalid: bool = Query(default=False)) -> PlainTextResponse:
    return PlainTextResponse(
        content=get_sample_outcomes_csv(include_invalid=include_invalid),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pilot_outcomes_sample_synthetic.csv"'},
    )


@router.post("/outcomes/validate")
def outcomes_validate(req: OutcomeCsvRequest) -> Dict[str, Any]:
    try:
        res = validate_outcomes_csv(req.csv_text, filename=req.filename)
        # Omit full accepted_records array from validate response if redundant, keep preview
        return {k: v for k, v in res.items() if k != "accepted_records"}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/outcomes/import")
def outcomes_import(req: OutcomeCsvRequest) -> Dict[str, Any]:
    try:
        return import_outcomes_csv(req.csv_text, filename=req.filename)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/outcomes/history")
def outcomes_history() -> Dict[str, Any]:
    return get_outcome_import_history()


@router.get("/outcomes/history/{batch_id}")
def outcomes_batch_detail(batch_id: str) -> Dict[str, Any]:
    res = get_outcome_batch_detail(batch_id)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Batch {batch_id} not found")
    return res


@router.post("/outcomes/reset")
def outcomes_reset() -> Dict[str, Any]:
    return reset_outcomes_sandbox()


@router.get("/impact/summary")
def impact_summary(
    dealership_id: Optional[int] = Query(default=None),
    window_start: Optional[str] = Query(default=None),
    window_end: Optional[str] = Query(default=None),
    as_of_date: str = Query(default=DEFAULT_AS_OF_DATE),
    maturity_days: int = Query(default=DEFAULT_MATURITY_DAYS, ge=1, le=365),
    outcome_source: str = Query(default="sandbox_only"),
) -> Dict[str, Any]:
    try:
        return get_impact_summary(
            dealership_id=dealership_id,
            window_start=window_start,
            window_end=window_end,
            as_of_date=as_of_date,
            maturity_days=maturity_days,
            outcome_source=outcome_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/impact/weekly")
def impact_weekly(
    dealership_id: Optional[int] = Query(default=None),
    window_start: Optional[str] = Query(default=None),
    window_end: Optional[str] = Query(default=None),
    as_of_date: str = Query(default=DEFAULT_AS_OF_DATE),
    maturity_days: int = Query(default=DEFAULT_MATURITY_DAYS, ge=1, le=365),
    outcome_source: str = Query(default="sandbox_only"),
) -> Dict[str, Any]:
    try:
        return get_impact_weekly(
            dealership_id=dealership_id,
            window_start=window_start,
            window_end=window_end,
            as_of_date=as_of_date,
            maturity_days=maturity_days,
            outcome_source=outcome_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/impact/guardrails")
def impact_guardrails(
    dealership_id: Optional[int] = Query(default=None),
    window_start: Optional[str] = Query(default=None),
    window_end: Optional[str] = Query(default=None),
    as_of_date: str = Query(default=DEFAULT_AS_OF_DATE),
    maturity_days: int = Query(default=DEFAULT_MATURITY_DAYS, ge=1, le=365),
    outcome_source: str = Query(default="sandbox_only"),
) -> Dict[str, Any]:
    try:
        return get_impact_guardrails(
            dealership_id=dealership_id,
            window_start=window_start,
            window_end=window_end,
            as_of_date=as_of_date,
            maturity_days=maturity_days,
            outcome_source=outcome_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/impact/methodology")
def impact_methodology(outcome_source: str = Query(default="sandbox_only")) -> Dict[str, Any]:
    return get_impact_methodology(outcome_source=outcome_source)
