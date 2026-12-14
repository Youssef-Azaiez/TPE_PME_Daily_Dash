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
    assert list(df.columns) == ["counterparty", "amount", "date", "category", "transaction_id"]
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
    # Lot C 1.0 : les factures en retard (5 000 + 3 000) sont attendues dès
    # maintenant, plus celle à échoir sous 30 jours (7 000) : total 15 000.
    # L'ancien attendu (7 000) omettait les retards, défaut corrigé.
    assert fc.loc[fc["horizon_jours"] == 30, "encaissements_attendus"].iloc[0] == 15000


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


def test_auth_roles():
    from auth import authenticate, can, load_users
    users = load_users(environment="demo")  # démo explicite, jamais par défaut (lot F)
    assert authenticate(users, "admin", "admin-demo") == "admin"
    assert authenticate(users, "admin", "mauvais") is None
    assert can("admin", "salaries") and not can("user", "salaries")
    assert can("viewer", "dashboard") and not can("viewer", "impayes")


def test_employee_validation():
    from core import iban_valid, nir_valid, payroll_summary, preprocess_employees, validate_employees
    assert nir_valid("2900575123456" + f"{97 - int('2900575123456') % 97:02d}")
    assert not nir_valid("123456789012345")
    assert iban_valid("FR7630006000011234567890189")
    assert not iban_valid("FR7630006000011234567890188")
    emp = preprocess_employees(pd.DataFrame({
        "Nom": ["Martin", "Durand"], "Prénom": ["Léa", "Noah"],
        "Poste": ["Office Manager", "Commercial"], "Contrat": ["CDI", "CDD"],
        "Date d'entrée": ["2024-03-01", "2026-02-01"], "Date de fin": ["", "2026-08-31"],
        "Salaire brut": [3200, 3000], "Salaire net": [2496, 3100],
        "NIR": ["", "123"], "IBAN": ["", "FR00 invalide"],
    }))
    issues = validate_employees(emp, today="2026-12-12")
    messages = " ".join(issues["anomalie"])
    assert "net supérieur au brut" in messages
    assert "sécurité sociale invalide" in messages
    assert "IBAN invalide" in messages
    summary = payroll_summary(emp)
    assert summary["effectif"] == 2 and summary["brut_mensuel"] == 6200


def test_contract_alerts_and_payroll_forecast():
    from core import contract_alerts, preprocess_employees, weekly_forecast_with_payroll
    emp = preprocess_employees(pd.DataFrame({
        "Nom": ["Durand", "Martin"], "Prénom": ["Noah", "Léa"],
        "Poste": ["Commercial", "Office Manager"], "Contrat": ["CDD", "CDI"],
        "Date d'entrée": ["2026-02-01", "2026-11-01"], "Date de fin": ["2026-12-31", ""],
        "Salaire brut": [3000, 3200], "Salaire net": [2340, 2496], "NIR": ["", ""], "IBAN": ["", ""],
    }))
    alerts = contract_alerts(emp, today="2026-12-12")
    text = " ".join(alerts["alerte"])
    assert "Fin de contrat dans 19 jours" in text
    assert "période" not in text
    df = preprocess(sample())
    fc = weekly_forecast_with_payroll(df, employees=emp, today="2026-12-12")
    assert (fc["paie_programmee"] < 0).sum() >= 3  # paie mensuelle sur 13 semaines
    assert fc["solde_projete"].iloc[-1] < weekly_forecast_with_payroll(df, today="2026-12-12")["solde_projete"].iloc[-1]


