# Suivi de facturation électronique sur données fictives de démonstration.
# Aucune transmission vers une plateforme agréée, aucune conformité promise.
from datetime import date

# Échéance d'émission des PME affichée à titre de préparation.
ECHEANCE_PME = date(2027, 9, 1)

# Statuts de cycle de vie suivis dans la démonstration.
STATUTS = ("déposée", "rejetée", "refusée", "encaissée")

# Factures entièrement fictives, une par statut au minimum.
DEMO_FACTURES_ELECTRONIQUES = [
    # Facture acceptée par la plateforme, en attente d'encaissement.
    {"numero": "DEMO-2026-001", "client": "Client fictif Alpha",
     "montant_ttc": 12480.00, "date_emission": "2026-12-02",
     "statut": "déposée", "plateforme_agreee": "Plateforme démo A"},
    # Facture rejetée pour un motif technique fictif à corriger.
    {"numero": "DEMO-2026-002", "client": "Client fictif Bravo",
     "montant_ttc": 5320.50, "date_emission": "2026-12-05",
     "statut": "rejetée", "plateforme_agreee": "Plateforme démo A"},
    # Facture refusée par le client fictif, litige à traiter.
    {"numero": "DEMO-2026-003", "client": "Client fictif Charlie",
     "montant_ttc": 8910.00, "date_emission": "2026-11-24",
     "statut": "refusée", "plateforme_agreee": "Plateforme démo B"},
    # Facture encaissée, cycle terminé.
    {"numero": "DEMO-2026-004", "client": "Client fictif Delta",
     "montant_ttc": 21750.75, "date_emission": "2026-11-10",
     "statut": "encaissée", "plateforme_agreee": "Plateforme démo B"},
    # Seconde facture déposée pour un total déposé non trivial.
    {"numero": "DEMO-2026-005", "client": "Client fictif Echo",
     "montant_ttc": 3640.00, "date_emission": "2026-12-12",
     "statut": "déposée", "plateforme_agreee": "Plateforme démo A"},
]


# Valide une facture de démonstration et ses champs obligatoires.
def validate_facture(facture):
    # Champs requis pour l'affichage et les totaux.
    for champ in ("numero", "client", "montant_ttc", "date_emission",
                  "statut", "plateforme_agreee"):
        # Un champ absent ou vide rend la facture inexploitable.
        if facture.get(champ) in (None, ""):
            raise ValueError(f"Champ manquant : {champ}")
    # Le statut doit appartenir au cycle de vie suivi.
    if facture["statut"] not in STATUTS:
        raise ValueError(f"Statut inconnu : {facture['statut']}")
    # Le montant doit être strictement positif.
    if float(facture["montant_ttc"]) <= 0:
        raise ValueError("Montant TTC doit être positif")
    return True


# Résume nombre et montant par statut, dans l'ordre du cycle de vie.
def resume_par_statut(factures=None):
    # Par défaut, seules les données fictives de démonstration.
    factures = DEMO_FACTURES_ELECTRONIQUES if factures is None else factures
    # Initialise chaque statut à zéro pour un affichage complet.
    resume = {statut: {"nombre": 0, "montant_ttc": 0.0} for statut in STATUTS}
    # Agrège chaque facture validée dans son statut.
    for facture in factures:
        # Rejette toute facture mal formée avant agrégation.
        validate_facture(facture)
        resume[facture["statut"]]["nombre"] += 1
        resume[facture["statut"]]["montant_ttc"] += float(facture["montant_ttc"])
    return resume


# Calcule les jours restants avant l'échéance PME.
def jours_avant_echeance(aujourdhui=None):
    # Date du jour par défaut, injectable pour les tests.
    aujourdhui = aujourdhui or date.today()
    return (ECHEANCE_PME - aujourdhui).days
