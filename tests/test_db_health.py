import urllib.error

import db


def test_health_check_reports_missing_configuration():
    result = db.health_check(None)
    assert result["status"] == "not_configured"
    assert result["configured"] is False
    assert result["reachable"] is False


def test_health_check_reports_success_without_leaking_credentials(monkeypatch):
    monkeypatch.setattr(db, "_request", lambda *args, **kwargs: [])
    result = db.health_check(("https://example.supabase.co", "secret-token"))
    assert result["status"] == "ok"
    assert result["reachable"] is True
    assert "secret-token" not in repr(result)
    assert "example.supabase.co" not in repr(result)


def test_health_check_reports_only_http_status(monkeypatch):
    def fail(*args, **kwargs):
        raise urllib.error.HTTPError(
            "https://example.supabase.co/rest/v1/audit_log",
            503,
            "unavailable",
            hdrs=None,
            fp=None,
        )

    monkeypatch.setattr(db, "_request", fail)
    result = db.health_check(("https://example.supabase.co", "secret-token"))
    assert result["status"] == "unreachable"
    assert result["error_code"] == "HTTP_503"
    assert "secret-token" not in repr(result)
    assert "example.supabase.co" not in repr(result)


def test_health_check_redacts_unexpected_exception(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("secret-token and customer payload")

    monkeypatch.setattr(db, "_request", fail)
    result = db.health_check(("https://example.supabase.co", "secret-token"))
    assert result["error_code"] == "RuntimeError"
    assert "secret-token" not in repr(result)
    assert "customer payload" not in repr(result)
