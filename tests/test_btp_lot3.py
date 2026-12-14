"""Lot 3 : fiabilisation des données BTP et des montants financiers.

Données exclusivement synthétiques. Aucun montant invalide ne doit être
transformé en zéro en silence, aucune échéance inventée.
"""
import math

import pandas as pd
import pytest

from btp import (achats_analysis, btp_quality_report, coherence_report,
                 normalize_btp, supplier_due, supplier_schedule)
from core import classify_amount, parse_amount, parse_percent, preprocess_chantiers
from core_operations import chantier_cost_control

TODAY = "2026-12-14"


# --- Parsing monétaire -----------------------------------------------------

def test_montant_francais_virgule():
    assert parse_amount("1200,50") == 1200.50
    assert parse_amount("1.200,50") == 1200.50


def test_espaces_insecables():
    assert parse_amount("1\u202f200,50") == 1200.50
    assert parse_amount("1\u00a0200,50") == 1200.50
    assert parse_amount("1 200") == 1200.0


def test_symbole_euro():
    assert parse_amount("1 200,50 €") == 1200.50
    assert parse_amount("€ 1 200,50") == 1200.50


def test_format_anglais():
    assert parse_amount("1,200.50") == 1200.50
    assert parse_amount("1234.56") == 1234.56


def test_montant_negatif():
    assert parse_amount("-250,00 €") == -250.0
    assert parse_amount("250,00-") == -250.0


def test_parentheses_comptables():
    assert parse_amount("(250,00 €)") == -250.0


def test_valeur_vide():
    assert math.isnan(parse_amount(""))
    assert math.isnan(parse_amount(None))
    assert classify_amount("")[0] == "absent"
    assert classify_amount(None)[0] == "absent"


def test_nan_refuse():
    assert math.isnan(parse_amount(float("nan")))
    assert classify_amount(float("nan"))[0] == "absent"


def test_infini_refuse():
    assert math.isnan(parse_amount(float("inf")))
    assert math.isnan(parse_amount("inf"))
    assert classify_amount(float("inf"))[0] == "illisible"


def test_booleen_refuse():
    assert math.isnan(parse_amount(True))
    assert classify_amount(False)[0] == "illisible"


def test_format_ambigu_refuse():
    # Un séparateur unique + trois chiffres : milliers ou décimales ?
    assert math.isnan(parse_amount("1,234"))
    assert math.isnan(parse_amount("1.234"))
    assert math.isnan(parse_amount("12,34,56"))
    assert math.isnan(parse_amount("1..2"))
    assert math.isnan(parse_amount("12 34"))
    # Non ambigus : groupes de milliers complets ou décimales claires.
    assert parse_amount("1.234.567") == 1234567.0
    assert parse_amount("1234,567") == 1234.567


def test_classify_amount_statuts():
    assert classify_amount("1 000,00")[0] == "valide"
    assert classify_amount("-5")[0] == "négatif"
    assert classify_amount("abc")[0] == "illisible"


def test_parse_percent():
    assert parse_percent("55 %") == 55.0
    assert parse_percent("55,5 %") == 55.5
    assert parse_percent(55) == 55.0


# --- Chantiers -------------------------------------------------------------

def test_marche_chantier_format_francais():
    out = preprocess_chantiers(pd.DataFrame([{
        "Chantier": "A", "Montant du marché": "1 200 000,50 €",
        "Facturé": "600 000", "Encaissé": "500 000,00",
        "Retenue de garantie": "(5 000)", "Avancement %": "55,5 %"}]))
    row = out.iloc[0]
    assert row["marche"] == 1200000.50 and row["avancement"] == 55.5
    assert row["retenue"] == -5000.0  # négatif conservé, signalé
    assert out.attrs["quality"]["montants_negatifs"] == 1


def test_avenants():
    out = preprocess_chantiers(pd.DataFrame([{
        "chantier": "A", "marche": "100 000", "avenants": "10 000,50"}]))
    assert out.iloc[0]["avenants"] == 10000.50


def test_avancement_superieur_100_signale_pas_corrige():
    out = preprocess_chantiers(pd.DataFrame([{
        "chantier": "A", "marche": 1000, "avancement": "150 %"}]))
    assert out.iloc[0]["avancement"] == 150.0
    assert any("hors 0-100" in a["anomalie"] for a in out.attrs["anomalies"])


def test_chantier_montant_illisible_rejete_avec_source():
    out = preprocess_chantiers(pd.DataFrame([
        {"chantier": "A", "marche": "abc"},
        {"chantier": "B", "marche": 1000}]))
    assert list(out["chantier"]) == ["B"]
    rejected = out.attrs["rejected_rows"]
    assert len(rejected) == 1 and "illisible" in rejected[0]["raison"]
    assert rejected[0]["valeurs_sources"]["marche"] == "abc"
    assert out.attrs["quality"]["lignes_rejetees"] == 1


