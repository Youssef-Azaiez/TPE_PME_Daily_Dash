"""Lot H 1.0 : dirigeant, filtres transversaux, garantie prévisions.

Données synthétiques uniquement. Garantie centrale prouvée ici : un filtre
d'affichage ne modifie jamais le solde ni la prévision 13 semaines
globaux, et la vue filtrée le dit explicitement.
"""
import pandas as pd

from dashboard import (active_filters, apply_cross_filters, executive_dashboard,
                       filter_notice, notifications)
from tests.test_dashboard import TODAY, achats, chantiers, costs, invoices, transactions

FILTRE_CLIENT_B = {"client": ["Client B"]}


def test_filtre_ne_modifie_jamais_prevision_globale():
    global_dash = executive_dashboard(
        transactions(), invoices(), None, achats(), chantiers(), costs(),
        opening_balance=1000.0, today=TODAY)
    filtered = executive_dashboard(
        transactions(), invoices(), None, achats(), chantiers(), costs(),
        opening_balance=1000.0, today=TODAY, filters=FILTRE_CLIENT_B)
    # Prévision et solde strictement identiques, filtre ou non.
    assert filtered["prevision_13_semaines"] == global_dash["prevision_13_semaines"]
    assert filtered["solde_tresorerie"] == global_dash["solde_tresorerie"]
    assert filtered["autonomie_mois"] == global_dash["autonomie_mois"]
    # Mais les cartes de sélection sont bien filtrées, et dites comme telles.
    assert filtered["factures_clients_impayees"]["montant"] == 0.0
    assert global_dash["factures_clients_impayees"]["montant"] == 3000.0
    assert filtered["vue_filtree"] is True
    assert "Vue filtrée" in filtered["notice_filtres"]
    assert "données complètes" in filtered["notice_filtres"]
    assert global_dash["vue_filtree"] is False
    assert global_dash["notice_filtres"] is None


def test_alerte_tresorerie_globale_malgre_filtre():
    # Même en filtrant tout le reste, l'alerte de trésorerie prévisionnelle
    # négative est calculée sur les données complètes.
    alerts = notifications(
        transactions(), invoices(), None, achats(), chantiers(), costs(),
        opening_balance=-20000.0, today=TODAY,
        filters={"client": ["Client B"], "fournisseur": ["Personne"]})
    types = [a["type"] for a in alerts]
    assert "Trésorerie prévisionnelle négative" in types
    assert "Facture client en retard" not in types  # sélection filtrée
    assert filter_notice({"client": ["Client B"]}) is not None
    assert filter_notice({}) is None
    assert active_filters({"periode": ("2026-01-01", "2026-01-31"),
                           "client": []}) == ["période 2026-01-01 → 2026-01-31"]


def test_dirigeant_solde_ouverture_et_situation_chantiers():
    dash = executive_dashboard(
        transactions(), invoices(), None, achats(), chantiers(), costs(),
        opening_balance=1000.0, today=TODAY)
    assert dash["solde_ouverture"] == 1000.0
    situation = dash["situation_chantiers"]
    assert situation["nombre"] == 1
    assert situation["marche_total"] == 100000.0
    assert situation["reste_a_facturer"] == 40000.0
    assert situation["reste_a_encaisser"] == 20000.0
    assert situation["tresorerie_bloquee"] == 23000.0
    assert executive_dashboard(transactions(), today=TODAY)["situation_chantiers"] is None


def test_jeux_vides_renseignes_zero_pas_inconnu():
    dash = executive_dashboard(
        None, invoices().iloc[0:0], None, achats().iloc[0:0],
        chantiers().iloc[0:0], None, today=TODAY)
    assert dash["solde_tresorerie"] == 0.0
    assert dash["factures_clients_impayees"]["montant"] == 0.0
    assert dash["factures_fournisseurs_a_payer"]["total"] == 0.0
    assert dash["situation_chantiers"]["nombre"] == 0
    assert dash["masse_salariale_estimee"] is None  # non fourni : inconnu


def test_impaye_partiel_au_solde_restant():
    inv = invoices()
    inv["solde_restant"] = [500.0, 1500.0]
    dash = executive_dashboard(transactions(), inv, today=TODAY)
    assert dash["factures_clients_impayees"]["montant"] == 500.0
    messages = [a["message"] for a in notifications(None, inv, today=TODAY)]
    assert any("500 €" in m for m in messages)
    assert not any("3 000" in m for m in messages)


def test_filtres_periode_casse_accents_et_achat_commande():
    # Période achats = date de commande (novembre), pas l'échéance (décembre).
    assert len(apply_cross_filters(
        achats(), {"periode": ("2026-11-01", "2026-11-30")})) == 1
    assert len(apply_cross_filters(
        achats(), {"periode": ("2026-12-01", "2026-12-31")})) == 0
    # Casse et accents ignorés, comme la cohérence inter-modules du lot G.
    assert len(apply_cross_filters(invoices(), {"client": ["client a"]})) == 1
    assert len(apply_cross_filters(
        transactions(), {"categorie": ["encaissements clients"]})) == 1
    assert len(apply_cross_filters(invoices(), {"statut": ["À PAYER"]})) == 2


def test_achat_echeance_lointaine_pas_d_alerte():
    lointain = achats()
    lointain["date_echeance"] = pd.to_datetime(["2028-01-01"])
    types = [a["type"] for a in notifications(None, None, None, lointain, today=TODAY)]
    assert "Facture fournisseur à payer" not in types
    proche = achats()  # échéance dépassée : alerte justifiée
    types = [a["type"] for a in notifications(None, None, None, proche, today=TODAY)]
    assert "Facture fournisseur à payer" in types
