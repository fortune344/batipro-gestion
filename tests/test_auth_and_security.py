import pytest
from rest_framework.test import APIClient
from gestion.models import RoleCode


@pytest.mark.django_db
def test_argon2id_hashing_lockout_and_jwt_refresh_rotation(users):
    chef = users[RoleCode.CHEF_ENTREPRISE]
    assert chef.password.startswith("argon2$argon2id$")

    api = APIClient()
    # 5 failed logins trigger lockout (HTTP 423)
    for _ in range(5):
        r = api.post("/api/v1/auth/login", {"username": chef.username, "password": "BadPassword!"}, format="json")
        assert r.status_code == 401
    r_locked = api.post("/api/v1/auth/login", {"username": chef.username, "password": chef._plain_password}, format="json")
    assert r_locked.status_code == 423
    assert r_locked.json()["code"] == "ACCOUNT_LOCKED"

    # Unlock and verify JWT login + HttpOnly refresh cookie + rotation/blacklist
    chef.failed_login_attempts = 0
    chef.locked_until = None
    chef.save(update_fields=["failed_login_attempts", "locked_until"])

    r_ok = api.post("/api/v1/auth/login", {"username": chef.username, "password": chef._plain_password}, format="json")
    assert r_ok.status_code == 200
    assert "access" in r_ok.json()
    assert "refresh_token" in r_ok.cookies
    assert r_ok.cookies["refresh_token"]["httponly"] is True

    old_cookie = r_ok.cookies["refresh_token"].value
    r_ref = api.post("/api/v1/auth/refresh", {}, format="json")
    assert r_ref.status_code == 200
    assert "access" in r_ref.json()

    # Reusing blacklisted old refresh token must fail (clear new cookie first)
    api.cookies.clear()
    r_reuse = api.post("/api/v1/auth/refresh", {"refresh": old_cookie}, format="json")
    assert r_reuse.status_code == 401
