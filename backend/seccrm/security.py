import os
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

password_hash = PasswordHash.recommended()
ALGORITHM = "HS256"
TOKEN_MINUTES = 60


def jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET")
    if secret is None or len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be configured with at least 32 characters")
    return secret


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_access_token(username: str, version: int) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)
    return jwt.encode({"sub": username, "ver": version, "exp": expires}, jwt_secret(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> tuple[str, int] | None:
    try:
        payload = jwt.decode(token, jwt_secret(), algorithms=[ALGORITHM], options={"require": ["exp", "sub", "ver"]})
    except jwt.InvalidTokenError:
        return None
    subject = payload.get("sub")
    if isinstance(subject, str) and type(payload["ver"]) is int:
        return subject, payload["ver"]
    return None
