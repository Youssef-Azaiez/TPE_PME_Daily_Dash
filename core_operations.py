"""Outils métier locaux pour les répertoires tiers et le contrôle des coûts BTP."""
import math
import re
import pandas as pd

from core import classify_amount, normalize, parse_amount

CLIENT_COLUMNS = ["raison_sociale", "contact", "email", "telephone", "ville", "delai_paiement_jours", "statut"]
SUPPLIER_COLUMNS = CLIENT_COLUMNS + ["categorie"]


def _normalise_headers(frame):
    out = frame.copy()
    out.columns = [re.sub(r"\s+", "_", str(col).strip().lower()) for col in out.columns]
    aliases = {"société": "raison_sociale", "societe": "raison_sociale", "entreprise": "raison_sociale",
               "nom": "raison_sociale", "téléphone": "telephone", "tel": "telephone",
               "delai_de_paiement": "delai_paiement_jours", "délai_de_paiement": "delai_paiement_jours"}
    out = out.rename(columns={col: aliases.get(col, col) for col in out.columns})
    if out.columns.duplicated().any():
        merged = {}
        for name in dict.fromkeys(out.columns):
            block = out.loc[:, out.columns == name]
            merged[name] = block.iloc[:, 0] if block.shape[1] == 1 else (
                block.replace("", pd.NA).bfill(axis=1).iloc[:, 0])
        out = pd.DataFrame(merged)
    return out


def normalize_directory(frame, party_type="client"):
    """Valide et normalise un répertoire clients ou fournisseurs."""
    if party_type not in {"client", "fournisseur"}:
        raise ValueError("party_type doit être 'client' ou 'fournisseur'")
    out = _normalise_headers(frame)
    if "raison_sociale" not in out.columns:
        raise KeyError("Colonne obligatoire absente : raison_sociale (ou société/entreprise/nom)")
    required = CLIENT_COLUMNS if party_type == "client" else SUPPLIER_COLUMNS
    for col in required:
        if col not in out.columns:
            out[col] = ""
    out["raison_sociale"] = out["raison_sociale"].fillna("").astype(str).str.strip()
    out = out[out["raison_sociale"] != ""].copy()
    out["email"] = out["email"].fillna("").astype(str).str.strip().str.lower()
    out["email_valide"] = out["email"].eq("") | out["email"].str.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    out["delai_paiement_jours"] = pd.to_numeric(out["delai_paiement_jours"], errors="coerce")
    out["doublon_potentiel"] = out["raison_sociale"].map(normalize).duplicated(keep=False)
    return out.reset_index(drop=True)


def directory_summary(frame):
    if frame is None or frame.empty:
        return {"total": 0, "actifs": 0, "emails_invalides": 0, "doublons": 0}
    status = frame["statut"].astype(str).str.casefold()
    return {"total": int(len(frame)),
            "actifs": int(status.isin(["actif", "active", "oui", "true"]).sum()),
            "emails_invalides": int((~frame["email_valide"]).sum()),
            "doublons": int(frame["doublon_potentiel"].sum())}


