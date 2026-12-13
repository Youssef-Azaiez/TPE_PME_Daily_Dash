"""Outils métier locaux pour les répertoires tiers et le contrôle des coûts BTP."""
import re
import pandas as pd

from core import normalize, parse_amount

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
    for col in ("budget", "engage", "facture", "paye", "marche"):
        raw_values = out[col]
        parsed = raw_values.map(parse_amount)
        bad = parsed.isna() & raw_values.notna() & raw_values.astype(str).str.strip().ne("")
        for _, row in out.loc[bad, ["chantier", "poste", col]].iterrows():
            invalid_values.append({
                "chantier": row["chantier"],
                "poste": row["poste"],
                "colonne": col,
                "valeur": row[col],
            })
        out[col] = parsed.fillna(0.0).clip(lower=0)
    grouped = out.groupby("chantier", as_index=False).agg(
        budget=("budget", "sum"), engage=("engage", "sum"),
        factures_fournisseurs=("facture", "sum"), paye=("paye", "sum"),
        marche=("marche", "max"))
    grouped["ecart_budget"] = grouped["engage"] - grouped["budget"]
    grouped["reste_a_payer"] = (grouped["factures_fournisseurs"] - grouped["paye"]).clip(lower=0)
    grouped["marge_budgetaire_estimee"] = grouped["marche"] - grouped["budget"]
    grouped["marge_sur_engage_estimee"] = grouped["marche"] - grouped["engage"]
    grouped["alerte_budget"] = grouped["ecart_budget"] > 0
    result = grouped.sort_values("ecart_budget", ascending=False).reset_index(drop=True)
    # Valeurs non vides mais illisibles : comptées à 0, signalées ici (liste de dicts).
    result.attrs["invalid_values"] = invalid_values
    return result
