"""Login with a password, then a signed cookie the browser's JavaScript cannot read."""

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, HTTPException

from .config import get_settings
from .service import app_db

COOKIE = "aml_session"
HOURS = 8
_SCRYPT = {"n": 2**14, "r": 8, "p": 5, "dklen": 32}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return base64.b64encode(salt + digest).decode()


def check_password(password: str, stored: str) -> bool:
    raw = base64.b64decode(stored)
    digest = hashlib.scrypt(password.encode(), salt=raw[:16], **_SCRYPT)
    return hmac.compare_digest(digest, raw[16:])


# Checked when the username does not exist, so both cases take the same time.
NOBODY = hash_password(secrets.token_hex())


def _secret() -> str:
    secret = get_settings().jwt_secret
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET must have at least 32 characters")
    return secret


def make_token(username: str) -> str:
    expires = datetime.now(UTC) + timedelta(hours=HOURS)
    return jwt.encode({"sub": username, "exp": expires}, _secret(), algorithm="HS256")


def current_user(aml_session: Annotated[str | None, Cookie()] = None) -> dict:
    try:
        claims = jwt.decode(
            aml_session or "", _secret(), algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )
    except jwt.InvalidTokenError as error:
        raise HTTPException(401, "Please log in") from error
    with app_db() as conn:
        user = conn.execute(
            "SELECT username, role FROM app.users WHERE username = %s", (claims["sub"],)
        ).fetchone()
    if not user:
        raise HTTPException(401, "Please log in")
    return user


User = Annotated[dict, Depends(current_user)]


def investigator(user: User) -> dict:
    if user["role"] != "investigator":
        raise HTTPException(403, "Only investigators can do this")
    return user


Investigator = Annotated[dict, Depends(investigator)]
