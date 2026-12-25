"""Sauvegarde et restauration locales complètes, sans base de données.

Format JSON versionné (v2, v1 toujours lisible) avec somme de contrôle
SHA-256 : toute altération est détectée avant restauration. La sauvegarde
préserve les 13 catégories de données, les règles de catégorisation, les
décisions de rapprochement et de détection, le solde d'ouverture et les
paramètres de prévision.

Chiffrement local optionnel par mot de passe (lot E) : dérivation
PBKDF2-HMAC-SHA256 (600 000 itérations, sel aléatoire de 16 octets) puis
Fernet (AES-128-CBC + HMAC-SHA256, chiffrement authentifié) via la
bibliothèque ``cryptography`` — dépendance minimale justifiée, aucun
chiffrement maison, aucune dépendance réseau. Le mot de passe n'est ni
stocké dans le fichier, ni journalisé ; sans lui, une sauvegarde chiffrée
est irrécupérable. Aucune donnée ne transite par un service externe.
"""
import base64
import hashlib
import json
import math
import os
from datetime import datetime, timezone

BACKUP_VERSION = 2
SUPPORTED_VERSIONS = (1, 2)
ENCRYPTED_FORMAT = "daily-dash-sauvegarde-chiffree"
_PBKDF2_ITERATIONS = 600_000
DATASETS = ("transactions", "factures", "salaries", "chantiers",
            "clients", "fournisseurs", "couts_chantiers",
            "achats", "cautions", "documents", "sous_traitants",
            "echeances", "validations")


def _checksum(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalize_settings(settings) -> dict:
    """Paramètres financiers sauvegardés, bornés et typés.

    Solde d'ouverture (export partiel) et paramètres de prévision
    (retard client, variation des encaissements). Toute valeur invalide
    retombe sur le défaut plutôt que de fausser les calculs.
    """
    settings = settings if isinstance(settings, dict) else {}
    forecast = settings.get("forecast") if isinstance(settings.get("forecast"), dict) else {}
    try:
        opening = float(settings.get("opening_balance") or 0.0)
    except (TypeError, ValueError):
        opening = 0.0
    if not math.isfinite(opening):
        opening = 0.0

    def _bounded(value, low, high):
        try:
            return max(low, min(high, int(value)))
        except (TypeError, ValueError):
            return 0

    return {
        "opening_balance": opening,
        "forecast": {
            "client_delay_days": _bounded(forecast.get("client_delay_days"), 0, 60),
            "revenue_change_pct": _bounded(forecast.get("revenue_change_pct"), -50, 50),
        },
    }


def _fernet(password: str, salt: bytes):
    try:
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    except ImportError as exc:
        raise ValueError(
            "Chiffrement indisponible : installez la dépendance "
            "« cryptography » (voir requirements.txt).") from exc
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt,
                     iterations=_PBKDF2_ITERATIONS)
    key = base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))
    return Fernet(key)


def _encrypt(raw: bytes, password: str) -> bytes:
    if not password or len(password) < 8:
        raise ValueError("Mot de passe de sauvegarde trop court (8 caractères minimum).")
    salt = os.urandom(16)
    token = _fernet(password, salt).encrypt(raw)
    envelope = {
        "format": ENCRYPTED_FORMAT,
        "version": 1,
        "kdf": "PBKDF2-HMAC-SHA256",
        "iterations": _PBKDF2_ITERATIONS,
        "salt": base64.b64encode(salt).decode("ascii"),
        "token": token.decode("ascii"),
    }
    return json.dumps(envelope, ensure_ascii=False, indent=1).encode("utf-8")


