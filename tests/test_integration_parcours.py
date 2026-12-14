"""Lot I 1.0 : parcours complet import -> rapprochement -> prévisions ->
sauvegarde (claire et chiffrée) -> redémarrage en processus séparé ->
restauration -> résultats identiques. Données fictives uniquement.
"""
import json
import subprocess
import sys
import textwrap

import pandas as pd

from backup import build_backup, frame_to_records, read_backup, restore_datasets
from core import (decisions_from_json, invoice_key, kpis, make_decision,
                  match_invoices, preprocess, preprocess_invoices,
                  weekly_forecast)

TODAY = "2026-01-26"
SETTINGS = {"opening_balance": 1000.0,
            "forecast": {"client_delay_days": 0, "revenue_change_pct": 0}}
PASSWORD = "mot-de-passe-test-1.0"  # fictif, test uniquement


def _import_parcours():
    """Étapes 1-2 du parcours : import transactions et factures (formats FR)."""
    transactions = preprocess(pd.DataFrame({
        "Date": ["05/01/2026", "12/01/2026", "19/01/2026", "26/01/2026",
                 "10/01/2026", "03/01/2026"],
        "Libellé": ["Client Alpha", "Client Alpha", "Client Beta",
                    "Client Gamma", "Fournisseur Delta", "Client Epsilon"],
        "Montant": ["600,00", "400,00", "500,00", "300,00",
                    "-200,00", "250,00"],
    }))
    factures = preprocess_invoices(pd.DataFrame({
        "Client": ["Alpha", "Beta", "Gamma", "Epsilon"],
        "Montant": [1000, 500, 900, 250],
        "Date d'échéance": ["2026-01-20", "2026-01-25",
                            "2026-02-15", "2026-01-30"],
        "Référence": ["F-1", "F-2", "F-3", "F-4"],
        "Date d'émission": ["2026-01-02", "2026-01-02",
                            "2026-01-02", "2026-01-10"],
    }))
    return transactions, factures


def _resultats(transactions, factures, decisions, settings):
    """Étapes 3-4 : rapprochement (décision manuelle incluse) et prévisions."""
    matched = match_invoices(transactions, factures, decisions=decisions)
    forecast = weekly_forecast(
        transactions, matched, weeks=4, today=TODAY,
        opening_balance=settings["opening_balance"])
    return {
        "kpis": {k: round(float(v), 2) for k, v in kpis(transactions).items()},
        "statuts": dict(zip(matched["invoice"],
                            matched["statut_rapprochement"], strict=True)),
        "encaisses": {ref: round(float(v), 2) for ref, v in
                      zip(matched["invoice"], matched["montant_encaisse"],
                          strict=True)},
        "soldes_restants": {ref: round(float(v), 2) for ref, v in
                            zip(matched["invoice"], matched["solde_restant"],
                                strict=True)},
        "solde_projete": [round(float(v), 2)
                          for v in forecast["solde_projete"]],
        "settings": settings,
        "decisions": decisions,
    }


def _parcours_avant_sauvegarde():
    transactions, factures = _import_parcours()
    # Epsilon : encaissement du 03/01 antérieur à l'émission du 10/01,
    # candidat « À vérifier » validé manuellement (lot B).
    epsilon = factures[factures["invoice"] == "F-4"].iloc[0]
    decisions = [make_decision("affecter", invoice_key(epsilon),
                               "2026-01-03", 250.0, "Client Epsilon",
                               motif="validation manuelle test")]
    resultats = _resultats(transactions, factures, decisions, SETTINGS)
    assert resultats["statuts"] == {"F-1": "soldee", "F-2": "soldee",
                                    "F-3": "partielle", "F-4": "soldee"}
    assert resultats["kpis"] == {"received": 2050.0, "spent": -200.0,
                                 "net": 1850.0, "count": 6}
    # Aucune transaction affectée deux fois : total encaissé rapproché
    # inférieur ou égal au total des encaissements bancaires.
    assert sum(resultats["encaisses"].values()) <= resultats["kpis"]["received"]
    datasets = {"transactions": frame_to_records(transactions),
                "factures": frame_to_records(factures)}
    return datasets, decisions, resultats


_SCRIPT_RESTAURATION = textwrap.dedent("""
    import json, sys
    from backup import read_backup, restore_datasets
    from core import decisions_from_json, kpis, match_invoices, weekly_forecast

    raw = open(sys.argv[1], "rb").read()
    payload = read_backup(raw, password=sys.argv[2] or None)
    restored = restore_datasets(payload)
    transactions, factures = restored["transactions"], restored["factures"]
    decisions = decisions_from_json(payload["match_decisions"])
    settings = payload["settings"]
    matched = match_invoices(transactions, factures, decisions=decisions)
    forecast = weekly_forecast(transactions, matched, weeks=4,
                               today="2026-01-26",
                               opening_balance=settings["opening_balance"])
    print(json.dumps({
        "kpis": {k: round(float(v), 2) for k, v in kpis(transactions).items()},
        "statuts": dict(zip(matched["invoice"],
                            matched["statut_rapprochement"])),
        "encaisses": {r: round(float(v), 2) for r, v in
                      zip(matched["invoice"], matched["montant_encaisse"])},
        "soldes_restants": {r: round(float(v), 2) for r, v in
                            zip(matched["invoice"], matched["solde_restant"])},
        "solde_projete": [round(float(v), 2)
                          for v in forecast["solde_projete"]],
        "settings": settings,
        "decisions": decisions,
    }))
""")


def _restaurer_en_processus_separe(tmp_path, raw, password=""):
    """Étapes 6-9 : fermeture, redémarrage (nouveau processus), restauration."""
    fichier = tmp_path / "sauvegarde.json"
    fichier.write_bytes(raw)
    proc = subprocess.run(
        [sys.executable, "-c", _SCRIPT_RESTAURATION, str(fichier), password],
        capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_parcours_complet_sauvegarde_claire_redemarrage(tmp_path):
    datasets, decisions, attendu = _parcours_avant_sauvegarde()
    raw = build_backup(datasets, rules={}, created_by="test-integration",
                       settings=SETTINGS, match_decisions=decisions)
    assert _restaurer_en_processus_separe(tmp_path, raw) == attendu


def test_parcours_complet_sauvegarde_chiffree_redemarrage(tmp_path):
    datasets, decisions, attendu = _parcours_avant_sauvegarde()
    raw = build_backup(datasets, rules={}, created_by="test-integration",
                       settings=SETTINGS, match_decisions=decisions,
                       password=PASSWORD)
    assert b"Client Alpha" not in raw and PASSWORD.encode() not in raw
    assert _restaurer_en_processus_separe(tmp_path, raw, PASSWORD) == attendu
    # Mauvais mot de passe : refus clair, aucune restauration partielle.
    try:
        read_backup(raw, password="mauvais-mot-de-passe")
    except ValueError:
        pass
    else:
        raise AssertionError("mauvais mot de passe accepté")


def test_parcours_restauration_locale_meme_processus():
    datasets, decisions, attendu = _parcours_avant_sauvegarde()
    payload = read_backup(build_backup(
        datasets, settings=SETTINGS, match_decisions=decisions))
    restored = restore_datasets(payload)
    obtenu = _resultats(restored["transactions"], restored["factures"],
                        decisions_from_json(payload["match_decisions"]),
                        payload["settings"])
    assert obtenu == attendu
