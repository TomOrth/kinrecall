"""Request-scoped wiring for the HTTP shell.

Providers live here so routes declare what they need and nothing else, and so
the application is built once in `app.main` and injected from `app.state`.
"""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Query, Request

from app.config import Settings
from app.core.access import FamilyScope, resolve_scope
from app.extraction import Extractor
from app.schemas import PreviewRequest
from app.storage import db


def get_settings(request: Request) -> Settings:
    """The settings the app was built with."""
    return request.app.state.settings


def get_extractor(request: Request) -> Extractor:
    """The extractor the app was built with, one for its whole life."""
    return request.app.state.extractor


SettingsDep = Annotated[Settings, Depends(get_settings)]
ExtractorDep = Annotated[Extractor, Depends(get_extractor)]

#: A version query parameter that names one stored wording. Version IDs count
#: from 1, so anything below is not a version.
VersionId = Annotated[int | None, Query(ge=1)]


def get_connection(settings: SettingsDep) -> Iterator[sqlite3.Connection]:
    """One connection for one request, committed when the request succeeds.

    A write command that already owns its transaction (`import_bundle`,
    `replace_text`, `record_decision`) makes the commit here a no-op. The
    commit is the backstop that keeps any future handler that composes two
    writes atomic, and the rollback keeps a failed request from leaving a
    half-written transaction for the next one.

    FastAPI runs a request in a worker thread, and the dependency teardown
    that closes the connection can run on a different one, so the default
    thread check would raise on teardown under a real server. The connection
    is still per request and never shared, so no two threads use it at the
    same time.
    """
    connection = db.connect(settings.database_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


ConnectionDep = Annotated[sqlite3.Connection, Depends(get_connection)]


def family_scope(family_id: str, connection: ConnectionDep) -> FamilyScope:
    """Authorize the family in the path before any route body runs."""
    return resolve_scope(connection, family_id=family_id)


ScopeDep = Annotated[FamilyScope, Depends(family_scope)]


def amendment_scope(
    body: PreviewRequest, family_id: str, connection: ConnectionDep
) -> FamilyScope:
    """Authorize the family and the amendment a preview names, before the body."""
    return resolve_scope(
        connection, family_id=family_id, amendment_id=body.amendment_id
    )


AmendmentScopeDep = Annotated[FamilyScope, Depends(amendment_scope)]
