from admin_ops import build_admin_snapshot, diagnostic_json, safe_filename_token


def test_snapshot_contains_only_metadata_and_counts():
    snapshot = build_admin_snapshot(
        app_env="production",
        instance_id="client-test-01",
        db_health={
            "status": "ok",
            "configured": True,
            "reachable": True,
            "latency_ms": 12,
            "error_code": None,
        },
        datasets={"transactions": 12, "factures": 3},
        users={
            "admin": {"role": "admin", "password_hash": "NEVER-EXPORT"},
            "viewer": {"role": "viewer", "password_hash": "NEVER-EXPORT"},
        },
        audit_entries=[{"date_audit": "2026-12-25", "detail": "secret bancaire"}],
        app_version="pilot-0.1",
    )

    assert snapshot["health"]["overall"] == "operational"
    assert snapshot["inventory"]["total_rows"] == 15
    assert snapshot["access"]["role_counts"] == {"admin": 1, "viewer": 1}
    serialized = diagnostic_json(snapshot)
    assert "NEVER-EXPORT" not in serialized
    assert "secret bancaire" not in serialized
    assert "business_records_included" in serialized


def test_production_database_failure_is_degraded():
    snapshot = build_admin_snapshot(
        app_env="production",
        instance_id="client-test-02",
        db_health={
            "status": "unreachable",
            "configured": True,
            "reachable": False,
            "latency_ms": None,
            "error_code": "HTTPError:503",
        },
        datasets={},
        users={},
        audit_entries=[],
    )
    assert snapshot["health"]["overall"] == "degraded"


def test_demo_environment_is_never_reported_as_production_ready():
    snapshot = build_admin_snapshot(
        app_env="demo",
        instance_id="demo",
        db_health={
            "status": "ok",
            "configured": True,
            "reachable": True,
            "latency_ms": 1,
            "error_code": None,
        },
        datasets={},
        users={},
        audit_entries=[],
    )
    assert snapshot["health"]["overall"] == "demo"


def test_invalid_dataset_counts_are_ignored():
    snapshot = build_admin_snapshot(
        app_env="production",
        instance_id="client-test-03",
        db_health={"status": "ok", "configured": True, "reachable": True},
        datasets={"valid": 4, "negative": -2, "bool": True, "text": "100"},
        users={},
        audit_entries=[],
    )
    assert snapshot["inventory"]["row_counts_by_dataset"] == {"valid": 4}


def test_instance_identifier_is_safe_for_download_filename():
    assert safe_filename_token("../../Client A/secret") == "Client-A-secret"
    assert safe_filename_token("***") == "instance"
