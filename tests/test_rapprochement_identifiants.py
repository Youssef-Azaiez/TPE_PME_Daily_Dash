"""Lot 1 (nouvelle série) : identifiants de rapprochement, scénarios A-J.

Données 100 % synthétiques. Chaque scénario de la mission a son test.
"""
import json

import pandas as pd

from backup import build_backup, frame_to_records, read_backup, restore_datasets
from core import (assign_invoice_ids, assign_transaction_ids, credit_key,
                  decisions_from_json, decisions_to_json, invoice_key,
                  make_decision, match_invoices, merge_accounts, preprocess,
                  preprocess_invoices)


def bank(rows, account=None):
    frame = pd.DataFrame({
        "Contrepartie": [r[0] for r in rows],
        "Montant": [r[1] for r in rows],
        "Date": [r[2] for r in rows],
    })
    if account:
        frame["Compte"] = account
    return frame


def invoices(rows):
    return preprocess_invoices(pd.DataFrame({
        "Client": [r[0] for r in rows],
        "Montant TTC": [r[1] for r in rows],
        "Date d'échéance": [r[2] for r in rows],
        "Numéro": [r[3] if len(r) > 3 else "" for r in rows],
    }))


def tx(rows):
    return assign_transaction_ids(pd.DataFrame({
        "counterparty": [r[0] for r in rows],
        "amount": [r[1] for r in rows],
        "date": pd.to_datetime([r[2] for r in rows]),
        "account": [r[3] if len(r) > 3 else "" for r in rows],
    }), force=True)


# --- A : deux comptes, opérations identiques, identifiants distincts ---
def test_a_deux_comptes_identifiants_distincts():
    frames = {name: bank([("Client Alpha", 1000.0, "2026-12-05")])
              for name in ("Compte A", "Compte B")}
    merged = merge_accounts(frames)
    ids = list(merged["transaction_id"])
    assert len(set(ids)) == 2
    assert "compte a" in ids[0] and "compte b" in ids[1]
    assert credit_key("2026-12-05", 1000, "Client Alpha", account="Compte A") != \
        credit_key("2026-12-05", 1000, "Client Alpha", account="Compte B")
    # Rejeter l'encaissement du compte A ne bloque plus celui du compte B.
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1")])
    row_a = merged[merged["account"] == "Compte A"].iloc[0]
    dec = [make_decision("rejeter", invoice_key(inv.iloc[0]), row_a["date"],
                         row_a["amount"], row_a["counterparty"],
                         account="Compte A", transaction_id=row_a["transaction_id"])]
    out = match_invoices(merged, inv, decisions=dec)
    assert out.iloc[0]["statut_rapprochement"] == "soldee"
    assert out.iloc[0]["paiements"][0]["compte"] == "Compte B"


def test_reference_source_prioritaire_et_stable():
    raw = bank([("Client Alpha", 1000.0, "2026-12-05"),
                ("Client Alpha", 1000.0, "2026-12-05")], account="Compte A")
    raw["Référence opération"] = ["OP-001", "OP-002"]
    out = preprocess(raw)
    assert list(out["transaction_id"]) == ["txref:compte a|op-001",
                                           "txref:compte a|op-002"]


def test_occurrences_identiques_meme_compte_distinctes():
    out = preprocess(bank([("Client Alpha", 500.0, "2026-12-05")] * 2,
                          account="Compte A"))
    assert len(set(out["transaction_id"])) == 2
    assert out["transaction_id"].iloc[1].endswith("#2")


# --- B : réimport du même fichier, identifiants et décisions conservés ---
def test_b_reimport_memes_identifiants_decisions_conservees():
    raw = bank([("Client Alpha", 1500.0, "2026-12-05")], account="Compte A")
    first, second = preprocess(raw), preprocess(raw.copy())
    assert list(first["transaction_id"]) == list(second["transaction_id"])
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1")])
    credit = first.iloc[0]
    dec = [make_decision("affecter", invoice_key(inv.iloc[0]), credit["date"],
                         credit["amount"], credit["counterparty"],
                         account="Compte A",
                         transaction_id=credit["transaction_id"])]
    restored = decisions_from_json(json.loads(json.dumps(decisions_to_json(dec))))
    out = match_invoices(second, inv, decisions=restored)
    assert out.iloc[0]["statut_rapprochement"] == "soldee"
    assert out.iloc[0]["montant_encaisse"] == 1000.0