def test_chantier_date_invalide_rejetee():
    out = preprocess_chantiers(pd.DataFrame([{
        "chantier": "A", "marche": 1000, "date debut": "32/13/2026"}]))
    assert len(out) == 0
    assert out.attrs["quality"]["dates_invalides"] == 1


def test_chantier_dates_incoherentes_signalees():
    out = preprocess_chantiers(pd.DataFrame([{
        "chantier": "A", "marche": 1000,
        "date debut": "2026-06-01", "date fin": "2026-01-01"}]))
    assert len(out) == 1
    assert any("antérieure" in a["anomalie"] for a in out.attrs["anomalies"])


# --- Budgets révisés --------------------------------------------------------

def _costs(**overrides):
    row = {"chantier": "A", "poste": "Matériaux", "budget": 1000,
           "engage": 1200, "facture": 800, "paye": 900, "marche": 5000}
    row.update(overrides)
    return pd.DataFrame([row])


def test_budget_revise_invalide_non_calculable():
    out = chantier_cost_control(_costs(budget_revise="abc"))
    row = out.iloc[0]
    assert row["statut_budget_revise"] == "illisible"
    assert pd.isna(row["budget_revise"]) and pd.isna(row["marge_previsionnelle"])
    assert out.attrs["invalid_values"][0]["valeur"] == "abc"


def test_budget_revise_negatif_non_calculable():
    out = chantier_cost_control(_costs(budget_revise="-200"))
    row = out.iloc[0]
    assert row["statut_budget_revise"] == "négatif"
    assert pd.isna(row["budget_revise"]) and pd.isna(row["ecart_budget_revise"])
    assert out.attrs["negative_values"][0]["colonne"] == "budget_revise"


def test_budget_revise_absent_egal_budget_initial():
    for frame in (_costs(), _costs(budget_revise="")):
        row = chantier_cost_control(frame).iloc[0]
        assert row["statut_budget_revise"] == "absent"
        assert row["budget_revise"] == 1000 and row["marge_previsionnelle"] == 4000


def test_budget_revise_valide_calculs():
    row = chantier_cost_control(_costs(budget_revise="1 500,50")).iloc[0]
    assert row["statut_budget_revise"] == "valide"
    assert row["budget_revise"] == 1500.50
    assert row["marge_previsionnelle"] == 3499.50
    assert row["ecart_budget"] == 200 and row["reste_a_payer"] == 0
    assert row["trop_percu"] == 100  # payé 900 pour 800 facturés, signalé


# --- Achats et fournisseurs --------------------------------------------------

def _achats(rows):
    return normalize_btp(pd.DataFrame(rows), "achats")


def test_facture_sans_echeance_non_datee():
    frame = _achats([{"fournisseur": "F", "chantier": "A",
                      "montant_commande": 1000, "montant_facture": 800,
                      "montant_paye": 300}])
    due = supplier_due(frame, today=TODAY)
    assert due["total"] == 500 and due["non_date"] == 500
    assert due["lignes_non_datees"] == 1 and due["en_retard"] == 0
    schedule = supplier_schedule(frame)
    assert len(schedule) == 0  # pas d'échéance inventée
    assert schedule.attrs["montant_non_date"] == 500
    row = achats_analysis(frame, today=TODAY).iloc[0]
    assert bool(row["sans_echeance"]) and "sans échéance" in row["alerte"]
    assert row["statut_paiement"] == "Partiellement réglée"


def test_facture_en_retard():
    frame = _achats([{"fournisseur": "F", "montant_facture": 800,
                      "montant_paye": 0, "date_echeance": "01/12/2026"}])
    due = supplier_due(frame, today=TODAY)
    assert due["en_retard"] == 800 and due["non_date"] == 0
    row = achats_analysis(frame, today=TODAY).iloc[0]
    assert bool(row["en_retard"]) and row["jours_retard"] == 13


def test_paiement_superieur_facture():
    frame = _achats([{"fournisseur": "F", "montant_commande": 1000,
                      "montant_facture": 700, "montant_paye": 900,
                      "date_echeance": "2027-01-01"}])
    row = achats_analysis(frame, today=TODAY).iloc[0]
    assert row["reste_a_payer"] == 0 and row["trop_percu"] == 200
    assert row["statut_paiement"] == "Réglée au-delà du facturé"
    assert "Trop-perçu" in row["alerte"]