def test_executive_collection_chantiers_import():
    from core import (chantier_analysis, collection_plan, detect_columns,
                      executive_summary, preprocess_chantiers, preprocess_invoices)
    df = preprocess(sample())
    inv = preprocess_invoices(pd.DataFrame({
        "Client": ["Alpha", "Bravo"], "Montant TTC": [5000, 9000],
        "Date d'échéance": ["2026-10-01", "2026-12-01"], "Statut": ["à payer"] * 2}))
    summary = executive_summary(df, inv, today="2026-12-12")
    assert summary["solde"] == 5300.0
    assert summary["plus_gros_impaye"]["client"] == "Bravo"
    assert any("impayée" in a for a in summary["alertes"])
    plan = collection_plan(inv, today="2026-12-12")
    assert plan.iloc[0]["client"] == "Bravo"
    assert "recommandé" in plan.loc[plan["client"] == "Alpha", "prochaine_action"].iloc[0]
    chantiers = chantier_analysis(preprocess_chantiers(pd.DataFrame({
        "Chantier": ["A", "B"], "Montant du marché": [100000, 50000],
        "Facturé": [80000, 50000], "Encaissé": [60000, 50000],
        "Retenue de garantie": [4000, 2500]})))
    assert chantiers.iloc[0]["chantier"] == "A"
    assert chantiers.iloc[0]["reste_a_facturer"] == 20000
    assert chantiers.iloc[0]["tresorerie_bloquee"] == 24000
    detected = detect_columns(sample())
    assert detected["counterparty"] == "Nom de la contrepartie"
    assert detected["amount"] == "Montant total (TTC)"


def test_lockout_and_session_timeout():
    from auth import is_locked, register_attempt, session_expired
    state = {"failures": 0, "locked_until": 0}
    for i in range(5):
        state = register_attempt(state, success=False, now=1000 + i)
    assert is_locked(state, now=1100)
    assert not is_locked(state, now=2000)
    assert register_attempt(state, success=True, now=2000)["failures"] == 0
    assert session_expired(last_activity=0, now=1801)
    assert not session_expired(last_activity=0, now=600)


def test_audit_log_per_user():
    from datetime import datetime
    from auth import audit_for_user, log_action
    audit = []
    log_action(audit, "admin", "admin", "Connexion", now=datetime(2026, 12, 13, 1, 40, 5))
    log_action(audit, "user", "user", "Import bancaire", "releve.xlsx",
               now=datetime(2026, 12, 13, 1, 42, 30))
    log_action(audit, "admin", "admin", "Export Excel", now=datetime(2026, 12, 13, 1, 45, 0))
    assert audit[0]["heure_exacte"] == "01:40:05"
    assert len(audit_for_user(audit)) == 3
    admin_history = audit_for_user(audit, "admin")
    assert [e["action"] for e in admin_history] == ["Export Excel", "Connexion"]
    assert audit_for_user(audit, "user")[0]["detail"] == "releve.xlsx"


def test_document_completeness_cautions_purchases():
    from core import (CHANTIER_DOCS, caution_alerts, document_completeness,
                      purchase_summary)
    rows = [{"entite": "A", "documents": {d: True for d in CHANTIER_DOCS}},
            {"entite": "B", "documents": {"Marché signé": True}}]
    comp = document_completeness(rows, CHANTIER_DOCS)
    assert comp.iloc[0]["entite"] == "B" and comp.iloc[0]["completude_pct"] < 100
    assert comp.iloc[1]["manquants"] == "Dossier complet"
    alerts = caution_alerts(
        [{"chantier": "A", "montant": 1000, "echeance": "2026-12-20"},
         {"chantier": "B", "montant": 2000, "echeance": "2026-11-01"}], today="2026-12-13")
    assert "Expire dans 7 jours" in alerts["statut"].iloc[1]
    assert "Expirée" in alerts["statut"].iloc[0]
    purchases = purchase_summary([
        {"chantier": "A", "statut": "facture", "montant": 10000},
        {"chantier": "A", "statut": "paye", "montant": 7000}])
    assert purchases.iloc[0]["reste_a_payer"] == 3000


def test_deadlines_and_validations():
    from core import admin_deadlines, validation_queue
    deadlines = admin_deadlines(
        [{"libelle": "URSSAF", "echeance": "2026-12-15", "montant": 8500},
         {"libelle": "Vigilance", "echeance": "2026-12-10"}], today="2026-12-13")
    assert deadlines.iloc[0]["echeance_libelle"] == "Vigilance"
    assert "En retard" in deadlines.iloc[0]["statut_echeance"]
    queue = validation_queue([
        {"libelle": "Achat", "date": "2026-12-10", "statut": "en attente"},
        {"libelle": "Congés", "date": "2026-12-09", "statut": "en attente"},
        {"libelle": "Fournitures", "date": "2026-12-05", "statut": "validée"}])
    assert list(queue["demande"]) == ["Congés", "Achat"]


