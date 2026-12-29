"""Back-end Admin : utilisateurs, paramètres, santé, licence.

Logique pure, sans Streamlit. Règles :
- seul un admin gère les utilisateurs et les paramètres sensibles
  (``require(role, "users")`` / ``require(role, "settings")``) ;
- niveaux d'accès : viewer (consultation), user (opérationnel),
  admin (complet) — matrice dans ``auth.ROLES`` ;
- mots de passe jamais en clair : hash PBKDF2 via ``auth.hash_password``,
  politique minimale, réinitialisation par l'admin ;
- dernier admin actif protégé : impossible de le désactiver/rétrograder ;
- persistance honnête : l'état vit en session et s'exporte/importe en
  JSON (hash uniquement). Sans base configurée, rien n'est promis comme
  permanent côté serveur — c'est dit dans l'interface.
"""
import json
import re

from auth import ROLES, hash_password, require

# --- Niveaux d'accès affichés en français simple ---
ROLE_LABELS = {
    "viewer": "Viewer — consultation seule",
    "user": "User — travail quotidien (imports, impayés, chantiers)",
    "admin": "Admin — tout, dont utilisateurs et paramètres",
}

# --- Paramètres par défaut de l'entreprise et des alertes ---
DEFAULT_SETTINGS = {
    "entreprise_nom": "",
    "entreprise_siret": "",
    "entreprise_adresse": "",
    "entreprise_email": "",
    "seuil_solde_bas_eur": 5000,
    "seuil_autonomie_mois": 2.0,
    "relance_delai_jours": 7,
    "modele_relance": ("Bonjour,\n\nSauf erreur de notre part, la facture {numero} "
                       "d'un montant de {montant} €, échue le {echeance}, reste impayée.\n"
                       "Merci de procéder au règlement ou de nous contacter.\n\nCordialement"),
    "mapping_memorise": {},
}

# --- Licence / abonnement : placeholder honnête, aucun paiement branché ---
LICENCE_PLACEHOLDER = {
    "statut": "Non activée — version de démonstration / installation locale",
    "offre": "À définir (ex. installation 299 €, puis abonnement mensuel)",
    "paiement": "Aucun paiement en ligne branché pour l'instant",
}


# --- Validation d'un nom d'utilisateur ---
def _clean_username(username) -> str:
    # Identifiant simple, sans espace, comparable sans casse.
    name = str(username or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,39}", name):
        raise ValueError("Identifiant invalide : 2 à 40 caractères, lettres/chiffres/./_/- uniquement.")
    return name


# --- Politique de mot de passe minimale, dite clairement ---
def check_password_policy(password) -> None:
    """Refuse les mots de passe trop courts ou évidents."""
    text = str(password or "")
    if len(text) < 10:
        raise ValueError("Mot de passe trop court : 10 caractères minimum.")
    if text.lower() in {"admin-demo", "user-demo", "viewer-demo", "motdepasse", "password123"}:
        raise ValueError("Mot de passe trop évident : choisissez-en un autre.")


# --- Nombre d'admins actifs, pour protéger le dernier ---
def _active_admins(users: dict) -> list:
    return [name for name, cfg in users.items()
            if cfg.get("role") == "admin" and not cfg.get("disabled")]


# --- Création d'utilisateur par un admin ---
def create_user(users: dict, actor_role: str, username: str, password: str, role: str) -> dict:
    """Crée un compte viewer/user/admin. Retourne le nouvel annuaire."""
    require(actor_role, "users")
    if role not in ROLES:
        raise ValueError(f"Niveau d'accès inconnu : {role!r} (viewer, user ou admin).")
    name = _clean_username(username)
    if name in users:
        raise ValueError(f"L'utilisateur « {name} » existe déjà.")
    check_password_policy(password)
    out = {k: dict(v) for k, v in users.items()}
    out[name] = {"password_hash": hash_password(password), "role": role, "disabled": False}
    return out


# --- Désactivation / réactivation, dernier admin protégé ---
def set_user_disabled(users: dict, actor_role: str, username: str, disabled: bool) -> dict:
    """Désactive ou réactive un compte sans le supprimer."""
    require(actor_role, "users")
    name = _clean_username(username)
    if name not in users:
        raise ValueError(f"Utilisateur inconnu : « {name} ».")
    if disabled and users[name].get("role") == "admin" and _active_admins(users) == [name]:
        raise ValueError("Impossible de désactiver le dernier admin actif.")
    out = {k: dict(v) for k, v in users.items()}
    out[name]["disabled"] = bool(disabled)
    return out


# --- Changement de niveau d'accès, dernier admin protégé ---
def set_user_role(users: dict, actor_role: str, username: str, role: str) -> dict:
    """Change le niveau viewer/user/admin d'un compte."""
    require(actor_role, "users")
    if role not in ROLES:
        raise ValueError(f"Niveau d'accès inconnu : {role!r}.")
    name = _clean_username(username)
    if name not in users:
        raise ValueError(f"Utilisateur inconnu : « {name} ».")
    if (users[name].get("role") == "admin" and role != "admin"
            and _active_admins(users) == [name]):
        raise ValueError("Impossible de rétrograder le dernier admin actif.")
    out = {k: dict(v) for k, v in users.items()}
    out[name]["role"] = role
    return out