def test_facture_superieure_commande():
    frame = _achats([{"fournisseur": "F", "montant_commande": 500,
                      "montant_facture": 700, "montant_paye": 0,
                      "date_echeance": "2027-01-01"}])
    row = achats_analysis(frame, today=TODAY).iloc[0]
    assert "Facturé supérieur au commandé" in row["alerte"]
    assert row["statut_paiement"] == "Non réglée"


def test_date_echeance_incoherente():
    frame = _achats([{"fournisseur": "F", "montant_facture": 700,
                      "date_commande": "2026-06-01",
                      "date_echeance": "2026-01-01"}])
    row = achats_analysis(frame, today=TODAY).iloc[0]
    assert "Échéance antérieure à la commande" in row["alerte"]


def test_reference_chantier_inconnue():
    chantiers = preprocess_chantiers(pd.DataFrame([{"chantier": "A", "marche": 1000}]))
    frame = _achats([{"fournisseur": "F", "chantier": "Inconnu",
                      "montant_facture": 100}])
    issues = coherence_report(chantiers, frame)
    assert any("inconnu" in i for i in issues)
    assert len(frame) == 1  # jamais supprimée automatiquement


def test_doublon_potentiel_achats_signale():
    frame = _achats([
        {"fournisseur": "F", "reference": "R1", "montant_facture": 100},
        {"fournisseur": "F", "reference": "R1", "montant_facture": 100}])
    issues = coherence_report(None, frame)
    assert any("doublon potentiel" in i for i in issues)
    assert len(frame) == 2


def test_import_btp_plusieurs_anomalies():
    frame = _achats([
        {"fournisseur": "F1", "chantier": "A", "montant_facture": "abc"},
        {"fournisseur": "F2", "chantier": "A", "montant_facture": -50},
        {"fournisseur": "F3", "chantier": "A", "montant_facture": 100,
         "date_echeance": "pas une date"},
        {"fournisseur": "F4", "chantier": "A", "montant_facture": 200}])
    quality = frame.attrs["quality"]
    assert quality["lignes_importees"] == 4 and quality["lignes_valides"] == 1
    assert quality["lignes_rejetees"] == 3
    assert quality["montants_invalides"] == 1
    assert quality["montants_negatifs"] == 1
    assert quality["dates_invalides"] == 1
    assert quality["factures_sans_echeance"] == 1


def test_preservation_donnees_sources():
    frame = _achats([{"fournisseur": "F", "reference": "R9",
                      "montant_facture": "1,234"}])  # ambigu, rejeté
    rejected = frame.attrs["rejected_rows"]
    assert len(frame) == 0 and len(rejected) == 1
    assert rejected[0]["valeurs_sources"]["montant_facture"] == "1,234"
    assert rejected[0]["valeurs_sources"]["reference"] == "R9"


def test_coherence_calculs_donnees_valides():
    frame = _achats([
        {"fournisseur": "F1", "chantier": "A", "montant_commande": "10 000",
         "montant_facture": "8 000,50", "montant_paye": "3 000",
         "date_echeance": "20/12/2026"},
        {"fournisseur": "F2", "chantier": "A", "montant_commande": 5000,
         "montant_facture": 5000, "montant_paye": 5000,
         "date_echeance": "2026-12-01"}])
    due = supplier_due(frame, today=TODAY)
    assert due["total"] == 5000.50 and due["sous_30_jours"] == 5000.50
    assert due["en_retard"] == 0 and due["non_date"] == 0
    schedule = supplier_schedule(frame)
    assert schedule["amount"].sum() == 5000.50
    assert schedule.attrs["total_reste_a_payer"] == 5000.50


def test_rapport_qualite_btp():
    chantiers = preprocess_chantiers(pd.DataFrame([
        {"chantier": "A", "marche": 1000},
        {"chantier": "B", "marche": "abc"}]))
    frame = _achats([{"fournisseur": "F", "chantier": "Inconnu",
                      "montant_facture": 500}])
    report = btp_quality_report(chantiers, frame)
    resume = report["resume"]
    assert resume["lignes_importees"] == 3 and resume["lignes_rejetees"] == 1
    assert resume["factures_sans_echeance"] == 1
    assert resume["montant_non_date"] == 500
    assert resume["incoherences"] >= 1
    assert any("illisible" in a["anomalie"] for a in report["anomalies"])
    assert any("inconnu" in a["anomalie"] for a in report["anomalies"])


@pytest.mark.parametrize("value", ["1 200,50 €", "1.200,50", "1200,50",
                                   "1,200.50", "1 200"])
def test_formats_mission_acceptes(value):
    assert parse_amount(value) == pytest.approx(
        1200.0 if value == "1 200" else 1200.50)
