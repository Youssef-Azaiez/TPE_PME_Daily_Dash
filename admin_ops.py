"""Fonctions sans effet de bord pour la supervision d'une installation Daily Dash.

Les diagnostics sont volontairement limités aux métadonnées techniques :
aucune ligne bancaire, facture, donnée RH, valeur de secret ou contenu de
document ne doit entrer dans un bundle de support.
"""
from __future__ import annotations

import json
import platform
import re
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version


def _package_version(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def safe_filename_token(value: str) -> str:
    """Convertit un identifiant d'instance en composant de nom de fichier sûr."""
    token = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "")).strip(".-_")
    return token[:64] or "instance"


def build_admin_snapshot(
    *,
    app_env: str,
    instance_id: str,
    db_health: dict,
    datasets: dict[str, int],
    users: dict,
    audit_entries: list[dict],
    app_version: str = "non-définie",
) -> dict:
    """Construit une vue de supervision sans copier de données métier."""
    counts = {
        str(name): max(0, int(count))
        for name, count in datasets.items()
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0
    }
    roles = {}
    for record in users.values():
        role = record.get("role", "inconnu") if isinstance(record, dict) else "inconnu"
        roles[role] = roles.get(role, 0) + 1

    latest_event = None
    if audit_entries:
        latest_event = audit_entries[0].get("date_audit") or audit_entries[0].get("date")

    database_status = db_health.get("status", "unknown")
    if app_env == "production" and database_status != "ok":
        overall_status = "degraded"
    elif app_env == "demo":
        overall_status = "demo"
    elif database_status == "ok":
        overall_status = "operational"
    else:
        overall_status = "limited"

    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "application": {
            "name": "Daily Dash",
            "version": str(app_version),
            "environment": str(app_env or "non-configuré"),
            "instance_id": str(instance_id or "non-configuré"),
            "python": platform.python_version(),
            "streamlit": _package_version("streamlit"),
            "pandas": _package_version("pandas"),
        },
        "health": {
            "overall": overall_status,
            "database": {
                "status": database_status,
                "configured": bool(db_health.get("configured")),
                "reachable": bool(db_health.get("reachable")),
                "latency_ms": db_health.get("latency_ms"),
                "error_code": db_health.get("error_code"),
            },
        },
        "inventory": {
            "row_counts_by_dataset": counts,
            "total_rows": sum(counts.values()),
        },
        "access": {
            "configured_user_count": len(users),
            "role_counts": roles,
        },
        "audit": {
            "visible_event_count": len(audit_entries),
            "latest_event_date": latest_event,
        },
        "privacy": {
            "business_records_included": False,
            "secrets_included": False,
            "raw_logs_included": False,
        },
    }


def diagnostic_json(snapshot: dict) -> str:
    """Sérialise uniquement le snapshot déjà minimisé."""
    return json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False)
