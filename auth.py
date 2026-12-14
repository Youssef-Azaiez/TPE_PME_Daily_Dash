"""Authentification et droits d'accès.

Les mots de passe sont hachés (PBKDF2-HMAC-SHA256, sel aléatoire).
En production, les comptes se définissent dans .streamlit/secrets.toml,
jamais dans le code. Les comptes de démonstration ci-dessous ne servent
qu'à tester l'application avec des données fictives.
"""
import hashlib
import hmac
import os
from datetime import datetime, timezone

# Matrice de la mission 1.0 : admin = gestion complète (import/export,
# paramétrage, utilisateurs, sauvegarde/restauration) ; user = modules
# autorisés et gestion opérationnelle, sans paramètres sensibles ;
# viewer = consultation uniquement, aucune modification.
ROLES = {
    "admin": {"dashboard", "prevision", "impayes", "salaries", "admin", "directories",
              "import", "backup", "restore", "validations", "export",
              "settings", "users"},
    "user": {"dashboard", "prevision", "impayes", "directories",
             "import", "validations"},
    "viewer": {"dashboard"},
}
ALL_PERMISSIONS = frozenset().union(*ROLES.values())


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Vérifie les nouveaux hashes à 600k itérations et les anciens hashes 200k."""
    try:
        parts = stored.split("$")
        if len(parts) == 4 and parts[0] == "pbkdf2_sha256":
            iterations, salt_hex, digest_hex = int(parts[1]), parts[2], parts[3]
        elif len(parts) == 3 and parts[0] == "pbkdf2":
            iterations, salt_hex, digest_hex = 200_000, parts[1], parts[2]
        else:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        if iterations < 100_000 or iterations > 1_000_000 or len(salt) < 16 or len(expected) != 32:
            return False
    except (ValueError, TypeError):
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return hmac.compare_digest(digest, expected)


# Comptes de DÉMONSTRATION uniquement (données fictives).
# En production : définir les comptes dans .streamlit/secrets.toml :
# [users.admin]
# password_hash = "pbkdf2$..."
# role = "admin"
DEMO_USERS = {
    "admin": {"password_hash": hash_password("admin-demo", bytes.fromhex("00" * 16)), "role": "admin"},
    "user": {"password_hash": hash_password("user-demo", bytes.fromhex("11" * 16)), "role": "user"},
    "viewer": {"password_hash": hash_password("viewer-demo", bytes.fromhex("22" * 16)), "role": "viewer"},
}


def demo_enabled(secrets: dict | None = None, environment: str | None = None) -> bool:
    """Démo explicite uniquement : APP_ENV=demo ou ALLOW_DEMO_USERS=true.

    Jamais par défaut, jamais en production. La démo publique doit donc
    déclarer APP_ENV=demo dans ses secrets pour continuer à fonctionner.
    """
    environment = (environment or os.getenv("APP_ENV", "")).strip().lower()
    if environment == "production":
        return False
    flag = str(os.getenv("ALLOW_DEMO_USERS")
               or (secrets or {}).get("ALLOW_DEMO_USERS") or "").strip().lower()
    return environment == "demo" or flag in ("1", "true", "yes", "oui")


def load_users(secrets: dict | None = None, environment: str | None = None) -> dict:
    """Charge les comptes configurés.

    Sans [users] dans les secrets, les comptes de démonstration ne sont
    actifs que si la démo est explicitement activée (APP_ENV=demo ou
    ALLOW_DEMO_USERS=true) ; sinon démarrage refusé, fail-closed, avec
    la marche à suivre. En production, [users] est toujours exigé.
    """
    environment = (environment or os.getenv("APP_ENV", "")).strip().lower()
    if secrets and "users" in secrets:
        users = {}
        for name, cfg in secrets["users"].items():
            role = cfg.get("role", "viewer")
            password_hash = cfg.get("password_hash", "")
            if role not in ROLES or not isinstance(password_hash, str) or not password_hash.startswith(("pbkdf2$", "pbkdf2_sha256$")):
                raise ValueError(f"Configuration utilisateur invalide pour {name!r}")
            users[name.strip().lower()] = {"password_hash": password_hash, "role": role}
        if not users:
            raise RuntimeError("Aucun utilisateur configuré.")
        return users
    if demo_enabled(secrets, environment):
        return DEMO_USERS
    raise RuntimeError(
        "Aucun compte configuré et démonstration non activée. Définissez "
        "[users] dans .streamlit/secrets.toml, ou activez explicitement la "
        "démonstration (données fictives uniquement) avec APP_ENV=demo ou "
        "ALLOW_DEMO_USERS=true.")


def authenticate(users: dict, username: str, password: str) -> str | None:
    """Retourne le rôle si les identifiants sont valides, sinon None."""
    record = users.get(username.strip().lower())
    if not record:
        # Coût PBKDF2 comparable pour limiter les différences temporelles évidentes.
        verify_password(password, DEMO_USERS["viewer"]["password_hash"])
        return None
    if verify_password(password, record["password_hash"]):
        return record["role"]
    return None


def can(role: str | None, permission: str) -> bool:
    return permission in ROLES.get(role or "", set())


def require(role: str | None, permission: str) -> None:
    """Garde côté logique métier : lève PermissionError si le rôle n'a pas
    la permission. À appeler avant toute opération sensible (import,
    export, sauvegarde, restauration, validations, décisions, paramétrage),
    jamais se contenter de masquer un bouton dans l'interface."""
    if not can(role, permission):
        raise PermissionError(
            f"Opération refusée : le rôle {role or 'non connecté'!r} "
            f"n'a pas la permission {permission!r}.")


# --- Protection contre les tentatives répétées et expiration de session ---

MAX_ATTEMPTS = 5
LOCKOUT_SECONDS = 300
SESSION_TIMEOUT_SECONDS = 1800


def register_attempt(state: dict, success: bool, now: float) -> dict:
    """Met à jour le compteur d'échecs. `state` : {failures, locked_until}."""
    if success:
        return {"failures": 0, "locked_until": 0}
    failures = state.get("failures", 0) + 1
    locked_until = now + LOCKOUT_SECONDS if failures >= MAX_ATTEMPTS else state.get("locked_until", 0)
    return {"failures": failures, "locked_until": locked_until}


def is_locked(state: dict, now: float) -> bool:
    return now < state.get("locked_until", 0)


def session_expired(last_activity: float, now: float) -> bool:
    return now - last_activity > SESSION_TIMEOUT_SECONDS


# --- Journal d'audit : historique des actions par utilisateur ---


def log_action(audit: list, username: str, role: str, action: str, detail: str = "",
               now: datetime | None = None) -> list:
    """Ajoute une entrée horodatée au journal. Retourne le journal mis à jour."""
    moment = now or datetime.now(timezone.utc).astimezone()
    audit.append({
        "date": moment.strftime("%d/%m/%Y"),
        "heure_exacte": moment.strftime("%H:%M:%S"),
        "utilisateur": username,
        "role": role,
        "action": action,
        "detail": detail,
    })
    return audit


def audit_for_user(audit: list, username: str | None = None) -> list:
    """Historique complet, ou filtré sur un utilisateur, du plus récent au plus ancien."""
    entries = [e for e in audit if username in (None, "", "Tous") or e["utilisateur"] == username]
    return list(reversed(entries))
