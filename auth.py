"""Authentification et droits d'accès.

Les mots de passe sont hachés (PBKDF2-HMAC-SHA256, sel aléatoire).
En production, les comptes se définissent dans .streamlit/secrets.toml,
jamais dans le code. Les comptes de démonstration ci-dessous ne servent
qu'à tester l'application avec des données fictives.
"""
import hashlib
import hmac
import os
import threading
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


def _valid_password_hash(stored) -> bool:
    """Format de hash strict : un hash illisible est une erreur de
    configuration, pas un compte silencieusement inutilisable."""
    if not isinstance(stored, str):
        return False
    parts = stored.split("$")
    try:
        if len(parts) == 4 and parts[0] == "pbkdf2_sha256":
            iterations, salt, digest = int(parts[1]), parts[2], parts[3]
        elif len(parts) == 3 and parts[0] == "pbkdf2":
            iterations, salt, digest = 200_000, parts[1], parts[2]
        else:
            return False
        return (100_000 <= iterations <= 1_000_000
                and len(bytes.fromhex(salt)) >= 16
                and len(bytes.fromhex(digest)) == 32)
    except ValueError:
        return False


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
            key = str(name).strip().lower()
            if (not key or key in users or role not in ROLES
                    or not _valid_password_hash(password_hash)):
                raise ValueError(f"Configuration utilisateur invalide pour {name!r}")
            users[key] = {"password_hash": password_hash, "role": role}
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
    if not isinstance(username, str) or not isinstance(password, str):
        return None
    record = users.get(username.strip().lower())
    # Compte désactivé par un admin : connexion refusée, même mot de passe juste.
    if record and record.get("disabled"):
        verify_password(password, DEMO_USERS["viewer"]["password_hash"])
        return None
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
SESSION_ABSOLUTE_SECONDS = 8 * 3600


def register_attempt(state: dict, success: bool, now: float) -> dict:
    """Met à jour le compteur d'échecs. `state` : {failures, locked_until}."""
    if success:
        return {"failures": 0, "locked_until": 0}
    failures = state.get("failures", 0) + 1
    locked_until = now + LOCKOUT_SECONDS if failures >= MAX_ATTEMPTS else state.get("locked_until", 0)
    return {"failures": failures, "locked_until": locked_until}


def is_locked(state: dict, now: float) -> bool:
    return now < state.get("locked_until", 0)


# Registre de verrouillage par compte, partagé par toutes les sessions
# du processus : ouvrir une nouvelle session ne réinitialise plus le
# compteur. Limite assumée : mémoire du processus, pas de persistance
# multi-instance (rate limiting centralisé = phase hébergement).
_ATTEMPT_REGISTRY: dict = {}
_ATTEMPT_LOCK = threading.Lock()
_ATTEMPT_REGISTRY_MAX = 1000


def attempt_state(username: str, now: float) -> dict:
    key = str(username or "").strip().lower()
    with _ATTEMPT_LOCK:
        state = dict(_ATTEMPT_REGISTRY.get(key, {"failures": 0, "locked_until": 0}))
    return state


def record_attempt(username: str, success: bool, now: float) -> dict:
    key = str(username or "").strip().lower()
    with _ATTEMPT_LOCK:
        # Nettoyage : entrées déverrouillées et anciennes, borne mémoire.
        stale = [k for k, v in _ATTEMPT_REGISTRY.items()
                 if k != key and now >= v.get("locked_until", 0)
                 and v.get("failures", 0) < MAX_ATTEMPTS]
        for k in stale:
            _ATTEMPT_REGISTRY.pop(k, None)
        if len(_ATTEMPT_REGISTRY) >= _ATTEMPT_REGISTRY_MAX and key not in _ATTEMPT_REGISTRY:
            _ATTEMPT_REGISTRY.pop(next(iter(_ATTEMPT_REGISTRY)), None)
        state = register_attempt(
            _ATTEMPT_REGISTRY.get(key, {"failures": 0, "locked_until": 0}),
            success, now)
        if success:
            _ATTEMPT_REGISTRY.pop(key, None)
        else:
            _ATTEMPT_REGISTRY[key] = state
    return state


def session_expired(last_activity: float, now: float,
                    login_at: float | None = None) -> bool:
    """Expiration d'inactivité (30 min) et absolue (8 h) : une session
    active en continu ne vit pas indéfiniment."""
    if now - last_activity > SESSION_TIMEOUT_SECONDS:
        return True
    return login_at is not None and now - login_at > SESSION_ABSOLUTE_SECONDS


def validate_session(users: dict, username, role) -> bool:
    """La session doit toujours correspondre à un compte configuré avec
    le même rôle : un compte supprimé ou un rôle modifié en secrets
    invalide la session au prochain passage, sans attendre l'expiration."""
    if not isinstance(username, str) or not role:
        return False
    record = users.get(username.strip().lower())
    # Session invalide si le compte a été désactivé entre-temps.
    return bool(record) and not record.get("disabled") and record.get("role") == role


# --- Journal d'audit : historique des actions par utilisateur ---


def log_action(audit: list, username: str, role: str, action: str, detail: str = "",
               now: datetime | None = None) -> list:
    """Ajoute une entrée horodatée au journal. Retourne le journal mis à jour."""
    from security import redact_secrets

    moment = now or datetime.now(timezone.utc).astimezone()
    audit.append({
        "date": moment.strftime("%d/%m/%Y"),
        "heure_exacte": moment.strftime("%H:%M:%S"),
        "utilisateur": redact_secrets(str(username))[:80],
        "role": role,
        "action": action,
        "detail": redact_secrets(str(detail))[:300],
    })
    return audit


def audit_for_user(audit: list, username: str | None = None) -> list:
    """Historique complet, ou filtré sur un utilisateur, du plus récent au plus ancien."""
    entries = [e for e in audit if username in (None, "", "Tous") or e["utilisateur"] == username]
    return list(reversed(entries))
