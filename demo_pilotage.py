"""Données fictives de pilotage : documents, cautions, achats, sous-traitants."""
from core import CHANTIER_DOCS, SALARIE_DOCS, SOUS_TRAITANT_DOCS


def _docs(required, missing):
    return {d: d not in missing for d in required}


DEMO_CHANTIER_DOCS = [
    {"entite": "Bureaux Horizon", "documents": _docs(CHANTIER_DOCS, ["PV de réception", "DGD"])},
    {"entite": "Résidence Les Oliviers", "documents": _docs(CHANTIER_DOCS, ["DGD"])},
    {"entite": "Rénovation Hôtel Bellevue", "documents": _docs(CHANTIER_DOCS, ["Caution", "PV de réception", "DGD"])},
    {"entite": "Entrepôt Logisud", "documents": _docs(CHANTIER_DOCS, ["Ordre de service", "Plan de prévention", "PV de réception", "DGD"])},
    {"entite": "Maison individuelle Dupont", "documents": _docs(CHANTIER_DOCS, [])},
    {"entite": "École Jules Ferry", "documents": _docs(CHANTIER_DOCS, ["DGD"])},
]

DEMO_CAUTIONS = [
    {"chantier": "Résidence Les Oliviers", "type": "Retenue de garantie", "montant": 49000, "echeance": "2027-03-15"},
    {"chantier": "École Jules Ferry", "type": "Caution de bonne fin", "montant": 25600, "echeance": "2027-01-20"},
    {"chantier": "Maison individuelle Dupont", "type": "Retenue de garantie", "montant": 14250, "echeance": "2026-11-30"},
    {"chantier": "Bureaux Horizon", "type": "Caution de démarrage", "montant": 105000, "echeance": "2027-09-01"},
]

DEMO_ACHATS = [
    {"chantier": "Bureaux Horizon", "statut": "commande", "montant": 420000},
    {"chantier": "Bureaux Horizon", "statut": "livre", "montant": 310000},
    {"chantier": "Bureaux Horizon", "statut": "facture", "montant": 285000},
    {"chantier": "Bureaux Horizon", "statut": "paye", "montant": 240000},
    {"chantier": "Résidence Les Oliviers", "statut": "commande", "montant": 520000},
    {"chantier": "Résidence Les Oliviers", "statut": "livre", "montant": 470000},
    {"chantier": "Résidence Les Oliviers", "statut": "facture", "montant": 455000},
    {"chantier": "Résidence Les Oliviers", "statut": "paye", "montant": 430000},
    {"chantier": "Rénovation Hôtel Bellevue", "statut": "commande", "montant": 310000},
    {"chantier": "Rénovation Hôtel Bellevue", "statut": "livre", "montant": 295000},
    {"chantier": "Rénovation Hôtel Bellevue", "statut": "facture", "montant": 290000},
    {"chantier": "Rénovation Hôtel Bellevue", "statut": "paye", "montant": 250000},
]

DEMO_SOUS_TRAITANTS = [
    {"entite": "Plomberie Martin SARL", "documents": _docs(SOUS_TRAITANT_DOCS, [])},
    {"entite": "Élec Plus SAS", "documents": _docs(SOUS_TRAITANT_DOCS, ["Attestation de vigilance"])},
    {"entite": "Menuiserie Bois & Fils", "documents": _docs(SOUS_TRAITANT_DOCS, ["Agrément du maître d'ouvrage", "Attestation assurance décennale"])},
    {"entite": "Peinture Rénov", "documents": _docs(SOUS_TRAITANT_DOCS, ["Kbis", "Attestation URSSAF", "Attestation de vigilance"])},
]

DEMO_SALARIE_DOCS = [
    {"entite": "Léa Martin", "documents": _docs(SALARIE_DOCS, [])},
    {"entite": "Hugo Bernard", "documents": _docs(SALARIE_DOCS, ["Visite médicale"])},
    {"entite": "Emma Petit", "documents": _docs(SALARIE_DOCS, [])},
    {"entite": "Jade Richard", "documents": _docs(SALARIE_DOCS, ["Attestation de formation sécurité", "Visite médicale"])},
    {"entite": "Noah Durand", "documents": _docs(SALARIE_DOCS, ["Contrat signé"])},
]

DEMO_ECHEANCES = [
    {"libelle": "URSSAF — cotisations mensuelles", "categorie": "Social", "echeance": "2026-12-15", "montant": 8500},
    {"libelle": "TVA — déclaration mensuelle", "categorie": "Fiscal", "echeance": "2026-12-24", "montant": 5400},
    {"libelle": "Paie — versement des salaires", "categorie": "Social", "echeance": "2026-12-28", "montant": 17481},
    {"libelle": "Assurance RC décennale — renouvellement", "categorie": "Assurance", "echeance": "2027-01-01", "montant": 8900},
    {"libelle": "Contrôle technique véhicules", "categorie": "Matériel", "echeance": "2027-01-18", "montant": 450},
    {"libelle": "Loyer bureaux", "categorie": "Charges", "echeance": "2027-01-01", "montant": 2400},
    {"libelle": "Attestation de vigilance sous-traitants", "categorie": "Conformité", "echeance": "2026-12-10", "montant": None},
]

DEMO_VALIDATIONS = [
    {"libelle": "Achat matériaux Bureaux Horizon", "demandeur": "Conducteur de travaux",
     "montant": 18500, "date": "2026-12-10", "valideur": "Direction", "statut": "en attente"},
    {"libelle": "Location grue Résidence Les Oliviers", "demandeur": "Chef de chantier",
     "montant": 6200, "date": "2026-12-11", "valideur": "Direction", "statut": "en attente"},
    {"libelle": "Congés Emma Petit — semaine 52", "demandeur": "Emma Petit",
     "montant": None, "date": "2026-12-09", "valideur": "Office Manager", "statut": "en attente"},
    {"libelle": "Devis réparation camion benne", "demandeur": "Assistant administratif",
     "montant": 1400, "date": "2026-12-12", "valideur": "Direction", "statut": "en attente"},
    {"libelle": "Fournitures bureau décembre", "demandeur": "Assistant administratif",
     "montant": 320, "date": "2026-12-05", "valideur": "Office Manager", "statut": "validée"},
]
