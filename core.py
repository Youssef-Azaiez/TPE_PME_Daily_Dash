"""Logique métier du dashboard de trésorerie PME.

Aucune donnée d'entreprise réelle : la catégorisation repose sur des
règles par mots-clés génériques, modifiables dans rules.json.
"""
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

DEFAULT_RULES = {
    "Salaires et charges sociales": ["salaire", "paie", "urssaf", "cotisation", "retraite", "prevoyance", "mutuelle"],
    "Impôts et taxes": ["dgfip", "impot", "tva", "tresor public", "taxe"],
    "Loyer et charges locatives": ["loyer", "bail", "sci ", "charges locatives"],
    "Transport et carburant": ["totalenergies", "esso", "shell", "bp ", "sncf", "ratp", "sanef", "autoroute", "bolt", "uber"],
    "Frais bancaires": ["frais bancaires", "commission", "agios", "qonto", "frais de tenue"],
    "Assurances": ["assurance", "axa", "maif", "allianz", "generali"],
    "Énergie et télécoms": ["edf", "engie", "orange", "free", "sfr", "bouygues"],
    "Fournitures et bureau": ["amazon", "fnac", "bureau vallee", "lyreco", "nespresso"],
    "Restauration": ["restaurant", "brasserie", "bistro", "cafe", "burger", "boulangerie"],
    "Sous-traitance": ["sous-traitant", "prestation", "honoraires"],
}

COLUMN_ALIASES = {
    "counterparty": ["nom de la contrepartie", "contrepartie", "counterparty", "libelle", "description", "tiers"],
    "amount": ["montant total (ttc)", "montant", "amount", "montant ttc"],
    "date": ["date de l'operation (utc)", "date de l'opération (utc)", "date", "date operation"],
}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower()).strip()


def load_rules(path: str | Path = "rules.json") -> dict:
    p = Path(path)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data:
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return DEFAULT_RULES


def categorize(counterparty: str, amount: float, rules: dict | None = None) -> str:
    rules = rules or DEFAULT_RULES
    cp = normalize(counterparty)
    for category, keywords in rules.items():
        if any(normalize(k) in cp for k in keywords):
            return category
    if amount > 0:
        return "Encaissements clients"
    return "Fournisseurs et autres charges"


def _find_column(df: pd.DataFrame, aliases: list[str]) -> str | None:
    normalized = {normalize(c): c for c in df.columns}
    for alias in aliases:
        if normalize(alias) in normalized:
            return normalized[normalize(alias)]
    return None


def preprocess(df: pd.DataFrame, rules: dict | None = None) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    mapping = {}
    for target, aliases in COLUMN_ALIASES.items():
        col = _find_column(df, aliases)
        if col is None:
            raise KeyError(f"Colonne introuvable pour « {target} » (attendu : {', '.join(aliases)})")
        mapping[col] = target
    df = df.rename(columns=mapping)[["counterparty", "amount", "date"]]
    df = df.dropna(subset=["counterparty", "amount"])
    df["counterparty"] = df["counterparty"].astype(str).str.strip()
    df["amount"] = pd.to_numeric(
        df["amount"].astype(str).str.replace("\u202f", "").str.replace(" ", "").str.replace(",", "."),
        errors="coerce",
    )
    parsed = pd.to_datetime(df["date"], errors="coerce")
    if parsed.isna().mean() > 0.5:  # format européen probable (jj/mm/aaaa)
        parsed = pd.to_datetime(df["date"], errors="coerce", dayfirst=True)
    df["date"] = parsed
    df = df.dropna(subset=["amount", "date"])
    df["category"] = [categorize(cp, amt, rules) for cp, amt in zip(df["counterparty"], df["amount"])]
    return df.sort_values("date").reset_index(drop=True)


def kpis(df: pd.DataFrame) -> dict:
    received = float(df.loc[df["amount"] > 0, "amount"].sum())
    spent = float(df.loc[df["amount"] < 0, "amount"].sum())
    return {"received": received, "spent": spent, "net": received + spent, "count": len(df)}


def monthly_cashflow(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["month"] = out["date"].dt.to_period("M").dt.to_timestamp()
    g = out.groupby("month")["amount"].agg(
        encaissements=lambda s: s[s > 0].sum(),
        decaissements=lambda s: s[s < 0].sum(),
        net="sum",
    ).reset_index()
    g["solde_cumule"] = g["net"].cumsum()
    return g


def by_category(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby("category")["amount"]
        .agg(total="sum", operations="count")
        .reset_index()
        .assign(abs_total=lambda d: d["total"].abs())
        .sort_values("abs_total", ascending=False)
    )


def top_counterparties(df: pd.DataFrame, n: int = 15) -> pd.DataFrame:
    return (
        df.groupby(["counterparty", "category"])["amount"]
        .agg(total="sum", operations="count")
        .reset_index()
        .assign(abs_total=lambda d: d["total"].abs())
        .sort_values("abs_total", ascending=False)
        .head(n)
    )


def recurring_charges(df: pd.DataFrame, min_months: int = 3) -> pd.DataFrame:
    """Charges présentes sur au moins `min_months` mois distincts, avec tendance."""
    charges = df[df["amount"] < 0].copy()
    charges["month"] = charges["date"].dt.to_period("M")
    g = charges.groupby(["counterparty", "category"]).agg(
        months=("month", "nunique"),
        operations=("amount", "count"),
        monthly_avg=("amount", lambda s: s.groupby(charges.loc[s.index, "month"]).sum().mean()),
        last_amount=("amount", "last"),
        total=("amount", "sum"),
    ).reset_index()
    g = g[g["months"] >= min_months].copy()
    g["variation_pct"] = ((g["last_amount"].abs() - g["monthly_avg"].abs()) / g["monthly_avg"].abs() * 100).round(1)
    return g.sort_values("total")


def forecast(df: pd.DataFrame, horizons=(30, 60, 90)) -> pd.DataFrame:
    """Projection simple : flux net moyen mensuel des 3 derniers mois complets."""
    monthly = monthly_cashflow(df)
    recent = monthly.tail(3)
    avg_net = float(recent["net"].mean()) if len(recent) else 0.0
    current = float(df["amount"].sum())
    rows = [
        {"horizon_jours": h, "flux_net_mensuel_moyen": round(avg_net, 2),
         "solde_projete": round(current + avg_net * h / 30, 2)}
        for h in horizons
    ]
    return pd.DataFrame(rows)


def anomalies(df: pd.DataFrame, factor: float = 3.0) -> pd.DataFrame:
    """Opérations dont le montant dépasse `factor` fois la médiane de leur catégorie."""
    out = df.copy()
    medians = out.groupby("category")["amount"].transform(lambda s: s.abs().median())
    out["mediane_categorie"] = medians
    flagged = out[(out["amount"].abs() > factor * medians) & (medians > 0)]
    return flagged.sort_values("amount", key=lambda s: s.abs(), ascending=False)
