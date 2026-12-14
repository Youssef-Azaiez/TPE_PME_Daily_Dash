"""Lot B : rapprochement avancé des factures, données synthétiques uniquement."""
import pandas as pd

from core import match_invoices, preprocess_invoices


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


def test_paiement_integral_et_libelle():
    out = match_invoices(tx([("Client Alpha", 1000.0, "2026-01-10")]),
                         inv([("Alpha", 1000.0, "2026-01-31")]))
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "soldee" and row["statut_libelle"] == "Soldée"
    assert row["montant_initial"] == 1000.0 and row["montant_regle"] == 1000.0
    assert row["solde_restant"] == 0.0 and len(row["paiements"]) == 1


def test_plusieurs_factures_meme_client_montant_exact_prioritaire():
    # Un encaissement de 250 solde la facture de 250 plutôt que d'entamer celle de 1000.
    out = match_invoices(tx([("Client Alpha", 250.0, "2026-01-10")]),
                         inv([("Alpha", 1000.0, "2026-01-31"), ("Alpha", 250.0, "2026-01-31")]))
    assert out.iloc[1]["statut_rapprochement"] == "soldee"
    assert out.iloc[0]["statut_rapprochement"] == "non_rapprochee"
    assert out["montant_encaisse"].sum() == 250.0  # jamais compté deux fois


def test_factures_identiques_meme_client_a_verifier():
    out = match_invoices(tx([("Client Alpha", 500.0, "2026-01-10")]),
                         inv([("Alpha", 500.0, "2026-01-31"), ("Alpha", 500.0, "2026-02-28")]))
    assert list(out["statut_rapprochement"]) == ["a_valider", "a_valider"]
    assert out["montant_encaisse"].sum() == 0.0  # candidat réservé, compté pour aucune
    assert all(len(r) == 1 for r in out["paiements_a_rapprocher"])


def test_paiement_superieur_au_restant_apres_partiel():
    out = match_invoices(tx([("Client Alpha", 400.0, "2026-01-10"),
                             ("Client Alpha", 900.0, "2026-01-20")]),
                         inv([("Alpha", 1000.0, "2026-01-31")]))
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "a_valider"
    assert row["montant_encaisse"] == 400.0 and row["solde_restant"] == 600.0
    assert row["paiements_a_rapprocher"][0]["montant"] == 900.0


def test_paiement_deja_declare_dans_le_fichier():
    invoices = preprocess_invoices(pd.DataFrame({
        "Client": ["Alpha"], "Montant TTC": [1000], "Montant réglé": [250],
        "Date d'échéance": ["2026-01-31"], "Statut": ["partiellement payée"],
    }))
    assert invoices.iloc[0]["montant_initial"] == 1000.0
    assert invoices.iloc[0]["montant_declare_regle"] == 250.0
    assert invoices.iloc[0]["amount"] == 750.0
    out = match_invoices(tx([("Client Alpha", 750.0, "2026-01-10")]), invoices)
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "soldee"
    assert row["montant_encaisse"] == 750.0 and row["montant_regle"] == 1000.0
    # Sans encaissement bancaire, la part déclarée suffit au statut partiel.
    out2 = match_invoices(tx([]), invoices)
    assert out2.iloc[0]["statut_rapprochement"] == "partielle"
    assert out2.iloc[0]["solde_restant"] == 750.0


def test_encaissement_deja_affecte_pas_reutilise():
    out = match_invoices(tx([("Client Alpha", 500.0, "2026-01-10")]),
                         inv([("Alpha", 500.0, "2026-01-31"), ("Alpha", 300.0, "2026-02-28")]))
    assert out.iloc[0]["statut_rapprochement"] == "soldee"
    assert out.iloc[1]["statut_rapprochement"] == "non_rapprochee"
    assert out["montant_encaisse"].sum() == 500.0


def test_litige_jamais_rapproche_automatiquement():
    out = match_invoices(tx([("Client Alpha", 1000.0, "2026-01-10")]),
                         inv([("Alpha", 1000.0, "2026-01-31", "en litige")]))
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "litige" and row["statut_libelle"] == "Litige"
    assert not row["rapprochee"] and row["montant_encaisse"] == 0.0


def test_reference_facture_dans_le_libelle():
    out = match_invoices(tx([("VIR F-2026-1001", 800.0, "2026-01-10")]),
                         inv([("Alpha", 800.0, "2026-01-31", "à payer", "F-2026-1001")]))
    assert out.iloc[0]["statut_rapprochement"] == "soldee"


def test_non_double_comptage_global():
    credits = tx([("Client Alpha", 250.0, "2026-01-10"), ("Client Alpha", 500.0, "2026-01-20"),
                  ("Client Bravo", 700.0, "2026-01-15")])
    out = match_invoices(credits, inv([("Alpha", 1000.0, "2026-01-31"),
                                       ("Alpha", 400.0, "2026-02-28"),
                                       ("Bravo", 700.0, "2026-01-31")]))
    assert out["montant_encaisse"].sum() <= credits["amount"].sum()
    dates = [(str(p["date"]), p["montant"]) for r in out["paiements"] for p in r]
    assert len(dates) == len(set(dates))
