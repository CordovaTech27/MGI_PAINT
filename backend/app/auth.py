from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import JWT_SECRET
from app.services.auth_settings import read_jwt_expiry_hours

security = HTTPBearer(auto_error=False)


def create_token(user: dict[str, Any]) -> str:
    payload = {
        "id": str(user["_id"]),
        "email": user["email"],
        "role": user["role"],
        "name": user["name"],
        "exp": datetime.now(timezone.utc) + timedelta(hours=read_jwt_expiry_hours()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode_token(token: str) -> dict[str, str]:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "Unauthorized"},
        ) from exc

    return {
        "id": payload["id"],
        "email": payload["email"],
        "role": payload["role"],
        "name": payload["name"],
    }


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, str]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "Unauthorized"},
        )

    return decode_token(credentials.credentials)


def get_user_header_or_query(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    token: str | None = Query(None),
) -> dict[str, str]:
    """For URLs used directly in <img> tags, which cannot send an Authorization header."""
    if credentials is not None and credentials.scheme.lower() == "bearer":
        return decode_token(credentials.credentials)
    if token:
        return decode_token(token)
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail={"error": "Unauthorized"})


def require_admin(current_user: dict[str, str] = Depends(get_current_user)) -> dict[str, str]:
    if current_user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "Forbidden"},
        )
    return current_user
