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
            "clients", "fournisseurs", "couts_chantiers",
            "achats", "cautions", "documents", "sous_traitants",
            "echeances", "validations")


def _checksum(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_backup(datasets: dict, rules: dict | None = None, created_by: str = "", decisions: dict | None = None) -> bytes:
    """Construit le fichier de sauvegarde (octets JSON téléchargeables)."""
    payload = {
        "version": BACKUP_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "created_by": created_by,
        "datasets": {name: datasets.get(name) or [] for name in DATASETS},
        "rules": rules or {},
        "decisions": decisions or {},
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


# --- Sérialisation typée des tableaux (dates, montants, valeurs nulles) ---

_DATE_HINTS = ("date", "echeance", "échéance", "debut", "début", "fin", "naissance", "embauche")
_NUMERIC_HINTS = ("amount", "montant", "salaire", "budget", "cout", "coût", "prix",
                  "total", "solde", "retenue", "avancement", "engage", "facture", "commande", "livre",
                  "paye", "payé", "reste", "marge", "caution", "encaisse", "encaissé", "marche",
                  "marché", "delai", "délai", "brut", "net", "jours", "heures")


def frame_to_records(frame) -> list:
    """Convertit un DataFrame en enregistrements JSON typés.

    Dates en ISO, nombres en nombres, valeurs manquantes en None :
    aucun passage par str() qui perdrait les types.
    """
    if frame is None:
        return []
    records = []
    for row in frame.to_dict("records"):
        clean = {}
        for key, value in row.items():
            if value is None or (isinstance(value, float) and value != value):
                clean[str(key)] = None
            elif hasattr(value, "isoformat") and not isinstance(value, (int, float, str)):
                clean[str(key)] = value.isoformat()
            elif isinstance(value, bool):
                clean[str(key)] = value
            elif isinstance(value, (int, float)):
                clean[str(key)] = value
            else:
                # numpy/pandas scalaires éventuels
                try:
                    import math
                    num = float(value)
                    clean[str(key)] = None if math.isnan(num) or math.isinf(num) else num
                except (TypeError, ValueError):
                    text = str(value)
                    clean[str(key)] = None if text in ("NaT", "nan", "None", "<NA>") else text
        records.append(clean)
    return records


def records_to_frame(records: list, dataset: str = ""):
    """Reconstruit un DataFrame typé depuis les enregistrements restaurés.

    Les colonnes de dates redeviennent datetime, les colonnes de montants
    redeviennent numériques, les None restent des valeurs manquantes.
    """
    import pandas as pd

    if not records:
        return None
    frame = pd.DataFrame(records)
    for column in frame.columns:
        lowered = str(column).lower()
        if any(hint in lowered for hint in _DATE_HINTS):
            parsed = pd.to_datetime(frame[column], errors="coerce")
            if parsed.notna().any():
                frame[column] = parsed
                continue
        if any(hint in lowered for hint in _NUMERIC_HINTS):
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def restore_datasets(payload: dict) -> dict:
    """Réinjecte une sauvegarde validée en DataFrames prêts pour les modules."""
    datasets = payload.get("datasets") or {}
    return {name: records_to_frame(datasets.get(name) or [], name) for name in DATASETS}
