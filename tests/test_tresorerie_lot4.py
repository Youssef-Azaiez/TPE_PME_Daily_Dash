"""Lot 4 : trésorerie, récurrents, prévisions — références manuelles A-G."""
import pandas as pd
import pytest

from core import (classify_flow_dates, forecast_breakdown, forecast_quality_report,
                  forecast_scenarios, preprocess_invoices, recurring_charges,
                  recurring_occurrences, weekly_forecast,
                  weekly_forecast_with_payroll)

TODAY = "2026-06-15"  # lundi


def tx(rows):
    return pd.DataFrame(rows, columns=["date", "amount", "counterparty", "category", "account"])


def empty():
    return tx([]).assign(date=pd.to_datetime([]), amount=pd.Series(dtype=float))


# A : 10 000 + encaissement daté 2 000 à J+5 = 12 000 en semaine 1.
def test_a_encaissement_date_reference():
    df = tx([(pd.Timestamp("2026-06-20"), 2000.0, "Client", "Clients", "principal")])
    w = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=10000.0)
    assert w.attrs["solde_actuel"] == 10000.0
    assert w["solde_projete"].iloc[0] == 12000.0


# B : 10 000 - décaissement daté 1 500 à J+3 = 8 500.
def test_b_decaissement_date_reference():
    df = tx([(pd.Timestamp("2026-06-18"), -1500.0, "Fourn.", "Achats", "principal")])
    w = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=10000.0)
    assert w["solde_projete"].iloc[0] == 8500.0


# C : loyer mensuel 1 000, chaque occurrence une fois, historique exclu.
def test_c_loyer_chaque_occurrence_une_fois():
    history = tx([(pd.Timestamp(f"2026-0{m}-01"), -1000.0, "SCI Bail", "Loyer", "principal")
                  for m in (3, 4, 5, 6)])
    flows = [{"libelle": "Loyer", "montant": -1000.0, "frequence": "mensuelle",
              "date_debut": "2026-03-01", "actif": True,
              "counterparty": "SCI Bail", "category": "Loyer",
              "occurrences_comptabilisees": ["2026-06-01"]}]
    occ = recurring_occurrences(flows, today=TODAY, weeks=13)
    assert [str(d.date()) for d in occ["date"]] == ["2026-07-01", "2026-08-01", "2026-09-01"]
    w = weekly_forecast(history, weeks=13, today=TODAY, opening_balance=10000.0,
                        recurring_flows=flows)
    assert w["flux_recurrents"].sum() == -3000.0
    assert (w["decaissement_retenu"] == w["flux_recurrents"]).all()


# D : facture 5 000 réglée 2 000, seul le reste 3 000 est intégré.
def test_d_facture_partielle_reste_seul():
    inv = pd.DataFrame({"client": ["A"], "amount": [5000.0],
                        "due_date": pd.to_datetime(["2026-06-20"]),
                        "solde_restant": [3000.0], "montant_regle": [2000.0]})
    w = weekly_forecast(empty(), inv, weeks=1, today=TODAY, opening_balance=10000.0)
    assert w["factures_a_echoir"].iloc[0] == 3000.0
    assert w["solde_projete"].iloc[0] == 13000.0


# E : non daté 2 500, solde daté non diminué, indicateur séparé, alerte.
def test_e_non_date_indicateur_separe():
    df = tx([(pd.NaT, -2500.0, "Inconnu", "Achats", "principal")])
    w = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=10000.0)
    assert w["solde_projete"].iloc[0] == 10000.0
    q = w.attrs["qualite"]
    assert q["transactions"]["montant_non_date"] == -2500.0
    assert q["prevision_incomplete"] and "incomplète" in q["alerte"]
    assert q["anomalies"][0]["statut"] == "non daté"


# F : transfert interne validé 1 000, ni entrée ni sortie consolidée.
def test_f_transfert_interne_ni_entree_ni_sortie():
    from core import find_internal_transfers
    df = tx([(pd.Timestamp("2026-06-10"), -1000.0, "Virement interne", "Virements", "a"),
             (pd.Timestamp("2026-06-10"), 1000.0, "Virement interne", "Virements", "b")])
    transfers = find_internal_transfers(df)
    decisions = {transfers["detection_id"].iloc[0]: "confirme"}
    w = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=10000.0,
                        transfers=transfers, transfer_decisions=decisions)
    assert w["encaissement_retenu"].iloc[0] == 0.0
    assert w["decaissement_retenu"].iloc[0] == 0.0
    assert w["solde_projete"].iloc[0] == 10000.0


