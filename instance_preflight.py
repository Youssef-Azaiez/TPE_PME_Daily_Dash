"""Fail-closed preflight for provisioning one dedicated production instance."""
from __future__ import annotations

import re
from collections.abc import Mapping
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
    expected_issuer = str(env.get("OIDC_EXPECTED_ISSUER") or secrets.get("OIDC_EXPECTED_ISSUER") or "").strip()
    allowed_tenants = str(env.get("OIDC_ALLOWED_TENANTS") or secrets.get("OIDC_ALLOWED_TENANTS") or "").strip()
    config = {**secrets, **env}
    auth_config = config.get("auth", {})
    provider_config = auth_config.get(oidc_provider, {}) if isinstance(auth_config, Mapping) else {}
    role_map = config.get("oidc_roles", {})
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
    if not expected_issuer.startswith("https://"):
        errors.append("OIDC_EXPECTED_ISSUER HTTPS doit être explicitement configuré.")
    else:
        checks.append("Issuer OIDC verrouillé.")
    if not allowed_tenants:
        errors.append("OIDC_ALLOWED_TENANTS doit contenir au moins un tenant autorisé.")
    else:
        checks.append("Liste de tenants autorisés déclarée.")
    if not isinstance(auth_config, Mapping) or not auth_config.get("redirect_uri") or not auth_config.get("cookie_secret"):
        errors.append("Configuration OIDC partagée auth.redirect_uri/auth.cookie_secret absente.")
    elif not str(auth_config.get("redirect_uri")).startswith("https://"):
        errors.append("auth.redirect_uri doit utiliser HTTPS en production.")
    elif len(str(auth_config.get("cookie_secret"))) < 32:
        errors.append("auth.cookie_secret doit contenir au moins 32 caractères.")
    elif not isinstance(provider_config, Mapping) or not all(provider_config.get(k) for k in ("client_id", "client_secret", "server_metadata_url")):
        errors.append("Configuration du client OIDC absente (client_id/client_secret/server_metadata_url).")
    elif not str(provider_config.get("server_metadata_url")).startswith("https://"):
        errors.append("server_metadata_url doit utiliser HTTPS.")
    else:
        checks.append("Client OIDC configuré (secrets masqués).")
    if not isinstance(role_map, Mapping) or not role_map:
        errors.append("Aucun mapping oidc_roles explicite n'est configuré.")
    elif any(not re.fullmatch(r"[a-f0-9]{64}", str(key)) or value not in {"admin", "user", "viewer"} for key, value in role_map.items()):
        errors.append("Le mapping oidc_roles contient une clé ou un rôle invalide.")
    else:
        checks.append("Mapping d'identités et rôles validé.")
    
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
