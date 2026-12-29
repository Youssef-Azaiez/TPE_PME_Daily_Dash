"""Lot 2 : permissions à l'exécution, exports, auth, uploads."""
import io
import os
import zipfile

import pandas as pd
import pytest

from auth import (attempt_state, hash_password, is_locked, load_users, log_action,
                  record_attempt, session_expired, validate_session)
from security import (neutralize_formula, safe_export_frame, validate_table_shape,
                      validate_xlsx_archive)

EXPORT_LABELS = ("Exporter les clients", "Exporter les fournisseurs",
                 "Exporter le contrôle des coûts", "Exporter la sélection",
                 "Sauvegarde locale")


def _run_role(monkeypatch, username, password):
    monkeypatch.setenv("APP_ENV", "demo")
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(
        os.path.join(os.path.dirname(__file__), "..", "app.py"),
        default_timeout=60).run()
    at.text_input[0].set_value(username)
    at.text_input[1].set_value(password)
    [b for b in at.button if b.label == "Se connecter"][0].click().run()
    [b for b in at.button if "démonstration" in b.label][0].click().run()
    assert not at.exception
    return at


def _collect(at):
    """Parcourt la navigation regroupée et collecte boutons/métriques/texte."""
    labels, metrics, texts = [], [], []
    groups = list(at.segmented_control[0].options) if at.segmented_control else [None]
    for group in groups:
        if group:
            at.segmented_control[0].set_value(group).run()
            assert not at.exception
        labels += [d.label for d in at.download_button]
        metrics += [(m.label, m.value) for m in at.metric]
        texts.append(" ".join(str(getattr(e, "value", "")) for e in at.markdown))
    return labels, metrics, " ".join(texts)


def test_user_sans_export_ni_masse_salariale(monkeypatch):
    at = _run_role(monkeypatch, "user", "user-demo")
    # Navigation regroupée : aucun groupe Admin pour un user.
    assert "⚙️ Admin" not in at.segmented_control[0].options
    labels, metrics, texte = _collect(at)
    assert not any(any(x in label for x in EXPORT_LABELS) for label in labels)
    # Les relances restent une fonction user documentée (impayes).
    assert any("lettre" in label for label in labels)
    masse = [value for label, value in metrics if "Masse salariale estimée" in label]
    assert masse and set(masse) == {"Non renseigné"}
    assert "Prochaine paie" not in texte


def test_viewer_consultation_sans_prevision_ni_salaries(monkeypatch):
    at = _run_role(monkeypatch, "viewer", "viewer-demo")
    assert "⚙️ Admin" not in at.segmented_control[0].options
    assert at.download_button == []
    projete = [m.value for m in at.metric if "Projeté 13" in m.label]
    assert projete == ["—"]
    masse = [m.value for m in at.metric if "Masse salariale estimée" in m.label]
    assert masse == ["Non renseigné"]
    texte = " ".join(str(getattr(e, "value", "")) for e in at.markdown)
    assert "Prochaine paie" not in texte and "Plus gros impayé" not in texte


def test_admin_conserve_exports_et_salaries(monkeypatch):
    at = _run_role(monkeypatch, "admin", "admin-demo")
    assert "⚙️ Admin" in at.segmented_control[0].options
    labels, metrics, _texte = _collect(at)
    for attendu in EXPORT_LABELS:
        assert any(attendu in label for label in labels), attendu
    masse = [value for label, value in metrics if "Masse salariale estimée" in label]
    assert masse and masse[0] != "Non renseigné"


def test_verrouillage_par_compte_partage_entre_sessions():
    user = "lot2-verrouillage"
    for _ in range(5):
        state = record_attempt(user, False, 1000.0)
    assert is_locked(state, 1001.0)
    # Une « nouvelle session » relit le même registre : pas de contournement.
    assert is_locked(attempt_state(user, 1001.0), 1001.0)
    assert not is_locked(attempt_state(user, 2000.0), 2000.0)
    record_attempt(user, True, 2000.0)
    assert attempt_state(user, 2000.0)["failures"] == 0


def test_session_revalidee_et_expiration_absolue():
    users = {"djo": {"password_hash": hash_password("motdepasse-test"),
                     "role": "user"}}
    assert validate_session(users, "djo", "user")
    assert not validate_session(users, "djo", "admin")
    assert not validate_session(users, "supprime", "user")
    assert not validate_session(users, None, "user")
    # Active en continu mais connectée depuis plus de 8 h : expirée.
    assert session_expired(100_000, 100_100, login_at=0)
    assert not session_expired(100_000, 100_100, login_at=90_000)


def test_comptes_configures_stricts():
    good = hash_password("motdepasse-test")
    with pytest.raises(ValueError):  # doublon après normalisation
        load_users({"users": {"Djo": {"password_hash": good, "role": "user"},
                              "djo": {"password_hash": good, "role": "admin"}}})
    with pytest.raises(ValueError):  # hash illisible
        load_users({"users": {"djo": {"password_hash": "pbkdf2$zz$yy",
                                      "role": "user"}}})
    with pytest.raises(ValueError):  # rôle inconnu (pas de manager inventé)
        load_users({"users": {"djo": {"password_hash": good,
                                      "role": "manager"}}})


def test_journal_sans_secret_ni_detail_geant():
    audit = []
    log_action(audit, "djo", "admin", "Test", "token=abc123 " + "x" * 500)
    assert "abc123" not in audit[0]["detail"]
    assert len(audit[0]["detail"]) <= 300


def test_injection_formule_export_neutralisee():
    frame = pd.DataFrame({"client": ["=cmd|' /C calc'!A0", "+2+2", "-2+2",
                                     "@SUM(A1)", "Client normal", -42],
                          "=titre": ["a"] * 6})
    out = safe_export_frame(frame)
    assert list(out.columns)[1].startswith("'=")
    for value in out["client"][:4]:
        assert value.startswith("'")
    assert out["client"][4] == "Client normal"
    assert out["client"][5] == -42  # nombre réel inchangé
    assert frame["client"][0].startswith("=")  # source non modifiée
    assert neutralize_formula("  =1+1").startswith("'")


def _xlsx(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_archive_xlsx_macros_liens_et_zip_bomb_refuses():
    validate_xlsx_archive(_xlsx({"xl/workbook.xml": "<workbook/>"}))
    with pytest.raises(ValueError, match="macros"):
        validate_xlsx_archive(_xlsx({"xl/workbook.xml": "x",
                                     "xl/vbaProject.bin": "x"}))
    with pytest.raises(ValueError, match="liens externes"):
        validate_xlsx_archive(_xlsx({"xl/workbook.xml": "x",
                                     "xl/externalLinks/externalLink1.xml": "x"}))
    with pytest.raises(ValueError):
        validate_xlsx_archive(_xlsx({"pas/un/classeur.xml": "x"}))
    with pytest.raises(ValueError):
        validate_xlsx_archive(b"pas un zip")
    bomb = _xlsx({"xl/workbook.xml": "x",
                  "xl/worksheets/sheet1.xml": "0" * 3_000_000})
    with pytest.raises(ValueError):
        validate_xlsx_archive(bomb)


def test_dimensions_tableau_bornees():
    validate_table_shape(1000, 20)
    with pytest.raises(ValueError):
        validate_table_shape(200_001, 20)
    with pytest.raises(ValueError):
        validate_table_shape(10, 201)
