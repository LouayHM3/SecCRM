from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from seccrm.models import Alert, Asset

SEVERITY_POINTS = {
    "informational": 5,
    "low": 20,
    "medium": 45,
    "high": 70,
    "critical": 90,
}

RECOMMENDATIONS = {
    "informational": "Consigner l'événement et vérifier s'il est attendu.",
    "low": "Examiner le contexte et surveiller les événements similaires.",
    "medium": "Trier l'alerte, vérifier l'asset et documenter les mesures prises.",
    "high": "Prioriser l'investigation et appliquer les mesures de confinement approuvées.",
    "critical": "Escalader immédiatement à l'équipe sécurité et suivre le plan de réponse à incident.",
}


def calculate_risk_score(
    severity: str, criticality: int, recent_alert_count: int
) -> int:
    if severity not in SEVERITY_POINTS:
        raise ValueError(f"Unknown severity: {severity}")
    if not 1 <= criticality <= 5:
        raise ValueError("Criticality must be between 1 and 5")
    if recent_alert_count < 1:
        raise ValueError("recent_alert_count must be at least 1")
    asset_points = criticality * 2
    frequency_points = min(15, max(0, recent_alert_count - 1) * 3)
    return min(100, SEVERITY_POINTS[severity] + asset_points + frequency_points)


def score_alert(db: Session, alert: Alert) -> int:
    since = datetime.now(timezone.utc) - timedelta(days=7)
    count = db.scalar(
        select(func.count(Alert.id)).where(
            Alert.customer_id == alert.customer_id,
            Alert.created_at >= since,
        )
    ) or 1
    asset = db.get(Asset, alert.asset_id) if alert.asset_id else None
    return calculate_risk_score(
        alert.severity, asset.criticality if asset else 1, count
    )
