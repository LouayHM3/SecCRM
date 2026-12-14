import json
import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pwdlib import PasswordHash
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from seccrm.accounts import audit, register_accounts
from seccrm.oidc import register_oidc
from seccrm.database import Base, build_database
from seccrm.models import Alert, AlertJob, Asset, AuditEvent, Customer, Organization, User
from seccrm.schemas import (
    AlertCreate,
    AlertOut,
    AlertStatusUpdate,
    AssetCreate,
    AssetOut,
    CustomerCreate,
    CustomerOut,
    DashboardCustomer,
    DashboardOut,
)
from seccrm.security import decode_access_token, jwt_secret
from seccrm.services.scoring import RECOMMENDATIONS
from seccrm.processing import evaluate

PASSWORD_HASHER = PasswordHash.recommended()
STATIC_DIR = Path(__file__).parent / "static"


def create_app(database_url: str | None = None) -> FastAPI:
    engine, session_factory = build_database(database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        jwt_secret()
        Base.metadata.create_all(bind=engine)
        username = os.getenv("ADMIN_USERNAME")
        password = os.getenv("ADMIN_PASSWORD")
        with session_factory() as db:
            if db.scalar(select(User.id).limit(1)) is None:
                if not username or not password:
                    raise RuntimeError(
                        "No account exists; configure ADMIN_USERNAME and ADMIN_PASSWORD"
                    )
                try:
                    if db.get(Organization, "default") is None:
                        db.add(Organization(slug="default"))
                        db.flush()
                    db.add(User(
                        organization="default", username=username, role="admin",
                        password_hash=PASSWORD_HASHER.hash(password),
                    ))
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    if db.scalar(select(User.id).where(User.username == username)) is None:
                        raise
        yield
        engine.dispose()

    app = FastAPI(title="SecCRM API", version="0.1.0", lifespan=lifespan)
    app.state.session_factory = session_factory

    def get_db():
        with session_factory() as db:
            yield db

    def authenticated_user(
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ) -> User:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
        claims = decode_access_token(authorization[7:])
        user = db.scalar(select(User).where(
            User.username == claims[0], User.version == claims[1]
        )) if claims else None
        if user is None or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or inactive account")
        return user

    def require_customer(db: Session, customer_id: int, organization: str) -> None:
        if db.scalar(select(Customer.id).where(
            Customer.id == customer_id, Customer.organization == organization
        )) is None:
            raise HTTPException(status_code=404, detail="Customer not found")

    def persist_alert(db: Session, data: AlertCreate, organization: str, actor: User | None = None) -> Alert:
        require_customer(db, data.customer_id, organization)
        if data.asset_id is not None:
            asset_id = db.scalar(select(Asset.id).where(
                Asset.id == data.asset_id, Asset.customer_id == data.customer_id
            ))
            if asset_id is None:
                raise HTTPException(status_code=422, detail="Asset does not belong to this customer")

        alert = Alert(
            customer_id=data.customer_id,
            asset_id=data.asset_id,
            title=data.title,
            description=data.description,
            source=data.source,
            severity=data.severity,
            enrichment=json.dumps({"ips": [], "domains": []}),
        )
        db.add(alert)
        db.flush()
        if os.getenv("ASYNC_ALERTS") == "1":
            alert.job = AlertJob()
        else:
            evaluate(db, alert)
        if actor:
            audit(db, actor, "alert.create", alert)
        else:
            db.add(AuditEvent(organization=organization, actor="webhook",
                              action="alert.create", target_id=alert.id))
        db.commit()
        db.refresh(alert)
        return alert

    def serialize_alert(alert: Alert) -> AlertOut:
        enrichment = json.loads(alert.enrichment)
        return AlertOut(
            pending=alert.job is not None,
            id=alert.id,
            customer_id=alert.customer_id,
            asset_id=alert.asset_id,
            title=alert.title,
            description=alert.description,
            source=alert.source,
            severity=alert.severity,
            status=alert.status,
            risk_score=alert.risk_score,
            enrichment=enrichment,
            recommendation=RECOMMENDATIONS[alert.severity],
            created_at=alert.created_at,
        )

    @app.get("/ready")
    def ready(db: Session = Depends(get_db)):
        db.execute(select(User.version).limit(1))
        return {"status": "ready"}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    register_accounts(app, get_db, authenticated_user)
    register_oidc(app, get_db)

    def writer(user: User = Depends(authenticated_user)) -> User:
        if user.role not in ("admin", "analyst"):
            raise HTTPException(403, "Lecture seule")
        return user

    @app.get("/api/customers", response_model=list[CustomerOut])
    def list_customers(
        user: User = Depends(authenticated_user), db: Session = Depends(get_db)
    ):
        return list(db.scalars(select(Customer).where(Customer.organization == user.organization).order_by(Customer.name)))

    @app.post("/api/customers", response_model=CustomerOut, status_code=201)
    def create_customer(
        data: CustomerCreate,
        user: User = Depends(writer),
        db: Session = Depends(get_db),
    ):
        customer = Customer(
            organization=user.organization, name=data.name.strip(),
            contact_email=data.contact_email.strip(),
        )
        db.add(customer)
        audit(db, user, "customer.create", customer)
        db.commit()
        db.refresh(customer)
        return customer

    @app.get("/api/customers/{customer_id}/assets", response_model=list[AssetOut])
    def list_assets(
        customer_id: int,
        user: User = Depends(authenticated_user),
        db: Session = Depends(get_db),
    ):
        require_customer(db, customer_id, user.organization)
        return list(db.scalars(select(Asset).where(Asset.customer_id == customer_id).order_by(Asset.name)))

    @app.post("/api/customers/{customer_id}/assets", response_model=AssetOut, status_code=201)
    def create_asset(
        customer_id: int,
        data: AssetCreate,
        user: User = Depends(writer),
        db: Session = Depends(get_db),
    ):
        require_customer(db, customer_id, user.organization)
        asset = Asset(customer_id=customer_id, **data.model_dump())
        db.add(asset)
        audit(db, user, "asset.create", asset)
        db.commit()
        db.refresh(asset)
        return asset

    @app.get("/api/alerts", response_model=list[AlertOut])
    def list_alerts(
        user: User = Depends(authenticated_user), db: Session = Depends(get_db)
    ):
        alerts = db.scalars(select(Alert).join(Customer).where(Customer.organization == user.organization).order_by(Alert.created_at.desc()).limit(200))
        return [serialize_alert(alert) for alert in alerts]

    @app.post("/api/alerts", response_model=AlertOut, status_code=201)
    def create_alert(
        data: AlertCreate,
        user: User = Depends(writer),
        db: Session = Depends(get_db),
    ):
        return serialize_alert(persist_alert(db, data, user.organization, user))

    @app.post("/api/webhooks/alerts", response_model=AlertOut, status_code=201)
    def ingest_webhook(
        data: AlertCreate,
        webhook_token: str | None = Header(default=None, alias="X-Webhook-Token"),
        db: Session = Depends(get_db),
    ):
        expected = os.getenv("WEBHOOK_TOKEN")
        if not expected:
            raise HTTPException(status_code=503, detail="Webhook ingestion is not configured")
        if webhook_token is None or not hmac.compare_digest(webhook_token, expected):
            raise HTTPException(status_code=401, detail="Invalid webhook token")
        return serialize_alert(persist_alert(db, data, "default"))

    @app.patch("/api/alerts/{alert_id}", response_model=AlertOut)
    def update_alert(
        alert_id: int,
        data: AlertStatusUpdate,
        user: User = Depends(writer),
        db: Session = Depends(get_db),
    ):
        alert = db.scalar(select(Alert).join(Customer).where(
            Alert.id == alert_id, Customer.organization == user.organization
        ))
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        alert.status = data.status
        audit(db, user, "alert." + data.status, alert)
        db.commit()
        db.refresh(alert)
        return serialize_alert(alert)

    @app.get("/api/dashboard", response_model=DashboardOut)
    def dashboard(
        user: User = Depends(authenticated_user), db: Session = Depends(get_db)
    ):
        customers = list(db.scalars(select(Customer).where(Customer.organization == user.organization).order_by(Customer.name)))
        assets_count = db.scalar(select(func.count(Asset.id)).join(Customer).where(
            Customer.organization == user.organization
        )) or 0
        summaries = []
        for customer in customers:
            alerts = list(db.scalars(select(Alert).where(Alert.customer_id == customer.id)))
            summaries.append(
                DashboardCustomer(
                    pending=sum(a.job is not None and a.status != "resolved" for a in alerts),
                    customer_id=customer.id,
                    customer_name=customer.name,
                    risk_score=max((a.risk_score for a in alerts if a.status != "resolved"), default=0),
                    open_alerts=sum(a.status != "resolved" for a in alerts),
                )
            )
        return DashboardOut(
            customers=len(customers),
            assets=assets_count,
            open_alerts=sum(row.open_alerts for row in summaries),
            customer_risks=summaries,
        )

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
