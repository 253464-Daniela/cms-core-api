import secrets
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException

from app.core.config import Settings

_GOOGLE_TIMEOUT = httpx.Timeout(45.0)
_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
_DEFAULT_SCOPES = [
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
]


class GoogleOAuthClient:
    """Async OAuth 2.0 client for Google Access (GA4 + Search Console)."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport or httpx.AsyncHTTPTransport(retries=1)

    def build_authorize_url(self, state: str | None = None) -> tuple[str, str]:
        if not self._settings.google_client_id:
            raise HTTPException(
                status_code=400, detail="GOOGLE_CLIENT_ID is not configured"
            )
        resolved_state = state or secrets.token_urlsafe(24)
        params = urlencode(
            {
                "client_id": self._settings.google_client_id,
                "redirect_uri": self._settings.google_redirect_uri,
                "response_type": "code",
                "scope": " ".join(_DEFAULT_SCOPES),
                "access_type": "offline",
                "prompt": "consent",
                "state": resolved_state,
            }
        )
        return f"{_GOOGLE_AUTH_URL}?{params}", resolved_state

    async def exchange_code(self, code: str) -> dict[str, Any]:
        if not self._settings.google_client_id or not self._settings.google_client_secret:
            raise HTTPException(
                status_code=400,
                detail="Google OAuth client credentials are not configured",
            )
        async with httpx.AsyncClient(
            timeout=_GOOGLE_TIMEOUT, transport=self._transport
        ) as client:
            try:
                response = await client.post(
                    _GOOGLE_TOKEN_URL,
                    data={
                        "code": code,
                        "client_id": self._settings.google_client_id,
                        "client_secret": self._settings.google_client_secret,
                        "redirect_uri": self._settings.google_redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502, detail="Google OAuth token endpoint unreachable"
                ) from exc
        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"Google OAuth code exchange failed ({response.status_code})",
            )
        return response.json()

    async def refresh_access_token(self, refresh_token: str) -> dict[str, Any]:
        async with httpx.AsyncClient(
            timeout=_GOOGLE_TIMEOUT, transport=self._transport
        ) as client:
            try:
                response = await client.post(
                    _GOOGLE_TOKEN_URL,
                    data={
                        "refresh_token": refresh_token,
                        "client_id": self._settings.google_client_id,
                        "client_secret": self._settings.google_client_secret,
                        "grant_type": "refresh_token",
                    },
                )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502, detail="Google OAuth refresh endpoint unreachable"
                ) from exc
        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"Google OAuth refresh failed ({response.status_code})",
            )
        return response.json()

    async def revoke_token(self, token: str) -> bool:
        if not token:
            return False
        async with httpx.AsyncClient(
            timeout=_GOOGLE_TIMEOUT, transport=self._transport
        ) as client:
            try:
                response = await client.post(
                    _GOOGLE_REVOKE_URL, params={"token": token}
                )
                return response.status_code < 400
            except httpx.HTTPError:
                return False
