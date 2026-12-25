"""Persistance optionnelle via Supabase (PostgreSQL gratuit).

Sans secrets SUPABASE_URL / SUPABASE_KEY, l'application reste en mode
session uniquement (démonstration). Avec les secrets, le journal d'audit
est écrit et relu dans la table `audit_log`, permanent et partagé entre
utilisateurs. Aucune dépendance supplémentaire : API REST PostgREST via
urllib. La clé service_role ne doit vivre que dans les secrets Streamlit,
jamais dans le code ni le dépôt.
"""
import json
import math
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone


def supabase_config(secrets: dict | None = None) -> tuple[str, str] | None:
    secrets = secrets or {}
    url = str(os.getenv("SUPABASE_URL") or secrets.get("SUPABASE_URL") or "").rstrip("/")
    key = str(os.getenv("SUPABASE_KEY") or secrets.get("SUPABASE_KEY") or "")
    return (url, key) if url.startswith("https://") and key else None


# Assainissement récursif avant envoi JSON strict (Postgres/jsonb).
def _sanitize(value):
    # Valeurs non finies et surrogates isolés rejetés par jsonb -> None/propre.
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return value.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")
    if isinstance(value, dict):
        return {_sanitize(str(k)): _sanitize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(v) for v in value]
    return value


def _request(config, method, path, payload=None, prefer="return=minimal"):
    url, key = config
    # JSON strict : allow_nan=False lève localement si un non-fini subsiste.
    data = (json.dumps(_sanitize(payload), allow_nan=False).encode()
            if payload is not None else None)
    req = urllib.request.Request(
        f"{url}/rest/v1/{path}", data=data, method=method,
        headers={"apikey": key, "Authorization": f"Bearer {key}",
                 "Content-Type": "application/json", "Prefer": prefer})
    with urllib.request.urlopen(req, timeout=5) as resp:  # nosec B310 - URL https validée dans supabase_config
        body = resp.read().decode()
        return json.loads(body) if body else None


def health_check(config) -> dict:
    """Vérifie la connectivité PostgREST sans exposer URL, clé ou corps d'erreur."""
    checked_at = datetime.now(timezone.utc).isoformat()
    if not config:
        return {
            "status": "not_configured",
            "configured": False,
            "reachable": False,
            "latency_ms": None,
            "error_code": None,
            "checked_at": checked_at,
        }
    started = time.perf_counter()
    try:
        _request(config, "GET", "audit_log?select=created_at&limit=1")
        return {
            "status": "ok",
            "configured": True,
            "reachable": True,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "error_code": None,
            "checked_at": checked_at,
        }
    except urllib.error.HTTPError as exc:
        error_code = f"HTTP_{exc.code}"
    except (urllib.error.URLError, TimeoutError):
        error_code = "NETWORK_ERROR"
    except Exception as exc:  # ne pas exposer le message qui peut contenir des détails internes
        error_code = type(exc).__name__[:60]
    return {
        "status": "unreachable",
        "configured": True,
        "reachable": False,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        "error_code": error_code,
        "checked_at": checked_at,
    }


def insert_audit(config, entry: dict) -> bool:
    """Écrit une entrée d'audit ; False si base absente ou injoignable."""
    if not config:
        return False
    try:
        _request(config, "POST", "audit_log", {
            "username": entry.get("utilisateur", ""),
            "role": entry.get("role", ""),
            "action": entry.get("action", ""),
            "detail": entry.get("detail", ""),
        })
        return True
    except Exception:
        return False


def fetch_audit(config, limit: int = 500) -> list[dict]:
    """Relit l'historique partagé, plus récent d'abord ; [] si indisponible."""
    if not config:
        return []
    try:
        rows = _request(config, "GET",
                        f"audit_log?select=created_at,username,role,action,detail"
                        f"&order=created_at.desc&limit={int(limit)}") or []
    except Exception:
        return []
    entries = []
    for row in rows:
        stamp = str(row.get("created_at", ""))
        entries.append({
            "date_audit": stamp[:10], "heure_exacte": stamp[11:19],
            "utilisateur": row.get("username", ""), "role": row.get("role", ""),
            "action": row.get("action", ""), "detail": row.get("detail", ""),
        })
    return entries


def save_state(config, key: str, data: dict, updated_by: str = "") -> bool:
    """Enregistre un jeu de données métier (JSON) ; False si base absente."""
    if not config:
        return False
    try:
        _request(config, "POST", "app_state?on_conflict=id",
                 {"id": key, "data": data, "updated_by": updated_by},
                 prefer="resolution=merge-duplicates,return=minimal")
        return True
    except urllib.error.HTTPError as exc:
        # Corps PostgREST remonté (code/message), jamais la clé.
        try:
            detail = exc.read().decode("utf-8", "replace")
        except Exception:
            detail = ""
        return f"HTTP {exc.code} {detail}"[:300]
    except Exception as exc:  # détail utile au diagnostic, sans secret
        return f"{type(exc).__name__}: {exc}"[:300]


def load_state(config, key: str) -> dict | None:
    """Relit un jeu de données métier enregistré ; None si absent/indisponible."""
    if not config:
        return None
    try:
        rows = _request(config, "GET",
                        f"app_state?id=eq.{key}&select=data,updated_at,updated_by") or []
        return rows[0] if rows else None
    except Exception:
        return None
