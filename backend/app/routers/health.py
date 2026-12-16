"""Health and the stored evaluation report."""

from fastapi import APIRouter, Response

from app.deps import SettingsDep
from app.errors import ApiError
from app.eval.report import EvaluationReport, read_report
from app.schemas import ErrorResponse, HealthResponse
from app.storage import db

router = APIRouter(prefix="/api", tags=["system"])


class ReportMissing(ApiError):
    """No evaluation report has been written for this deployment."""

    code = "not_found"
    status_code = 404


class ReportUnreadable(ApiError):
    """The stored report file is not the shape the endpoint serves."""

    code = "invalid_report"
    status_code = 503


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "Database unreachable"}},
)
def health(response: Response, settings: SettingsDep) -> HealthResponse:
    """The service's own status and its database reachability."""
    if db.check(settings.database_path):
        return HealthResponse(status="ok", database="ok")
    response.status_code = 503
    return HealthResponse(status="degraded", database="error")


@router.get(
    "/eval/report",
    response_model=EvaluationReport,
    responses={
        404: {"model": ErrorResponse, "description": "No report stored"},
        503: {"model": ErrorResponse, "description": "Report unreadable"},
    },
)
def evaluation_report(settings: SettingsDep) -> EvaluationReport:
    """The stored compact comparison report the evaluation view reads."""
    path = settings.eval_report_path
    if not path.is_file():
        raise ReportMissing(
            f"No evaluation report at {path.name}. Run "
            "`cd backend && uv run python -m app.eval.compare`."
        )
    try:
        return read_report(path)
    except (OSError, ValueError) as error:
        raise ReportUnreadable(
            "the evaluation report could not be read as the documented shape "
            f"({type(error).__name__})"
        ) from error
