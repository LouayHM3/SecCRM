from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    contact_email: str = Field(default="", max_length=320)


class CustomerOut(CustomerCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class AssetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["domain", "server", "application"]
    identifier: str = Field(min_length=1, max_length=500)
    criticality: int = Field(default=3, ge=1, le=5)


class AssetOut(AssetCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: int


class AlertCreate(BaseModel):
    customer_id: int
    asset_id: int | None = None
    title: str = Field(min_length=1, max_length=250)
    description: str = Field(default="", max_length=10000)
    source: str = Field(default="manual", min_length=1, max_length=80)
    severity: Literal["informational", "low", "medium", "high", "critical"]


class AlertStatusUpdate(BaseModel):
    status: Literal["open", "triaged", "resolved"]


class AlertOut(BaseModel):
    pending: bool
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: int
    asset_id: int | None
    title: str
    description: str
    source: str
    severity: str
    status: str
    risk_score: int
    enrichment: dict[str, list[str]]
    recommendation: str
    created_at: datetime


class DashboardCustomer(BaseModel):
    pending: int
    customer_id: int
    customer_name: str
    risk_score: int
    open_alerts: int


class DashboardOut(BaseModel):
    customers: int
    assets: int
    open_alerts: int
    customer_risks: list[DashboardCustomer]