# --- C : même client/échéance/montant, références différentes ---
def test_c_factures_references_differentes_distinctes():
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1"),
                    ("Alpha", 1000.0, "2026-12-31", "F-2")])
    assert len(set(inv["invoice_id"])) == 2
    assert not inv["invoice_id"].str.contains("#").any()


# --- D : factures sans référence, aucune fusion injustifiée ---
def test_d_factures_sans_reference_pas_de_fusion():
    # Montants différents : identifiants distincts, rapprochement par montant.
    inv = invoices([("Alpha", 1000.0, "2026-12-31"),
                    ("Alpha", 2000.0, "2026-12-31")])
    assert len(set(inv["invoice_id"])) == 2
    out = match_invoices(tx([("Client Alpha", 2000.0, "2026-12-05")]), inv)
    assert out.iloc[1]["statut_rapprochement"] == "soldee"
    assert out.iloc[0]["montant_encaisse"] == 0.0
    # Strictement indiscernables : collision signalée, aucun choix
    # automatique même pour un partiel, validation manuelle possible.
    twins = invoices([("Alpha", 1000.0, "2026-12-31"),
                      ("Alpha", 1000.0, "2026-12-31")])
    assert len(set(twins["invoice_id"])) == 2
    credits = tx([("Client Alpha", 400.0, "2026-12-05")])
    out = match_invoices(credits, twins)
    assert list(out["statut_rapprochement"]) == ["a_valider", "a_valider"]
    assert out["montant_encaisse"].sum() == 0.0
    assert out["collision_identifiant"].all()
    assert all("Collision" in a for alertes in out["alertes_rapprochement"]
               for a in alertes)
    credit = credits.iloc[0]
    dec = [make_decision("affecter", invoice_key(twins.iloc[1]), credit["date"],
                         credit["amount"], credit["counterparty"],
                         transaction_id=credit["transaction_id"])]
    out = match_invoices(credits, twins, decisions=dec)
    assert out.iloc[1]["montant_encaisse"] == 400.0
    assert out.iloc[0]["montant_encaisse"] == 0.0


# --- E : paiement partiel ---
def test_e_paiement_partiel():
    out = match_invoices(tx([("Client Alpha", 800.0, "2026-12-05")]),
                         invoices([("Alpha", 2000.0, "2026-12-31", "F-1")]))
    row = out.iloc[0]
    assert row["solde_restant"] == 1200.0
    assert row["statut_rapprochement"] == "partielle"


# --- F : plusieurs paiements, soldée une fois, sans double comptage ---
def test_f_plusieurs_paiements_sans_double_comptage():
    out = match_invoices(
        tx([("Client Alpha", 800.0, "2026-12-05"),
            ("Client Alpha", 1200.0, "2026-12-20")]),
        invoices([("Alpha", 2000.0, "2026-12-31", "F-1")]))
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "soldee"
    assert row["montant_encaisse"] == 2000.0 and row["solde_restant"] == 0.0
    assert len(row["paiements"]) == 2


# --- G : même transaction, deux factures, jamais plus que disponible ---
def test_g_affectation_multiple_plafonnee_au_disponible():
    credits = tx([("Client Alpha", 1500.0, "2026-12-05", "Compte A")])
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1"),
                    ("Alpha", 1000.0, "2027-01-31", "F-2")])
    credit = credits.iloc[0]
    dec = [make_decision("affecter", invoice_key(inv.iloc[i]), credit["date"],
                         credit["amount"], credit["counterparty"],
                         account="Compte A",
                         transaction_id=credit["transaction_id"])
           for i in (0, 1)]
    out = match_invoices(credits, inv, decisions=dec)
    # 1 000 € à F-1, puis seulement les 500 € restants à F-2.
    assert list(out["montant_encaisse"]) == [1000.0, 500.0]
    assert out["montant_encaisse"].sum() == 1500.0
    assert out.iloc[1]["solde_restant"] == 500.0
    # Troisième affectation de la même transaction : plus rien de disponible.
    inv3 = invoices([("Alpha", 1000.0, "2026-12-31", "F-1"),
                     ("Alpha", 1000.0, "2027-01-31", "F-2"),
                     ("Alpha", 1000.0, "2027-02-28", "F-3")])
    dec3 = dec + [make_decision("affecter", invoice_key(inv3.iloc[2]),
                                credit["date"], credit["amount"],
                                credit["counterparty"], account="Compte A",
                                transaction_id=credit["transaction_id"])]
    out = match_invoices(credits, inv3, decisions=dec3)
    assert out["montant_encaisse"].sum() == 1500.0
    assert out.iloc[2]["montant_encaisse"] == 0.0
    assert any("déjà affecté" in a for a in out.iloc[2]["alertes_rapprochement"])


