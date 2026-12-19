# Tests du module facturation électronique (données fictives).
from datetime import date

import pytest

from facturation_electronique import (DEMO_FACTURES_ELECTRONIQUES, ECHEANCE_PME,
                                      STATUTS, jours_avant_echeance,
                                      resume_par_statut, validate_facture)


# Les quatre statuts sont présents dans la démonstration.
def test_quatre_statuts_demo():
    # Chaque statut du cycle de vie a au moins une facture fictive.
    assert {f["statut"] for f in DEMO_FACTURES_ELECTRONIQUES} == set(STATUTS)


# Chaque facture fictive porte une plateforme agréée.
def test_plateforme_agreee_presente():
    # Le champ plateforme est renseigné et marqué démo.
    assert all("démo" in f["plateforme_agreee"]
               for f in DEMO_FACTURES_ELECTRONIQUES)


# Le résumé agrège nombre et montant par statut.
def test_resume_par_statut():
    # Totaux attendus calculés depuis les données fictives.
    resume = resume_par_statut()
    assert resume["déposée"] == {"nombre": 2, "montant_ttc": 16120.00}
    assert resume["encaissée"]["nombre"] == 1
    assert sum(v["nombre"] for v in resume.values()) == 5


# Un statut inconnu est rejeté.
def test_statut_inconnu_rejete():
    # Copie modifiée avec un statut hors cycle de vie.
    facture = dict(DEMO_FACTURES_ELECTRONIQUES[0], statut="payée")
    with pytest.raises(ValueError):
        validate_facture(facture)


# L'échéance PME est le 1er septembre 2027.
def test_echeance_pme():
    # Date exacte et compte à rebours cohérent.
    assert ECHEANCE_PME == date(2027, 9, 1)
    assert jours_avant_echeance(date(2027, 8, 1)) == 31
