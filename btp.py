"""Modules BTP en données réelles : imports CSV/XLSX validés, alertes, calculs.

Chaque import normalise les en-têtes (accents/casse tolérés), contrôle les
formats et rejette les lignes incohérentes avec une raison précise
(attribut ``rejected_rows``), sans jamais inventer de donnée. Les modules
fonctionnent intégralement en local, sans base de données.
"""
import math
import re
import unicodedata

import pandas as pd

from core import normalize, parse_amount


def _slug(text):
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


# Schémas d'import : champ -> (alias acceptés, type, obligatoire)
SCHEMAS = {
    "achats": {
        "reference": (["reference", "ref", "bon_de_commande", "numero_commande", "commande"], "text", False),
        "fournisseur": (["fournisseur", "supplier"], "text", True),
        "chantier": (["chantier", "affaire", "projet"], "text", False),
        "montant_commande": (["montant_commande", "commande_montant", "commande"], "amount", False),
        "montant_livre": (["montant_livre", "livre"], "amount", False),
        "montant_facture": (["montant_facture", "facture", "facture_fournisseur"], "amount", False),
        "montant_paye": (["montant_paye", "paye", "regle"], "amount", False),
        "date_commande": (["date_commande"], "date", False),
        "date_echeance": (["date_echeance", "echeance"], "date", False),
        "statut": (["statut"], "text", False),
    },
    "cautions": {
        "chantier": (["chantier", "affaire"], "text", True),
        "type": (["type", "type_caution"], "text", False),
        "montant": (["montant"], "amount", True),
        "date_emission": (["date_emission", "emission"], "date", False),
        "echeance": (["echeance", "date_expiration", "expiration", "date_echeance"], "date", True),
        "statut": (["statut"], "text", False),
    },
    "documents": {
        "entite": (["entite", "nom", "salarie", "fournisseur", "sous_traitant", "chantier"], "text", True),
        "type_entite": (["type_entite", "categorie", "type"], "text", True),
        "document": (["document", "piece", "justificatif"], "text", True),
        "present": (["present", "fourni", "valide"], "bool", False),
        "date_expiration": (["date_expiration", "expiration", "echeance"], "date", False),
    },
    "sous_traitants": {
        "raison_sociale": (["raison_sociale", "entreprise", "nom", "sous_traitant"], "text", True),
        "contact": (["contact"], "text", False),
        "email": (["email", "courriel"], "text", False),
        "telephone": (["telephone", "tel"], "text", False),
        "chantier": (["chantier", "affaire"], "text", False),
        "montant_engage": (["montant_engage", "engage"], "amount", False),
        "montant_facture": (["montant_facture", "facture"], "amount", False),
        "montant_paye": (["montant_paye", "paye"], "amount", False),
        "kbis": (["kbis"], "bool", False),
        "urssaf": (["urssaf", "attestation_urssaf"], "bool", False),
        "decennale": (["decennale", "assurance_decennale"], "bool", False),
        "contrat": (["contrat", "contrat_de_sous_traitance"], "bool", False),
        "agrement": (["agrement", "agrement_du_maitre_d_ouvrage"], "bool", False),
        "vigilance": (["vigilance", "attestation_de_vigilance"], "bool", False),
    },
    "echeances": {
        "libelle": (["libelle", "objet", "nom"], "text", True),
        "categorie": (["categorie", "type"], "text", False),
        "echeance": (["echeance", "date_echeance", "date"], "date", True),
        "montant": (["montant", "montant_estime"], "amount", False),
        "statut": (["statut"], "text", False),
    },
    "validations": {
        "libelle": (["libelle", "objet", "demande"], "text", True),
        "demandeur": (["demandeur"], "text", False),
        "montant": (["montant", "montant_demande"], "amount", False),
        "date": (["date", "date_demande"], "date", False),
        "justificatif": (["justificatif", "piece"], "text", False),
        "valideur": (["valideur"], "text", False),
        "statut": (["statut"], "text", False),
        "historique": (["historique", "historique_decision", "decision"], "text", False),
    },
}

_TRUE = {"oui", "yes", "true", "1", "x", "present", "fourni", "valide", "ok"}
_FALSE = {"non", "no", "false", "0", "", "absent", "manquant"}


