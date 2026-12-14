"""Lot B 1.0 : contrôle chronologique et décisions manuelles, données fictives."""
import json

import pandas as pd

from core import (decisions_from_json, decisions_to_json, invoice_key,
                  make_decision, match_invoices, preprocess_invoices)


def tx(rows):
    return pd.DataFrame({
        "counterparty": [r[0] for r in rows],
        "amount": [r[1] for r in rows],
        "date": pd.to_datetime([r[2] for r in rows]),
    })


def inv(rows):
    return pd.DataFrame({
        "client": [r[0] for r in rows],
        "amount": [r[1] for r in rows],
        "due_date": pd.to_datetime([r[2] for r in rows]),
        "status": [r[3] if len(r) > 3 else "à payer" for r in rows],
        "invoice": [r[4] if len(r) > 4 else "" for r in rows],
    })


def test_paiement_anterieur_a_emission_a_verifier():
    invoices = inv([("Alpha", 1000.0, "2026-06-01", "à payer", "F-1")])
    invoices["issue_date"] = pd.to_datetime(["2026-05-01"])
    out = match_invoices(tx([("Client Alpha", 1000.0, "2026-04-15")]), invoices)
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "a_valider"
    assert row["montant_encaisse"] == 0.0 and row["solde_restant"] == 1000.0
    assert "antérieur à l'émission" in row["paiements_a_rapprocher"][0]["motif"]


def test_paiement_tres_eloigne_echeance_a_verifier():
    # Les sondes du lot A : 2024 et 2030 ne soldent plus une facture 2026.
    for date in ("2024-01-05", "2030-01-05"):
        out = match_invoices(tx([("Client Alpha", 1000.0, date)]),
                             inv([("Alpha", 1000.0, "2026-06-01")]))
        row = out.iloc[0]
        assert row["statut_rapprochement"] == "a_valider", date
        assert row["montant_encaisse"] == 0.0
        assert "échéance" in row["paiements_a_rapprocher"][0]["motif"]


def test_fenetre_chronologique_parametrable():
    out = match_invoices(tx([("Client Alpha", 1000.0, "2025-06-01")]),
                         inv([("Alpha", 1000.0, "2026-06-01")]),
                         fenetre_avant_jours=400)
    assert out.iloc[0]["statut_rapprochement"] == "soldee"


def test_partiel_superieur_identique_multi_deja_regle_litige_consomme():
    # Partiel puis supérieur au solde : candidat, pas d'affectation.
    out = match_invoices(tx([("Client Alpha", 400.0, "2026-05-10"),
                             ("Client Alpha", 900.0, "2026-05-20")]),
                         inv([("Alpha", 1000.0, "2026-06-01")]))
    assert out.iloc[0]["montant_encaisse"] == 400.0
    assert out.iloc[0]["statut_rapprochement"] == "a_valider"
    # Identique pour deux factures : réservé, compté pour aucune.
    out = match_invoices(tx([("Client Alpha", 500.0, "2026-05-10")]),
                         inv([("Alpha", 500.0, "2026-06-01"),
                              ("Alpha", 500.0, "2026-07-01")]))
    assert list(out["statut_rapprochement"]) == ["a_valider", "a_valider"]
    assert out["montant_encaisse"].sum() == 0.0
    # Client multi-factures, paiement déjà consommé jamais réutilisé.
    out = match_invoices(tx([("Client Alpha", 300.0, "2026-05-10")]),
                         inv([("Alpha", 300.0, "2026-06-01"),
                              ("Alpha", 700.0, "2026-07-01")]))
    assert out.iloc[0]["statut_rapprochement"] == "soldee"
    assert out.iloc[1]["montant_encaisse"] == 0.0
    # Déjà partiellement réglée déclarée : préservée, restant seul rapproché.
    invoices = preprocess_invoices(pd.DataFrame({
        "Client": ["Alpha"], "Montant TTC": [1000.0],
        "Date d'échéance": ["2026-06-01"], "Montant réglé": [600.0],
        "Date d'émission": ["2026-05-01"], "Numéro": ["F-9"]}))
    out = match_invoices(tx([("Client Alpha", 400.0, "2026-05-20")]), invoices)
    row = out.iloc[0]
    assert row["montant_declare_regle"] == 600.0 and row["montant_regle"] == 1000.0
    assert row["statut_rapprochement"] == "soldee"
    # Litige : jamais rapproché automatiquement, même à date cohérente.
    out = match_invoices(tx([("Client Alpha", 1000.0, "2026-05-20")]),
                         inv([("Alpha", 1000.0, "2026-06-01", "en litige")]))
    assert out.iloc[0]["statut_rapprochement"] == "litige"
    assert out.iloc[0]["montant_encaisse"] == 0.0


def test_affectation_manuelle_candidat_chrono():
    invoices = inv([("Alpha", 1000.0, "2026-06-01", "à payer", "F-1")])
    credits = tx([("Client Alpha", 1000.0, "2024-01-05")])
    dec = [make_decision("affecter", invoice_key(invoices.iloc[0]),
                         "2024-01-05", 1000.0, "Client Alpha")]
    out = match_invoices(credits, invoices, decisions=dec)
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "soldee"
    assert row["paiements"][0]["manuel"] is True


def test_correction_affectation_erronee():
    invoices = inv([("Alpha", 1000.0, "2026-06-01", "à payer", "F-1"),
                    ("Alpha", 1000.0, "2026-08-01", "à payer", "F-2")])
    credits = tx([("Client Alpha", 1000.0, "2026-05-20")])
    # Ambigu au départ ; désaffecter F-1 puis affecter F-2 corrige le tir.
    dec = [make_decision("desaffecter", invoice_key(invoices.iloc[0]),
                         "2026-05-20", 1000.0, "Client Alpha"),
           make_decision("affecter", invoice_key(invoices.iloc[1]),
                         "2026-05-20", 1000.0, "Client Alpha")]
    out = match_invoices(credits, invoices, decisions=dec)
    assert out.iloc[1]["statut_rapprochement"] == "soldee"
    assert out["montant_encaisse"].sum() == 1000.0  # jamais deux fois


def test_rejet_candidat_et_persistance_decisions():
    invoices = inv([("Alpha", 1000.0, "2026-06-01", "à payer", "F-1")])
    credits = tx([("Client Alpha", 1000.0, "2024-01-05")])
    dec = [make_decision("rejeter", invoice_key(invoices.iloc[0]),
                         "2024-01-05", 1000.0, "Client Alpha")]
    out = match_invoices(credits, invoices, decisions=dec)
    assert out.iloc[0]["statut_rapprochement"] == "non_rapprochee"
    assert out.iloc[0]["paiements_a_rapprocher"] == []
    # Structure prête pour la sauvegarde : aller-retour JSON fidèle.
    restored = decisions_from_json(json.loads(json.dumps(decisions_to_json(dec))))
    assert restored == dec
    out2 = match_invoices(credits, invoices, decisions=restored)
    assert out2.iloc[0]["statut_rapprochement"] == "non_rapprochee"
    assert decisions_from_json([{"action": "nimporte"}, "x", None]) == []
