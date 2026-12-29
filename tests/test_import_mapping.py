"""Alignement feuilles/colonnes : proposition auto, diagnostic, modèles.

Données 100 % synthétiques. Le classeur de test du 29/12/2026 est lu
s'il est présent sur la machine ; sinon un classeur équivalent est
reconstruit en mémoire pour garder le test autonome en CI.
"""
import io
from pathlib import Path

import pandas as pd
import pytest

from core import preprocess, preprocess_chantiers, preprocess_invoices
from core_operations import normalize_directory
from btp import normalize_btp
from import_mapping import (ZONES, apply_mapping, diagnostic_message,
                            mapping_diagnostic, normalize_header,
                            propose_column_mapping, propose_workbook_mapping,
                            read_sheets, template_csv_bytes,
                            template_workbook_bytes)

TEST_WORKBOOK = Path.home() / "workspace/your_files/dailydash-test-import-2026-12-29.xlsx"


# --- Classeur synthétique équivalent au fichier de test du 29/12 ---
def _synthetic_sheets():
    return {
        "Transactions": pd.DataFrame({
            "Date": ["05/01/2027"], "Nom de la contrepartie": ["Client exemple"],
            "Montant total (TTC)": [1200.0], "Référence": ["OP-1"],
            "Compte bancaire": ["Compte courant"]}),
        "Factures clients": pd.DataFrame({
            "Numéro de facture": ["F-1"], "Client": ["Client exemple"],
            "Chantier": ["Chantier exemple"], "Montant HT": [1000.0], "TVA %": [20],
            "Montant TTC": [1200.0], "Date de facture": ["05/01/2027"],
            "Date d'échéance": ["04/02/2027"], "Statut": ["À payer"],
            "Montant réglé": [0.0]}),
        "Factures fournisseurs": pd.DataFrame({
            "Numéro de facture": ["FF-1"], "Client": ["Fournisseur exemple"],
            "Chantier": ["Chantier exemple"], "Montant HT": [1000.0], "TVA %": [20],
            "Montant TTC": [1200.0], "Date de facture": ["05/01/2027"],
            "Date d'échéance": ["04/02/2027"], "Statut": ["À payer"]}),
        "Chantiers": pd.DataFrame({
            "Chantier": ["Chantier exemple"], "Client": ["Client exemple"],
            "Montant du marché": [50000.0], "Facturé": [10000.0],
            "Encaissé": [8000.0], "Retenue de garantie": [500.0],
            "Avancement %": [25], "Statut": ["En cours"]}),
        "Clients": pd.DataFrame({
            "raison_sociale": ["Client exemple"], "contact": ["Alex"],
            "email": ["a@exemple.fr"], "telephone": ["0600000000"], "ville": ["Paris"],
            "delai_paiement_jours": [30], "statut": ["Actif"]}),
        "Fournisseurs": pd.DataFrame({
            "raison_sociale": ["Fournisseur exemple"], "contact": ["Alex"],
            "email": ["a@exemple.fr"], "telephone": ["0600000000"], "ville": ["Paris"],
            "delai_paiement_jours": [45], "categorie": ["Matériaux"], "statut": ["Actif"]}),
        "Lisez-moi": pd.DataFrame({"Mode d'emploi": ["synthétique"]}),
    }


# --- Feuilles du vrai fichier de test si présent, sinon synthétique ---
def _sheets():
    if TEST_WORKBOOK.exists():
        return read_sheets(TEST_WORKBOOK.read_bytes(), TEST_WORKBOOK.name), True
    return _synthetic_sheets(), False


# --- Normalisation accents / casse / espaces / ponctuation ---
def test_normalize_header():
    assert normalize_header("Date d'Échéance") == normalize_header("date_echeance")
    assert normalize_header("  MONTANT   TTC ") == "montant ttc"


# --- Classeur test : toutes les zones présentes alignées automatiquement ---
def test_classeur_test_zones_alignees():
    sheets, real = _sheets()
    proposal = propose_workbook_mapping(sheets)
    expected = {"transactions", "factures_clients", "factures_fournisseurs",
                "chantiers", "clients", "fournisseurs"}
    assert expected <= set(proposal["zones"])
    for zone in expected:
        assert proposal["zones"][zone]["diagnostic"]["ready"], zone
    assert "Lisez-moi" in proposal["ignored_sheets"]
    # Pas de feuille Salariés dans ce classeur : zone absente, pas inventée.
    assert "salaries" not in proposal["zones"]
    if real:
        assert proposal["zones"]["transactions"]["rows"] == 69
        assert proposal["zones"]["factures_clients"]["rows"] == 36
        assert proposal["zones"]["chantiers"]["rows"] == 6


