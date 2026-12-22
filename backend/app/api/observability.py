"""All dashboard summaries and traces enforce administrator access in FastAPI."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from backend.app.auth.dependencies import administrator
from backend.app.core.config import PROJECT_ROOT
from backend.app.persistence.observability import overview
from backend.app.schemas.accounts import MachineID
from backend.app.schemas.chat import Activity
from backend.app.schemas.observability import ObservabilitySummary

router = APIRouter(prefix="/admin/observability", dependencies=[Depends(administrator)])


@router.get("", response_model=ObservabilitySummary)
def summary(request: Request, days: int = Query(7, ge=0, le=365), machine_id: MachineID | None = None):
    evaluation_dir = getattr(request.app.state, "evaluation_dir", PROJECT_ROOT / "runtime/evaluation")
    return overview(request.app.state.accounts.database, days=days, machine_id=machine_id, evaluation_dir=evaluation_dir)


@router.get("/traces/{turn_id}", response_model=Activity)
def trace(turn_id: int, request: Request):
    rows = request.app.state.conversations.activity(limit=1, turn_id=turn_id)
    if not rows:
        raise HTTPException(404, "Completed request not found.")
    return rows[0]