def _decrypt(envelope: dict, password: str | None) -> bytes:
    if not password:
        raise ValueError("Sauvegarde chiffrée : saisissez son mot de passe pour la restaurer.")
    try:
        salt = base64.b64decode(envelope["salt"], validate=True)
        token = str(envelope["token"]).encode("ascii")
    except Exception as exc:
        raise ValueError("Sauvegarde chiffrée illisible (enveloppe invalide).") from exc
    from cryptography.fernet import InvalidToken
    try:
        return _fernet(password, salt).decrypt(token)
    except InvalidToken as exc:
        raise ValueError(
            "Mot de passe incorrect ou sauvegarde altérée : restauration refusée, "
            "aucune donnée n'a été modifiée.") from exc


def is_encrypted_backup(raw: bytes) -> bool:
    """Vrai si le fichier est une enveloppe chiffrée (sans le déchiffrer)."""
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return False
    return isinstance(payload, dict) and payload.get("format") == ENCRYPTED_FORMAT


def build_backup(datasets: dict, rules: dict | None = None, created_by: str = "",
                 decisions: dict | None = None, settings: dict | None = None,
                 match_decisions: list | None = None,
                 password: str | None = None) -> bytes:
    """Construit le fichier de sauvegarde (octets JSON téléchargeables).

    Avec ``password``, le fichier est chiffré (voir en-tête du module) ;
    le mot de passe n'apparaît nulle part dans le fichier produit.
    """
    payload = {
        "version": BACKUP_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "created_by": created_by,
        "datasets": {name: datasets.get(name) or [] for name in DATASETS},
        "rules": rules or {},
        "decisions": decisions or {},
        "match_decisions": [dict(d) for d in (match_decisions or [])
                            if isinstance(d, dict)],
        "settings": normalize_settings(settings),
    }
    payload["checksum"] = _checksum({k: v for k, v in payload.items() if k != "checksum"})
    raw = json.dumps(payload, ensure_ascii=False, indent=1, default=str).encode("utf-8")
    return _encrypt(raw, password) if password else raw


def read_backup(raw: bytes, password: str | None = None) -> dict:
    """Valide et relit une sauvegarde ; ValueError si altérée ou incompatible.

    Accepte les versions 1 et 2 (compatibilité ascendante : les champs
    absents d'une v1 retombent sur leurs défauts) et les enveloppes
    chiffrées si le mot de passe est fourni.
    """
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Fichier de sauvegarde illisible (JSON attendu).") from exc
    if isinstance(payload, dict) and payload.get("format") == ENCRYPTED_FORMAT:
        return read_backup(_decrypt(payload, password))
    if not isinstance(payload, dict) or payload.get("version") not in SUPPORTED_VERSIONS:
        raise ValueError("Version de sauvegarde non prise en charge.")
    checksum = payload.pop("checksum", None)
    if not checksum or checksum != _checksum(payload):
        raise ValueError("Somme de contrôle invalide : sauvegarde altérée, restauration refusée.")
    datasets = payload.get("datasets") or {}
    if not isinstance(datasets, dict) or not all(
            isinstance(v, list) for v in datasets.values()):
        raise ValueError("Format de sauvegarde invalide (catégories de données).")
    for field, kind in (("rules", dict), ("decisions", dict),
                        ("match_decisions", list), ("settings", dict)):
        if payload.get(field) is not None and not isinstance(payload[field], kind):
            raise ValueError(f"Format de sauvegarde invalide ({field}).")
    payload["datasets"] = {name: datasets.get(name) or [] for name in DATASETS}
    payload["rules"] = payload.get("rules") or {}
    payload["decisions"] = payload.get("decisions") or {}
    payload["match_decisions"] = [dict(d) for d in (payload.get("match_decisions") or [])
                                  if isinstance(d, dict)]
    payload["settings"] = normalize_settings(payload.get("settings"))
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
                # inf/-inf -> None (JSON strict), nombres finis préservés.
                clean[str(key)] = value if not isinstance(value, float) or math.isfinite(value) else None
            else:
                # numpy/pandas scalaires éventuels
                try:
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
        # Identifiants stables (transaction/facture) : jamais convertis en
        # nombres ou en dates, ils doivent survivre tels quels.
        if lowered.endswith("_id") or "identifiant" in lowered:
            continue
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