# --- Réinitialisation du mot de passe par un admin ---
def reset_user_password(users: dict, actor_role: str, username: str, password: str) -> dict:
    """Réinitialise un mot de passe (hashé, jamais affiché en clair)."""
    require(actor_role, "users")
    name = _clean_username(username)
    if name not in users:
        raise ValueError(f"Utilisateur inconnu : « {name} ».")
    check_password_policy(password)
    out = {k: dict(v) for k, v in users.items()}
    out[name]["password_hash"] = hash_password(password)
    return out


# --- Liste publique des utilisateurs : jamais de hash exposé à l'écran ---
def public_users(users: dict) -> list:
    """Vue affichable : identifiant, niveau, actif/désactivé."""
    return [{"utilisateur": name, "niveau": cfg.get("role", "viewer"),
             "libelle_niveau": ROLE_LABELS.get(cfg.get("role", "viewer"), cfg.get("role")),
             "statut": "Désactivé" if cfg.get("disabled") else "Actif"}
            for name, cfg in sorted(users.items())]


# --- Validation des paramètres entreprise / seuils / relance ---
def validate_settings(settings: dict) -> dict:
    """Nettoie et borne les paramètres ; ValueError si incohérent."""
    out = dict(DEFAULT_SETTINGS)
    out.update({k: v for k, v in (settings or {}).items() if k in DEFAULT_SETTINGS})
    for key in ("entreprise_nom", "entreprise_siret", "entreprise_adresse",
                "entreprise_email", "modele_relance"):
        out[key] = str(out[key] or "").strip()[:2000]
    if out["entreprise_email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", out["entreprise_email"]):
        raise ValueError("E-mail entreprise invalide.")
    if out["entreprise_siret"] and not re.fullmatch(r"\d{14}", re.sub(r"\s", "", out["entreprise_siret"])):
        raise ValueError("SIRET invalide : 14 chiffres attendus.")
    out["seuil_solde_bas_eur"] = float(out["seuil_solde_bas_eur"])
    if not -1_000_000 <= out["seuil_solde_bas_eur"] <= 10_000_000:
        raise ValueError("Seuil de solde bas hors limites.")
    out["seuil_autonomie_mois"] = float(out["seuil_autonomie_mois"])
    if not 0 <= out["seuil_autonomie_mois"] <= 24:
        raise ValueError("Seuil d'autonomie : entre 0 et 24 mois.")
    out["relance_delai_jours"] = int(out["relance_delai_jours"])
    if not 1 <= out["relance_delai_jours"] <= 90:
        raise ValueError("Délai de relance : entre 1 et 90 jours.")
    if not isinstance(out["mapping_memorise"], dict):
        raise ValueError("Mapping mémorisé invalide.")
    return out


# --- Export / import de la configuration admin (hash uniquement) ---
def export_admin_config(users: dict, settings: dict) -> bytes:
    """JSON exportable : utilisateurs (hash PBKDF2) + paramètres validés."""
    payload = {"version": 1, "users": users, "settings": validate_settings(settings)}
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def import_admin_config(data: bytes, actor_role: str) -> tuple:
    """Relit une configuration exportée ; admin uniquement, formats contrôlés."""
    require(actor_role, "users")
    try:
        payload = json.loads(bytes(data).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Fichier de configuration illisible (JSON attendu).") from exc
    users = payload.get("users")
    if not isinstance(users, dict) or not users:
        raise ValueError("Configuration sans utilisateur.")
    cleaned = {}
    for name, cfg in users.items():
        key = _clean_username(name)
        if not isinstance(cfg, dict) or cfg.get("role") not in ROLES \
                or not str(cfg.get("password_hash", "")).startswith(("pbkdf2_sha256$", "pbkdf2$")):
            raise ValueError(f"Utilisateur invalide dans le fichier : {name!r}.")
        cleaned[key] = {"password_hash": cfg["password_hash"], "role": cfg["role"],
                        "disabled": bool(cfg.get("disabled"))}
    if not _active_admins(cleaned):
        raise ValueError("Configuration refusée : aucun admin actif.")
    return cleaned, validate_settings(payload.get("settings") or {})


# --- Santé système : état réel, sans promesse inventée ---
def system_health(*, datasets: dict, audit_entries: int, users: dict,
                  demo_mode: bool, database_configured: bool) -> list:
    """Lignes de santé affichables : composant, état, détail honnête."""
    rows = []
    for name, frame in datasets.items():
        count = 0 if frame is None else len(frame)
        rows.append({"composant": f"Données : {name}",
                     "état": "Chargées" if count else "Non renseigné",
                     "détail": f"{count} ligne(s) en session"})
    rows.append({"composant": "Utilisateurs",
                 "état": "Actifs" if _active_admins(users) else "Aucun admin actif",
                 "détail": f"{len(users)} compte(s), {len(_active_admins(users))} admin(s) actif(s)"})
    rows.append({"composant": "Journal d'audit", "état": "Session",
                 "détail": f"{audit_entries} action(s) journalisée(s) dans cette session"})
    rows.append({"composant": "Base de données",
                 "état": "Configurée" if database_configured else "Non configurée",
                 "détail": "Sauvegarde base disponible" if database_configured
                           else "Utilisez la sauvegarde locale exportée"})
    rows.append({"composant": "Mode", "état": "Démonstration" if demo_mode else "Données importées",
                 "détail": "Données fictives" if demo_mode else "Fichiers de l'utilisateur"})
    rows.append({"composant": "Licence", "état": LICENCE_PLACEHOLDER["statut"],
                 "détail": LICENCE_PLACEHOLDER["paiement"]})
    return rows
