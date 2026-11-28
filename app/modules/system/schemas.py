from typing import Literal

from pydantic import BaseModel


class ServiceProbe(BaseModel):
    service: str
    status: Literal["ok", "error"]
    status_code: int | None = None


class WarmupResponse(BaseModel):
    status: Literal["ok", "degraded"]
    services: dict[str, ServiceProbe]