# --- H : décision persistante via sauvegarde/restauration complète ---
def test_h_decision_persistante_sauvegarde_restauration():
    merged = merge_accounts({
        name: bank([("Client Alpha", 1000.0, "2026-12-05")])
        for name in ("Compte A", "Compte B")})
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1")])
    row_b = merged[merged["account"] == "Compte B"].iloc[0]
    dec = [make_decision("affecter", invoice_key(inv.iloc[0]), row_b["date"],
                         row_b["amount"], row_b["counterparty"],
                         account="Compte B",
                         transaction_id=row_b["transaction_id"])]
    raw = build_backup(
        {"transactions": frame_to_records(merged),
         "factures": frame_to_records(inv)},
        match_decisions=decisions_to_json(dec))
    restored = restore_datasets(read_backup(raw))
    payload = read_backup(raw)
    out = match_invoices(restored["transactions"], restored["factures"],
                         decisions=decisions_from_json(payload["match_decisions"]))
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "soldee"
    assert row["paiements"][0]["compte"] == "Compte B"
    assert row["paiements"][0]["transaction_id"] == row_b["transaction_id"]


# --- I : rejet et désaffectation sans effet de bord ---
def test_i_rejet_desaffectation_sans_effet_de_bord():
    credits = tx([("Client Alpha", 1000.0, "2026-12-05", "Compte A"),
                  ("Client Alpha", 1000.0, "2026-12-05", "Compte B")])
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1"),
                    ("Alpha", 1000.0, "2027-01-31", "F-2")])
    credit_a = credits.iloc[0]
    # Rejeter A pour F-1 : F-1 peut encore prendre B, F-2 reste intacte.
    dec = [make_decision("rejeter", invoice_key(inv.iloc[0]), credit_a["date"],
                         credit_a["amount"], credit_a["counterparty"],
                         account="Compte A",
                         transaction_id=credit_a["transaction_id"])]
    out = match_invoices(credits, inv, decisions=dec)
    # A rejeté pour F-1 reste utilisable par F-2 ; B, pouvant solder les
    # deux factures, est réservé « à vérifier » pour F-1, compté pour aucune.
    assert out.iloc[1]["paiements"][0]["compte"] == "Compte A"
    assert out.iloc[0]["montant_encaisse"] == 0.0
    assert out.iloc[0]["paiements_a_rapprocher"][0]["compte"] == "Compte B"
    # Désaffecter A de F-1 uniquement : A reste disponible pour F-2.
    dec = [make_decision("desaffecter", invoice_key(inv.iloc[0]),
                         credit_a["date"], credit_a["amount"],
                         credit_a["counterparty"], account="Compte A",
                         transaction_id=credit_a["transaction_id"])]
    out = match_invoices(credits, inv, decisions=dec)
    # Même garantie : A désaffecté de F-1 reste disponible et solde F-2,
    # B reste candidat à vérifier pour F-1, rien d'autre n'est touché.
    assert out.iloc[1]["paiements"][0]["compte"] == "Compte A"
    assert out.iloc[0]["montant_encaisse"] == 0.0
    assert out.iloc[0]["paiements_a_rapprocher"][0]["compte"] == "Compte B"


# --- J : encaissement excédentaire signalé, solde jamais négatif ---
def test_j_encaissement_excedentaire_signale():
    credits = tx([("Client Alpha", 1500.0, "2026-12-05", "Compte A")])
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1")])
    credit = credits.iloc[0]
    dec = [make_decision("affecter", invoice_key(inv.iloc[0]), credit["date"],
                         credit["amount"], credit["counterparty"],
                         account="Compte A",
                         transaction_id=credit["transaction_id"])]
    out = match_invoices(credits, inv, decisions=dec)
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "soldee"
    assert row["montant_encaisse"] == 1000.0  # plafonné au dû, pas 1 500
    assert row["solde_restant"] == 0.0
    assert row["paiements"][0]["excedent"] == 500.0
    assert any("Trop-perçu" in a and "500.00" in a
               for a in row["alertes_rapprochement"])
    # Sans décision, l'excédentaire reste candidat, jamais affecté d'office.
    out = match_invoices(credits, inv)
    assert out.iloc[0]["statut_rapprochement"] == "a_valider"
    assert out.iloc[0]["montant_encaisse"] == 0.0


