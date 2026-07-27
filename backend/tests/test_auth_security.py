from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.api.routes.auth import get_current_user, password_hasher, token_digest
from app.core.config import Settings
from app.main import app
from app.models import AuthSession, BusinessPoint, User

PASSWORD = "strong-password"


def credentials(login: str = "alice", password: str = PASSWORD) -> dict[str, str]:
    return {"login": login, "password": password}


def register(client, login: str = "alice"):
    return client.post("/api/v1/auth/register", json=credentials(login))


def test_register_normalizes_login_and_auto_logs_in(unauthenticated_client):
    response = register(unauthenticated_client, "Alice.USER")
    assert response.status_code == 201
    assert response.json()["login"] == "alice.user"
    assert unauthenticated_client.get("/api/v1/auth/me").json()["login"] == "alice.user"


def test_duplicate_login_is_structured_and_case_insensitive(unauthenticated_client):
    assert register(unauthenticated_client, "Alice").status_code == 201
    response = register(unauthenticated_client, "ALICE")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "login_already_exists"


@pytest.mark.parametrize("login", ["ab", "-alice", "a b", "alice!", "аlisa"])
def test_registration_rejects_invalid_login(unauthenticated_client, login):
    assert register(unauthenticated_client, login).status_code == 422


@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_registration_rejects_invalid_password(unauthenticated_client, password):
    response = unauthenticated_client.post(
        "/api/v1/auth/register", json=credentials(password=password)
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [credentials("unknown"), credentials(password="wrong-password")],
)
def test_login_uses_unified_invalid_credentials(unauthenticated_client, payload):
    register(unauthenticated_client)
    unauthenticated_client.cookies.clear()
    response = unauthenticated_client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_login_is_case_insensitive(unauthenticated_client):
    register(unauthenticated_client, "Alice")
    unauthenticated_client.cookies.clear()
    response = unauthenticated_client.post(
        "/api/v1/auth/login", json=credentials("ALICE")
    )
    assert response.status_code == 200
    assert response.json()["login"] == "alice"


def test_password_and_session_are_only_stored_as_hashes(unauthenticated_client, db):
    register(unauthenticated_client)
    user = db.scalar(select(User).where(User.login == "alice"))
    session = db.scalar(select(AuthSession).where(AuthSession.user_id == user.id))
    raw_token = unauthenticated_client.cookies.get("dzmainor_session")
    assert user.password_hash != PASSWORD
    assert user.password_hash.startswith("$argon2")
    assert password_hasher.verify(user.password_hash, PASSWORD)
    assert session.token_hash == token_digest(raw_token)
    assert session.token_hash != raw_token


def test_session_cookie_has_security_attributes(unauthenticated_client):
    response = register(unauthenticated_client)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert "max-age=604800" in cookie
    assert "expires=" in cookie


def test_secure_cookie_is_configurable(unauthenticated_client, monkeypatch):
    settings = SimpleNamespace(
        session_cookie_name="secure_session",
        session_lifetime_days=7,
        session_cookie_secure=True,
    )
    monkeypatch.setattr("app.api.routes.auth.get_settings", lambda: settings)
    response = register(unauthenticated_client)
    assert "secure" in response.headers["set-cookie"].lower()


def test_logout_revokes_session_and_is_idempotent(client, db):
    assert db.scalar(select(func.count(AuthSession.id))) == 1
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert db.scalar(select(func.count(AuthSession.id))) == 0
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post("/api/v1/auth/logout").status_code == 204


def test_expired_session_is_rejected_and_cleaned_up(client, db):
    session = db.scalar(select(AuthSession))
    session.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401
    assert db.scalar(select(func.count(AuthSession.id))) == 0


def test_inactive_user_cannot_use_session_or_login(client, db):
    user = db.scalar(select(User).where(User.login == "test-user"))
    user.is_active = False
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login", json=credentials("test-user")
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_login_rotates_current_session(client, db):
    old_token = client.cookies.get("dzmainor_session")
    response = client.post(
        "/api/v1/auth/login", json=credentials("test-user")
    )
    new_token = client.cookies.get("dzmainor_session")
    assert response.status_code == 200
    assert new_token != old_token
    assert db.scalar(
        select(AuthSession).where(AuthSession.token_hash == token_digest(old_token))
    ) is None


