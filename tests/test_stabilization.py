"""Tests de stabilisation : import, rapprochement, prévisions, sauvegarde."""
import math

import pandas as pd

from core import parse_amount, preprocess


def test_parse_amount_rejects_non_finite_and_bool():
    for bad in (float("inf"), float("-inf"), float("nan"), None, True, "inf", "-Infinity", "NaN", "", "abc"):
        assert math.isnan(parse_amount(bad)), bad


def test_parse_amount_french_formats():
    assert parse_amount("1 234,56 €") == 1234.56
    assert parse_amount("(1 234,56)") == -1234.56
    assert parse_amount("-2.500,00") == -2500.0
    assert parse_amount(42) == 42.0


def test_preprocess_rejects_invalid_with_reason_and_source_line():
    raw = pd.DataFrame({
        "contrepartie": ["Client A", "Client B", "", "Client C"],
        "montant": ["1 000,00", "inf", "500", "pas un nombre"],
        "date": ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"],
    })
    out = preprocess(raw)
    assert len(out) == 1 and out["amount"].iloc[0] == 1000.0
    rejected = out.attrs["rejected_rows"]
    assert len(rejected) == 3
    assert all(r["motif"] for r in rejected)
    assert {r["ligne_source"] for r in rejected} == {3, 4, 5}


def test_match_invoices_partial_payments():
    from core import match_invoices
    tx = pd.DataFrame({
        "counterparty": ["Client Alpha", "Client Alpha", "Client Alpha", "Autre"],
        "amount": [250.0, 500.0, 250.0, 1000.0],
        "date": pd.to_datetime(["2026-01-10", "2026-01-20", "2026-02-01", "2026-01-15"]),
    })
    inv = pd.DataFrame({"client": ["Alpha"], "amount": [1000.0],
                        "due_date": pd.to_datetime(["2026-01-31"])})
    out = match_invoices(tx, inv)
    row = out.iloc[0]
    assert row["rapprochee"] and row["statut_rapprochement"] == "soldee"
    assert row["montant_encaisse"] == 1000.0 and row["solde_restant"] == 0.0
    assert len(row["paiements"]) == 3


def test_match_invoices_partial_remaining_and_no_double_use():
    from core import match_invoices
    tx = pd.DataFrame({
        "counterparty": ["Client Alpha"],
        "amount": [250.0],
        "date": pd.to_datetime(["2026-01-10"]),
    })
    inv = pd.DataFrame({"client": ["Alpha", "Alpha"], "amount": [1000.0, 250.0],
                        "due_date": pd.to_datetime(["2026-01-31", "2026-01-31"])})
    out = match_invoices(tx, inv)
    # Lot B : le montant exact solde la facture de 250 en priorité ;
    # l'encaissement n'est jamais réutilisé pour l'autre facture.
    assert out.iloc[1]["statut_rapprochement"] == "soldee"
    assert out.iloc[0]["statut_rapprochement"] == "non_rapprochee"
    assert out["montant_encaisse"].sum() == 250.0


def test_match_invoices_oversized_credit_needs_manual_validation():
    from core import match_invoices
    tx = pd.DataFrame({"counterparty": ["Client Alpha"], "amount": [1500.0],
                       "date": pd.to_datetime(["2026-01-10"])})
    inv = pd.DataFrame({"client": ["Alpha"], "amount": [1000.0],
                        "due_date": pd.to_datetime(["2026-01-31"])})
    out = match_invoices(tx, inv)
    assert out.iloc[0]["statut_rapprochement"] == "a_valider"
    assert not out.iloc[0]["rapprochee"]


def test_forecast_no_double_counting_invoices():
    from core import forecast_with_schedule, preprocess
    raw = pd.DataFrame({
        "contrepartie": ["Client A"] * 3 + ["Loyer"] * 3,
        "montant": [10000, 10000, 10000, -1000, -1000, -1000],
        "date": ["2026-10-05", "2026-11-05", "2026-12-05"] * 2,
    })
    df = preprocess(raw)
    inv = pd.DataFrame({"client": ["A"], "amount": [10000.0],
                        "due_date": pd.to_datetime(["2027-01-05"])})
    fc = forecast_with_schedule(df, inv, today="2026-12-12")
    row = fc[fc["horizon_jours"] == 30].iloc[0]
    # Solde 27000, sorties -1000, entrée retenue max(10000, 10000) : pas 20000.
    assert row["solde_projete"] == 27000 - 1000 + 10000


def test_data_freshness_flags_stale():
    from core import data_freshness, preprocess
    df = preprocess(pd.DataFrame({"contrepartie": ["A"], "montant": [100],
                                  "date": ["2026-01-01"]}))
    fresh = data_freshness(df, today="2026-01-10")
    stale = data_freshness(df, today="2026-03-01")
    assert not fresh["obsolete"] and stale["obsolete"] and stale["jours"] == 59


def test_backup_roundtrip_and_integrity():
    from backup import build_backup, read_backup
    raw = build_backup({"transactions": [{"amount": 100}]}, rules={"a": ["b"]}, created_by="admin")
    payload = read_backup(raw)
    assert payload["datasets"]["transactions"] == [{"amount": 100}]
    assert payload["datasets"]["salaries"] == []
    assert payload["created_at"] and payload["rules"] == {"a": ["b"]}
    tampered = raw.replace(b"100", b"999", 1)
    try:
        read_backup(tampered)
        raise AssertionError("altération non détectée")
    except ValueError:
        pass


def test_find_duplicates_no_auto_delete():
    from core import find_duplicates, preprocess
    df = preprocess(pd.DataFrame({
        "contrepartie": ["EDF", "EDF", "Loyer"],
        "montant": [-100, -100, -500],
        "date": ["2026-01-05", "2026-01-05", "2026-01-06"],
    }))
    dup = find_duplicates(df)
    assert len(df) == 3 and len(dup) == 2 and set(dup["occurrences"]) == {2}


def test_find_internal_transfers_between_accounts():
    from core import find_internal_transfers
    df = pd.DataFrame({
        "counterparty": ["Virement interne", "Virement interne", "Client"],
        "amount": [-1000.0, 1000.0, 1000.0],
        "date": pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-06"]),
        "account": ["Principal", "Épargne", "Principal"],
    })
    out = find_internal_transfers(df)
    assert len(out) == 1 and out.iloc[0]["montant"] == 1000.0