# G : doublon potentiel jamais doublé automatiquement dans la prévision
# (détection seule, aucune suppression ni génération).
def test_g_doublon_potentiel_pas_de_generation():
    from core import find_duplicates
    df = tx([(pd.Timestamp("2026-06-10"), -500.0, "Fourn.", "Achats", "principal")] * 2)
    assert len(find_duplicates(df)) == 2
    w = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=10000.0)
    assert w.attrs["solde_actuel"] == 9000.0  # données sources inchangées
    assert len(df) == 2


def test_classification_quatre_statuts():
    df = tx([(pd.Timestamp("2026-06-10"), 100.0, "A", "X", "p"),
             (pd.NaT, -200.0, "B", "X", "p"),
             ("pas-une-date", -300.0, "C", "X", "p"),
             (pd.Timestamp("2026-06-20"), 400.0, "D", "X", "p")])
    c = classify_flow_dates(df, today=TODAY)
    assert (c["dates"], c["non_dates"], c["dates_invalides"], c["a_confirmer"]) == (1, 1, 1, 1)
    assert {a["statut"] for a in c["anomalies"]} == {"non daté", "date invalide", "à confirmer"}


def test_facture_sans_echeance_tracee_import():
    inv = preprocess_invoices(pd.DataFrame({
        "client": ["A", "B"], "montant": [5000, 3000],
        "date d'echeance": ["", "2026-06-20"]}))
    assert len(inv) == 1
    assert inv.attrs["rejected_rows"][0]["motif"].startswith("échéance absente")


def test_facture_date_invalide_tracee_import():
    inv = preprocess_invoices(pd.DataFrame({
        "client": ["A"], "montant": [5000], "date d'echeance": ["32/13/2026"]}))
    assert len(inv) == 0
    assert "date invalide" in inv.attrs["rejected_rows"][0]["motif"]


def test_fournisseur_non_date_et_negatif_signales():
    sp = pd.DataFrame({"date": [pd.NaT, pd.Timestamp("2026-06-18")],
                       "amount": [2500.0, -500.0]})
    w = weekly_forecast(empty(), weeks=1, today=TODAY, opening_balance=10000.0,
                        supplier_payments=sp)
    assert w["solde_projete"].iloc[0] == 10000.0
    q = w.attrs["qualite"]
    assert q["decaissements_non_dates"] == 2500.0
    assert any("invalide ou négatif" in a["motif"] for a in q["anomalies"])


def test_solde_ouverture_invalide_refuse():
    for bad in (float("nan"), float("inf"), True, "abc"):
        with pytest.raises(ValueError):
            weekly_forecast(empty(), weeks=1, today=TODAY, opening_balance=bad)


def test_facteurs_scenario_negatifs_refuses():
    with pytest.raises(ValueError):
        weekly_forecast(empty(), weeks=1, today=TODAY, inflow_factor=-1)
    with pytest.raises(ValueError):
        weekly_forecast(empty(), weeks=1, today=TODAY, client_delay_days=-5)


def test_recurrent_inactif_aucune_occurrence():
    occ = recurring_occurrences([{"libelle": "X", "montant": -100.0,
                                  "frequence": "mensuelle", "date_debut": "2026-06-01",
                                  "actif": False}], today=TODAY)
    assert len(occ) == 0


def test_recurrent_date_fin_respectee():
    occ = recurring_occurrences([{"libelle": "X", "montant": -100.0,
                                  "frequence": "mensuelle", "date_debut": "2026-06-20",
                                  "date_fin": "2026-07-31"}], today=TODAY, weeks=13)
    assert [str(d.date()) for d in occ["date"]] == ["2026-06-20", "2026-07-20"]


def test_recurrent_hebdomadaire_bornes_horizon():
    occ = recurring_occurrences([{"libelle": "X", "montant": 100.0,
                                  "frequence": "hebdomadaire", "date_debut": "2026-06-15"}],
                                today=TODAY, weeks=2)
    assert [str(d.date()) for d in occ["date"]] == ["2026-06-15", "2026-06-22"]


def test_recurrent_mois_court_ancrage():
    occ = recurring_occurrences([{"libelle": "X", "montant": -100.0,
                                  "frequence": "mensuelle", "date_debut": "2026-01-31"}],
                                today="2026-02-01", weeks=9)
    assert [str(d.date()) for d in occ["date"]] == ["2026-02-28", "2026-03-31"]


