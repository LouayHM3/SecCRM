import json

from seccrm.services.enrichment import extract_indicators
from seccrm.services.scoring import score_alert


def evaluate(db, alert):
    text = f"{alert.title} {alert.description} {alert.source}"
    alert.enrichment = json.dumps(extract_indicators(text))
    alert.risk_score = score_alert(db, alert)