def test_me_and_business_api_require_authentication(unauthenticated_client):
    assert unauthenticated_client.get("/api/v1/auth/me").status_code == 401
    assert unauthenticated_client.get("/api/v1/points").status_code == 401
    assert unauthenticated_client.post(
        "/api/v1/points", json={"name": "Point"}
    ).status_code == 401


def test_every_business_route_has_central_auth_dependency():
    business_routes = [
        route
        for route in app.routes
        if route.path.startswith("/api/v1/")
        and not route.path.startswith("/api/v1/auth/")
    ]
    assert business_routes
    for route in business_routes:
        assert any(
            dependency.call is get_current_user
            for dependency in route.dependant.dependencies
        ), route.path


def test_second_user_does_not_list_first_users_points(client, db):
    first_point = client.post("/api/v1/points", json={"name": "Private"}).json()
    first_owner_id = db.get(BusinessPoint, first_point["id"]).owner_id
    client.cookies.clear()
    assert register(client, "second-user").status_code == 201
    assert client.get("/api/v1/points").json() == []
    assert db.get(BusinessPoint, first_point["id"]).owner_id == first_owner_id


def test_malicious_origin_is_denied(client):
    response = client.post(
        "/api/v1/points",
        json={"name": "Point"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "invalid_origin"


def test_allowed_and_absent_origins_are_accepted(client):
    assert client.post("/api/v1/points", json={"name": "No origin"}).status_code == 201
    response = client.post(
        "/api/v1/points",
        json={"name": "Allowed origin"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 201


def test_credentialed_cors_uses_only_configured_origin(client):
    allowed = client.options(
        "/api/v1/points",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert allowed.headers["access-control-allow-credentials"] == "true"

    denied = client.options(
        "/api/v1/points",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize(
    "origins",
    ["*", "", "http://localhost:5173/", "https://user:pass@example.com"],
)
def test_settings_reject_non_exact_cors_origins(origins):
    with pytest.raises(ValidationError):
        Settings(backend_cors_origins=origins, _env_file=None)


def test_production_requires_secure_session_cookie():
    with pytest.raises(ValidationError):
        Settings(app_env="production", session_cookie_secure=False, _env_file=None)


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("get", "/points/{id}", {}),
        ("patch", "/points/{id}", {"json": {"name": "Stolen"}}),
        (
            "post",
            "/points/{id}/attendance/upload",
            {"files": {"file": ("data.csv", b"timestamp,visitors\n2026-01-01,1\n")}},
        ),
        ("get", "/points/{id}/attendance", {}),
        (
            "put",
            "/points/{id}/attendance/days/2026-01-01",
            {
                "json": {
                    "hours": [
                        {"hour": hour, "visitors": 1} for hour in range(9, 22)
                    ]
                }
            },
        ),
        ("get", "/points/{id}/attendance/days", {}),
        ("delete", "/points/{id}/attendance/days/2026-01-01", {}),
        ("delete", "/points/{id}/attendance", {"params": {"confirm": True}}),
        ("post", "/points/{id}/attendance/demo", {}),
        (
            "post",
            "/points/{id}/forecasts",
            {"json": {"start_date": "2026-01-01", "horizon_days": 1}},
        ),
        ("get", "/points/{id}/forecasts", {}),
        (
            "post",
            "/points/{id}/evaluation",
            {"json": {"model_type": "baseline"}},
        ),
        ("get", "/points/{id}/analytics/summary", {}),
        ("get", "/points/{id}/analytics/heatmap", {}),
        ("get", "/points/{id}/analytics/insights", {}),
        ("get", "/points/{id}/dashboard", {}),
        (
            "get",
            "/points/{id}/staffing/recommendations",
            {"params": {"date_from": "2026-01-01", "date_to": "2026-01-01"}},
        ),
        (
            "get",
            "/points/{id}/staffing/day-plan",
            {"params": {"date": "2026-01-01"}},
        ),
    ],
)
def test_foreign_point_is_hidden_for_every_endpoint_family(
    client, method, path, kwargs
):
    point_id = client.post("/api/v1/points", json={"name": "Private"}).json()["id"]
    client.cookies.clear()
    assert register(client, "second-user").status_code == 201
    response = getattr(client, method)(
        "/api/v1" + path.format(id=point_id), **kwargs
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "point_not_found"
