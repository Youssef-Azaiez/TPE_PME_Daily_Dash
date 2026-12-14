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

from core import normalize, parse_amount, parse_date_fr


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
        "date_livraison": (["date_livraison", "livraison"], "date", False),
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
        "date_emission": (["date_emission", "emission", "date_delivrance"], "date", False),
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
    counts = {"montants_invalides": 0, "montants_negatifs": 0, "dates_invalides": 0}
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
                    counts["montants_invalides"] += 1
                    reasons.append(f"{field} illisible : {value!r}")
                elif float(parsed) < 0:
                    counts["montants_negatifs"] += 1
                    reasons.append(f"{field} négatif : {value!r}")
                else:
                    out.at[idx, field] = float(parsed)
            elif kind == "date":
                parsed = parse_date_fr(value)
                if pd.isna(parsed):
                    counts["dates_invalides"] += 1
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
        # Cohérence des dates : rejet motivé, jamais correction silencieuse.
        def _d(field):
            value = out.at[idx, field] if field in out.columns else None
            return pd.Timestamp(value) if value is not None and pd.notna(value) else None
        if module == "cautions":
            em, ech = _d("date_emission"), _d("echeance")
            if em is not None and ech is not None and ech < em:
                reasons.append("echeance antérieure à la date_emission")
        if module == "documents":
            em, exp = _d("date_emission"), _d("date_expiration")
            if em is not None and exp is not None and exp < em:
                reasons.append("date_expiration antérieure à la date_emission")
        if reasons:
            rejected.append({"ligne": int(idx) + 2 if isinstance(idx, int) else str(idx),
                             "raison": " ; ".join(reasons),
                             "valeurs_sources": {
                                 f: (None if row[f] is None or pd.isna(row[f])
                                     else row[f]) for f in schema}})
        else:
            keep.append(idx)
    result = out.loc[keep, list(schema)].reset_index(drop=True)
    for field, (_a, kind, _r) in schema.items():
        if kind == "amount":
            result[field] = pd.to_numeric(result[field], errors="coerce")
        elif kind == "date":
            result[field] = pd.to_datetime(result[field], errors="coerce")
    result.attrs["rejected_rows"] = rejected
    sans_echeance = 0
    if module == "achats" and len(result):
        reste = (result["montant_facture"].fillna(0)
                 - result["montant_paye"].fillna(0))
        sans_echeance = int(((reste > 0)
                             & result["date_echeance"].isna()).sum())
    result.attrs["quality"] = {
        "lignes_importees": int(len(frame)), "lignes_valides": int(len(result)),
        "lignes_rejetees": int(len(rejected)), **counts,
        "factures_sans_echeance": sans_echeance, "incoherences": 0}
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
    out["trop_percu"] = (out["montant_paye"] - out["montant_facture"]).clip(lower=0).round(2)
    out["non_facture"] = (out["montant_commande"] - out["montant_facture"]).clip(lower=0).round(2)
    echeances = pd.to_datetime(out.get("date_echeance"), errors="coerce") \
        if "date_echeance" in out else pd.Series(pd.NaT, index=out.index)
    out["sans_echeance"] = (out["reste_a_payer"] > 0) & echeances.isna()
    out["en_retard"] = (out["reste_a_payer"] > 0) & (echeances < today)
    out["jours_retard"] = (today - echeances).dt.days.where(out["en_retard"], 0)

    def statut(row):
        if row["trop_percu"] > 0:
            return "Réglée au-delà du facturé"
        if row["montant_facture"] <= 0:
            return "Non facturée"
        if row["reste_a_payer"] <= 0:
            return "Soldée"
        return "Partiellement réglée" if row["montant_paye"] > 0 else "Non réglée"

    out["statut_paiement"] = out.apply(statut, axis=1)

    def alert(row):
        notes = []
        if row["montant_paye"] > row["montant_facture"] > 0 or (
                row["montant_paye"] > 0 and row["montant_facture"] == 0):
            notes.append(f"Trop-perçu fournisseur : payé {row['montant_paye']:.2f} "
                         f"pour {row['montant_facture']:.2f} facturés")
        if row["montant_commande"] > 0 and row["montant_livre"] > row["montant_commande"]:
            notes.append("Livré supérieur au commandé")
        if row["montant_commande"] > 0 and row["montant_facture"] > row["montant_commande"]:
            notes.append("Facturé supérieur au commandé")
        if row["montant_livre"] > row["montant_facture"]:
            notes.append("Livraison non facturée")
        cmd, ech = row.get("date_commande"), row.get("date_echeance")
        if pd.notna(cmd) and pd.notna(ech) and pd.Timestamp(ech) < pd.Timestamp(cmd):
            notes.append("Échéance antérieure à la commande")
        liv = row.get("date_livraison")
        if pd.notna(cmd) and pd.notna(liv) and pd.Timestamp(liv) < pd.Timestamp(cmd):
            notes.append("Livraison antérieure à la commande")
        if row["reste_a_payer"] > 0:
            due = row.get("date_echeance")
            if pd.isna(due):
                notes.append("Facture fournisseur non réglée, sans échéance renseignée")
            elif pd.Timestamp(due) < today:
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
        return {"total": 0.0, "en_retard": 0.0, "sous_30_jours": 0.0,
                "non_date": 0.0, "lignes": 0, "lignes_non_datees": 0}
    dates = pd.to_datetime(due["date_echeance"], errors="coerce")
    return {
        "total": round(float(due["reste_a_payer"].sum()), 2),
        "en_retard": round(float(due.loc[dates < today, "reste_a_payer"].sum()), 2),
        "sous_30_jours": round(float(
            due.loc[(dates >= today) & (dates <= today + pd.Timedelta(days=30)),
                    "reste_a_payer"].sum()), 2),
        # Sans échéance : jamais inventée, jamais perdue, indicateur séparé.
        "non_date": round(float(due.loc[dates.isna(), "reste_a_payer"].sum()), 2),
        "lignes": int(len(due)),
        "lignes_non_datees": int(dates.isna().sum()),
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
    def _st_alert(row):
        notes = []
        if row["montant_paye"] > row["montant_facture"]:
            notes.append("Trop-perçu : payé supérieur au facturé")
        if row["montant_engage"] > 0 and row["montant_facture"] > row["montant_engage"]:
            notes.append("Facturé supérieur à l'engagé")
        return " ; ".join(notes)
    out["alerte"] = out.apply(_st_alert, axis=1)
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
    dates = pd.to_datetime(due["date_echeance"], errors="coerce")
    out = pd.DataFrame({
        "date": dates,
        "amount": due["reste_a_payer"].astype(float),
    }).dropna(subset=["date"]).reset_index(drop=True)
    # Le non-daté ne peut pas entrer dans une prévision datée sans inventer
    # une échéance : il est tracé ici et dans supplier_due, jamais perdu.
    out.attrs["montant_non_date"] = round(
        float(due.loc[dates.isna(), "reste_a_payer"].sum()), 2)
    out.attrs["lignes_non_datees"] = int(dates.isna().sum())
    out.attrs["total_reste_a_payer"] = round(float(due["reste_a_payer"].sum()), 2)
    return out



def coherence_report(chantiers=None, achats=None, cautions=None,
                     sous_traitants=None, documents=None):
    """Incohérences entre modules, signalées avec raison, jamais corrigées.

    Références chantier inconnues, doublons potentiels, dates incohérentes
    et montants incompatibles. Aucune ligne n'est supprimée ni fusionnée.
    """
    issues = []
    known = set()
    if chantiers is not None and len(chantiers) and "chantier" in chantiers:
        known = {normalize(str(c)) for c in chantiers["chantier"].dropna()
                 if str(c).strip()}
        names = [normalize(str(c)) for c in chantiers["chantier"].dropna()
                 if str(c).strip()]
        for name in sorted({n for n in names if names.count(n) > 1}):
            issues.append(f"chantiers : doublon potentiel « {name} »")
    if known:
        for module, frame in (("achats", achats), ("cautions", cautions),
                              ("sous_traitants", sous_traitants)):
            if frame is None or not len(frame) or "chantier" not in frame:
                continue
            for ref in sorted({str(c).strip() for c in frame["chantier"].dropna()
                               if str(c).strip()}):
                if normalize(ref) not in known:
                    issues.append(f"{module} : chantier référencé inconnu « {ref} »")
        if documents is not None and len(documents):
            for _, doc in documents.iterrows():
                if normalize(str(doc.get("type_entite", ""))) == "chantier" \
                        and normalize(str(doc.get("entite", ""))) not in known:
                    issues.append("documents : chantier référencé inconnu "
                                  f"« {doc.get('entite')} »")
    if achats is not None and len(achats):
        seen = {}
        for _, row in achats.iterrows():
            ref = str(row.get("reference") or "").strip()
            if ref:
                key = (normalize(str(row.get("fournisseur", ""))), normalize(ref))
                if key in seen:
                    issues.append("achats : doublon potentiel "
                                  f"« {row.get('fournisseur')} / {ref} »")
                seen[key] = True
            cmd = row.get("montant_commande") or 0
            fac = row.get("montant_facture") or 0
            paye = row.get("montant_paye") or 0
            label = ref or str(row.get("fournisseur", ""))
            if cmd > 0 and fac > cmd:
                issues.append(f"achats : facturé supérieur au commandé « {label} »")
            if paye > fac:
                issues.append(f"achats : payé supérieur au facturé « {label} »")
            for debut, fin, texte in (
                    ("date_commande", "date_echeance", "échéance antérieure à la commande"),
                    ("date_commande", "date_livraison", "livraison antérieure à la commande")):
                a, b = row.get(debut), row.get(fin)
                if pd.notna(a) and pd.notna(b) and pd.Timestamp(b) < pd.Timestamp(a):
                    issues.append(f"achats : {texte} « {label} »")
    if sous_traitants is not None and len(sous_traitants):
        seen = set()
        for _, row in sous_traitants.iterrows():
            key = (normalize(str(row.get("raison_sociale", ""))),
                   normalize(str(row.get("chantier", ""))))
            if key in seen and key[0]:
                issues.append("sous_traitants : doublon potentiel "
                              f"« {row.get('raison_sociale')} »")
            seen.add(key)
            if (row.get("montant_paye") or 0) > (row.get("montant_facture") or 0):
                issues.append("sous_traitants : payé supérieur au facturé "
                              f"« {row.get('raison_sociale')} »")
    if cautions is not None and len(cautions):
        for _, row in cautions.iterrows():
            if (row.get("montant") or 0) <= 0:
                issues.append("cautions : montant nul ou négatif "
                              f"« {row.get('chantier')} »")
            em, ech = row.get("date_emission"), row.get("echeance")
            if pd.notna(em) and pd.notna(ech) and pd.Timestamp(ech) < pd.Timestamp(em):
                issues.append("cautions : échéance antérieure à l'émission "
                              f"« {row.get('chantier')} »")
    if documents is not None and len(documents):
        seen = set()
        for _, doc in documents.iterrows():
            key = (normalize(str(doc.get("entite", ""))),
                   normalize(str(doc.get("type_entite", ""))),
                   normalize(str(doc.get("document", ""))))
            if key in seen and key[0]:
                issues.append("documents : doublon potentiel "
                              f"« {doc.get('entite')} / {doc.get('document')} »")
            seen.add(key)
            em, exp = doc.get("date_emission"), doc.get("date_expiration")
            if pd.notna(em) and pd.notna(exp) and pd.Timestamp(exp) < pd.Timestamp(em):
                issues.append("documents : expiration antérieure à l'émission "
                              f"« {doc.get('entite')} / {doc.get('document')} »")
    return sorted(set(issues))


def btp_quality_report(chantiers=None, achats=None, cautions=None,
                       sous_traitants=None, documents=None, costs=None):
    """Résumé de contrôle qualité BTP, consultable dans l'interface.

    Agrège les compteurs d'import (``attrs['quality']``), les lignes
    rejetées et anomalies tracées, les factures fournisseurs sans échéance
    et les incohérences entre modules. Ne corrige et ne supprime rien.
    """
    summary = {"lignes_importees": 0, "lignes_valides": 0, "lignes_rejetees": 0,
               "montants_invalides": 0, "montants_negatifs": 0,
               "dates_invalides": 0, "factures_sans_echeance": 0,
               "montant_non_date": 0.0, "incoherences": 0}
    anomalies = []
    frames = (("chantiers", chantiers), ("achats", achats),
              ("cautions", cautions), ("sous_traitants", sous_traitants),
              ("documents", documents))
    for module, frame in frames:
        if frame is None:
            continue
        quality = frame.attrs.get("quality", {}) if hasattr(frame, "attrs") else {}
        for key in summary:
            if key in quality and key != "montant_non_date":
                summary[key] += int(quality[key] or 0)
        if not quality:
            summary["lignes_importees"] += int(len(frame))
            summary["lignes_valides"] += int(len(frame))
        for rejected in frame.attrs.get("rejected_rows", []):
            anomalies.append({"module": module, "ligne": rejected.get("ligne"),
                              "reference": rejected.get("chantier", ""),
                              "anomalie": rejected.get("raison", ""),
                              "valeurs_sources": str(
                                  rejected.get("valeurs_sources", ""))})
        for anomaly in frame.attrs.get("anomalies", []):
            anomalies.append({"module": module, "ligne": anomaly.get("ligne"),
                              "reference": anomaly.get("chantier", ""),
                              "anomalie": anomaly.get("anomalie", ""),
                              "valeurs_sources": str(anomaly.get("valeur_source", ""))})
    if costs is not None and hasattr(costs, "attrs"):
        for kind in ("invalid_values", "negative_values"):
            for entry in costs.attrs.get(kind, []):
                summary["montants_invalides" if kind == "invalid_values"
                        else "montants_negatifs"] += 1
                anomalies.append({"module": "couts_chantiers", "ligne": "",
                                  "reference": entry.get("chantier", ""),
                                  "anomalie": f"{entry.get('colonne')} "
                                              f"{'illisible' if kind == 'invalid_values' else 'négatif'}",
                                  "valeurs_sources": str(entry.get("valeur", ""))})
    if achats is not None and len(achats):
        due = supplier_due(achats)
        if due:
            summary["factures_sans_echeance"] = max(
                summary["factures_sans_echeance"], due["lignes_non_datees"])
            summary["montant_non_date"] = due["non_date"]
    issues = coherence_report(chantiers, achats, cautions, sous_traitants,
                              documents)
    for issue in issues:
        anomalies.append({"module": "cohérence", "ligne": "", "reference": "",
                          "anomalie": issue, "valeurs_sources": ""})
    summary["incoherences"] += len(issues)
    return {"resume": summary, "anomalies": anomalies}

def chantier_fiche(nom, chantiers=None, costs=None, achats=None,
                   cautions=None, documents=None):
    """Fiche complète d'un chantier, agrégée depuis les modules réels.

    Indicateurs de gestion (pilotage), pas des indicateurs comptables
    certifiés. Les valeurs absentes restent None (« non renseigné »).
    """
    fiche = {"chantier": nom, "client": None, "adresse": None,
             "responsable": None, "reference": None, "statut": None,
             "date_debut": None, "date_fin_prevue": None,
             "marche_total": None, "facture": None, "encaisse": None,
             "retenue": None, "avancement": None, "reste_a_facturer": None,
             "reste_a_encaisser": None, "budget": None, "engage": None,
             "reste_a_payer_fournisseurs": None, "marge_previsionnelle": None,
             "achats_reste_a_payer": None, "cautions": [],
             "documents_manquants": [], "documents_expires": [],
             "incoherences": []}
    if chantiers is not None and len(chantiers):
        rows = chantiers[chantiers["chantier"].astype(str) == str(nom)]
        if len(rows):
            row = rows.iloc[0]
            for field in ("client", "adresse", "responsable", "reference", "statut"):
                value = row.get(field)
                fiche[field] = str(value) if value not in (None, "") and pd.notna(value) else None
            for field in ("date_debut", "date_fin_prevue"):
                value = row.get(field)
                fiche[field] = str(pd.Timestamp(value).date()) if pd.notna(value) else None
            marche = float(row.get("marche", 0) or 0) + float(row.get("avenants", 0) or 0)
            fiche["marche_total"] = round(marche, 2)
            for field in ("facture", "encaisse", "retenue", "avancement"):
                fiche[field] = round(float(row.get(field, 0) or 0), 2)
            fiche["reste_a_facturer"] = round(marche - fiche["facture"], 2)
            fiche["reste_a_encaisser"] = round(fiche["facture"] - fiche["encaisse"], 2)
            fiche["incoherences"] = list(row.get("incoherences") or []) \
                if isinstance(row.get("incoherences"), list) else []
    if costs is not None and len(costs) and "chantier" in costs:
        rows = costs[costs["chantier"].astype(str) == str(nom)]
        if len(rows):
            row = rows.iloc[0]
            for src, dst in (("budget", "budget"), ("engage", "engage"),
                             ("reste_a_payer", "reste_a_payer_fournisseurs"),
                             ("marge_previsionnelle", "marge_previsionnelle")):
                if src in rows.columns and pd.notna(row.get(src)):
                    fiche[dst] = round(float(row[src]), 2)
    if achats is not None and len(achats) and "chantier" in achats:
        rows = achats_analysis(achats)
        rows = rows[rows["chantier"].astype(str) == str(nom)]
        if len(rows):
            fiche["achats_reste_a_payer"] = round(float(rows["reste_a_payer"].sum()), 2)
    if cautions is not None and len(cautions) and "chantier" in cautions:
        for _, row in cautions[cautions["chantier"].astype(str) == str(nom)].iterrows():
            fiche["cautions"].append({
                "type": row.get("type"), "montant": float(row.get("montant", 0) or 0),
                "echeance": str(pd.Timestamp(row["echeance"]).date())
                if pd.notna(row.get("echeance")) else None,
                "statut": row.get("statut")})
    if documents is not None and len(documents):
        docs = documents[(documents["entite"].astype(str) == str(nom))]
        today = pd.Timestamp.today().normalize()
        for _, doc in docs.iterrows():
            expiry = doc.get("date_expiration")
            if pd.notna(expiry) and pd.Timestamp(expiry) < today:
                fiche["documents_expires"].append(str(doc["document"]))
            elif doc.get("present") is not True:
                fiche["documents_manquants"].append(str(doc["document"]))
    return fiche