def test_recurrent_invalide_anomalie():
    occ = recurring_occurrences([{"libelle": "X", "montant": 0,
                                  "frequence": "quotidienne", "date_debut": ""}],
                                today=TODAY)
    assert len(occ) == 0 and occ.attrs["anomalies"]


def test_factures_variables_pas_recurrent_confirme():
    rows = [(pd.Timestamp(f"2026-0{m}-05"), -1000.0 - m * 137, "Fourn. X", "Achats", "p")
            for m in range(1, 5)]
    rec = recurring_charges(tx(rows))
    assert rec["statut_recurrence"].iloc[0] == "à confirmer"


def test_loyer_stable_recurrent_confirme():
    rows = [(pd.Timestamp(f"2026-0{m}-01"), -1000.0, "SCI", "Loyer", "p")
            for m in range(1, 5)]
    rec = recurring_charges(tx(rows))
    assert rec["statut_recurrence"].iloc[0] == "récurrent confirmé"


def test_scenarios_ordonnes_sources_non_modifiees():
    df = tx([(pd.Timestamp("2026-06-01"), 3000.0, "A", "Clients", "p"),
             (pd.Timestamp("2026-06-02"), -1000.0, "B", "Achats", "p")])
    before = df.copy(deep=True)
    sc = forecast_scenarios(df, today=TODAY, opening_balance=10000.0)
    finals = [sc[k]["solde_final_estime"] for k in ("prudent", "realiste", "optimiste")]
    assert finals[0] <= finals[1] <= finals[2]
    assert all(sc[k]["hypotheses"] for k in ("prudent", "realiste", "optimiste"))
    pd.testing.assert_frame_equal(df, before)


def test_scenario_alerte_non_date():
    df = tx([(pd.NaT, -2500.0, "?", "Achats", "p")])
    sc = forecast_scenarios(df, today=TODAY, opening_balance=10000.0)
    assert "incomplète" in sc["avertissement"]


def test_horizon_13_semaines_borne_exacte():
    inv = pd.DataFrame({"client": ["A", "B"], "amount": [100.0, 200.0],
                        "due_date": [pd.Timestamp(TODAY) + pd.Timedelta(weeks=13) - pd.Timedelta(days=1),
                                     pd.Timestamp(TODAY) + pd.Timedelta(weeks=13)]})
    w = weekly_forecast(empty(), inv, weeks=13, today=TODAY, opening_balance=0.0)
    assert w["factures_a_echoir"].sum() == 100.0


def test_paie_sans_double_comptage_avec_recurrent():
    df = tx([(pd.Timestamp("2026-05-28"), -1420.0, "Paie", "Salaires et charges sociales", "p")])
    emp = pd.DataFrame({"salaire_brut": [1000.0], "salaire_net": [780.0]})
    w = weekly_forecast_with_payroll(df, employees=emp, weeks=6, today=TODAY,
                                     opening_balance=10000.0)
    assert w["paie_programmee"].sum() == -1420.0  # 28/06 une fois
    assert (w["decaissement_retenu"] == 0).all()


def test_breakdown_qualite_et_solde_date():
    df = tx([(pd.Timestamp("2026-06-20"), 2000.0, "A", "Clients", "p"),
             (pd.NaT, -500.0, "B", "Achats", "p")])
    bd = forecast_breakdown(df, today=TODAY, opening_balance=10000.0)
    assert bd["solde_actuel_estime"] == 10000.0
    assert bd["qualite"]["prevision_incomplete"]


def test_quality_report_anomalies_consultables():
    q = forecast_quality_report(tx([(pd.NaT, -100.0, "RefX", "Achats", "p")]), today=TODAY)
    a = q["anomalies"][0]
    assert set(a) == {"reference", "montant", "date", "motif", "statut"}


def test_montant_invalide_transaction_exclu_signale():
    df = tx([(pd.Timestamp("2026-06-10"), float("nan"), "A", "X", "p")])
    w = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=10000.0)
    assert w["solde_projete"].iloc[0] == 10000.0


def test_ancien_format_sans_colonnes_optionnelles():
    df = pd.DataFrame({"date": pd.to_datetime(["2026-06-10"]), "amount": [500.0],
                       "counterparty": ["A"], "category": ["Clients"]})
    w = weekly_forecast(df, weeks=1, today=TODAY, opening_balance=1000.0)
    assert w.attrs["solde_actuel"] == 1500.0
