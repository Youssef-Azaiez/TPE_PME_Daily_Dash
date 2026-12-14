"""Lot F 1.0 : matrice de rôles, démo explicite, gardes logiques."""
import pytest

from auth import (ALL_PERMISSIONS, DEMO_USERS, ROLES, authenticate, can,
                  demo_enabled, hash_password, load_users, require,
                  session_expired)
from security import purge_session, safe_error_message, validate_upload

ADMIN_ONLY = ("backup", "restore", "export", "settings", "users",
              "salaries", "admin")
USER_OK = ("dashboard", "prevision", "impayes", "directories",
           "import", "validations")


def test_matrice_permissions_complete():
    for perm in ALL_PERMISSIONS:
        assert can("admin", perm), perm
    for perm in USER_OK:
        assert can("user", perm), perm
    for perm in ADMIN_ONLY:
        assert not can("user", perm), perm
    assert ROLES["viewer"] == {"dashboard"}
    for perm in ALL_PERMISSIONS - {"dashboard"}:
        assert not can("viewer", perm), perm
    assert not can(None, "dashboard") and not can("inconnu", "dashboard")


def test_garde_logique_refuse_viewer_et_user():
    for perm in ADMIN_ONLY:
        require("admin", perm)
        with pytest.raises(PermissionError):
            require("user", perm)
        with pytest.raises(PermissionError):
            require("viewer", perm)
    require("user", "validations")
    require("user", "import")
    with pytest.raises(PermissionError):
        require("viewer", "validations")
    with pytest.raises(PermissionError):
        require(None, "dashboard")


def test_demo_jamais_par_defaut(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("ALLOW_DEMO_USERS", raising=False)
    assert not demo_enabled({}, "")
    assert not demo_enabled({}, "development")
    assert not demo_enabled({"ALLOW_DEMO_USERS": "true"}, "production")
    with pytest.raises(RuntimeError, match="APP_ENV=demo"):
        load_users({}, environment="")
    with pytest.raises(RuntimeError):
        load_users({}, environment="development")
    with pytest.raises(RuntimeError):
        load_users({}, environment="production")


def test_demo_explicite_et_comptes_configures(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("ALLOW_DEMO_USERS", raising=False)
    assert load_users({}, environment="demo") is DEMO_USERS
    assert load_users({"ALLOW_DEMO_USERS": "true"}, environment="") is DEMO_USERS
    assert authenticate(DEMO_USERS, "admin", "admin-demo") == "admin"
    secrets = {"users": {"djo": {"password_hash": hash_password("motdepasse-test"),
                                 "role": "user"}}}
    users = load_users(secrets, environment="production")
    assert authenticate(users, "djo", "motdepasse-test") == "user"
    assert authenticate(users, "admin", "admin-demo") is None


def test_session_expiration_purge_upload_erreurs():
    assert session_expired(0, 1801) and not session_expired(0, 1799)
    state = {"attempts": {"failures": 1}, "role": "admin",
             "restored_datasets": {"salaries": [1]}, "backup_password": "x"}
    purge_session(state)
    assert state == {"attempts": {"failures": 1}}
    with pytest.raises(ValueError):
        validate_upload("sauvegarde.json", 100, b"pas du json", allowed=("json",))
    msg = safe_error_message("Restauration", RuntimeError("token=abc123"))
    assert "abc123" not in msg
