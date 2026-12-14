"""Vérification pré-fusion : cas limites, données synthétiques uniquement."""
import json
import subprocess
import sys

import pandas as pd

from backup import build_backup, frame_to_records
from core import forecast_scenarios, match_invoices, preprocess


def _tx(rows):
    return pd.DataFrame({"counterparty": [r[0] for r in rows],
                         "amount": [r[1] for r in rows],
                         "date": pd.to_datetime([r[2] for r in rows])})


def _inv(rows):
    return pd.DataFrame({"client": [r[0] for r in rows], "amount": [r[1] for r in rows],
                         "due_date": pd.to_datetime([r[2] for r in rows]),
                         "status": ["à payer"] * len(rows), "invoice": [""] * len(rows)})


def test_rapprochement_zero_negatif_et_vide():
    out = match_invoices(_tx([("Alpha", 0.0, "2026-01-10"), ("Alpha", -500.0, "2026-01-11")]),
                         _inv([("Alpha", 500.0, "2026-01-31")]))
    assert out.iloc[0]["montant_encaisse"] == 0.0
    assert out.iloc[0]["statut_rapprochement"] == "non_rapprochee"
    empty = match_invoices(_tx([]), _inv([]))
    assert len(empty) == 0


def test_rapprochement_partiels_en_chaine_et_dates_extremes():
    # Partiels en chaîne à dates cohérentes : soldée exactement.
    out = match_invoices(
        _tx([("Alpha", 100.0, "2026-01-05"), ("Alpha", 200.0, "2026-01-15"),
             ("Alpha", 700.0, "2026-06-01")]),
        _inv([("Alpha", 1000.0, "2026-01-31")]))
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "soldee" and row["solde_restant"] == 0.0
    assert len(row["paiements"]) == 3
    # Dates extrêmes (défaut lot A) : réservées « À vérifier », jamais soldées.
    out = match_invoices(
        _tx([("Alpha", 100.0, "2020-01-01"), ("Alpha", 700.0, "2030-12-31")]),
        _inv([("Alpha", 1000.0, "2026-01-31")]))
    row = out.iloc[0]
    assert row["statut_rapprochement"] == "a_valider"
    assert row["montant_encaisse"] == 0.0 and len(row["paiements_a_rapprocher"]) == 2


def test_scenarios_ordonnes_donnees_vides_et_extremes():
    empty = preprocess(pd.DataFrame({"date": [], "counterparty": [], "amount": []}))
    sc = forecast_scenarios(empty)
    assert sc is not None
    df = preprocess(pd.DataFrame({
        "date": pd.to_datetime(["2026-01-05", "2026-01-12", "2026-01-19"]),
        "counterparty": ["Alpha", "Beta", "Alpha"], "amount": [10000.0, -4000.0, 0.0]}))
    sc = forecast_scenarios(df)
    p = sc["prudent"]["prevision"]["solde_projete"]
    r = sc["realiste"]["prevision"]["solde_projete"]
    o = sc["optimiste"]["prevision"]["solde_projete"]
    assert (p <= r + 1e-6).all() and (r <= o + 1e-6).all()


def test_restauration_apres_redemarrage_processus(tmp_path):
    datasets = {name: pd.DataFrame({"nom": [f"{name}-test"], "montant": [123.45],
                                    "date": pd.to_datetime(["2026-01-01"])})
                for name in ("transactions", "factures", "salaries", "chantiers",
                             "clients", "fournisseurs", "couts_chantiers",
                             "achats", "cautions", "documents", "sous_traitants",
                             "echeances", "validations")}
    raw = build_backup({k: frame_to_records(v) for k, v in datasets.items()},
                       rules={"Ventes": ["alpha"]}, created_by="pre-fusion")
    path = tmp_path / "backup.json"
    path.write_bytes(raw)
    code = (
        "import json,sys; from backup import read_backup, restore_datasets;"
        "p=read_backup(open(sys.argv[1],'rb').read()); d=restore_datasets(p);"
        "print(json.dumps({k: len(v) for k,v in d.items() if hasattr(v,'__len__')}))"
    )
    res = subprocess.run([sys.executable, "-c", code, str(path)],
                         capture_output=True, text=True, timeout=60, check=False)
    assert res.returncode == 0, res.stderr
    counts = json.loads(res.stdout.strip().splitlines()[-1])
    assert counts.get("transactions") == 1 and counts.get("achats") == 1
