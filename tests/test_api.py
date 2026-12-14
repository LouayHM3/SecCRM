import uuid

import pytest
from fastapi.testclient import TestClient

from seccrm.main import create_app


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("JWT_SECRET", "test-secret-that-is-long-enough!")
    monkeypatch.setenv("WEBHOOK_TOKEN", "test-webhook-secret")
    monkeypatch.setenv("ADMIN_USERNAME", "analyst")
    monkeypatch.setenv("ADMIN_PASSWORD", "a-test-password")
    app = create_app(f"sqlite:///{tmp_path / (uuid.uuid4().hex + '.db')}")
    with TestClient(app) as test_client:
        yield test_client


def test_api_health_and_requires_authentication(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/customers").status_code == 401


def test_login_customer_asset_alert_and_status_flow(client):
    token_response = client.post(
        "/api/auth/login",
        json={"username": "analyst", "password": "a-test-password"},
    )
    assert token_response.status_code == 200
    headers = {"Authorization": f"Bearer {token_response.json()['access_token']}"}
    customer = client.post(
        "/api/customers", headers=headers, json={"name": "Acme", "contact_email": "ops@example.com"}
    )
    assert customer.status_code == 201
    customer_id = customer.json()["id"]
    asset = client.post(
        f"/api/customers/{customer_id}/assets",
        headers=headers,
        json={"name": "Web", "kind": "domain", "identifier": "example.com", "criticality": 5},
    )
    alert = client.post(
        "/api/alerts",
        headers=headers,
        json={
            "customer_id": customer_id,
            "asset_id": asset.json()["id"],
            "title": "Suspicious login",
            "description": "Connection from 192.0.2.10",
            "severity": "high",
            "source": "wazuh",
        },
    )
    assert alert.status_code == 201
    assert alert.json()["risk_score"] == 80
    assert alert.json()["enrichment"]["ips"] == ["192.0.2.10"]
    resolved = client.patch(
        f"/api/alerts/{alert.json()['id']}", headers=headers, json={"status": "resolved"}
    )
    assert resolved.json()["status"] == "resolved"
    assert client.get("/api/dashboard", headers=headers).json()["open_alerts"] == 0


def test_webhook_requires_and_checks_secret(client):
    token = client.post(
        "/api/auth/login",
        json={"username": "analyst", "password": "a-test-password"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    customer = client.post("/api/customers", headers=headers, json={"name": "Webhook customer"})
    body = {"customer_id": customer.json()["id"], "title": "Webhook alert", "severity": "high", "source": "wazuh"}
    assert client.post("/api/webhooks/alerts", json=body).status_code == 401
    assert client.post(
        "/api/webhooks/alerts",
        headers={"X-Webhook-Token": "wrong"},
        json=body,
    ).status_code == 401
    response = client.post(
        "/api/webhooks/alerts",
        headers={"X-Webhook-Token": "test-webhook-secret"},
        json=body,
    )
    assert response.status_code == 201
    assert response.json()["source"] == "wazuh"


def test_organization_boundaries(client):
    from seccrm.main import PASSWORD_HASHER
    from seccrm.models import Organization, User

    with client.app.state.session_factory() as db:
        db.add(Organization(slug="second"))
        db.flush()
        db.add(User(role="analyst", username="other", organization="second",
                    password_hash=PASSWORD_HASHER.hash("a-test-password")))
        db.commit()

    def login(username):
        token = client.post("/api/auth/login", json={
            "username": username, "password": "a-test-password"
        }).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    first, second = login("analyst"), login("other")
    own = client.post("/api/customers", headers=first, json={"name": "First"}).json()["id"]
    foreign = client.post("/api/customers", headers=second, json={"name": "Second"}).json()["id"]
    other_id = client.get("/api/auth/me", headers=second).json()["id"]
    assert client.patch(f"/api/users/{other_id}", headers=first, json={"revoke": True}).status_code == 404
    assert [u["username"] for u in client.get("/api/users", headers=first).json()] == ["analyst"]
    path = f"/api/customers/{foreign}/assets"
    asset = {"name": "Web", "kind": "domain", "identifier": "example.org", "criticality": 5}
    aid = client.post(path, headers=second, json=asset).json()["id"]
    body = {"customer_id": foreign, "asset_id": aid, "title": "Incident", "severity": "high"}
    alert = client.post("/api/alerts", headers=second, json=body).json()

    assert [c["id"] for c in client.get("/api/customers", headers=first).json()] == [own]
    assert client.get(path, headers=first).status_code == 404
    assert client.post(path, headers=first, json=asset).status_code == 404
    assert client.get("/api/alerts", headers=first).json() == []
    assert client.post("/api/alerts", headers=first, json=body).status_code == 404
    assert client.post("/api/alerts", headers=first, json={**body, "customer_id": own}).status_code == 422
    assert client.patch(f"/api/alerts/{alert['id']}", headers=first,
                        json={"status": "resolved"}).status_code == 404
    assert client.post("/api/webhooks/alerts", json=body,
                       headers={"X-Webhook-Token": "test-webhook-secret"}).status_code == 404
    events = client.get("/api/audit", headers=first).json()
    assert [(e["action"], e["target_id"]) for e in events] == [("customer.create", own)]
    assert client.get("/api/audit", headers=second).status_code == 403
    dashboard = client.get("/api/dashboard", headers=first).json()
    assert dashboard["customers"] == 1
    assert dashboard["assets"] == dashboard["open_alerts"] == 0
    assert [r["customer_id"] for r in dashboard["customer_risks"]] == [own]
    assert client.get("/api/dashboard", headers=second).json()["open_alerts"] == 1


def auth(client, name="analyst", password="a-test-password"):
    result = client.post("/api/auth/login", json={"username": name, "password": password})
    assert result.status_code == 200
    return {"Authorization": "Bearer " + result.json()["access_token"]}


def test_permissions_and_revocation(client):
    admin = auth(client)
    assert client.get("/ready").status_code == 200
    data = {"username": "reader", "password": "a-test-password"}
    for extra in ({"role": "admin"}, {"organization": "other"}):
        assert client.post("/api/users", headers=admin, json=data | extra).status_code == 422
    result = client.post("/api/users", headers=admin, json=data)
    assert result.status_code == 201 and "password" not in result.text
    path = f"/api/users/{result.json()['id']}"
    reader = auth(client, "reader")
    assert client.get("/api/users", headers=reader).status_code == 403
    assert client.get("/api/dashboard", headers=reader).status_code == 200
    for url, payload in [
        ("/api/customers", {"name": "Acme"}),
        ("/api/customers/1/assets", {"name": "Web", "kind": "domain", "identifier": "example.org"}),
        ("/api/alerts", {"customer_id": 1, "title": "Test", "severity": "low"}),
    ]:
        assert client.post(url, headers=reader, json=payload).status_code == 403
    assert client.patch("/api/alerts/1", headers=reader, json={"status": "resolved"}).status_code == 403
    assert client.patch(path, headers=admin, json={"role": "analyst"}).status_code == 200
    assert client.get("/api/auth/me", headers=reader).status_code == 401
    analyst = auth(client, "reader")
    assert client.post("/api/customers", headers=analyst, json={"name": "Test"}).status_code == 201
    assert client.patch(path, headers=analyst, json={"revoke": True}).status_code == 403
    for change in [{"revoke": True}, {"password": "replacement-test"}, {"is_active": False}]:
        current = auth(client, "reader", data["password"])
        assert client.patch(path, headers=admin, json=change).status_code == 200
        assert client.get("/api/auth/me", headers=current).status_code == 401
        if "password" in change:
            assert client.post("/api/auth/login", json=data).status_code == 401
            data.update(change)
    assert client.post("/api/auth/login", json=data).status_code == 401
    assert client.patch(path, headers=admin, json={"is_active": True}).status_code == 200
    auth(client, "reader", data["password"])


def test_lockout_and_password_change(client, monkeypatch):
    monkeypatch.setattr("seccrm.accounts.time", lambda: 1000)
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "analyst", "password": "bad"}).status_code == 401
    locked = client.post("/api/auth/login", json={"username": "analyst", "password": "a-test-password"})
    assert locked.status_code == 429 and locked.headers["Retry-After"] == "900"
    monkeypatch.setattr("seccrm.accounts.time", lambda: 1901)
    headers = auth(client)
    payload = {"current_password": "a-test-password", "new_password": "another-test-password"}
    assert client.post("/api/auth/password", headers=headers, json=payload).status_code == 204
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    new = auth(client, password=payload["new_password"])
    assert client.post("/api/auth/logout", headers=new).status_code == 204
    assert client.get("/api/auth/me", headers=new).status_code == 401


def test_durable_job_and_duplicate_delivery(client, monkeypatch):
    from seccrm.worker import process, publish

    monkeypatch.setenv("ASYNC_ALERTS", "1")
    headers = auth(client)
    customer = client.post("/api/customers", headers=headers, json={"name": "Queue"}).json()
    body = {"customer_id": customer["id"], "title": "Demo 192.0.2.1", "severity": "high"}
    alert = client.post("/api/alerts", headers=headers, json=body).json()
    assert alert["pending"]
    factory = client.app.state.session_factory

    class Offline:
        def basic_publish(self, **kwargs):
            raise ConnectionError()

    with pytest.raises(ConnectionError):
        publish(factory, Offline())
    assert client.get("/api/dashboard", headers=headers).json()["customer_risks"][0]["pending"] == 1
    from unittest.mock import Mock
    channel = Mock()
    publish(factory, channel)
    publish(factory, channel)
    channel.basic_publish.assert_called_once()
    assert channel.basic_publish.call_args.kwargs["body"] == str(alert["id"]).encode()
    process(factory, alert["id"])
    process(factory, alert["id"])
    row = client.get("/api/alerts", headers=headers).json()[0]
    assert not row["pending"] and row["risk_score"] == 72
    assert row["enrichment"]["ips"] == ["192.0.2.1"]
    events = client.get("/api/audit", headers=headers).json()
    assert sum(e["action"] == "alert.scored" for e in events) == 1


def test_oidc_signature_and_mapping(client, monkeypatch, tmp_path):
    import time
    from types import SimpleNamespace

    import httpx
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    issuer = "https://identity.example.org/realms/test"
    monkeypatch.setenv("AUTH_MODE", "keycloak")
    monkeypatch.setenv("OIDC_ISSUER", issuer)
    monkeypatch.setenv("OIDC_REDIRECT", "https://app.example.org/")
    monkeypatch.setenv("OIDC_BINDINGS", '{"subject-1":"analyst"}')
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(jwt.PyJWKClient, "get_signing_key_from_jwt",
                        lambda self, token: SimpleNamespace(key=key.public_key()))
    now = int(time.time())
    nonce = "n" * 43
    claims = {"iss": issuer, "aud": "seccrm", "sub": "subject-1", "iat": now,
              "exp": now + 60, "nonce": nonce}
    payload = {"code": "code", "verifier": "x" * 43, "nonce": nonce}
    with TestClient(create_app(f"sqlite:///{tmp_path / 'sso.db'}")) as api:
        assert not api.get("/api/auth/config").json()["local"]
        assert api.post("/api/auth/login", json={"username": "analyst", "password": "a-test-password"}).status_code == 403
        for change, expected in [({}, 200), ({"iss": "wrong"}, 401), ({"aud": "other"}, 401),
                                 ({"nonce": "other"}, 401), ({"exp": now - 10}, 401),
                                 ({"sub": "unknown", "preferred_username": "analyst"}, 403)]:
            token = jwt.encode(claims | change, key, algorithm="RS256")
            monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(
                200, request=httpx.Request("POST", url), json={"id_token": token}))
            result = api.post("/api/auth/oidc", json=payload)
            assert result.status_code == expected