def test_facture_soldee_ne_recoit_plus_de_paiement():
    credits = tx([("Client Alpha", 1000.0, "2026-12-05", "Compte A"),
                  ("Client Alpha", 500.0, "2026-12-06", "Compte A")])
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1")])
    second = credits.iloc[1]
    dec = [make_decision("affecter", invoice_key(inv.iloc[0]), second["date"],
                         second["amount"], second["counterparty"],
                         account="Compte A",
                         transaction_id=second["transaction_id"])]
    out = match_invoices(credits, inv, decisions=dec)
    row = out.iloc[0]
    # Affectation manuelle de 500 € ; l'encaissement de 1 000 €, supérieur
    # au solde restant de 500 €, reste candidat et n'est pas forcé.
    assert row["montant_encaisse"] == 500.0 and row["solde_restant"] == 500.0
    assert row["statut_rapprochement"] == "a_valider"
    # Facture soldée par une première décision : la seconde est ignorée
    # et signalée, aucun nouveau paiement n'est affecté.
    first = credits.iloc[0]
    dec = [make_decision("affecter", invoice_key(inv.iloc[0]), first["date"],
                         first["amount"], first["counterparty"],
                         account="Compte A",
                         transaction_id=first["transaction_id"]),
           make_decision("affecter", invoice_key(inv.iloc[0]), second["date"],
                         second["amount"], second["counterparty"],
                         account="Compte A",
                         transaction_id=second["transaction_id"])]
    out = match_invoices(credits, inv, decisions=dec)
    row = out.iloc[0]
    assert row["montant_encaisse"] == 1000.0 and row["solde_restant"] == 0.0
    assert any("déjà soldée" in a for a in row["alertes_rapprochement"])


# --- Compatibilité : anciennes décisions (clés sans compte/client) ---
def test_anciennes_decisions_non_ambigues_appliquees():
    credits = tx([("Client Alpha", 1000.0, "2024-01-05")])
    inv = invoices([("Alpha", 1000.0, "2026-06-01", "F-1")])
    legacy = [{"action": "affecter", "facture": "ref:f-1",
               "encaissement": "2024-01-05|1000.00|client alpha",
               "date": "2024-01-05", "montant": 1000.0,
               "contrepartie": "Client Alpha", "motif": ""}]
    out = match_invoices(credits, inv, decisions=legacy)
    assert out.iloc[0]["statut_rapprochement"] == "soldee"


def test_ancienne_decision_ambigue_appliquee_a_aucune():
    # Deux comptes, ancienne clé sans compte : impossible de savoir
    # lequel était visé, la décision ne doit toucher ni l'un ni l'autre.
    merged = merge_accounts({
        name: bank([("Client Alpha", 1500.0, "2026-12-05")])
        for name in ("Compte A", "Compte B")})
    inv = invoices([("Alpha", 1000.0, "2026-12-31", "F-1")])
    legacy = [{"action": "affecter", "facture": "ref:f-1",
               "encaissement": "2026-12-05|1500.00|client alpha",
               "date": "2026-12-05", "montant": 1500.0,
               "contrepartie": "Client Alpha", "motif": ""}]
    out = match_invoices(merged, inv, decisions=legacy)
    # Aucune affectation manuelle ; l'automatique réserve en à vérifier.
    assert out.iloc[0]["montant_encaisse"] == 0.0
    assert out.iloc[0]["statut_rapprochement"] == "a_valider"
    assert all(not p.get("manuel") for p in out.iloc[0]["paiements"])


def test_assign_ids_conserve_identifiants_restaures():
    frame = tx([("Client Alpha", 1000.0, "2026-12-05", "Compte A")])
    again = assign_transaction_ids(frame)
    assert list(again["transaction_id"]) == list(frame["transaction_id"])
    inv = assign_invoice_ids(invoices([("Alpha", 1000.0, "2026-12-31", "F-1")]))
    assert inv["invoice_id"].iloc[0].startswith("facture:alpha|ref:f-1")
