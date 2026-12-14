"""Lot A : restauration locale complète, données synthétiques uniquement."""
import json

import pandas as pd
import pytest

from backup import build_backup, frame_to_records, read_backup, restore_datasets
from core import kpis


def _datasets():
    return {
        "transactions": pd.DataFrame({
            "counterparty": ["Client Alpha", "Fournisseur Beta", "Client Alpha"],
            "amount": [1000.50, -250.25, 500.0],
            "date": pd.to_datetime(["2026-01-05", "2026-01-10", "2026-02-01"]),
            "category": ["Ventes", "Achats", "Ventes"],
        }),
        "factures": pd.DataFrame({
            "client": ["Client Alpha"], "amount": [750.0],
            "due_date": pd.to_datetime(["2026-03-01"]), "status": ["à payer"],
        }),
        "salaries": pd.DataFrame({
            "nom": ["Martin"], "salaire_brut": [2800.0],
            "date_entree": pd.to_datetime(["2025-09-01"]), "date_fin": [None],
        }),
        "chantiers": pd.DataFrame({
            "chantier": ["Chantier Test"], "marche": [120000.0],
            "facture": [60000.0], "encaisse": [45000.0],
            "retenue": [6000.0], "avancement": [50.0],
        }),
        "clients": pd.DataFrame({"raison_sociale": ["Client Alpha"],
                                 "delai_paiement_jours": [30]}),
        "fournisseurs": pd.DataFrame({"raison_sociale": ["Fournisseur Beta"],
                                      "delai_paiement_jours": [45]}),
        "couts_chantiers": pd.DataFrame({"chantier": ["Chantier Test"],
                                         "budget": [90000.0], "paye": [30000.0]}),
    }


def _roundtrip():
    frames = _datasets()
    raw = build_backup({k: frame_to_records(v) for k, v in frames.items()},
                       rules={"Ventes": ["alpha"]}, created_by="test")
    return frames, read_backup(raw)


def test_sauvegarde_restauration_complete_types_et_kpi():
    frames, payload = _roundtrip()
    restored = restore_datasets(payload)
    assert set(frames) <= set(restored)  # lot E : catégories BTP ajoutées
    tx = restored["transactions"]
    assert str(tx["date"].dtype).startswith("datetime64")
    assert tx["amount"].sum() == pytest.approx(frames["transactions"]["amount"].sum())
    assert kpis(tx) == kpis(frames["transactions"])
    assert restored["factures"]["amount"].iloc[0] == 750.0
    assert restored["chantiers"]["marche"].iloc[0] == 120000.0
    assert payload["rules"] == {"Ventes": ["alpha"]}


def test_restauration_apres_redemarrage_nouvelle_session():
    _, payload = _roundtrip()
    # Nouvelle session : aucun état partagé, reconstruction depuis le seul payload.
    restored = restore_datasets(json.loads(json.dumps(payload)))
    assert len(restored["transactions"]) == 3
    assert restored["salaries"]["nom"].iloc[0] == "Martin"


def test_sauvegarde_alteree_refusee():
    raw = build_backup({"transactions": [{"amount": 100}]})
    tampered = raw.replace(b"100", b"999", 1)
    with pytest.raises(ValueError, match="altérée|contrôle"):
        read_backup(tampered)


def test_version_inconnue_refusee():
    payload = json.loads(build_backup({"transactions": []}))
    payload["version"] = 99
    with pytest.raises(ValueError, match="Version"):
        read_backup(json.dumps(payload).encode())


def test_donnees_manquantes_tolerees():
    payload = read_backup(build_backup({"transactions": [{"amount": 10}]}))
    restored = restore_datasets(payload)
    assert restored["factures"] is None
    assert restored["clients"] is None
    assert len(restored["transactions"]) == 1


def test_dates_et_valeurs_nulles():
    _, payload = _roundtrip()
    restored = restore_datasets(payload)
    salaries = restored["salaries"]
    assert str(salaries["date_entree"].dtype).startswith("datetime64")
    assert pd.isna(salaries["date_fin"].iloc[0])
    records = frame_to_records(pd.DataFrame({"amount": [float("nan"), 5.0]}))
    assert records[0]["amount"] is None and records[1]["amount"] == 5.0
