"""Console d'administration locale, réservée au rôle admin de l'installation.

Lancer séparément avec :
    streamlit run admin_console.py --server.port 8502

Cette console ne pilote que l'instance locale. Elle n'envoie aucune donnée
client vers un service central et ne montre jamais les secrets.
"""
from __future__ import annotations

import os
import time

import pandas as pd
import streamlit as st

from admin_ops import build_admin_snapshot, diagnostic_json, safe_filename_token
from auth import (
    attempt_state,
    authenticate,
    is_locked,
    load_users,
    log_action,
    record_attempt,
    session_expired,
    validate_session,
)
from oidc_auth import resolve_oidc_identity
from security import purge_session
from db import fetch_audit, health_check, insert_audit, load_state, supabase_config
from persistence import normalize_state_payload

st.set_page_config(
    page_title="Daily Dash · Admin Ops",
    page_icon="🛡️",
    layout="wide",
)

st.title("🛡️ Daily Dash — Admin Ops")
st.caption("Supervision technique de cette installation uniquement. Aucun montant, relevé ou dossier métier n'est transmis dans les diagnostics.")

try:
    secrets = dict(st.secrets)
except Exception:
    secrets = {}

app_env = str(os.getenv("APP_ENV") or secrets.get("APP_ENV") or "").strip().lower()
AUTH_MODE = str(os.getenv("AUTH_MODE") or secrets.get("AUTH_MODE") or "password").strip().lower()
if AUTH_MODE == "oidc":
    OIDC_PROVIDER = str(os.getenv("OIDC_PROVIDER") or secrets.get("OIDC_PROVIDER") or "microsoft").strip()
    try:
        _claims = dict(st.user)
        _claims["is_logged_in"] = bool(getattr(st.user, "is_logged_in", False))
    except Exception:
        _claims = {"is_logged_in": False}
    _oidc_username, _oidc_role, _oidc_error = resolve_oidc_identity(_claims, secrets, os.environ)
    users = {}
    if _oidc_role:
        st.session_state["username"] = _oidc_username
        st.session_state["role"] = _oidc_role
        st.session_state.setdefault("login_at", time.time())
        st.session_state["last_activity"] = time.time()
    else:
        purge_session(st.session_state)
elif AUTH_MODE == "password":
    try:
        users = load_users(secrets, environment=app_env)
    except (RuntimeError, ValueError) as exc:
        st.error(f"Configuration d'authentification invalide : {exc}")
        st.stop()
else:
    st.error("AUTH_MODE invalide : accès refusé.")
    st.stop()

db_config = supabase_config(secrets)


def write_audit(action: str, detail: str = "") -> None:
    """Journalise l'action admin sans inclure de secret ni de donnée métier."""
    username = st.session_state.get("username", "")
    role = st.session_state.get("role", "")
    if not username:
        return
    entries = log_action(
        st.session_state.setdefault("audit", []),
        username,
        role,
        action,
        detail,
    )
    insert_audit(db_config, entries[-1])


if AUTH_MODE == "oidc" and _oidc_role == "admin" and not st.session_state.get("oidc_admin_login_audited"):
    write_audit("Connexion Admin Ops via OIDC")
    st.session_state["oidc_admin_login_audited"] = True


role = st.session_state.get("role")
username = st.session_state.get("username")
if AUTH_MODE == "oidc":
    if not _oidc_role or role != _oidc_role or username != _oidc_username:
        purge_session(st.session_state)
        role = None
    elif session_expired(
        st.session_state.get("last_activity", 0),
        time.time(),
        st.session_state.get("login_at"),
    ):
        purge_session(st.session_state)
        role = None
elif role and not validate_session(users, username, role):
    purge_session(st.session_state)
    role = None
elif role and session_expired(
    st.session_state.get("last_activity", 0),
    time.time(),
    st.session_state.get("login_at"),
):
    purge_session(st.session_state)
    role = None
elif role:
    st.session_state["last_activity"] = time.time()

