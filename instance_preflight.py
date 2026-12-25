"""Fail-closed preflight for provisioning one dedicated production instance."""
from __future__ import annotations

import re
from dataclasses import dataclass

from db import supabase_config

_INSTANCE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,62}$")


@dataclass(frozen=True)
class PreflightResult:
    ok: bool
    instance_id: str | None
    checks: tuple[str, ...]
    errors: tuple[str, ...]


def validate_instance_config(env: dict, secrets: dict | None = None) -> PreflightResult:
    """Validate production prerequisites without returning secrets or database URLs."""
    secrets = secrets or {}
    errors = []
    instance_id = str(env.get("DAILY_DASH_INSTANCE_ID") or secrets.get("DAILY_DASH_INSTANCE_ID") or "").strip()
    app_env = str(env.get("APP_ENV") or secrets.get("APP_ENV") or "").strip().lower()
    app_version = str(env.get("DAILY_DASH_VERSION") or secrets.get("DAILY_DASH_VERSION") or "").strip()
    auth_mode = str(env.get("AUTH_MODE") or secrets.get("AUTH_MODE") or "").strip().lower()
    oidc_provider = str(env.get("OIDC_PROVIDER") or secrets.get("OIDC_PROVIDER") or "").strip()
    checks = []

    if not _INSTANCE_ID.fullmatch(instance_id):
        errors.append("DAILY_DASH_INSTANCE_ID absent ou invalide (3 à 63 caractères, minuscules, chiffres et tirets).")
    else:
        checks.append("Identifiant d'installation valide.")

    if app_env != "production":
        errors.append("APP_ENV doit être explicitement défini à production.")
    else:
        checks.append("Environnement production explicite.")

    if not app_version:
        errors.append("DAILY_DASH_VERSION doit être défini.")
    else:
        checks.append("Version applicative déclarée.")

    demo_flag = str(env.get("ALLOW_DEMO_USERS") or secrets.get("ALLOW_DEMO_USERS") or "").strip().lower()
    if demo_flag in {"1", "true", "yes", "oui"}:
        errors.append("ALLOW_DEMO_USERS ne doit pas être activé en production.")
    else:
        checks.append("Comptes de démonstration désactivés.")

    if auth_mode != "oidc":
        errors.append("AUTH_MODE doit être oidc en production.")
    else:
        checks.append("Authentification OIDC activée.")
    if not oidc_provider:
        errors.append("OIDC_PROVIDER doit identifier un fournisseur configuré.")
    else:
        checks.append("Fournisseur OIDC déclaré.")
    
    if not supabase_config({**secrets, **env}):
        errors.append("Connexion Supabase HTTPS et clé de service absentes ou invalides.")
    else:
        checks.append("Configuration PostgreSQL/Supabase présente (valeurs masquées).")

    return PreflightResult(
        ok=not errors,
        instance_id=instance_id if _INSTANCE_ID.fullmatch(instance_id) else None,
        checks=tuple(checks),
        errors=tuple(errors),
    )
