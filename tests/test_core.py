import pandas as pd
import pytest

from core import by_category, categorize, kpis, monthly_cashflow, preprocess


def sample():
    return pd.DataFrame({
        "Nom de la contrepartie": ["Client Alpha", "URSSAF", "EDF", "Fournisseur X"],
        "Montant total (TTC)": [10000, -3000, -200, -1500],
        "Date": ["2026-01-05", "2026-01-15", "2026-02-02", "2026-02-10"],
    })


def test_categorize_keywords():
    assert categorize("URSSAF Ile-de-France", -100) == "Salaires et charges sociales"
    assert categorize("Client Alpha", 5000) == "Encaissements clients"
    assert categorize("Inconnu", -50) == "Fournisseurs et autres charges"


def test_preprocess_and_kpis():
    df = preprocess(sample())
    assert list(df.columns) == ["counterparty", "amount", "date", "category"]
    k = kpis(df)
    assert k == {"received": 10000.0, "spent": -4700.0, "net": 5300.0, "count": 4}


def test_monthly_and_category():
    df = preprocess(sample())
    monthly = monthly_cashflow(df)
    assert monthly["solde_cumule"].iloc[-1] == 5300.0
    cats = by_category(df)
    assert cats.iloc[0]["category"] == "Encaissements clients"


def test_missing_column():
    with pytest.raises(KeyError):
        preprocess(pd.DataFrame({"a": [1]}))


def test_recurring_forecast_anomalies():
    from core import anomalies, forecast, recurring_charges
    rows = []
    for m in range(1, 7):
        rows.append({"Nom de la contrepartie": "EDF", "Montant total (TTC)": -200 - m, "Date": f"2026-{m:02d}-05"})
        rows.append({"Nom de la contrepartie": "Client Alpha", "Montant total (TTC)": 10000, "Date": f"2026-{m:02d}-10"})
    rows.append({"Nom de la contrepartie": "Client Alpha", "Montant total (TTC)": 90000, "Date": "2026-06-20"})
    df = preprocess(pd.DataFrame(rows))
    rec = recurring_charges(df)
    assert "EDF" in set(rec["counterparty"])
    fc = forecast(df)
    assert list(fc["horizon_jours"]) == [30, 60, 90]
    assert fc["solde_projete"].is_monotonic_increasing
    an = anomalies(df)
    assert 90000 in set(an["amount"])


def test_invoices_overdue_and_forecast_schedule():
    from core import forecast_with_schedule, overdue_summary, preprocess_invoices
    inv = preprocess_invoices(pd.DataFrame({
        "Client": ["Alpha", "Alpha", "Bravo", "Charlie"],
        "Montant TTC": [5000, 3000, 7000, 9000],
        "Date d'échéance": ["2026-11-01", "2026-12-01", "2027-01-05", "2026-10-01"],
        "Statut": ["à payer", "à payer", "à payer", "payée"],
    }))
    assert len(inv) == 3  # la facture payée est exclue
    summary = overdue_summary(inv, today="2026-12-12")
    assert summary["overdue_count"] == 2
    assert summary["overdue_amount"] == 8000
    df = preprocess(sample())
    fc = forecast_with_schedule(df, inv, today="2026-12-12")
    assert fc.loc[fc["horizon_jours"] == 30, "encaissements_attendus"].iloc[0] == 7000


def test_merge_accounts():
    from core import merge_accounts
    merged = merge_accounts({"Compte principal": sample(), "Compte épargne": sample()})
    assert len(merged) == 8
    assert set(merged["account"]) == {"Compte principal", "Compte épargne"}


def test_match_invoices():
    from core import match_invoices, preprocess_invoices
    tx = preprocess(pd.DataFrame({
        "Nom de la contrepartie": ["Client Alpha SARL", "Client Bravo"],
        "Montant total (TTC)": [5000, 7000],
        "Date": ["2026-11-20", "2026-11-25"],
    }))
    inv = preprocess_invoices(pd.DataFrame({
        "Client": ["Client Alpha SARL", "Client Charlie"],
        "Montant TTC": [5000, 7000],
        "Date d'échéance": ["2026-11-15", "2026-11-15"],
        "Statut": ["à payer", "à payer"],
    }))
    matched = match_invoices(tx, inv)
    assert matched.loc[matched["client"] == "Client Alpha SARL", "rapprochee"].iloc[0]
    # Même montant mais autre client : pas de rapprochement
    assert not matched.loc[matched["client"] == "Client Charlie", "rapprochee"].iloc[0]


def test_reminders_levels_and_letter():
    from core import all_reminders, preprocess_invoices, reminder_level
    assert reminder_level(5) == "Relance courtoise"
    assert reminder_level(30) == "Relance ferme"
    assert reminder_level(90) == "Mise en demeure"
    inv = preprocess_invoices(pd.DataFrame({
        "Client": ["Alpha", "Alpha", "Bravo"],
        "Montant TTC": [5000, 3000, 7000],
        "Date d'échéance": ["2026-10-01", "2026-11-01", "2027-01-05"],
        "Statut": ["à payer"] * 3,
    }))
    letters = all_reminders(inv, today="2026-12-12")
    assert set(letters) == {"Alpha"}  # Bravo n'est pas en retard
    assert "Mise en demeure" in letters["Alpha"]
    assert "8,000.00 €" in letters["Alpha"] or "8000" in letters["Alpha"]


def test_weekly_forecast_and_scenarios():
    from core import weekly_forecast
    df = preprocess(sample())
    base = weekly_forecast(df, weeks=13, today="2026-02-15")
    assert len(base) == 13
    stressed = weekly_forecast(df, weeks=13, today="2026-02-15", revenue_change_pct=-50)
    assert stressed["solde_projete"].iloc[-1] < base["solde_projete"].iloc[-1]


def test_health_and_delta():
    from core import health_indicators, period_delta
    df = preprocess(sample())
    h = health_indicators(df, today="2026-02-15")
    assert h["solde"] == 5300.0
    assert h["runway_mois"] is not None
    d = period_delta(df, "2026-02-01", "2026-02-28")
    assert d["encaissements_pct"] == -100.0
