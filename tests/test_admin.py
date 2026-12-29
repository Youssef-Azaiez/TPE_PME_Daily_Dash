"""Back-end Admin : utilisateurs, niveaux d'accès, paramètres, santé.

Données synthétiques. Règle centrale : viewer/user ne voient pas
l'Admin et ne peuvent pas gérer les utilisateurs ; l'admin le peut,
sans jamais exposer de mot de passe en clair.
"""
import pandas as pd
import pytest

from admin import (create_user, export_admin_config, import_admin_config,
                   public_users, reset_user_password, set_user_disabled,
                   set_user_role, system_health, validate_settings)
from auth import authenticate, can, hash_password, validate_session


# --- Annuaire de départ synthétique ---
def _users():
    return {
        "admin": {"password_hash": hash_password("motdepasse-admin"), "role": "admin"},
        "user": {"password_hash": hash_password("motdepasse-user"), "role": "user"},
        "viewer": {"password_hash": hash_password("motdepasse-viewer"), "role": "viewer"},
    }


# --- Permissions : seul l'admin voit et gère l'Admin ---
def test_permissions_admin():
    assert can("admin", "admin") and can("admin", "users") and can("admin", "settings")
    for role in ("user", "viewer", None):
        assert not can(role, "admin")
        assert not can(role, "users")
        assert not can(role, "settings")
    assert can("user", "import") and not can("viewer", "import")


# --- Création d'utilisateurs aux trois niveaux, par l'admin seul ---
def test_admin_cree_utilisateurs():
    users = _users()
    for role in ("viewer", "user", "admin"):
        users = create_user(users, "admin", f"nouveau-{role}", "motdepasse-long", role)
        assert authenticate(users, f"nouveau-{role}", "motdepasse-long") == role
    with pytest.raises(PermissionError):
        create_user(users, "user", "pirate", "motdepasse-long", "admin")
    with pytest.raises(PermissionError):
        create_user(users, "viewer", "pirate", "motdepasse-long", "viewer")
    with pytest.raises(ValueError, match="existe déjà"):
        create_user(users, "admin", "admin", "motdepasse-long", "user")
    with pytest.raises(ValueError, match="trop court"):
        create_user(users, "admin", "court", "abc", "user")


# --- Désactivation, changement de niveau, réinitialisation ---
def test_admin_gere_comptes():
    users = _users()
    users = set_user_disabled(users, "admin", "user", True)
    assert authenticate(users, "user", "motdepasse-user") is None
    assert not validate_session(users, "user", "user")
    users = set_user_disabled(users, "admin", "user", False)
    assert authenticate(users, "user", "motdepasse-user") == "user"
    users = set_user_role(users, "admin", "viewer", "user")
    assert authenticate(users, "viewer", "motdepasse-viewer") == "user"
    users = reset_user_password(users, "admin", "user", "nouveau-motdepasse")
    assert authenticate(users, "user", "motdepasse-user") is None
    assert authenticate(users, "user", "nouveau-motdepasse") == "user"
    with pytest.raises(PermissionError):
        set_user_disabled(users, "user", "viewer", True)


# --- Dernier admin actif protégé ---
def test_dernier_admin_protege():
    users = _users()
    with pytest.raises(ValueError, match="dernier admin"):
        set_user_disabled(users, "admin", "admin", True)
    with pytest.raises(ValueError, match="dernier admin"):
        set_user_role(users, "admin", "admin", "viewer")


# --- Vue publique sans hash, paramètres validés, config export/import ---
def test_vue_publique_et_configuration():
    users = _users()
    view = public_users(users)
    assert {row["utilisateur"] for row in view} == {"admin", "user", "viewer"}
    assert all("password" not in str(row).lower() and "pbkdf2" not in str(row) for row in view)
    settings = validate_settings({"entreprise_nom": "Exemple BTP",
                                  "seuil_solde_bas_eur": 3000,
                                  "mapping_memorise": {"transactions": {"date": "Date pièce"}}})
    assert settings["entreprise_nom"] == "Exemple BTP"
    with pytest.raises(ValueError, match="SIRET"):
        validate_settings({"entreprise_siret": "123"})
    data = export_admin_config(users, settings)
    assert b"motdepasse-admin" not in data  # hash uniquement, jamais en clair
    imported_users, imported_settings = import_admin_config(data, "admin")
    assert authenticate(imported_users, "admin", "motdepasse-admin") == "admin"
    assert imported_settings["entreprise_nom"] == "Exemple BTP"
    with pytest.raises(PermissionError):
        import_admin_config(data, "user")


# --- Santé système honnête, licence placeholder explicite ---
def test_sante_systeme():
    rows = system_health(datasets={"transactions": pd.DataFrame({"a": [1]}),
                                   "salariés": None},
                         audit_entries=3, users=_users(), demo_mode=True,
                         database_configured=False)
    text = " ".join(str(row) for row in rows)
    assert "Non renseigné" in text
    assert "Non configurée" in text
    assert "Aucun paiement" in text
