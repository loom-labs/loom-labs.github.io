"""Bearer-token auth for the dev API gateway.

The hosted product will replace this with real account-scoped tokens; the
prototype accepts a single static dev token.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from chompute.api.config import ApiSettings, get_settings

_bearer = HTTPBearer(auto_error=False)


def require_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: ApiSettings = Depends(get_settings),
) -> str:
    """FastAPI dependency that asserts a valid bearer token was presented."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if credentials.credentials != settings.dev_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    request.state.token = credentials.credentials
    return credentials.credentials