def test_office_expenses():
    from core import office_expenses
    df = preprocess(pd.DataFrame({
        "Nom de la contrepartie": ["SCI Les Lilas Loyer", "EDF", "Client Alpha"],
        "Montant total (TTC)": [-2400, -380, 10000],
        "Date": ["2026-11-01", "2026-11-05", "2026-11-10"]}))
    office = office_expenses(df)
    assert set(office["poste_depense"]) == {"Loyer et charges locatives", "Énergie et télécoms"}
    assert office["total"].sum() == -2780


def test_invoice_status_exact_match_and_partial_payment():
    from core import preprocess_invoices
    inv = preprocess_invoices(pd.DataFrame({
        "Client": ["Alpha", "Bravo", "Charlie", "Delta"],
        "Montant TTC": [1000, 1000, 1000, 1000],
        "Montant réglé": [0, 0, 250, 1000],
        "Date d'échéance": ["2026-11-01"] * 4,
        "Statut": ["impayée", "à payer", "partiellement payée", "payée"],
    }))
    assert set(inv["client"]) == {"Alpha", "Bravo", "Charlie"}
    assert inv.loc[inv["client"] == "Charlie", "amount"].iloc[0] == 750


def test_opening_balance_is_included_in_cash_position_and_forecast():
    from core import health_indicators, weekly_forecast, forecast_with_schedule
    df = preprocess(sample())
    health = health_indicators(df, today="2026-02-15", opening_balance=20000)
    assert health["solde"] == 25300
    weekly = weekly_forecast(df, weeks=1, today="2026-02-15", opening_balance=20000)
    assert weekly.iloc[0]["solde_projete"] > 20000
    scheduled = forecast_with_schedule(df, horizons=(30,), today="2026-02-15", opening_balance=20000)
    assert scheduled.iloc[0]["solde_projete"] >= 25300


def test_payroll_is_not_double_counted_in_historical_outflows():
    from core import preprocess_employees, weekly_forecast, weekly_forecast_with_payroll
    df = preprocess(pd.DataFrame({
        "Nom de la contrepartie": ["Client A", "Salaire", "Fournisseur"],
        "Montant total (TTC)": [10000, -4000, -1000],
        "Date": ["2026-12-01", "2026-12-02", "2026-12-03"],
    }))
    without_payroll_module = weekly_forecast(df, weeks=1, today="2026-12-10")
    assert without_payroll_module.iloc[0]["decaissements_moyens"] < -1000
    employees = preprocess_employees(pd.DataFrame({
        "Nom": ["Test"], "Prénom": ["Demo"], "Salaire brut": [3000],
    }))
    with_payroll_module = weekly_forecast_with_payroll(
        df, employees=employees, weeks=1, today="2026-12-10"
    )
    assert with_payroll_module.iloc[0]["decaissements_moyens"] > -1000
    assert with_payroll_module.iloc[0]["paie_programmee"] == 0

def test_production_auth_fails_closed_without_configured_users():
    from auth import load_users
    with pytest.raises(RuntimeError):
        load_users({}, environment="production")


def test_password_hash_validation_handles_malformed_values():
    from auth import verify_password
    assert not verify_password("anything", "not-a-valid-hash")
    assert not verify_password("anything", "pbkdf2_sha256$99999999$00$00")


def test_trial_end_alert_requires_explicit_contract_date():
    from core import contract_alerts, preprocess_employees
    employees = preprocess_employees(pd.DataFrame({
        "Nom": ["Martin"], "Prénom": ["Léa"], "Salaire brut": [3200],
        "Contrat": ["CDI"], "Date d'entrée": ["2026-11-01"],
        "Date fin période essai": ["2026-12-20"],
    }))
    alerts = contract_alerts(employees, today="2026-12-12")
    assert any("période d’essai contractuelle" in item for item in alerts["alerte"])

def test_empty_operational_lists_and_zero_market_are_safe():
    from core import admin_deadlines, caution_alerts, document_completeness, chantier_analysis, preprocess_chantiers
    assert admin_deadlines([]).empty
    assert caution_alerts([]).empty
    assert document_completeness([], ["Document"]).empty
    projects = preprocess_chantiers(pd.DataFrame({"Chantier": ["Test"], "Marché": [0], "Facturé": [0]}))
    analysis = chantier_analysis(projects)
    assert analysis.loc[0, "pct_facture"] == 0

