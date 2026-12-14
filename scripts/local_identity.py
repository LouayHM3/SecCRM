"""Create one local Keycloak identity for a fresh Compose demo."""
import json
import secrets
from pathlib import Path

import httpx
from dotenv import dotenv_values, set_key

env = Path(__file__).resolve().parents[1] / ".env"
settings = dotenv_values(env)
if json.loads(settings["OIDC_BINDINGS"]) or "KC_DEMO_PASSWORD" in settings:
    raise SystemExit("Existing demo or mappings detected. Configure additional identities manually.")

with httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=20) as client:
    token = client.post("/realms/master/protocol/openid-connect/token", data={
        "client_id": "admin-cli", "grant_type": "password",
        "username": "admin", "password": settings["KC_PASSWORD"],
    }).raise_for_status().json()["access_token"]
    password = secrets.token_hex(24)
    response = client.post("/admin/realms/seccrm/users",
                           headers={"Authorization": "Bearer " + token}, json={
        "username": "demo", "enabled": True, "firstName": "SecCRM",
        "lastName": "Demo", "email": "demo@example.invalid", "emailVerified": True,
        "credentials": [{"type": "password", "temporary": False, "value": password}],
    }).raise_for_status()
    subject = response.headers["location"].rstrip("/").split("/")[-1]
    set_key(str(env), "KC_DEMO_PASSWORD", password, quote_mode="never")
    set_key(str(env), "OIDC_BINDINGS", json.dumps({subject: settings["ADMIN_USERNAME"]}))
    print("Local demo identity created. Recreate the API to load the mapping.")
