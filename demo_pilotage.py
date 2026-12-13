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
