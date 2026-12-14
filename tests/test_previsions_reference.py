"""Lot C 1.0 : prévisions sur jeux de référence calculés à la main, synthétiques.

Cas de référence : aujourd'hui 14/12/2026, historique +1 200 € et -600 €
le 02/11/2026 (6 semaines observées), solde d'ouverture 1 000 €.
Donc moyenne encaissements 200 €/sem., décaissements -100 €/sem.,
solde actuel 1 600 €, flux net +100 €/sem. sans échéance connue.
"""
import pandas as pd

from btp import supplier_schedule
from core import (find_internal_transfers, forecast_breakdown, forecast_scenarios,
                  forecast_with_schedule, weekly_forecast, weekly_forecast_with_payroll)

TODAY = "2026-12-14"


def _ref():
    return pd.DataFrame({
        "date": pd.to_datetime(["2026-11-02", "2026-11-02"]),
        "counterparty": ["Client Alpha", "Fournisseur Beta"],
        "amount": [1200.0, -600.0],
        "category": ["Encaissements clients", "Achats"],
        "account": ["principal", "principal"],
    })


def test_solde_projete_exact_semaine_par_semaine():
    weekly = weekly_forecast(_ref(), weeks=3, today=TODAY, opening_balance=1000.0)
    assert list(weekly["encaissement_retenu"]) == [200.0, 200.0, 200.0]
    assert list(weekly["decaissement_retenu"]) == [-100.0, -100.0, -100.0]
    assert list(weekly["solde_projete"]) == [1700.0, 1800.0, 1900.0]


def test_facture_a_echoir_comptee_une_fois():
    inv = pd.DataFrame({"client": ["Client Gamma"], "amount": [500.0],
                        "due_date": pd.to_datetime(["2026-12-23"])})  # semaine 2
    weekly = weekly_forecast(_ref(), inv, weeks=3, today=TODAY, opening_balance=1000.0)
    # Semaine 2 : max(moyenne 200, facture 500) = 500, jamais 700.
    assert list(weekly["factures_a_echoir"]) == [0.0, 500.0, 0.0]
    assert list(weekly["solde_projete"]) == [1700.0, 2100.0, 2200.0]


def test_facture_en_retard_attendue_semaine_1_jamais_omise():
    inv = pd.DataFrame({"client": ["Client Gamma"], "amount": [500.0],
                        "due_date": pd.to_datetime(["2026-12-01"])})  # déjà en retard
    weekly = weekly_forecast(_ref(), inv, weeks=2, today=TODAY, opening_balance=1000.0)
    assert list(weekly["factures_a_echoir"]) == [500.0, 0.0]
    assert list(weekly["solde_projete"]) == [2000.0, 2100.0]
    scheduled = forecast_with_schedule(_ref(), inv, horizons=(30,), today=TODAY)
    assert scheduled["encaissements_attendus"].iloc[0] == 500.0


def test_facture_deja_encaissee_aucun_double_comptage():
    inv = pd.DataFrame({"client": ["Client Gamma"], "amount": [500.0],
                        "due_date": pd.to_datetime(["2026-12-21"]),
                        "statut_rapprochement": ["soldee"], "solde_restant": [0.0],
                        "montant_regle": [500.0]})
    weekly = weekly_forecast(_ref(), inv, weeks=2, today=TODAY, opening_balance=1000.0)
    assert list(weekly["solde_projete"]) == [1700.0, 1800.0]  # comme sans facture


def test_echeance_fournisseur_incluse_une_fois():
    supplier = pd.DataFrame({"date": pd.to_datetime(["2026-12-23"]), "amount": [800.0]})
    weekly = weekly_forecast(_ref(), weeks=3, today=TODAY, opening_balance=1000.0,
                             supplier_payments=supplier)
    # Semaine 2 : min(moyenne -100, échéance -800) = -800, jamais -900.
    assert list(weekly["factures_fournisseurs_a_echoir"]) == [0.0, 800.0, 0.0]
    assert list(weekly["decaissement_retenu"]) == [-100.0, -800.0, -100.0]
    assert list(weekly["solde_projete"]) == [1700.0, 1100.0, 1200.0]


