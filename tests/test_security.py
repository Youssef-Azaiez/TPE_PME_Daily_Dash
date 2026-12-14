"""Lot G : permissions, purge de session, échappement, uploads, erreurs."""
import pytest

from auth import can
from security import (escape_html, purge_session, redact_secrets,
                      safe_error_message, validate_upload)


def test_permissions_par_role():
    for perm in ("import", "backup", "restore", "validations", "export",
                 "salaries", "admin"):
        assert can("admin", perm)
    for perm in ("import", "validations", "prevision", "impayes", "directories"):
        assert can("user", perm)
    # Matrice 1.0 : sauvegarde, restauration, export et paramètres = admin.
    for perm in ("backup", "restore", "export", "settings", "users",
                 "salaries", "admin"):
        assert not can("user", perm)
    for perm in ("import", "backup", "restore", "validations", "export",
                 "salaries", "admin", "prevision", "impayes"):
        assert not can("viewer", perm)
    assert can("viewer", "dashboard") and not can(None, "dashboard")


def test_purge_session_ne_laisse_que_anti_force_brute():
    state = {"attempts": {"failures": 2}, "role": "admin", "username": "x",
             "restored_datasets": {"salaries": [1]}, "audit": [1],
             "validations_locales": [1], "demo": True}
    removed = purge_session(state)
    assert state == {"attempts": {"failures": 2}}
    assert "restored_datasets" in removed and "role" in removed


def test_echappement_html():
    assert escape_html('<script>alert("x")</script>') == \
        "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;"
    assert escape_html(None) == ""


def test_upload_valide_et_refus():
    assert validate_upload("export.csv", 100, b"date;montant\n") == "csv"
    assert validate_upload("export.xlsx", 100, b"PK\x03\x04rest") == "xlsx"
    with pytest.raises(ValueError):
        validate_upload("export.csv", 11 * 1024 * 1024, b"a;b")
    with pytest.raises(ValueError):
        validate_upload("export.exe", 100, b"MZ")
    with pytest.raises(ValueError):  # xlsx renommé, contenu texte
        validate_upload("export.xlsx", 100, b"date;montant")
    with pytest.raises(ValueError):  # binaire déguisé en csv
        validate_upload("export.csv", 100, b"PK\x03\x04\x00\x00")
    with pytest.raises(ValueError):
        validate_upload("vide.csv", 0, b"")


def test_erreurs_sans_secret():
    exc = RuntimeError("SUPABASE_KEY=abc123 https://user:pass@host token=xyz")
    msg = safe_error_message("Import", exc)
    assert "abc123" not in msg and "pass" not in msg and "xyz" not in msg
    assert "abc123" not in redact_secrets(str(exc))
