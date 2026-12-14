"""Sauvegarde et restauration locales complètes, sans base de données.

Format JSON versionné avec somme de contrôle SHA-256 : toute altération
est détectée avant restauration. Aucune donnée ne transite par un service
externe ; le fichier est téléchargé puis réimporté par l'utilisateur.
"""
import hashlib
import json
from datetime import datetime, timezone

BACKUP_VERSION = 1
DATASETS = ("transactions", "factures", "salaries", "chantiers",
            "clients", "fournisseurs", "couts_chantiers")


def _checksum(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_backup(datasets: dict, rules: dict | None = None, created_by: str = "") -> bytes:
    """Construit le fichier de sauvegarde (octets JSON téléchargeables)."""
    payload = {
        "version": BACKUP_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "created_by": created_by,
        "datasets": {name: datasets.get(name) or [] for name in DATASETS},
        "rules": rules or {},
    }
    payload["checksum"] = _checksum({k: v for k, v in payload.items() if k != "checksum"})
    return json.dumps(payload, ensure_ascii=False, indent=1, default=str).encode("utf-8")


def read_backup(raw: bytes) -> dict:
    """Valide et relit une sauvegarde ; ValueError si altérée ou incompatible."""
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Fichier de sauvegarde illisible (JSON attendu).") from exc
    if not isinstance(payload, dict) or payload.get("version") != BACKUP_VERSION:
        raise ValueError("Version de sauvegarde non prise en charge.")
    checksum = payload.pop("checksum", None)
    if not checksum or checksum != _checksum(payload):
        raise ValueError("Somme de contrôle invalide : sauvegarde altérée, restauration refusée.")
    datasets = payload.get("datasets") or {}
    payload["datasets"] = {name: datasets.get(name) or [] for name in DATASETS}
    return payload
