from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, field_validator

from app.auth import create_token, get_current_user
from app.database import get_db
from app.seed import hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

OPERATOR_EMAIL = "ops@morrisgarage.com"
OPERATOR_NAME = "Operator"
OPERATOR_ROLE = "operational"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def password_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password is required")
        return value


def serialize_user(user: dict[str, Any]) -> dict[str, str]:
    return {
        "id": str(user["_id"]),
        "email": user["email"],
        "name": user["name"],
        "role": user["role"],
    }


def _ensure_operator_user() -> dict[str, Any]:
    """Return the operational user, creating the default one if needed."""
    db = get_db()
    user = db.users.find_one({"email": OPERATOR_EMAIL})
    if user is not None:
        return user

    user = db.users.find_one({"role": OPERATOR_ROLE})
    if user is not None:
        return user

    inserted = db.users.insert_one(
        {
            "email": OPERATOR_EMAIL,
            "password": hash_password("Ops@123"),
            "name": OPERATOR_NAME,
            "role": OPERATOR_ROLE,
        }
    )
    user = db.users.find_one({"_id": inserted.inserted_id})
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "Could not create operator user"},
        )
    return user


@router.post("/login")
def login(body: LoginRequest):
    email = body.email.strip().lower()
    password = body.password

    user = get_db().users.find_one({"email": email})
    if user is None or not verify_password(password, user["password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "Invalid email or password"},
        )

    token = create_token(user)
    return {"token": token, "user": serialize_user(user)}


@router.post("/operator")
def login_as_operator():
    """One-click operator login — same API access as an operational user."""
    user = _ensure_operator_user()
    token = create_token(user)
    return {"token": token, "user": serialize_user(user)}


@router.get("/me")
def me(current_user: dict[str, str] = Depends(get_current_user)):
    return {"user": current_user}
