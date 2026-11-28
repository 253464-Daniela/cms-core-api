from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.modules.system.adapters import HttpxDownstreamProbeAdapter
from app.modules.system.schemas import WarmupResponse
from app.modules.system.service import SystemWarmupService

router = APIRouter(tags=["system"])


def _get_warmup_service(
    settings: Settings = Depends(get_settings),
) -> SystemWarmupService:
    return SystemWarmupService(HttpxDownstreamProbeAdapter(), settings)


@router.api_route("/system/warmup", methods=["GET", "POST"], response_model=WarmupResponse)
async def warmup(
    service: SystemWarmupService = Depends(_get_warmup_service),
) -> WarmupResponse:
    return await service.warmup()
