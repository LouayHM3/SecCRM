import json
import os
from urllib.parse import urlsplit

import httpx
import jwt
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from seccrm.models import User
from seccrm.schemas import TokenResponse
from seccrm.security import create_access_token


class Callback(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    verifier: str = Field(pattern=r"^[A-Za-z0-9_-]{43,128}$")
    nonce: str = Field(pattern=r"^[A-Za-z0-9_-]{32,128}$")


def register_oidc(app, get_db):
    mode = os.getenv("AUTH_MODE", "local")
    if mode not in ("local", "both", "keycloak"):
        raise RuntimeError("Invalid AUTH_MODE")
    config = {"local": mode != "keycloak"}

    @app.get("/api/auth/config")
    def settings():
        return config

    if mode == "local":
        return

    issuer = os.environ["OIDC_ISSUER"].rstrip("/")
    internal = (os.getenv("OIDC_INTERNAL") or issuer).rstrip("/")
    redirect = os.environ["OIDC_REDIRECT"]
    client = os.getenv("OIDC_CLIENT", "seccrm")
    bindings = json.loads(os.environ["OIDC_BINDINGS"])
    if not isinstance(bindings, dict) or not all(
        isinstance(v, str) and v for v in bindings.values()
    ):
        raise RuntimeError("Expected OIDC_BINDINGS as a subject to username mapping")
    for url in (issuer, internal, redirect):
        parsed = urlsplit(url)
        if not parsed.hostname or (parsed.scheme != "https" and not (
            parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "keycloak")
        )):
            raise RuntimeError("HTTPS required outside local development")
    config.update(authorization=issuer + "/protocol/openid-connect/auth",
                  client=client, redirect=redirect)
    base = internal + "/protocol/openid-connect"
    keys = jwt.PyJWKClient(base + "/certs", timeout=5)

    @app.post("/api/auth/oidc", response_model=TokenResponse)
    def exchange(data: Callback, db: Session = Depends(get_db)):
        try:
            response = httpx.post(base + "/token", data={
                "grant_type": "authorization_code", "client_id": client,
                "code": data.code, "code_verifier": data.verifier, "redirect_uri": redirect,
            }, timeout=8)
            if response.status_code >= 500:
                raise HTTPException(503, "Keycloak indisponible")
            response.raise_for_status()
            token = response.json()["id_token"]
            key = keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, algorithms=["RS256"], issuer=issuer,
                                audience=client, options={"require": ["exp", "iat", "sub", "nonce"]})
            if claims["nonce"] != data.nonce or claims.get("azp", client) != client:
                raise HTTPException(401, "Session Keycloak invalide")
        except (httpx.RequestError, jwt.PyJWKClientConnectionError):
            raise HTTPException(503, "Keycloak indisponible")
        except (httpx.HTTPStatusError, jwt.PyJWTError, ValueError, KeyError, TypeError):
            raise HTTPException(401, "Session Keycloak invalide")
        username = bindings.get(claims["sub"])
        user = db.scalar(select(User).where(User.username == username, User.is_active.is_(True)))
        if not user:
            raise HTTPException(403, "Compte SecCRM absent ou suspendu")
        return TokenResponse(access_token=create_access_token(user.username, user.version))