def test_payroll_rate_is_validated():
    from core import payroll_summary, preprocess_employees
    employees = preprocess_employees(pd.DataFrame({"Nom": ["Test"], "Prénom": ["Demo"], "Salaire brut": [3000]}))
    with pytest.raises(ValueError):
        payroll_summary(employees, charges_rate=1.5)
def test_locale_amount_parser():
    from core import parse_amount
    assert parse_amount("1 234,56 €") == 1234.56
    assert parse_amount("1.234,56") == 1234.56
    assert parse_amount("1,234.56") == 1234.56
    assert parse_amount("(250,00)") == -250.0
    assert parse_amount("1234.56") == 1234.56
    # Lot 3 : séparateur unique + trois chiffres = ambigu, refusé.
    assert pd.isna(parse_amount("1.234"))
    assert pd.isna(parse_amount("1,234"))
    assert parse_amount("1.234.567") == 1234567.0
    assert parse_amount("1,234,567") == 1234567.0
    assert pd.isna(parse_amount("montant inconnu"))


def test_preprocess_locale_amounts():
    df = preprocess(pd.DataFrame({
        "Nom de la contrepartie": ["Client A", "Fournisseur B"],
        "Montant total (TTC)": ["1.234,56 €", "(250,00)"],
        "Date": ["13/12/2026", "14/12/2026"],
    }))
    assert df["amount"].tolist() == [1234.56, -250.0]


def test_local_directories_and_btp_cost_control():
    from core_operations import normalize_directory, directory_summary, chantier_cost_control
    clients = normalize_directory(pd.DataFrame({
        "Société": ["Entreprise Alpha", "Entreprise Alpha", "Entreprise Beta"],
        "Email": ["alpha@example.test", "invalid-email", "beta@example.test"],
        "Statut": ["Actif", "Actif", "Prospect"],
    }), "client")
    summary = directory_summary(clients)
    assert summary["total"] == 3
    assert summary["emails_invalides"] == 1
    assert summary["doublons"] == 2
    costs = chantier_cost_control(pd.DataFrame({
        "chantier": ["A", "A", "B"], "poste": ["Matériaux", "Sous-traitance", "Matériaux"],
        "budget": [100, 200, 150], "engage": [130, 190, 140],
        "facture": [90, 150, 100], "paye": [80, 120, 100],
        "marche": [500, 500, 400],
    }))
    row_a = costs[costs["chantier"] == "A"].iloc[0]
    assert row_a["budget"] == 300
    assert row_a["engage"] == 320
    assert row_a["ecart_budget"] == 20
    assert row_a["reste_a_payer"] == 40
    assert row_a["marge_budgetaire_estimee"] == 200
    assert bool(row_a["alerte_budget"])


def test_parse_amount_typographic_and_trailing_minus():
    from core import parse_amount
    assert parse_amount("\u2212150,00") == -150.0
    assert parse_amount("120,00-") == -120.0
    assert parse_amount("\u2013 45,50 \u20ac") == -45.5
    assert parse_amount("(80,00)") == -80.0
    assert parse_amount("1 234,56") == 1234.56


def test_preprocess_reports_rejected_rows_instead_of_silently_dropping():
    raw = pd.DataFrame({
        "Date": ["2026-01-05", "2026-01-06", "2026-02-30"],
        "Nom de la contrepartie": ["EDF", "Client X", "Loyer"],
        "Montant total (TTC)": ["\u2212150,00", "abc", "-10,00"],
    })
    out = preprocess(raw)
    assert out["amount"].tolist() == [-150.0]
    rejected = pd.DataFrame(out.attrs["rejected_rows"])
    assert sorted(rejected["counterparty"]) == ["Client X", "Loyer"]
    assert set(rejected["motif"]) == {"montant illisible", "date illisible"}


def test_merge_accounts_keeps_rejected_rows_with_account():
    from core import merge_accounts
    raw = pd.DataFrame({
        "Date": ["2026-01-05", "2026-01-06"],
        "Nom de la contrepartie": ["A", "B"],
        "Montant total (TTC)": ["10,00", "n/a"],
    })
    out = merge_accounts({"Compte 1": raw})
    assert len(out) == 1
    assert [r["account"] for r in out.attrs["rejected_rows"]] == ["Compte 1"]


