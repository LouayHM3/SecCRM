import os
from datetime import datetime
from time import time
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from seccrm.models import AuditEvent, User
from seccrm.schemas import LoginRequest, TokenResponse
from seccrm.security import create_access_token, hash_password, verify_password

Role = Literal["analyst", "viewer"]


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    actor: str
    action: str
    target_id: int
    created_at: datetime


def audit(db, actor, action, target):
    db.flush()
    db.add(AuditEvent(organization=actor.organization, actor="user:" + actor.username,
                      action=action, target_id=target.id))


class Profile(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    organization: str
    role: str
    is_active: bool


class NewAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[\w.@-]{1,100}$")
    password: str = Field(min_length=12, max_length=256)
    role: Role = "viewer"


class AccountChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=12, max_length=256)
    revoke: bool = False


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


def check_password(db, user, password, error_code=401):
    now = int(time())
    if user.locked_until > now:
        raise HTTPException(429, "Compte temporairement bloqué",
                            headers={"Retry-After": str(user.locked_until - now)})
    if not verify_password(password, user.password_hash):
        user.failures += 1
        if user.failures >= 5:
            user.locked_until = now + 900
            user.failures = 0
        db.commit()
        raise HTTPException(error_code, "Identifiants invalides")
    user.failures = user.locked_until = 0


def register_accounts(app, get_db, authenticated_user):
    def admin(user: User = Depends(authenticated_user)):
        if user.role != "admin":
            raise HTTPException(403, "Administration réservée")
        return user

    @app.get("/api/audit", response_model=list[EventOut])
    def history(actor: User = Depends(admin), db: Session = Depends(get_db)):
        return list(db.scalars(select(AuditEvent).where(
            AuditEvent.organization == actor.organization
        ).order_by(AuditEvent.id.desc()).limit(200)))

    @app.post("/api/auth/login", response_model=TokenResponse)
    def login(data: LoginRequest, db: Session = Depends(get_db)):
        if os.getenv("AUTH_MODE", "local") not in ("local", "both"):
            raise HTTPException(403, "Connexion via Keycloak requise")
        user = db.scalar(select(User).where(User.username == data.username).with_for_update())
        if not user or not user.is_active:
            raise HTTPException(401, "Identifiants invalides")
        check_password(db, user, data.password)
        token = create_access_token(user.username, user.version)
        db.commit()
        return TokenResponse(access_token=token)

    @app.get("/api/auth/me", response_model=Profile)
    def profile(user: User = Depends(authenticated_user)):
        return user

    @app.post("/api/auth/logout", status_code=204)
    def logout(user: User = Depends(authenticated_user), db: Session = Depends(get_db)):
        user.version = User.version + 1
        db.commit()

    @app.post("/api/auth/password", status_code=204)
    def change_password(data: PasswordChange, user: User = Depends(authenticated_user),
                        db: Session = Depends(get_db)):
        version = user.version
        db.refresh(user, with_for_update=True)
        if user.version != version or not user.is_active:
            raise HTTPException(401, "Session expirée")
        check_password(db, user, data.current_password, 403)
        user.password_hash = hash_password(data.new_password)
        user.version += 1
        audit(db, user, "user.password", user)
        db.commit()

    @app.get("/api/users", response_model=list[Profile])
    def accounts(actor: User = Depends(admin), db: Session = Depends(get_db)):
        return list(db.scalars(select(User).where(
            User.organization == actor.organization
        ).order_by(User.username)))

    @app.post("/api/users", response_model=Profile, status_code=201)
    def create(data: NewAccount, actor: User = Depends(admin), db: Session = Depends(get_db)):
        user = User(organization=actor.organization, username=data.username,
                    role=data.role, password_hash=hash_password(data.password))
        db.add(user)
        try:
            audit(db, actor, "user.create", user)
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Identifiant indisponible")
        return user

    @app.patch("/api/users/{user_id}", response_model=Profile)
    def update(user_id: int, data: AccountChanges, actor: User = Depends(admin),
               db: Session = Depends(get_db)):
        user = db.scalar(select(User).where(
            User.id == user_id, User.organization == actor.organization
        ).with_for_update())
        if not user:
            raise HTTPException(404, "Compte introuvable")
        if user.role == "admin":
            raise HTTPException(403, "Compte administrateur protégé")
        if data.role is not None:
            user.role = data.role
        if data.is_active is not None:
            user.is_active = data.is_active
        if data.password:
            user.password_hash = hash_password(data.password)
            user.failures = user.locked_until = 0
        if not data.revoke and not db.is_modified(user):
            raise HTTPException(422, "Aucune modification")
        user.version += 1
        audit(db, actor, "user.update." + ".".join(sorted(data.model_fields_set)), user)
        db.commit()
        return user
