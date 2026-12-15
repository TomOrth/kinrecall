from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: Literal["kinrecall-api"] = "kinrecall-api"
    version: Literal["0.1.0"] = "0.1.0"
    database: Literal["ok", "error"]