# --- Les cadres alignés passent les preprocess existants ---
def test_cadres_alignes_acceptes_par_les_preprocess():
    sheets, _ = _sheets()
    proposal = propose_workbook_mapping(sheets)

    def aligned(zone):
        info = proposal["zones"][zone]
        return apply_mapping(sheets[info["sheet"]], zone, info["mapping"])

    assert len(preprocess(aligned("transactions"))) >= 1
    assert len(preprocess_invoices(aligned("factures_clients"))) >= 1
    assert len(preprocess_chantiers(aligned("chantiers"))) >= 1
    assert len(normalize_directory(aligned("clients"), "client")) >= 1
    assert len(normalize_directory(aligned("fournisseurs"), "fournisseur")) >= 1
    assert len(normalize_btp(aligned("factures_fournisseurs"), "achats")) >= 1


# --- Alias type Graneet : Date pièce, Libellé, Échéance, Raison sociale ---
def test_alias_graneet():
    tx = pd.DataFrame({"Date pièce": ["05/01/2027"], "Libellé": ["Client exemple"],
                       "Montant TTC": [1200.0]})
    mapping = propose_column_mapping(tx, "transactions")
    assert mapping["date"] == "Date pièce"
    assert mapping["counterparty"] == "Libellé"
    assert mapping["amount"] == "Montant TTC"
    inv = pd.DataFrame({"Raison sociale": ["Client exemple"], "Total TTC": [1200.0],
                        "Échéance": ["04/02/2027"], "Date pièce": ["05/01/2027"]})
    mapping = propose_column_mapping(inv, "factures_clients")
    assert mapping["client"] == "Raison sociale"
    assert mapping["due_date"] == "Échéance"
    assert mapping["issue_date"] == "Date pièce"


# --- Colonne obligatoire manquante : diagnostic clair, import refusé ---
def test_colonne_manquante_diagnostiquee():
    frame = pd.DataFrame({"Client": ["Client exemple"], "Montant TTC": [1200.0]})
    mapping = propose_column_mapping(frame, "factures_clients")
    diag = mapping_diagnostic(frame, "factures_clients", mapping)
    assert not diag["ready"]
    assert diag["missing_required"] == ["due_date"]
    message = diagnostic_message(frame, "factures_clients", mapping)
    assert "Date d'échéance" in message and "echeance" in message
    with pytest.raises(ValueError, match="échéance"):
        apply_mapping(frame, "factures_clients", mapping)


# --- Correction manuelle par l'utilisateur après proposition ---
def test_correction_manuelle_du_mapping():
    frame = pd.DataFrame({"Quand": ["05/01/2027"], "Qui": ["Client exemple"],
                          "Combien": [1200.0]})
    mapping = propose_column_mapping(frame, "transactions")
    assert not mapping_diagnostic(frame, "transactions", mapping)["ready"]
    corrected = {"date": "Quand", "counterparty": "Qui", "amount": "Combien",
                 "source_ref": None, "account": None}
    aligned = apply_mapping(frame, "transactions", corrected)
    assert list(aligned.columns) == ["Date", "Nom de la contrepartie", "Montant total (TTC)"]
    assert len(preprocess(aligned)) == 1


# --- Modèles téléchargeables par zone et classeur complet ---
def test_modeles_par_zone():
    for zone in ZONES:
        csv = template_csv_bytes(zone).decode("utf-8-sig")
        assert ZONES[zone]["fields"]["date" if zone == "transactions" else
                                     next(iter(ZONES[zone]["fields"]))]["label"] in csv
    sheets = pd.read_excel(io.BytesIO(template_workbook_bytes()), sheet_name=None)
    assert len(sheets) == len(ZONES)
    # Chaque modèle se réaligne automatiquement sur sa zone.
    proposal = propose_workbook_mapping(sheets)
    assert set(proposal["zones"]) == set(ZONES)