def chantier_cost_control(frame):
    """Consolide budget, engagements, factures et paiements par chantier.

    La marge budgetaire estimee = montant du marche - budget de couts.
    C'est un indicateur de pilotage, pas une marge comptable certifiee.
    """
    required = {"chantier", "poste", "budget", "engage", "facture", "paye", "marche"}
    missing = required - set(frame.columns)
    if missing:
        raise KeyError("Colonnes coûts chantier manquantes : " + ", ".join(sorted(missing)))
    out = frame.copy()
    out["chantier"] = out["chantier"].fillna("").astype(str).str.strip()
    out = out[out["chantier"] != ""].copy()
    invalid_values = []
    negative_values = []
    market_values = {}

    for col in ("budget", "engage", "facture", "paye", "marche"):
        raw_values = out[col]
        parsed = raw_values.map(parse_amount)
        non_finite = parsed.map(
            lambda value: pd.notna(value) and not math.isfinite(float(value))
        )
        non_empty = raw_values.notna() & raw_values.astype(str).str.strip().ne("")
        bad = (parsed.isna() & non_empty) | non_finite
        for index, row in out.loc[bad, ["chantier", "poste", col]].iterrows():
            invalid_values.append({
                "chantier": row["chantier"],
                "poste": row["poste"],
                "colonne": col,
                "valeur": row[col],
            })
        negative = parsed.notna() & ~non_finite & parsed.lt(0)
        for index, row in out.loc[negative, ["chantier", "poste", col]].iterrows():
            negative_values.append({
                "chantier": row["chantier"],
                "poste": row["poste"],
                "colonne": col,
                "valeur": row[col],
            })
        if col == "marche":
            for chantier, values in out.assign(_parsed_marche=parsed).groupby("chantier")["_parsed_marche"]:
                distinct = sorted({round(float(value), 2) for value in values if pd.notna(value) and math.isfinite(float(value))})
                if len(distinct) > 1:
                    market_values[chantier] = distinct
        parsed = parsed.mask(non_finite)
        out[col] = parsed.fillna(0.0).clip(lower=0)

    grouped = out.groupby("chantier", as_index=False).agg(
        budget=("budget", "sum"), engage=("engage", "sum"),
        factures_fournisseurs=("facture", "sum"), paye=("paye", "sum"),
        marche=("marche", "max"))
    # Budget révisé : absent, valide, illisible et négatif sont distingués.
    # Absent (colonne ou cellule) = budget initial du poste. Illisible ou
    # négatif = budget révisé et marge prévisionnelle non calculables (NaN),
    # jamais transformés en zéro ; valeurs sources tracées dans les attrs.
    revise_status = {}
    if "budget_revise" in out.columns:
        revised, statuses = [], []
        for _, row in out.iterrows():
            status, amount = classify_amount(row["budget_revise"])
            statuses.append(status)
            if status == "absent":
                revised.append(float(row["budget"]))
            elif status == "valide":
                revised.append(amount)
            else:
                revised.append(float("nan"))
                entry = {"chantier": row["chantier"], "poste": row["poste"],
                         "colonne": "budget_revise", "valeur": row["budget_revise"]}
                (invalid_values if status == "illisible"
                 else negative_values).append(entry)
        out["_budget_revise"] = revised
        out["_budget_revise_statut"] = statuses
        grouped = grouped.merge(
            out.groupby("chantier", as_index=False)["_budget_revise"].sum(min_count=1),
            on="chantier", how="left").rename(
                columns={"_budget_revise": "budget_revise"})
        for chantier, group in out.groupby("chantier")["_budget_revise_statut"]:
            seen = set(group)
            revise_status[chantier] = (
                "illisible" if "illisible" in seen else
                "négatif" if "négatif" in seen else
                "absent" if seen == {"absent"} else "valide")
    else:
        grouped["budget_revise"] = grouped["budget"]
        revise_status = {c: "absent" for c in grouped["chantier"]}
    grouped["statut_budget_revise"] = grouped["chantier"].map(revise_status)
    grouped["cout_reel"] = grouped["factures_fournisseurs"]
    grouped["ecart_budget"] = grouped["engage"] - grouped["budget"]
    grouped["reste_a_payer"] = (grouped["factures_fournisseurs"] - grouped["paye"]).clip(lower=0)
    grouped["trop_percu"] = (grouped["paye"] - grouped["factures_fournisseurs"]).clip(lower=0)
    grouped["marge_budgetaire_estimee"] = grouped["marche"] - grouped["budget"]
    grouped["marge_previsionnelle"] = grouped["marche"] - grouped["budget_revise"]
    grouped["marge_reelle_estimee"] = grouped["marche"] - grouped["cout_reel"]
    grouped["marge_sur_engage_estimee"] = grouped["marche"] - grouped["engage"]
    grouped["ecart_budget_revise"] = grouped["engage"] - grouped["budget_revise"]
    grouped["alerte_budget"] = (grouped["ecart_budget"] > 0) | (grouped["ecart_budget_revise"] > 0)
    result = grouped.sort_values("ecart_budget", ascending=False).reset_index(drop=True)
    # Les valeurs problématiques restent visibles pour éviter de masquer les écarts.
    result.attrs["invalid_values"] = invalid_values
    result.attrs["negative_values"] = negative_values
    result.attrs["market_inconsistencies"] = [
        {"chantier": chantier, "montants_marche": values}
        for chantier, values in sorted(market_values.items())
    ]
    return result
