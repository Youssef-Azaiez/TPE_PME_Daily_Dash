"""Lot D 1.0 : cas limites doublons/transferts, données fictives."""
import pandas as pd

from core import consolidated_transactions, find_duplicates, find_internal_transfers, kpis


def frame(rows):
    return pd.DataFrame(rows)


def tx(date, amount, party, account="A"):
    return {"date": pd.Timestamp(date), "amount": float(amount),
            "counterparty": party, "account": account}


def test_deux_transferts_identiques_ids_uniques_et_confirmation_unitaire():
    df = frame([tx("2026-01-05", -500, "Virement interne", "A"),
                tx("2026-01-05", 500, "Virement interne", "B"),
                tx("2026-01-05", -500, "Virement interne", "A"),
                tx("2026-01-05", 500, "Virement interne", "B"),
                tx("2026-01-06", 1000, "Client Z", "A")])
    tr = find_internal_transfers(df)
    assert len(tr) == 2 and tr["detection_id"].nunique() == 2
    kept = consolidated_transactions(df, tr, {tr.iloc[0]["detection_id"]: "confirme"})
    assert len(kept) == 3  # un seul transfert exclu, pas les deux
    assert kpis(kept)["net"] == kpis(df)["net"]  # solde inchangé


def test_quasi_doublon_une_seule_detection():
    df = frame([tx("2026-01-05", -200, "Fournisseur X"),
                tx("2026-01-06", -200, "Fournisseur X")])
    dups = find_duplicates(df)
    assert len(dups) == 2 and dups["detection_id"].nunique() == 1


def test_doublon_variante_forme_juridique():
    df = frame([tx("2026-01-05", -200, "FOURNISSEUR X SARL"),
                tx("2026-01-05", -200, "Fournisseur X")])
    assert len(find_duplicates(df)) == 2


def test_faux_positif_transfert_confiance_faible():
    df = frame([tx("2026-01-05", -800, "Fournisseur Y", "A"),
                tx("2026-01-05", 800, "Client Z", "B")])
    tr = find_internal_transfers(df)
    assert len(tr) == 1 and tr.iloc[0]["confiance"] == "Faible"
    # Sans validation, rien n'est exclu.
    assert len(consolidated_transactions(df, tr, {})) == 2


def test_salaires_identiques_mensuels_pas_doublons():
    df = frame([tx("2026-01-28", -2100, "Salaire employe 1"),
                tx("2026-02-28", -2100, "Salaire employe 1"),
                tx("2026-03-28", -2100, "Salaire employe 1")])
    assert find_duplicates(df).empty


def test_decision_reversible_et_stable_au_reimport():
    rows = [tx("2026-01-05", -500, "Virement interne", "A"),
            tx("2026-01-05", 500, "Virement interne", "B"),
            tx("2026-01-06", 1000, "Client Z", "A")]
    df1, df2 = frame(rows), frame(list(reversed(rows))).reset_index(drop=True)
    id1 = find_internal_transfers(df1).iloc[0]["detection_id"]
    id2 = find_internal_transfers(df2).iloc[0]["detection_id"]
    assert id1 == id2  # identifiant stable entre sessions/réimports
    tr = find_internal_transfers(df1)
    assert len(consolidated_transactions(df1, tr, {id1: "confirme"})) == 1
    assert len(consolidated_transactions(df1, tr, {id1: "rejete"})) == 3
    assert len(consolidated_transactions(df1, tr, {})) == 3
