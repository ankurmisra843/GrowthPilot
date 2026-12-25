from typing import Literal

from pydantic import BaseModel


class AppInfoResponse(BaseModel):
    name: str
    environment: str


class HealthResponse(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["connected", "unavailable"]
    ai_enabled: bool
