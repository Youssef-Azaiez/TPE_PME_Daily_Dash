"""Fail-closed OIDC claim validation and local RBAC mapping for Streamlit."""
from __future__ import annotations

import hashlib
import time
from collections.abc import Mapping


def _setting(env: Mapping, secrets: Mapping, name: str, default: str = "") -> str:
    return str(env.get(name) or secrets.get(name) or default).strip()


def identity_digest(issuer: str, subject: str) -> str:
    """Stable opaque key; never use email as the authorization principal."""
    material = f"{issuer}\0{subject}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def resolve_oidc_identity(
    claims: Mapping,
    secrets: Mapping | None = None,
    env: Mapping | None = None,
    now: float | None = None,
    leeway_seconds: int = 60,
) -> tuple[str | None, str | None, str | None]:
    """Return (opaque_username, role, error); authorization is explicit and fail-closed."""
    secrets = secrets or {}
    env = env or {}
    if not isinstance(claims, Mapping):
        return None, None, "Claims OIDC indisponibles."
    if claims.get("is_logged_in") is not True:
        return None, None, "Authentification OIDC requise."

    issuer = str(claims.get("iss") or "").strip()
    subject = str(claims.get("sub") or "").strip()
    if not issuer or not subject:
        return None, None, "Claims issuer/subject absents."

    expected_issuer = _setting(env, secrets, "OIDC_EXPECTED_ISSUER")
    if expected_issuer and issuer != expected_issuer:
        return None, None, "Issuer OIDC non autorisé."

    current = time.time() if now is None else float(now)
    try:
        expires_at = float(claims["exp"])
        issued_at = float(claims["iat"])
    except (KeyError, TypeError, ValueError):
        return None, None, "Horodatages OIDC absents ou invalides."
    if expires_at <= current - leeway_seconds:
        return None, None, "Jeton OIDC expiré."
    if issued_at > current + leeway_seconds or issued_at > expires_at:
        return None, None, "Horodatages OIDC incohérents."
    try:
        not_before = float(claims.get("nbf", issued_at))
    except (TypeError, ValueError):
        return None, None, "Claim nbf invalide."
    if not_before > current + leeway_seconds:
        return None, None, "Jeton OIDC pas encore valide."

    provider = _setting(env, secrets, "OIDC_PROVIDER", "microsoft")
    auth_config = secrets.get("auth", {})
    provider_config = auth_config.get(provider, {}) if isinstance(auth_config, Mapping) else {}
    expected_client = provider_config.get("client_id") if isinstance(provider_config, Mapping) else None
    audience = claims.get("aud")
    if expected_client:
        audiences = audience if isinstance(audience, (list, tuple)) else [audience]
        if expected_client not in audiences:
            return None, None, "Audience OIDC incorrecte."

    verified = claims.get("email_verified")
    if verified is not None and verified is not True:
        return None, None, "Adresse email non vérifiée par le fournisseur."

    allowed_tenants = {
        item.strip() for item in _setting(env, secrets, "OIDC_ALLOWED_TENANTS").split(",")
        if item.strip()
    }
    tenant = str(claims.get("tid") or "").strip()
    if allowed_tenants and tenant not in allowed_tenants:
        return None, None, "Tenant OIDC non autorisé."
    if allowed_tenants and not tenant:
        return None, None, "Tenant OIDC absent."

    digest = identity_digest(issuer, subject)
    role_map = secrets.get("oidc_roles", {})
    role = role_map.get(digest) if isinstance(role_map, Mapping) else None
    if role not in {"admin", "user", "viewer"}:
        return None, None, "Identité OIDC non autorisée ou rôle non configuré."

    return f"oidc:{digest[:20]}", str(role), None
