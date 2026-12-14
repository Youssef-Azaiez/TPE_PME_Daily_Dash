"""Lot D : prévisions fiabilisées, données 100 % synthétiques."""
import pandas as pd

from core import (forecast_breakdown, forecast_scenarios, forecast_with_schedule,
                  health_indicators, weekly_forecast, weekly_forecast_with_payroll)

TODAY = "2026-12-14"


def _df(rows):
    return pd.DataFrame(rows, columns=["date", "counterparty", "amount", "category"]).assign(
        date=lambda d: pd.to_datetime(d["date"]))


def _history():
    rows = []
    for i in range(12):
        d = pd.Timestamp(TODAY) - pd.Timedelta(weeks=i + 1)
        rows.append((d, "Client Alpha", 1000.0, "Encaissements clients"))
        rows.append((d, "Fournisseur Beta", -400.0, "Achats"))
        rows.append((d, "Paie", -2000.0, "Salaires et charges sociales"))
    return _df(rows)


def _employees():
    return pd.DataFrame({"salaire_brut": [3000.0], "salaire_net": [2340.0]})


def test_facture_deja_encaissee_jamais_recomptee():
    df = _history()
    inv = pd.DataFrame({
        "client": ["Client Alpha", "Client Gamma"],
        "amount": [5000.0, 700.0],
        "due_date": pd.to_datetime(["2026-12-21", "2026-12-21"]),
        "statut_rapprochement": ["soldee", "non_rapprochee"],
        "solde_restant": [0.0, 700.0],
        "montant_regle": [5000.0, 0.0],
    })
    weekly = weekly_forecast(df, inv, weeks=2, today=TODAY)
    assert weekly["factures_a_echoir"].sum() == 700.0
    scheduled = forecast_with_schedule(df, inv, horizons=(30,), today=TODAY)
    assert scheduled["encaissements_attendus"].iloc[0] == 700.0
    breakdown = forecast_breakdown(df, inv, today=TODAY)
    assert breakdown["factures_deja_encaissees_exclues"] == 5000.0
    assert breakdown["factures_clients_a_echoir"] == 700.0


def test_paiement_partiel_seul_solde_restant_attendu():
    df = _history()
    inv = pd.DataFrame({
        "client": ["Client Alpha"], "amount": [1000.0],
        "due_date": pd.to_datetime(["2026-12-21"]),
        "statut_rapprochement": ["partielle"], "solde_restant": [250.0],
        "montant_regle": [750.0],
    })
    weekly = weekly_forecast(df, inv, weeks=2, today=TODAY)
    assert weekly["factures_a_echoir"].sum() == 250.0


def test_paie_non_double_comptee():
    df = _history()
    with_payroll = weekly_forecast_with_payroll(df, employees=_employees(), weeks=13, today=TODAY)
    # La paie historique (-2000/sem) est exclue de la moyenne quand la paie
    # programmée est ajoutée : décaissements moyens = achats seuls (-400/sem).
    # -400 x 11/12 semaines observées ; sans exclusion ce serait -2 200 environ.
    assert (with_payroll["decaissements_moyens"] == -366.67).all()
    assert (with_payroll["paie_programmee"] < 0).sum() >= 2


def test_scenarios_ordonnes_et_hypotheses():
    df = _history()
    inv = pd.DataFrame({
        "client": ["Client Gamma"], "amount": [3000.0],
        "due_date": pd.to_datetime(["2027-01-15"]),
    })
    scenarios = forecast_scenarios(df, inv, _employees(), today=TODAY, opening_balance=10000.0)
    prudent = scenarios["prudent"]["prevision"]["solde_projete"]
    realiste = scenarios["realiste"]["prevision"]["solde_projete"]
    optimiste = scenarios["optimiste"]["prevision"]["solde_projete"]
    assert (prudent <= realiste).all() and (realiste <= optimiste).all()
    for name in ("prudent", "realiste", "optimiste"):
        assert scenarios[name]["hypotheses"]
    assert "estim" in scenarios["mention"].lower()


def test_solde_ouverture_export_partiel():
    df = _history()
    base = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=0.0)
    with_opening = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=20000.0)
    assert with_opening["solde_projete"].iloc[0] - base["solde_projete"].iloc[0] == 20000.0
    breakdown = forecast_breakdown(df, today=TODAY, opening_balance=20000.0)
    assert breakdown["solde_ouverture"] == 20000.0
    assert breakdown["solde_actuel_estime"] == 20000.0 + float(df["amount"].sum())


def test_donnees_anciennes_signalees():
    old = _df([("2026-09-01", "Client Alpha", 1000.0, "Encaissements clients")])
    scenarios = forecast_scenarios(old, today=TODAY)
    assert scenarios["fraicheur"]["obsolete"] is True
    assert scenarios["avertissement"] and "anciennes" in scenarios["avertissement"]
    health = health_indicators(old, today=TODAY)
    assert health["donnees_obsoletes"] is True
    fresh = forecast_scenarios(_history(), today=TODAY)
    assert fresh["avertissement"] is None


def test_decomposition_flux_fournisseurs_non_renseignes():
    breakdown = forecast_breakdown(_history(), employees=_employees(), today=TODAY)
    assert breakdown["echeances_fournisseurs"] is None
    assert "Non renseignées" in breakdown["echeances_fournisseurs_note"]
    assert breakdown["salaires_charges_mensuels_estimes"] == 4260.0
    assert breakdown["encaissements_historiques_12_semaines"] == 11000.0  # fenêtre stricte > J-12 sem.
