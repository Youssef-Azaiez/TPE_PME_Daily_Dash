# Flux récurrents explicites : saisie, confirmation et stockage local.
"""Écran des flux récurrents de Daily Dash.

Règle simple : seuls les flux actifs et confirmés (statut « stable »)
alimentent la prévision 13 semaines. Un flux « à confirmer » reste
visible dans l'écran mais n'entre dans aucun calcul. Le stockage est un
fichier JSON local : aucune base de données n'est obligatoire.
"""
import json
import math
import uuid
from datetime import date
from pathlib import Path

# Fréquences acceptées, alignées sur le moteur de prévision existant.
FREQUENCES = ("hebdomadaire", "mensuelle", "trimestrielle", "annuelle")

# Statuts visibles dans l'écran : stable confirmé, ou à confirmer.
STATUTS = ("stable", "a_confirmer")


# Validation d'un flux saisi, sans jamais deviner une valeur manquante.
def valider_flux(flux):
    """Retourne la liste des erreurs du flux, vide si le flux est valide."""
    erreurs = []
    if not str(flux.get("libelle", "")).strip():
        erreurs.append("libellé manquant")
    montant = flux.get("montant")
    if isinstance(montant, bool) or not isinstance(montant, (int, float)) \
            or not math.isfinite(montant) or montant == 0:
        erreurs.append("montant signé non nul requis")
    if flux.get("frequence") not in FREQUENCES:
        erreurs.append("fréquence invalide")
    if flux.get("statut", "a_confirmer") not in STATUTS:
        erreurs.append("statut invalide")
    debut = _parse_date(flux.get("date_debut"))
    if debut is None:
        erreurs.append("date de début invalide")
    fin_brute = flux.get("date_fin")
    if fin_brute not in (None, ""):
        fin = _parse_date(fin_brute)
        if fin is None:
            erreurs.append("date de fin invalide")
        elif debut is not None and fin < debut:
            erreurs.append("date de fin avant la date de début")
    return erreurs


# Lecture d'une date ISO, None si la valeur est illisible.
def _parse_date(valeur):
    try:
        return date.fromisoformat(str(valeur)[:10])
    except (TypeError, ValueError):
        return None


# Normalisation d'un flux valide vers le format stocké et affiché.
def normaliser_flux(flux, identifiant=None):
    """Copie propre du flux, montant arrondi, dates ISO, statut explicite."""
    return {
        "id": identifiant or flux.get("id") or uuid.uuid4().hex[:12],
        "libelle": str(flux["libelle"]).strip(),
        "montant": round(float(flux["montant"]), 2),
        "frequence": flux["frequence"],
        "date_debut": _parse_date(flux["date_debut"]).isoformat(),
        "date_fin": (_parse_date(flux["date_fin"]).isoformat()
                     if flux.get("date_fin") not in (None, "") else None),
        "actif": bool(flux.get("actif", True)),
        "statut": flux.get("statut", "a_confirmer"),
        "counterparty": str(flux.get("counterparty", "")).strip(),
        "category": str(flux.get("category", "")).strip(),
        "occurrences_comptabilisees": [
            d.isoformat() for d in
            (_parse_date(v) for v in flux.get("occurrences_comptabilisees") or [])
            if d is not None],
    }


# Création d'un flux dans la liste, refusée si la saisie est invalide.
def creer_flux(flux_liste, flux):
    """Ajoute un flux validé ; lève ValueError avec les erreurs sinon."""
    erreurs = valider_flux(flux)
    if erreurs:
        raise ValueError(" ; ".join(erreurs))
    nouveau = normaliser_flux(flux)
    return list(flux_liste) + [nouveau], nouveau


# Modification d'un flux existant, identifiant et occurrences préservés.
def modifier_flux(flux_liste, identifiant, changements):
    """Applique les changements validés au flux visé, liste inchangée sinon."""
    resultat = []
    trouve = None
    for flux in flux_liste:
        if flux.get("id") == identifiant:
            fusion = {**flux, **changements, "id": identifiant}
            erreurs = valider_flux(fusion)
            if erreurs:
                raise ValueError(" ; ".join(erreurs))
            trouve = normaliser_flux(fusion, identifiant=identifiant)
            resultat.append(trouve)
        else:
            resultat.append(flux)
    if trouve is None:
        raise ValueError("flux introuvable")
    return resultat, trouve


# Confirmation d'un flux : il devient stable et entre en prévision.
def confirmer_flux(flux_liste, identifiant):
    """Passe le flux en statut stable, après revalidation complète."""
    return modifier_flux(flux_liste, identifiant, {"statut": "stable"})


# Sélection des seuls flux qui alimentent la prévision 13 semaines.
def flux_pour_prevision(flux_liste):
    """Flux actifs et stables uniquement ; à confirmer = visible, hors calcul."""
    return [flux for flux in flux_liste
            if flux.get("actif", True) and flux.get("statut") == "stable"
            and not valider_flux(flux)]


# Résumé visible stable contre à confirmer, en nombre et en montant.
def resume_flux(flux_liste):
    """Comptes et montants par statut, pour les cartes de l'écran."""
    resume = {"stable": 0, "a_confirmer": 0,
              "montant_stable": 0.0, "montant_a_confirmer": 0.0}
    for flux in flux_liste:
        statut = flux.get("statut", "a_confirmer")
        if statut in STATUTS:
            resume[statut] += 1
            resume[f"montant_{statut}"] += float(flux.get("montant") or 0)
    resume["montant_stable"] = round(resume["montant_stable"], 2)
    resume["montant_a_confirmer"] = round(resume["montant_a_confirmer"], 2)
    return resume


# Chargement du fichier local, liste vide si absent ou illisible.
def charger_flux(chemin):
    """Lit le JSON local ; jamais d'erreur bloquante sans base de données."""
    chemin = Path(chemin)
    if not chemin.exists():
        return []
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(donnees, list):
        return []
    return [normaliser_flux(flux) for flux in donnees
            if isinstance(flux, dict) and not valider_flux(flux)]


# Sauvegarde locale atomique du fichier JSON des flux.
def sauvegarder_flux(chemin, flux_liste):
    """Écrit via fichier temporaire puis remplacement, sans base requise."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    temporaire = chemin.with_suffix(chemin.suffix + ".tmp")
    temporaire.write_text(
        json.dumps(list(flux_liste), ensure_ascii=False, indent=2),
        encoding="utf-8")
    temporaire.replace(chemin)
    return chemin