if not role:
    if AUTH_MODE == "oidc":
        st.info("Authentification administrateur via le fournisseur d'identité.")
        if _claims.get("is_logged_in"):
            st.error(_oidc_error or "Compte non autorisé pour Admin Ops.")
            if st.button("Changer de compte"):
                st.logout()
        elif st.button("Connexion professionnelle"):
            st.login(OIDC_PROVIDER)
    else:
        with st.form("admin_login"):
            login = st.text_input("Identifiant")
            password = st.text_input("Mot de passe", type="password")
            submitted = st.form_submit_button("Connexion administrateur")
        if submitted:
            now = time.time()
            attempts = attempt_state(login, now)
            if is_locked(attempts, now):
                st.error("Connexion temporairement verrouillée.")
            else:
                authenticated_role = authenticate(users, login, password)
                record_attempt(login, bool(authenticated_role), now)
                if authenticated_role == "admin":
                    st.session_state["username"] = login.strip().lower()
                    st.session_state["role"] = authenticated_role
                    st.session_state["last_activity"] = now
                    st.session_state["login_at"] = now
                    write_audit("Connexion Admin Ops")
                    st.rerun()
                else:
                    st.error("Accès administrateur refusé.")
    st.stop()

if role != "admin":
    st.error("Cette console est réservée au rôle administrateur.")
    if st.button("Se déconnecter ou changer de compte"):
        purge_session(st.session_state)
        if AUTH_MODE == "oidc":
            st.logout()
        else:
            st.rerun()
    st.stop()

with st.sidebar:
    st.success(f"Connecté : {username}")
    st.caption(f"Environnement : {app_env or 'non configuré'}")
    if st.button("Se déconnecter"):
        write_audit("Déconnexion Admin Ops")
        purge_session(st.session_state)
        if AUTH_MODE == "oidc":
            st.logout()
        else:
            st.rerun()

instance_id = str(
    os.getenv("DAILY_DASH_INSTANCE_ID")
    or secrets.get("DAILY_DASH_INSTANCE_ID")
    or "non-configuré"
)
db_health = health_check(db_config)
try:
    saved_state = load_state(db_config, "donnees-metier")
except Exception:
    saved_state = None

try:
    audit_entries = fetch_audit(db_config, limit=500) if db_config else []
except Exception:
    audit_entries = []
if not audit_entries:
    audit_entries = st.session_state.get("audit", [])

# Les compteurs sont des métadonnées : aucune ligne métier n'est exportée.
datasets = {}
payload_schema = None
saved_payload = saved_state.get("data", {}) if isinstance(saved_state, dict) else {}
if isinstance(saved_payload, dict) and saved_payload:
    try:
        normalized_payload = normalize_state_payload(saved_payload)
        payload_schema = normalized_payload["schema_version"]
        datasets = {
            name: len(normalized_payload["datasets"][name])
            for name in normalized_payload["datasets"]
        }
    except ValueError:
        datasets = {}

snapshot = build_admin_snapshot(
    app_env=app_env,
    instance_id=instance_id,
    db_health=db_health,
    datasets=datasets,
    users=users,
    audit_entries=audit_entries,
    app_version=str(os.getenv("DAILY_DASH_VERSION") or "non-définie"),
)

if st.button("Actualiser les contrôles", type="primary"):
    st.rerun()

health = snapshot["health"]
database = health["database"]
status_labels = {
    "operational": "Opérationnel (connectivité vérifiée)",
    "degraded": "Dégradé",
    "limited": "Mode limité",
    "demo": "Démonstration",
}
st.subheader("Vue d'ensemble")
c1, c2, c3, c4 = st.columns(4)
c1.metric("État", status_labels.get(health["overall"], health["overall"]))
c2.metric("Base configurée", "Oui" if database["configured"] else "Non")
c3.metric("Base joignable", "Oui" if database["reachable"] else "Non")
c4.metric("Latence DB", f'{database["latency_ms"]} ms' if database["latency_ms"] is not None else "—")

if app_env != "production":
    st.warning("Cette instance n'est pas déclarée en environnement production.")