def _parse_bool(value):
    if isinstance(value, bool):
        return value
    text = normalize("" if value is None else str(value))
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    return None


def normalize_btp(frame, module):
    """Valide un import BTP ; ValueError si colonne obligatoire absente.

    Les lignes rejetées (montant illisible/négatif, date invalide, champ
    obligatoire vide, booléen inconnu) sont listées avec raison dans
    ``result.attrs['rejected_rows']`` et exclues des calculs.
    """
    if module not in SCHEMAS:
        raise ValueError(f"Module BTP inconnu : {module}")
    schema = SCHEMAS[module]
    raw = frame.copy()
    raw.columns = [_slug(c) for c in raw.columns]
    mapping = {}
    for field, (aliases, _kind, _req) in schema.items():
        for alias in aliases:
            if alias in raw.columns and alias not in mapping:
                # 'commande'/'facture' seuls ne doivent pas capter la référence
                if module == "achats" and field == "reference" and alias == "commande" \
                        and "montant_commande" not in raw.columns:
                    continue
                mapping[alias] = field
                break
    present_fields = set(mapping.values())
    missing = [f for f, (_a, _k, req) in schema.items() if req and f not in present_fields]
    if missing:
        raise ValueError("Colonnes obligatoires absentes pour "
                         f"{module} : {', '.join(missing)}")
    out = raw.rename(columns=mapping).astype(object)
    for field in schema:
        if field not in out.columns:
            out[field] = None
    rejected, keep = [], []
    for idx, row in out.iterrows():
        reasons = []
        for field, (_a, kind, req) in schema.items():
            value = row[field]
            empty = value is None or (isinstance(value, float) and math.isnan(value)) \
                or str(value).strip() in ("", "nan", "None", "NaT")
            if empty:
                if req:
                    reasons.append(f"{field} manquant")
                out.at[idx, field] = None
                continue
            if kind == "amount":
                parsed = parse_amount(value)
                if parsed is None or not math.isfinite(float(parsed)):
                    reasons.append(f"{field} illisible : {value!r}")
                elif float(parsed) < 0:
                    reasons.append(f"{field} négatif : {value!r}")
                else:
                    out.at[idx, field] = float(parsed)
            elif kind == "date":
                parsed = pd.to_datetime(value, errors="coerce", dayfirst=True)
                if pd.isna(parsed):
                    reasons.append(f"{field} invalide : {value!r}")
                else:
                    out.at[idx, field] = parsed
            elif kind == "bool":
                parsed = _parse_bool(value)
                if parsed is None:
                    reasons.append(f"{field} oui/non attendu : {value!r}")
                else:
                    out.at[idx, field] = parsed
            else:
                out.at[idx, field] = str(value).strip()
        if reasons:
            rejected.append({"ligne": int(idx) + 2 if isinstance(idx, int) else str(idx),
                             "raison": " ; ".join(reasons)})
        else:
            keep.append(idx)
    result = out.loc[keep, list(schema)].reset_index(drop=True)
    for field, (_a, kind, _r) in schema.items():
        if kind == "amount":
            result[field] = pd.to_numeric(result[field], errors="coerce")
        elif kind == "date":
            result[field] = pd.to_datetime(result[field], errors="coerce")
    result.attrs["rejected_rows"] = rejected
    return result


# --- Analyses par module ---------------------------------------------------