def test_echeancier_fournisseur_depuis_achats():
    achats = pd.DataFrame({
        "fournisseur": ["Fournisseur Beta", "Fournisseur Delta"],
        "montant_commande": [1000.0, 500.0], "montant_livre": [1000.0, 500.0],
        "montant_facture": [1000.0, 500.0], "montant_paye": [200.0, 500.0],
        "date_echeance": ["2026-12-23", "2026-12-23"], "chantier": ["A", "A"],
        "statut": ["facture", "paye"],
    })
    schedule = supplier_schedule(achats)
    assert schedule["amount"].sum() == 800.0  # seule la facture non réglée
    assert supplier_schedule(None) is None


def test_transfert_interne_valide_exclu_des_flux():
    df = pd.concat([_ref(), pd.DataFrame({
        "date": pd.to_datetime(["2026-12-10", "2026-12-10"]),
        "counterparty": ["Virement interne", "Virement interne"],
        "amount": [-5000.0, 5000.0], "category": ["Virements", "Virements"],
        "account": ["principal", "secondaire"],
    })], ignore_index=True)
    transfers = find_internal_transfers(df)
    assert len(transfers) == 1
    decisions = {transfers["detection_id"].iloc[0]: "confirme"}
    weekly = weekly_forecast(df, weeks=3, today=TODAY, opening_balance=1000.0,
                             transfers=transfers, transfer_decisions=decisions)
    # Identique au cas de référence : moyennes et solde non faussés.
    assert list(weekly["solde_projete"]) == [1700.0, 1800.0, 1900.0]
    breakdown = forecast_breakdown(df, today=TODAY, transfers=transfers,
                                   transfer_decisions=decisions)
    flux9 = breakdown["transferts_internes_valides_exclus"]
    assert flux9["nombre"] == 1 and flux9["montant"] == 5000.0
    # Sans validation, rien n'est exclu.
    unvalidated = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=1000.0,
                                  transfers=transfers, transfer_decisions={})
    # Les jambes gonflent les moyennes brutes (net inchangé, flux faussés).
    assert unvalidated["encaissement_retenu"].iloc[0] > 1000.0
    assert weekly["encaissement_retenu"].iloc[0] == 200.0


def test_paie_programmee_exacte_non_double_comptee():
    df = pd.concat([_ref(), pd.DataFrame({
        "date": pd.to_datetime(["2026-11-28"]), "counterparty": ["Paie"],
        "amount": [-1420.0], "category": ["Salaires et charges sociales"],
        "account": ["principal"],
    })], ignore_index=True)
    employees = pd.DataFrame({"salaire_brut": [1000.0], "salaire_net": [780.0]})
    weekly = weekly_forecast_with_payroll(df, employees=employees, weeks=3,
                                          today=TODAY, opening_balance=1000.0)
    # Coût employeur 1 000 x 1,42 = 1 420 € le 28/12, semaine 3.
    # Solde actuel : 1 000 + 1 200 - 600 - 1 420 = 180 €.
    # Moyennes hors paie : +200 / -100 par semaine (6 semaines observées).
    assert list(weekly["paie_programmee"]) == [0.0, 0.0, -1420.0]
    assert list(weekly["solde_projete"]) == [280.0, 380.0, -940.0]


def test_scenarios_ordonnes_hypotheses_sans_garantie():
    supplier = pd.DataFrame({"date": pd.to_datetime(["2026-12-23"]), "amount": [800.0]})
    scenarios = forecast_scenarios(_ref(), None, None, weeks=13, today=TODAY,
                                   opening_balance=1000.0, supplier_payments=supplier)
    prudent = scenarios["prudent"]["prevision"]["solde_projete"]
    realiste = scenarios["realiste"]["prevision"]["solde_projete"]
    optimiste = scenarios["optimiste"]["prevision"]["solde_projete"]
    assert (prudent <= realiste).all() and (realiste <= optimiste).all()
    for name in ("prudent", "realiste", "optimiste"):
        assert "fournisseur" in scenarios[name]["hypotheses"]
    assert "garantis" in scenarios["mention"]


def test_donnees_vides_solde_ouverture_seul():
    empty = _ref().iloc[0:0]
    weekly = weekly_forecast(empty, weeks=2, today=TODAY, opening_balance=5000.0)
    assert list(weekly["solde_projete"]) == [5000.0, 5000.0]
    scenarios = forecast_scenarios(empty, today=TODAY, opening_balance=5000.0)
    assert scenarios["realiste"]["solde_final_estime"] == 5000.0