if app_env == "production" and not database["reachable"]:
    st.error("Base de données indisponible : ne pas considérer cette instance comme prête pour un pilote.")
if instance_id == "non-configuré":
    st.warning("DAILY_DASH_INSTANCE_ID doit être défini pour identifier cette installation.")
if database["reachable"]:
    st.success("Connexion PostgreSQL/Supabase vérifiée. Cela ne prouve pas que toutes les catégories métier sont persistées ou restaurables.")
elif database["configured"]:
    st.error(f"Échec du contrôle DB : {database.get('error_code') or 'erreur inconnue'}. Aucun secret ni URL n'est affiché.")
else:
    st.info("Aucune base configurée : l'historique et l'état métier ne sont pas garantis après redémarrage.")

st.subheader("Identité et configuration")
identity = pd.DataFrame(
    [
        {"Paramètre": "Instance", "Valeur": instance_id},
        {"Paramètre": "Environnement", "Valeur": app_env or "non configuré"},
        {"Paramètre": "Version", "Valeur": snapshot["application"]["version"]},
        {"Paramètre": "Python", "Valeur": snapshot["application"]["python"]},
        {"Paramètre": "Streamlit", "Valeur": snapshot["application"]["streamlit"] or "indisponible"},
        {"Paramètre": "Pandas", "Valeur": snapshot["application"]["pandas"] or "indisponible"},
        {"Paramètre": "Utilisateurs configurés", "Valeur": snapshot["access"]["configured_user_count"]},
    ]
)
st.dataframe(identity, hide_index=True, width="stretch")

st.subheader("Inventaire de persistance")
if saved_state:
    st.success(
        f"Un enregistrement app_state existe (mis à jour le {saved_state.get('updated_at', 'date inconnue')})."
    )
else:
    st.warning("Aucun état métier persistant n'a été retrouvé pour la clé actuelle.")
if saved_state and not datasets:
    st.error("Le payload métier est invalide ou incompatible : inventaire non certifié.")
st.caption(f"Contrat de persistance : {len(datasets)}/13 catégories reconnues · schéma {payload_schema if payload_schema is not None else 'inconnu'}. Cela ne remplace pas un test de restauration complet.")
if datasets:
    st.dataframe(
        pd.DataFrame(
            [{"Jeu de données": name, "Lignes persistées": count} for name, count in datasets.items()]
        ),
        hide_index=True,
        width="stretch",
    )
else:
    st.info("Aucun compteur de lignes persistées disponible.")

st.subheader("Comptes et rôles")
st.dataframe(
    pd.DataFrame(
        [{"Utilisateur": name, "Rôle": record.get("role", "inconnu")}
         for name, record in users.items()]
    ),
    hide_index=True,
    width="stretch",
)

st.subheader("Historique des actions")
st.caption("Journal partagé si la base est disponible ; sinon, journal limité à la session courante.")
if audit_entries:
    history = pd.DataFrame(audit_entries)
    st.dataframe(history.head(200), hide_index=True, width="stretch")
else:
    st.info("Aucun événement disponible.")

with st.expander("Diagnostic technique détaillé"):
    st.write(
        {
            "database_status": database["status"],
            "database_error_code": database.get("error_code"),
            "database_latency_ms": database.get("latency_ms"),
            "audit_events_visible": len(audit_entries),
            "saved_state_present": bool(saved_state),
            "configured_user_count": len(users),
        }
    )
    st.caption("Les traces brutes, mots de passe, clés API, données bancaires, factures et données RH sont volontairement exclus.")

st.subheader("Exporter un diagnostic de support")
st.caption("Le fichier contient uniquement des métadonnées techniques et des compteurs. Il n'inclut ni lignes métier, ni journaux bruts, ni secrets.")
st.download_button(
    "Télécharger le diagnostic JSON",
    data=diagnostic_json(snapshot),
    file_name=f"daily-dash-diagnostic-{safe_filename_token(instance_id)}.json",
    mime="application/json",
)