def achats_analysis(achats, today=None):
    """Reste à payer, factures non réglées, commandes non facturées."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    if achats is None or not len(achats):
        return pd.DataFrame(columns=["reference", "fournisseur", "chantier",
                                     "reste_a_payer", "non_facture", "alerte"])
    out = achats.copy()
    for col in ("montant_commande", "montant_livre", "montant_facture", "montant_paye"):
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)
    out["reste_a_payer"] = (out["montant_facture"] - out["montant_paye"]).clip(lower=0).round(2)
    out["non_facture"] = (out["montant_commande"] - out["montant_facture"]).clip(lower=0).round(2)

    def alert(row):
        notes = []
        if row["reste_a_payer"] > 0:
            due = row.get("date_echeance")
            if pd.notna(due) and pd.Timestamp(due) < today:
                notes.append("Facture fournisseur non réglée, échéance dépassée")
            else:
                notes.append("Facture fournisseur non réglée")
        if row["non_facture"] > 0:
            notes.append("Commande non facturée")
        return " ; ".join(notes) if notes else "Soldé"

    out["alerte"] = out.apply(alert, axis=1)
    return out.sort_values("reste_a_payer", ascending=False).reset_index(drop=True)


def supplier_due(achats, today=None, horizon_days=90):
    """Échéances fournisseurs à payer (reste facturé non réglé), pour prévisions."""
    if achats is None or not len(achats):
        return None
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    analysis = achats_analysis(achats, today=today)
    due = analysis[analysis["reste_a_payer"] > 0]
    if not len(due):
        return {"total": 0.0, "en_retard": 0.0, "sous_30_jours": 0.0, "lignes": 0}
    dates = pd.to_datetime(due["date_echeance"], errors="coerce")
    return {
        "total": round(float(due["reste_a_payer"].sum()), 2),
        "en_retard": round(float(due.loc[dates < today, "reste_a_payer"].sum()), 2),
        "sous_30_jours": round(float(
            due.loc[(dates >= today) & (dates <= today + pd.Timedelta(days=30)),
                    "reste_a_payer"].sum()), 2),
        "lignes": int(len(due)),
    }


def documents_analysis(documents, today=None):
    """Complétude, manquants et expirés par entité et type d'entité."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    cols = ["entite", "type_entite", "documents", "presents", "manquants",
            "expires", "completude_pct", "detail"]
    if documents is None or not len(documents):
        return pd.DataFrame(columns=cols)
    rows = []
    for (entite, type_entite), group in documents.groupby(["entite", "type_entite"]):
        missing, expired = [], []
        present = 0
        for _, doc in group.iterrows():
            expiry = doc.get("date_expiration")
            is_expired = pd.notna(expiry) and pd.Timestamp(expiry) < today
            if doc.get("present") is True and not is_expired:
                present += 1
            elif is_expired:
                expired.append(str(doc["document"]))
            else:
                missing.append(str(doc["document"]))
        total = len(group)
        detail = []
        if missing:
            detail.append("Manquants : " + ", ".join(missing))
        if expired:
            detail.append("Expirés : " + ", ".join(expired))
        rows.append({"entite": entite, "type_entite": type_entite, "documents": total,
                     "presents": present, "manquants": len(missing),
                     "expires": len(expired),
                     "completude_pct": round(present / total * 100) if total else 100,
                     "detail": " ; ".join(detail) if detail else "Dossier complet"})
    return pd.DataFrame(rows, columns=cols).sort_values(
        ["completude_pct", "entite"]).reset_index(drop=True)


ST_DOCS = ("kbis", "urssaf", "decennale", "contrat", "agrement", "vigilance")


def sous_traitants_analysis(sous_traitants):
    """Complétude documentaire et reste à payer par sous-traitant."""
    if sous_traitants is None or not len(sous_traitants):
        return pd.DataFrame(columns=["raison_sociale", "completude_pct",
                                     "documents_manquants", "reste_a_payer"])
    out = sous_traitants.copy()
    for col in ("montant_engage", "montant_facture", "montant_paye"):
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)
    out["reste_a_payer"] = (out["montant_facture"] - out["montant_paye"]).clip(lower=0).round(2)
    out["documents_manquants"] = out.apply(
        lambda r: ", ".join(d for d in ST_DOCS if r.get(d) is not True) or "Dossier complet",
        axis=1)
    out["completude_pct"] = out.apply(
        lambda r: round(sum(1 for d in ST_DOCS if r.get(d) is True) / len(ST_DOCS) * 100),
        axis=1)
    return out.sort_values("completude_pct").reset_index(drop=True)


def supplier_schedule(achats):
    """Échéancier fournisseur daté pour la prévision : reste à payer par date.

    Une ligne par facture fournisseur non réglée (date d'échéance, montant
    restant positif). None si le module Achats n'est pas renseigné, pour
    distinguer « non renseigné » de « rien à payer ».
    """
    if achats is None or not len(achats):
        return None
    analysis = achats_analysis(achats)
    due = analysis[analysis["reste_a_payer"] > 0]
    out = pd.DataFrame({
        "date": pd.to_datetime(due["date_echeance"], errors="coerce"),
        "amount": due["reste_a_payer"].astype(float),
    }).dropna(subset=["date"])
    return out.reset_index(drop=True)
