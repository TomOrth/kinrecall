"""Amendment previews and the durable human decisions made about them."""

from fastapi import APIRouter

from app.core.review import ReviewPreview, assign_review, preview_amendment
from app.core.tasks import ReviewTask, list_tasks, read_task
from app.deps import AmendmentScopeDep, ExtractorDep, ScopeDep
from app.schemas import AssignmentRequest, PreviewRequest

router = APIRouter(prefix="/api/families/{family_id}", tags=["reviews"])


@router.post("/previews", response_model=ReviewPreview)
def preview(
    body: PreviewRequest,
    scope: AmendmentScopeDep,
    extractor: ExtractorDep,
) -> ReviewPreview:
    """Preview one amendment. The amendment is authorized before the gate runs."""
    return preview_amendment(
        scope,
        amendment_id=body.amendment_id,
        extractor=extractor,
        version_id=body.version_id,
    )


@router.post("/reviews", response_model=ReviewTask, status_code=201)
def record_review(
    body: AssignmentRequest,
    scope: ScopeDep,
    extractor: ExtractorDep,
) -> ReviewTask:
    """Record one explicit decision, then read back what was stored."""
    task_id = assign_review(
        scope,
        amendment_id=body.amendment_id,
        person_id=body.person_id,
        review_type=body.review_type,
        reviewer=body.reviewer,
        owner=body.owner,
        decision=body.decision,
        extractor=extractor,
    )
    return read_task(scope, task_id=task_id)


@router.get("/reviews", response_model=list[ReviewTask])
def list_reviews(scope: ScopeDep) -> list[ReviewTask]:
    """Every recorded decision in this family, current decision first."""
    return list_tasks(scope)


@router.get("/reviews/{task_id}", response_model=ReviewTask)
def read_review(task_id: str, scope: ScopeDep) -> ReviewTask:
    """One recorded decision with its full history."""
    return read_task(scope, task_id=task_id)
