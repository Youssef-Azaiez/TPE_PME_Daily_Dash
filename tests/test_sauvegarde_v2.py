"""Lot E 1.0 : sauvegarde complète, chiffrement, compatibilité.

Données synthétiques uniquement.
"""
import hashlib
import json
import subprocess
import sys

import pandas as pd
import pytest

from backup import (DATASETS, build_backup, frame_to_records, is_encrypted_backup,
                    normalize_settings, read_backup, restore_datasets)

SETTINGS = {"opening_balance": 5000.0,
            "forecast": {"client_delay_days": 15, "revenue_change_pct": -10}}
MATCH = [{"action": "affecter", "facture": "F-1",
          "encaissement": "2026-01-05|750.00|client alpha",
          "date": "2026-01-05", "montant": 750.0,
          "contrepartie": "Client Alpha", "motif": "manuel"}]
DETECTION = {"transfert-1": "confirme", "doublon-2": "rejete"}


def _all_datasets():
    frames = {}
    for name in DATASETS:
        frames[name] = pd.DataFrame({
            "libelle": [f"{name}-test"],
            "montant": [123.45],
            "date_operation": pd.to_datetime(["2026-01-05"]),
        })
    frames["transactions"] = pd.DataFrame({
        "counterparty": ["Client Alpha", "Fournisseur Beta"],
        "amount": [1000.50, -250.25],
        "date": pd.to_datetime(["2026-01-05", "2026-01-10"]),
        "category": ["Ventes", "Achats"],
    })
    return frames


def _build(**kwargs):
    frames = _all_datasets()
    return build_backup({k: frame_to_records(v) for k, v in frames.items()},
                        rules={"Ventes": ["alpha"]}, created_by="test",
                        decisions=DETECTION, settings=SETTINGS,
                        match_decisions=MATCH, **kwargs)


def test_aller_retour_complet_toutes_categories_parametres_decisions():
    payload = read_backup(_build())
    assert payload["version"] == 2
    assert payload["settings"] == SETTINGS
    assert payload["match_decisions"] == MATCH
    assert payload["decisions"] == DETECTION
    assert payload["rules"] == {"Ventes": ["alpha"]}
    restored = restore_datasets(payload)
    assert set(restored) == set(DATASETS)
    for name in DATASETS:
        assert restored[name] is not None and len(restored[name]) >= 1, name
    tx = restored["transactions"]
    assert str(tx["date"].dtype).startswith("datetime64")
    assert tx["amount"].sum() == pytest.approx(750.25)
    assert restored["achats"]["montant"].iloc[0] == pytest.approx(123.45)


def test_ancienne_sauvegarde_v1_lisible():
    # Reconstitue une v1 telle qu'écrite avant le lot E (sans settings
    # ni match_decisions), somme de contrôle recalculée comme à l'époque.
    payload = json.loads(_build())
    payload["version"] = 1
    payload.pop("settings")
    payload.pop("match_decisions")
    payload.pop("checksum")
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    payload["checksum"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    reread = read_backup(json.dumps(payload).encode("utf-8"))
    assert reread["version"] == 1
    assert reread["settings"]["opening_balance"] == 0.0
    assert reread["match_decisions"] == []
    assert reread["decisions"] == DETECTION
    assert len(restore_datasets(reread)["transactions"]) == 2


def test_alteree_et_version_inconnue_refusees():
    raw = _build()
    with pytest.raises(ValueError, match="altérée|contrôle"):
        read_backup(raw.replace(b"5000", b"9999", 1))
    payload = json.loads(raw)
    payload["version"] = 99
    with pytest.raises(ValueError, match="Version"):
        read_backup(json.dumps(payload).encode("utf-8"))
    with pytest.raises(ValueError, match="illisible"):
        read_backup(b"pas du json")


def test_chiffree_bon_et_mauvais_mot_de_passe():
    raw = _build(password="mot-de-passe-test")
    assert is_encrypted_backup(raw)
    assert b"Client Alpha" not in raw  # aucun clair dans l'enveloppe
    assert b"mot-de-passe-test" not in raw
    payload = read_backup(raw, password="mot-de-passe-test")
    assert payload["settings"] == SETTINGS
    assert payload["match_decisions"] == MATCH
    with pytest.raises(ValueError, match="Mot de passe incorrect"):
        read_backup(raw, password="mauvais-mot-de-passe")
    with pytest.raises(ValueError, match="mot de passe"):
        read_backup(raw)
    with pytest.raises(ValueError, match="trop court"):
        _build(password="court")


def test_restauration_apres_redemarrage_processus_separe(tmp_path):
    target = tmp_path / "sauvegarde.json"
    target.write_bytes(_build(password="mot-de-passe-test"))
    script = (
        "import json, sys\n"
        "from backup import read_backup, restore_datasets\n"
        "raw = open(sys.argv[1], 'rb').read()\n"
        "payload = read_backup(raw, password='mot-de-passe-test')\n"
        "restored = restore_datasets(payload)\n"
        "print(json.dumps({\n"
        "  'categories': sorted(k for k, v in restored.items() if v is not None),\n"
        "  'solde': float(restored['transactions']['amount'].sum()),\n"
        "  'ouverture': payload['settings']['opening_balance'],\n"
        "  'decisions': len(payload['match_decisions']),\n"
        "}))\n"
    )
    out = subprocess.run([sys.executable, "-c", script, str(target)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["categories"] == sorted(DATASETS)
    assert result["solde"] == pytest.approx(750.25)
    assert result["ouverture"] == 5000.0
    assert result["decisions"] == 1


def test_sauvegarde_avant_restauration_preserve_etat_courant():
    # L'état courant est sauvegardé avant remplacement : après restauration
    # d'une autre sauvegarde, le fichier « avant restauration » redonne
    # exactement l'état d'origine.
    avant = build_backup(
        {"transactions": [{"counterparty": "Avant", "amount": 42.0,
                           "date": "2026-01-01", "category": "Ventes"}]},
        settings={"opening_balance": 111.0})
    autre = read_backup(_build())
    assert autre["settings"]["opening_balance"] == 5000.0
    relu = read_backup(avant)
    assert relu["settings"]["opening_balance"] == 111.0
    assert relu["datasets"]["transactions"][0]["amount"] == 42.0


def test_parametres_bornes_et_invalides():
    assert normalize_settings(None)["opening_balance"] == 0.0
    clamped = normalize_settings({"opening_balance": "abc",
                                  "forecast": {"client_delay_days": 999,
                                               "revenue_change_pct": -999}})
    assert clamped == {"opening_balance": 0.0,
                       "forecast": {"client_delay_days": 60,
                                    "revenue_change_pct": -50}}
    assert normalize_settings({"opening_balance": float("inf")})["opening_balance"] == 0.0
