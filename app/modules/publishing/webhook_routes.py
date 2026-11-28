from fastapi import APIRouter, Depends, Header, Request

from app.modules.publishing.router import get_publishing_service
from app.modules.publishing.schemas import WebhookAckResponse
from app.modules.publishing.service import PublishingService

router = APIRouter(tags=["webhooks"])


@router.post("/webhooks/github", response_model=WebhookAckResponse)
async def github_deploy_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(
        default=None, alias="X-Hub-Signature-256"
    ),
    service: PublishingService = Depends(get_publishing_service),
) -> WebhookAckResponse:
    raw_body = await request.body()
    deployment = await service.handle_github_webhook(raw_body, x_hub_signature_256)
    return WebhookAckResponse(
        status="ok",
        deployment_id=deployment.id,
        deployment_status=deployment.status,
    )
