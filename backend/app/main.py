import sqlite3
from contextlib import asynccontextmanager
from typing import Iterator

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import db
from app.access import (
    AccessError,
    Amendment,
    AmendmentMeta,
    Document,
    DocumentMeta,
    FamilyRoster,
    FamilyScope,
    InvalidBundle,
    Person,
    TextVersion,
    resolve_scope,
)
from app.bundles import (
    FamilyBundle,
    export_bundle,
    import_bundle,
    list_families,
)
from app.config import Settings
from app.eval_report import EvaluationReport, read_report
from app.extraction import RecordEvidence, record_evidence
from app.model import build_extractor
from app.records import (
    AmendmentVersion,
    RecordVersion,
    recorded_versions,
    replace_text,
)
from app.review import ReviewPreview, assign_review, preview_amendment
from app.schemas import (
    AssignmentRequest,
    FamilySummary,
    HealthResponse,
    PreviewRequest,
    TextRequest,
)
from app.tasks import ReviewTask, list_tasks, read_task

ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the KinRecall API application."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.initialize(settings.database_path)
        yield

    app = FastAPI(title="KinRecall API", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AccessError)
    def access_error(_: Request, error: AccessError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"code": error.code, "detail": error.detail},
        )

    def get_connection(request: Request) -> Iterator[sqlite3.Connection]:
        connection = db.connect(request.app.state.settings.database_path)
        try:
            yield connection
        finally:
            connection.close()

    def family_scope(
        family_id: str, connection: sqlite3.Connection = Depends(get_connection)
    ) -> FamilyScope:
        """Authorize the family in the path before any route body runs."""
        return resolve_scope(connection, family_id=family_id)

    @app.get("/api/health", response_model=HealthResponse)
    def health(request: Request):
        current = request.app.state.settings
        if db.check(current.database_path):
            return HealthResponse(status="ok", database="ok")
        return JSONResponse(
            status_code=503,
            content=HealthResponse(status="degraded", database="error").model_dump(),
        )

    @app.get("/api/eval/report", response_model=EvaluationReport)
    def evaluation_report(request: Request):
        """The stored compact comparison report the evaluation view reads."""
        path = request.app.state.settings.eval_report_path
        if not path.is_file():
            return JSONResponse(
                status_code=404,
                content={
                    "code": "not_found",
                    "detail": (
                        f"No evaluation report at {path.name}. Run "
                        "`cd backend && uv run python -m app.eval_compare`."
                    ),
                },
            )
        try:
            return read_report(path)
        except (OSError, ValueError) as error:
            return JSONResponse(
                status_code=503,
                content={
                    "code": "invalid_report",
                    "detail": f"The evaluation report could not be read: {error}",
                },
            )

    @app.get("/api/families", response_model=list[FamilySummary])
    def families(connection: sqlite3.Connection = Depends(get_connection)):
        """Every family ID in the roster, and nothing else.

        A counselor picks a family before any text is read, so the listing
        carries IDs only: no people, no documents, no amendment status.
        """
        return [FamilySummary(family_id=family_id) for family_id in list_families(connection)]

    @app.post(
        "/api/families/{family_id}/import", response_model=FamilyBundle
    )
    def import_family(
        bundle: FamilyBundle,
        family_id: str,
        connection: sqlite3.Connection = Depends(get_connection),
    ):
        """Upload one family's data as a bundle, then read it back.

        The whole bundle is validated before a row is written. The path and
        the bundle must name the same family, and an ID that already belongs
        to another family is rejected instead of re-homed.
        """
        if bundle.family_id != family_id:
            raise InvalidBundle(
                "the bundle names another family than the request"
            )
        import_bundle(connection, bundle=bundle)
        scope = resolve_scope(connection, family_id=family_id)
        return export_bundle(scope)

    @app.get("/api/families/{family_id}/people", response_model=list[Person])
    def list_people(scope: FamilyScope = Depends(family_scope)):
        return scope.people()

    @app.get("/api/families/{family_id}/roster", response_model=FamilyRoster)
    def family_roster(scope: FamilyScope = Depends(family_scope)):
        """People and the explicit edges between them, for the family tree."""
        return scope.roster()

    @app.get(
        "/api/families/{family_id}/people/{person_id}/documents",
        response_model=list[Document],
    )
    def person_documents(
        person_id: str, scope: FamilyScope = Depends(family_scope)
    ):
        """The source view for one relative: authorized person, then text."""
        return [
            scope.read_document(meta.document_id)
            for meta in scope.document_meta(person_id)
        ]

    @app.get(
        "/api/families/{family_id}/documents", response_model=list[DocumentMeta]
    )
    def list_documents(scope: FamilyScope = Depends(family_scope)):
        return scope.document_meta()

    @app.get(
        "/api/families/{family_id}/documents/{document_id}",
        response_model=Document,
    )
    def read_document(document_id: str, scope: FamilyScope = Depends(family_scope)):
        return scope.read_document(document_id)

    @app.post(
        "/api/families/{family_id}/previews", response_model=ReviewPreview
    )
    def preview(
        body: PreviewRequest,
        family_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ):
        """Preview one amendment. The amendment is authorized before the gate runs."""
        resolve_scope(connection, family_id=family_id, amendment_id=body.amendment_id)
        return preview_amendment(
            connection,
            amendment_id=body.amendment_id,
            family_id=family_id,
            extractor=build_extractor(request.app.state.settings),
            version_id=body.version_id,
        )

    @app.get(
        "/api/families/{family_id}/records/{record_id}/evidence",
        response_model=RecordEvidence,
    )
    def record_source(
        record_id: str,
        request: Request,
        version_id: int | None = None,
        scope: FamilyScope = Depends(family_scope),
    ):
        """One cited record's verbatim text and the quotes to highlight."""
        return record_evidence(
            scope,
            record_id,
            extractor=build_extractor(request.app.state.settings),
            version_id=version_id,
        )

    @app.get(
        "/api/families/{family_id}/records/{record_id}/text-versions",
        response_model=list[TextVersion],
    )
    def record_text_versions(
        record_id: str, scope: FamilyScope = Depends(family_scope)
    ):
        """Every appended wording of one record, oldest first."""
        return scope.text_versions(record_id)

    @app.get(
        "/api/families/{family_id}/amendments", response_model=list[AmendmentMeta]
    )
    def list_amendments(scope: FamilyScope = Depends(family_scope)):
        return scope.amendment_meta()

    @app.get(
        "/api/families/{family_id}/amendments/{amendment_id}",
        response_model=Amendment,
    )
    def read_amendment(amendment_id: str, scope: FamilyScope = Depends(family_scope)):
        """One amendment with its verbatim text, for the pane that shows it."""
        return scope.read_amendment(amendment_id)

    @app.get(
        "/api/families/{family_id}/amendments/{amendment_id}/versions",
        response_model=list[AmendmentVersion],
    )
    def amendment_versions(
        amendment_id: str, scope: FamilyScope = Depends(family_scope)
    ):
        """The recorded wordings this amendment can be replayed with."""
        return recorded_versions(
            scope.connection, family_id=scope.family_id, record_id=amendment_id
        )

    @app.put(
        "/api/families/{family_id}/amendments/{amendment_id}/text",
        response_model=Amendment,
    )
    def replace_amendment_text(
        body: TextRequest,
        amendment_id: str,
        scope: FamilyScope = Depends(family_scope),
    ):
        """Store the amendment text a counselor pasted, then read it back."""
        return replace_text(
            scope.connection,
            family_id=scope.family_id,
            record_id=amendment_id,
            text=body.text,
        )

    @app.get(
        "/api/families/{family_id}/documents/{document_id}/versions",
        response_model=list[RecordVersion],
    )
    def document_versions_route(
        document_id: str, scope: FamilyScope = Depends(family_scope)
    ):
        """The recorded wordings a stored record can be replayed with."""
        return recorded_versions(
            scope.connection, family_id=scope.family_id, record_id=document_id
        )

    @app.put(
        "/api/families/{family_id}/documents/{document_id}/text",
        response_model=Document,
    )
    def replace_document(
        body: TextRequest,
        document_id: str,
        scope: FamilyScope = Depends(family_scope),
    ):
        """Store the text a counselor loaded, then read the record back."""
        return replace_text(
            scope.connection,
            family_id=scope.family_id,
            record_id=document_id,
            text=body.text,
        )

    @app.post("/api/families/{family_id}/reviews", response_model=ReviewTask)
    def record_review(
        body: AssignmentRequest,
        family_id: str,
        request: Request,
        connection: sqlite3.Connection = Depends(get_connection),
    ):
        """Record one explicit decision, then read back what was stored."""
        resolve_scope(
            connection,
            family_id=family_id,
            person_id=body.person_id,
            amendment_id=body.amendment_id,
        )
        task_id = assign_review(
            connection,
            amendment_id=body.amendment_id,
            person_id=body.person_id,
            review_type=body.review_type,
            reviewer=body.reviewer,
            owner=body.owner,
            decision=body.decision,
            extractor=build_extractor(request.app.state.settings),
        )
        return read_task(connection, family_id=family_id, task_id=task_id)

    @app.get("/api/families/{family_id}/reviews", response_model=list[ReviewTask])
    def list_reviews(scope: FamilyScope = Depends(family_scope)):
        return list_tasks(scope.connection, family_id=scope.family_id)

    @app.get(
        "/api/families/{family_id}/reviews/{task_id}", response_model=ReviewTask
    )
    def read_review(task_id: str, scope: FamilyScope = Depends(family_scope)):
        return read_task(scope.connection, family_id=scope.family_id, task_id=task_id)

    @app.get("/api/families/{family_id}/export", response_model=FamilyBundle)
    def export_family(scope: FamilyScope = Depends(family_scope)):
        """One family's bundle. Every part is read through the same scope.

        The response is the same shape the import route accepts, so a
        downloaded family can be uploaded again unchanged.
        """
        return export_bundle(scope)

    return app


app = create_app()
