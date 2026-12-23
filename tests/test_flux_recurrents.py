# Tests des flux récurrents, données entièrement synthétiques.
import pandas as pd
import pytest

from core import recurring_occurrences, weekly_forecast_with_payroll
from flux_recurrents import (charger_flux, confirmer_flux, creer_flux,
                             flux_pour_prevision, modifier_flux, resume_flux,
                             sauvegarder_flux)

# Flux synthétique de référence, loyer mensuel fictif.
LOYER = {"libelle": "Loyer fictif", "montant": -1200.0,
         "frequence": "mensuelle", "date_debut": "2026-01-05",
         "statut": "a_confirmer"}


# Création valide puis refus d'une saisie invalide.
def test_creation_et_refus_invalide():
    liste, flux = creer_flux([], LOYER)
    assert len(liste) == 1 and flux["id"]
    with pytest.raises(ValueError):
        creer_flux([], {**LOYER, "montant": 0})
    with pytest.raises(ValueError):
        creer_flux([], {**LOYER, "frequence": "quotidienne"})


# Modification du montant, identifiant préservé, inconnu refusé.
def test_modification():
    liste, flux = creer_flux([], LOYER)
    liste, modifie = modifier_flux(liste, flux["id"], {"montant": -1250.0})
    assert modifie["montant"] == -1250.0 and modifie["id"] == flux["id"]
    with pytest.raises(ValueError):
        modifier_flux(liste, "inconnu", {"montant": -1.0})


# Règle à confirmer : visible dans le résumé, hors prévision.
def test_a_confirmer_hors_prevision():
    liste, _ = creer_flux([], LOYER)
    assert flux_pour_prevision(liste) == []
    resume = resume_flux(liste)
    assert resume["a_confirmer"] == 1 and resume["stable"] == 0
    assert resume["montant_a_confirmer"] == -1200.0


# Confirmation : le flux devient stable et alimente la prévision.
def test_confirmation():
    liste, flux = creer_flux([], LOYER)
    liste, confirme = confirmer_flux(liste, flux["id"])
    assert confirme["statut"] == "stable"
    assert flux_pour_prevision(liste)[0]["libelle"] == "Loyer fictif"
    assert resume_flux(liste)["montant_stable"] == -1200.0


# Occurrence déjà comptabilisée jamais régénérée par le moteur.
def test_occurrence_comptabilisee_non_regeneree():
    flux = {**LOYER, "statut": "stable",
            "occurrences_comptabilisees": ["2026-01-05"]}
    occurrences = recurring_occurrences(
        [flux], today="2026-01-01", weeks=13)
    dates = [d.strftime("%Y-%m-%d") for d in occurrences["date"]]
    assert "2026-01-05" not in dates
    assert "2026-02-05" in dates and "2026-03-05" in dates


# Delta de prévision 13 semaines : confirmé compte, à confirmer non.
def test_delta_prevision_13_semaines():
    vide = pd.DataFrame(columns=["date", "amount", "counterparty", "category"])
    base = weekly_forecast_with_payroll(
        vide, today="2026-01-01", opening_balance=10000.0)
    liste, flux = creer_flux([], LOYER)
    sans = weekly_forecast_with_payroll(
        vide, today="2026-01-01", opening_balance=10000.0,
        recurring_flows=flux_pour_prevision(liste))
    assert sans["solde_projete"].iloc[-1] == base["solde_projete"].iloc[-1]
    liste, _ = confirmer_flux(liste, flux["id"])
    avec = weekly_forecast_with_payroll(
        vide, today="2026-01-01", opening_balance=10000.0,
        recurring_flows=flux_pour_prevision(liste))
    # Trois loyers fictifs dans l'horizon : 5 janvier, 5 février, 5 mars.
    delta = avec["solde_projete"].iloc[-1] - base["solde_projete"].iloc[-1]
    assert delta == -3600.0
    assert avec["flux_recurrents"].sum() == -3600.0


# Stockage local JSON sans base : aller-retour et fichier absent.
def test_stockage_local_sans_base(tmp_path):
    chemin = tmp_path / "flux.json"
    assert charger_flux(chemin) == []
    liste, flux = creer_flux([], LOYER)
    liste, _ = confirmer_flux(liste, flux["id"])
    sauvegarder_flux(chemin, liste)
    relu = charger_flux(chemin)
    assert len(relu) == 1 and relu[0]["statut"] == "stable"
    assert relu[0]["montant"] == -1200.0