def test_chantier_cost_control_parses_french_amounts():
    from core_operations import chantier_cost_control
    frame = pd.DataFrame({
        "chantier": ["A"], "poste": ["x"], "budget": ["1 200,50"],
        "engage": ["1 500,00"], "facture": ["900,00"], "paye": ["0"],
        "marche": ["5 000,00"],
    })
    row = chantier_cost_control(frame).iloc[0]
    assert row["budget"] == 1200.5 and row["marche"] == 5000.0
    assert row["marge_budgetaire_estimee"] == 3799.5
    assert bool(row["alerte_budget"]) is True


def test_normalize_directory_handles_duplicate_alias_columns_and_accents():
    from core_operations import directory_summary, normalize_directory
    frame = pd.DataFrame(
        [["", "Soci\u00e9t\u00e9 Alpha"], ["Beta", ""], ["Societe Alpha", "X"]],
        columns=["nom", "entreprise"],
    )
    out = normalize_directory(frame)
    assert out["raison_sociale"].tolist() == ["Soci\u00e9t\u00e9 Alpha", "Beta", "Societe Alpha"]
    assert out["doublon_potentiel"].tolist() == [True, False, True]
    assert directory_summary(out)["doublons"] == 2


def test_chantier_cost_control_reports_unreadable_values():
    from core_operations import chantier_cost_control
    frame = pd.DataFrame({"chantier": ["A", "A"], "poste": ["x", "y"], "budget": ["abc", "100,00"],
                          "engage": ["", "50,00"], "facture": [None, "10,00"], "paye": ["0", "0"],
                          "marche": ["1 000,00", "1 000,00"]})
    out = chantier_cost_control(frame)
    assert out.iloc[0]["budget"] == 100.0
    assert out.attrs["invalid_values"] == [
        {"chantier": "A", "poste": "x", "colonne": "budget", "valeur": "abc"}]


def test_chantier_cost_control_no_invalid_values_on_clean_data():
    from core_operations import chantier_cost_control
    out = chantier_cost_control(pd.read_csv("data/demo_chantier_costs.csv"))
    assert out.attrs["invalid_values"] == []


def test_employee_and_office_column_labels_do_not_collide():
    import ast
    import pathlib
    tree = ast.parse(pathlib.Path("app.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict) and len(node.keys) > 20:
            keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
            assert len(keys) == len(set(keys)), "clé dupliquée dans un dictionnaire de libellés"


def test_chantier_cost_control_flags_negative_and_inconsistent_market_values():
    from core_operations import chantier_cost_control

    frame = pd.DataFrame({
        "chantier": ["A", "A", "A"],
        "poste": ["Matériaux", "Main d'œuvre", "Transport"],
        "budget": ["100", "-10", "50"],
        "engage": ["120", "0", "50"],
        "facture": ["90", "0", "30"],
        "paye": ["80", "0", "30"],
        "marche": ["500", "550", "500"],
    })
    report = chantier_cost_control(frame)
    assert report.loc[0, "budget"] == 150
    assert len(report.attrs["negative_values"]) == 1
    assert report.attrs["negative_values"][0]["colonne"] == "budget"
    assert report.attrs["market_inconsistencies"] == [
        {"chantier": "A", "montants_marche": [500.0, 550.0]}
    ]


def test_chantier_cost_control_flags_non_finite_values():
    from core_operations import chantier_cost_control

    frame = pd.DataFrame({
        "chantier": ["A"], "poste": ["Matériaux"], "budget": [float("inf")],
        "engage": ["10"], "facture": ["10"], "paye": ["0"], "marche": ["100"],
    })
    report = chantier_cost_control(frame)
    assert report.loc[0, "budget"] == 0
    assert report.attrs["invalid_values"][0]["valeur"] == float("inf")


def test_payroll_and_office_charts_use_distinct_business_columns():
    from pathlib import Path

    source = Path("app.py").read_text(encoding="utf-8")
    assert 'employees.groupby("poste")["salaire_brut"]' in source
    assert 'color=alt.Color("poste:N"' in source
    assert 'y=alt.Y("poste_depense:N"' in source
    assert 'color=alt.Color("poste_depense:N"' in source


def test_directory_permission_is_not_available_to_viewer():
    from auth import can

    assert can("admin", "directories")
    assert can("user", "directories")
    assert not can("viewer", "directories")
