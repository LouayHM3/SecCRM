import pytest

from seccrm.services.enrichment import extract_indicators
from seccrm.services.scoring import calculate_risk_score


@pytest.mark.parametrize(
    ("severity", "criticality", "count", "expected"),
    [
        ("informational", 1, 1, 7),
        ("medium", 3, 2, 54),
        ("critical", 5, 100, 100),
    ],
)
def test_calculate_risk_score(severity, criticality, count, expected):
    assert calculate_risk_score(severity, criticality, count) == expected


def test_calculate_risk_score_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        calculate_risk_score("unknown", 3, 1)
    with pytest.raises(ValueError):
        calculate_risk_score("high", 6, 1)


def test_extract_indicators_normalizes_and_ignores_invalid_ip():
    result = extract_indicators("Alert from 192.0.2.10 and EXAMPLE.COM; bad 999.1.1.1")
    assert result == {"ips": ["192.0.2.10"], "domains": ["example.com"]}
