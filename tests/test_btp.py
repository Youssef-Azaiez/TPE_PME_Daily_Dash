"""Lot E : modules BTP réels, imports validés, alertes, sauvegarde étendue."""
import pandas as pd
import pytest

from backup import build_backup, frame_to_records, read_backup, restore_datasets
from btp import (achats_analysis, documents_analysis, normalize_btp,
                 sous_traitants_analysis, supplier_due)
from core import chantier_analysis, forecast_breakdown, preprocess_chantiers
from core_operations import chantier_cost_control

TODAY = "2026-12-14"


def test_achats_import_alertes_et_echeances_fournisseurs():
    frame = normalize_btp(pd.DataFrame({
        "Fournisseur": ["MatCo", "LocMat"], "Chantier": ["C1", "C1"],
        "Montant commande": ["10 000", 5000], "Montant facture": [8000, 0],
        "Montant payé": [3000, 0], "Échéance": ["01/12/2026", ""]}), "achats")
    analysis = achats_analysis(frame, today=TODAY)
    row = analysis.iloc[0]
    assert row["reste_a_payer"] == 5000 and row["non_facture"] == 2000
    assert "non réglée" in row["alerte"] and "dépassée" in row["alerte"]
    assert "Commande non facturée" in analysis.iloc[1]["alerte"]
    due = supplier_due(frame, today=TODAY)
    assert due == {"total": 5000.0, "en_retard": 5000.0, "sous_30_jours": 0.0,
                   "non_date": 0.0, "lignes": 1, "lignes_non_datees": 0}


def test_import_invalide_rejete_avec_raison():
    frame = normalize_btp(pd.DataFrame({
        "Chantier": ["C1", "C2", ""], "Montant": [1000, "abc", 500],
        "Échéance": ["2027-01-01", "2027-01-01", "2027-01-01"]}), "cautions")
    assert len(frame) == 1
    reasons = " ".join(r["raison"] for r in frame.attrs["rejected_rows"])
    assert "illisible" in reasons and "manquant" in reasons
    with pytest.raises(ValueError):
        normalize_btp(pd.DataFrame({"X": [1]}), "cautions")


def test_documents_manquants_et_expires():
    frame = normalize_btp(pd.DataFrame({
        "Entité": ["Dupont", "Dupont", "Dupont"], "Type entité": ["salarie"] * 3,
        "Document": ["Contrat", "Visite médicale", "RIB"],
        "Présent": ["oui", "oui", "non"],
        "Date expiration": ["", "01/01/2026", ""]}), "documents")
    out = documents_analysis(frame, today=TODAY).iloc[0]
    assert out["presents"] == 1 and out["manquants"] == 1 and out["expires"] == 1
    assert "Expirés : Visite médicale" in out["detail"]


def test_sous_traitants_completude_et_reste():
    frame = normalize_btp(pd.DataFrame({
        "Entreprise": ["PlombCo"], "Kbis": ["oui"], "URSSAF": ["oui"],
        "Décennale": ["non"], "Contrat": ["oui"], "Agrément": ["oui"],
        "Vigilance": ["oui"], "Montant facturé": [10000], "Montant payé": [4000]}),
        "sous_traitants")
    out = sous_traitants_analysis(frame).iloc[0]
    assert out["completude_pct"] == 83 and "decennale" in out["documents_manquants"]
    assert out["reste_a_payer"] == 6000


def test_chantier_etendu_avenants_et_detail():
    frame = preprocess_chantiers(pd.DataFrame({
        "Référence": ["CH-1"], "Chantier": ["École"], "Client": ["Mairie"],
        "Adresse": ["1 rue A"], "Date de démarrage": ["01/09/2026"],
        "Montant du marché": [100000], "Avenants": [10000], "Facturé": [60000],
        "Encaissé": [50000], "Retenue de garantie": [5000], "Avancement %": [55],
        "Responsable": ["Mme R"], "Statut": ["en cours"]}))
    out = chantier_analysis(frame).iloc[0]
    assert out["marche_total"] == 110000 and out["reste_a_facturer"] == 50000
    assert out["reference"] == "CH-1" and out["responsable"] == "Mme R"


def test_couts_marge_previsionnelle_reelle_et_alerte():
    out = chantier_cost_control(pd.DataFrame({
        "chantier": ["C1"], "poste": ["Matériaux"], "budget": [80000],
        "budget_revise": [85000], "engage": [90000], "facture": [70000],
        "paye": [60000], "marche": [120000]})).iloc[0]
    assert out["marge_previsionnelle"] == 35000
    assert out["marge_reelle_estimee"] == 50000
    assert out["reste_a_payer"] == 10000 and bool(out["alerte_budget"])


def test_echeances_validations_import():
    ech = normalize_btp(pd.DataFrame({
        "Libellé": ["URSSAF"], "Catégorie": ["Social"],
        "Échéance": ["15/12/2026"], "Montant": ["8 500"]}), "echeances")
    assert ech.iloc[0]["montant"] == 8500
    val = normalize_btp(pd.DataFrame({
        "Libellé": ["Grue"], "Demandeur": ["Chef"], "Montant": [6200],
        "Justificatif": ["devis.pdf"], "Valideur": ["Direction"],
        "Statut": ["en attente"]}), "validations")
    assert val.iloc[0]["justificatif"] == "devis.pdf"


def test_sauvegarde_etendue_et_ancienne_compatible():
    achats = normalize_btp(pd.DataFrame({
        "Fournisseur": ["F"], "Montant facture": [100], "Montant payé": [40]}), "achats")
    payload = read_backup(build_backup({"achats": frame_to_records(achats)}))
    restored = restore_datasets(payload)
    assert restored["achats"].iloc[0]["montant_facture"] == 100
    assert restored["cautions"] is None  # ancienne sauvegarde sans le module
    # Sauvegarde ancienne (7 catégories) : relue sans erreur
    old = read_backup(build_backup({"transactions": [{"amount": 1.0}]}))
    assert restore_datasets(old)["validations"] is None


def test_previsions_echeances_fournisseurs_branchees():
    df = pd.DataFrame({"date": pd.to_datetime(["2026-12-01"]), "amount": [1000.0],
                       "category": ["Ventes"]})
    bd = forecast_breakdown(df, today=TODAY, supplier_due={
        "total": 5000.0, "en_retard": 5000.0, "sous_30_jours": 0.0, "lignes": 1})
    assert bd["echeances_fournisseurs"]["total"] == 5000.0
    assert "module Achats" in bd["echeances_fournisseurs_note"]
