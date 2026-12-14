"""Lot C : doublons, transferts internes, validation manuelle."""
import pandas as pd

from backup import build_backup, read_backup
from core import consolidated_transactions, find_duplicates, find_internal_transfers, kpis


def frame(rows):
    df = pd.DataFrame(rows, columns=["date", "counterparty", "amount", "account"])
    df["date"] = pd.to_datetime(df["date"])
    df["category"] = "Divers"
    return df


def test_doublon_exact_confiance_elevee():
    df = frame([("2026-01-05", "Client A", 500, "courant"),
                ("2026-01-05", "Client A", 500, "courant"),
                ("2026-01-06", "Client B", 300, "courant")])
    dups = find_duplicates(df)
    assert len(dups) == 2 and set(dups["confiance"]) == {"Élevée"}
    assert dups["detection_id"].nunique() == 1


def test_quasi_doublon_dates_proches():
    df = frame([("2026-01-05", "Client A", 500, "courant"),
                ("2026-01-06", "Client A", 500, "courant")])
    dups = find_duplicates(df)
    assert len(dups) == 2 and set(dups["confiance"]) == {"Moyenne"}


def test_faux_positif_meme_montant_clients_differents():
    df = frame([("2026-01-05", "Client A", 500, "courant"),
                ("2026-01-05", "Client B", 500, "courant")])
    assert find_duplicates(df).empty
    assert find_internal_transfers(df).empty  # même compte, pas un transfert


def transfer_frame():
    return frame([("2026-01-05", "Virement interne", -1000, "courant"),
                  ("2026-01-05", "Virement interne", 1000, "epargne"),
                  ("2026-01-07", "Client A", 2000, "courant")])


def test_transfert_intercomptes_detecte():
    tr = find_internal_transfers(transfer_frame())
    assert len(tr) == 1
    row = tr.iloc[0]
    assert row["compte_debit"] == "courant" and row["compte_credit"] == "epargne"
    assert row["montant"] == 1000 and row["confiance"] == "Élevée"


def test_exclusion_seulement_apres_validation_et_reversible():
    df, tr = transfer_frame(), find_internal_transfers(transfer_frame())
    tid = tr.iloc[0]["detection_id"]
    assert kpis(consolidated_transactions(df, tr, {}))["received"] == 3000
    assert kpis(consolidated_transactions(df, tr, {tid: "rejete"}))["received"] == 3000
    confirmed = consolidated_transactions(df, tr, {tid: "confirme"})
    assert kpis(confirmed)["received"] == 2000 and kpis(confirmed)["spent"] == 0
    # Réversibilité : retirer la décision réintègre les deux jambes.
    assert len(consolidated_transactions(df, tr, {})) == 3
    assert len(df) == 3  # aucune suppression dans les données source


def test_decisions_conservees_dans_sauvegarde():
    raw = build_backup({}, {}, "test", decisions={"trf-x": "confirme"})
    assert read_backup(raw)["decisions"] == {"trf-x": "confirme"}
