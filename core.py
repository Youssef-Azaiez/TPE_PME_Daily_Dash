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


INVOICE_ALIASES = {
    "client": ["client", "nom du client", "contrepartie"],
    "amount": ["montant ttc", "montant", "montant total (ttc)"],
    "due_date": ["date d'echeance", "echeance", "date echeance", "due date"],
    "invoice": ["numero", "numero de facture", "facture", "reference"],
    "status": ["statut", "etat", "status"],
}


def preprocess_invoices(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    mapping = {}
    for target, aliases in INVOICE_ALIASES.items():
        col = _find_column(df, aliases)
        if col is not None:
            mapping[col] = target
    for required in ("client", "amount", "due_date"):
        if required not in mapping.values():
            raise KeyError(f"Colonne facture introuvable : {required}")
    df = df.rename(columns=mapping)
    keep = [c for c in INVOICE_ALIASES if c in df.columns]
    df = df[keep].copy()
    df["amount"] = pd.to_numeric(
        df["amount"].astype(str).str.replace(" ", "").str.replace(",", "."), errors="coerce")
    parsed = pd.to_datetime(df["due_date"], errors="coerce")
    if parsed.isna().mean() > 0.5:
        parsed = pd.to_datetime(df["due_date"], errors="coerce", dayfirst=True)
    df["due_date"] = parsed
    if "status" not in df.columns:
        df["status"] = "à payer"
    if "invoice" not in df.columns:
        df["invoice"] = ""
    df = df.dropna(subset=["amount", "due_date"])
    paid = df["status"].astype(str).map(normalize).str.contains(r"payee|reglee|encaissee|soldee|^paye$|^regle$")
    return df[~paid].reset_index(drop=True)


def overdue_summary(invoices: pd.DataFrame, today=None) -> dict:
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    inv = invoices.copy()
    inv["days_late"] = (today - inv["due_date"]).dt.days
    overdue = inv[inv["days_late"] > 0]
    upcoming = inv[(inv["days_late"] <= 0) & (inv["days_late"] >= -30)]
    return {
        "overdue_count": len(overdue),
        "overdue_amount": round(float(overdue["amount"].sum()), 2),
        "upcoming_30d_amount": round(float(upcoming["amount"].sum()), 2),
        "by_client": (overdue.groupby("client")["amount"].agg(total="sum", factures="count")
                      .reset_index().sort_values("total", ascending=False)),
        "overdue": overdue.sort_values("days_late", ascending=False),
    }


def forecast_with_schedule(df: pd.DataFrame, invoices: pd.DataFrame | None = None,
                           horizons=(30, 60, 90), today=None) -> pd.DataFrame:
    """Prévision intégrant les factures clients à échoir (encaissements attendus)."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    base = forecast(df, horizons)
    current = float(df["amount"].sum())
    avg_net = float(base["flux_net_mensuel_moyen"].iloc[0]) if len(base) else 0.0
    rows = []
    for h in horizons:
        expected = 0.0
        if invoices is not None and len(invoices):
            window = invoices[(invoices["due_date"] > today) &
                              (invoices["due_date"] <= today + pd.Timedelta(days=h))]
            expected = float(window["amount"].sum())
        rows.append({
            "horizon_jours": h,
            "flux_net_mensuel_moyen": round(avg_net, 2),
            "encaissements_attendus": round(expected, 2),
            "solde_projete": round(current + avg_net * h / 30 + expected, 2),
        })
    return pd.DataFrame(rows)


def merge_accounts(frames: dict[str, pd.DataFrame], rules: dict | None = None) -> pd.DataFrame:
    """Consolide plusieurs exports bancaires (multi-comptes)."""
    parts = []
    for account, raw in frames.items():
        part = preprocess(raw, rules)
        part["account"] = account
        parts.append(part)
    if not parts:
        raise ValueError("Aucun compte à consolider")
    return pd.concat(parts, ignore_index=True).sort_values("date").reset_index(drop=True)


def match_invoices(transactions: pd.DataFrame, invoices: pd.DataFrame,
                   tolerance: float = 0.01) -> pd.DataFrame:
    """Rapproche les factures des encaissements bancaires.

    Une facture est rapprochée si un encaissement du même montant (à la
    tolérance près) provient d'une contrepartie dont le nom recoupe celui
    du client. Chaque encaissement ne sert qu'une fois.
    """
    generic = {"client", "sarl", "sas", "sasu", "eurl", "sa", "sci", "entreprise", "societe", "groupe"}
    credits = transactions[transactions["amount"] > 0].copy()
    credits["used"] = False
    results = []
    for _, inv in invoices.iterrows():
        client_tokens = {t for t in normalize(inv["client"]).split() if len(t) > 2} - generic
        match = None
        for idx, tx in credits[~credits["used"]].iterrows():
            if abs(tx["amount"] - inv["amount"]) > tolerance:
                continue
            tx_tokens = {t for t in normalize(tx["counterparty"]).split() if len(t) > 2} - generic
            if client_tokens & tx_tokens:
                match = idx
                break
        if match is not None:
            credits.loc[match, "used"] = True
            results.append({**inv.to_dict(), "rapprochee": True,
                            "date_encaissement": credits.loc[match, "date"]})
        else:
            results.append({**inv.to_dict(), "rapprochee": False, "date_encaissement": pd.NaT})
    return pd.DataFrame(results)


def reminder_level(days_late: int) -> str:
    if days_late <= 15:
        return "Relance courtoise"
    if days_late <= 45:
        return "Relance ferme"
    return "Mise en demeure"


def reminder_letter(client: str, invoices: pd.DataFrame, sender: str = "Le service comptabilité",
                    today=None) -> str:
    """Génère une lettre de relance regroupant les factures impayées d'un client."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    inv = invoices.copy()
    inv["days_late"] = (today - inv["due_date"]).dt.days
    inv = inv[inv["days_late"] > 0].sort_values("due_date")
    if inv.empty:
        return ""
    level = reminder_level(int(inv["days_late"].max()))
    total = inv["amount"].sum()
    lines = [
        f"Objet : {level} — factures impayées",
        "",
        f"Bonjour {client},",
        "",
    ]
    if level == "Relance courtoise":
        lines.append("Sauf erreur de notre part, les factures suivantes restent en attente de règlement :")
    elif level == "Relance ferme":
        lines.append("Malgré nos précédents rappels, les factures suivantes demeurent impayées :")
    else:
        lines.append("Nous vous mettons en demeure de régler les factures suivantes, restées impayées malgré nos relances :")
    lines.append("")
    for _, row in inv.iterrows():
        ref = f" {row['invoice']}" if str(row.get("invoice", "")).strip() else ""
        lines.append(f"- Facture{ref} : {row['amount']:,.2f} €, échue le "
                     f"{row['due_date'].strftime('%d/%m/%Y')} ({int(row['days_late'])} jours de retard)")
    lines += [
        "",
        f"Montant total dû : {total:,.2f} €",
        "",
        "Nous vous remercions de bien vouloir procéder au règlement dans les meilleurs délais, "
        "ou de nous contacter si un règlement a déjà été effectué.",
        "",
        "Cordialement,",
        sender,
    ]
    return "\n".join(lines)


def all_reminders(invoices: pd.DataFrame, sender: str = "Le service comptabilité", today=None) -> dict[str, str]:
    """Une lettre de relance par client ayant au moins une facture en retard."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    overdue = invoices[(today - invoices["due_date"]).dt.days > 0]
    return {
        client: reminder_letter(client, group, sender=sender, today=today)
        for client, group in overdue.groupby("client")
    }


def weekly_forecast(df: pd.DataFrame, invoices: pd.DataFrame | None = None, weeks: int = 13,
                    today=None, client_delay_days: int = 0, revenue_change_pct: float = 0.0) -> pd.DataFrame:
    """Prévision glissante sur 13 semaines, comme les outils de cash management.

    Combine le flux net hebdomadaire moyen récent, les factures à échoir
    (décalées de `client_delay_days` en scénario) et une variation
    d'activité `revenue_change_pct` appliquée aux encaissements moyens.
    """
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    recent = df[df["date"] > today - pd.Timedelta(weeks=12)]
    weeks_observed = max(1, min(12, (today - df["date"].min()).days // 7 or 1))
    avg_in = float(recent.loc[recent["amount"] > 0, "amount"].sum()) / weeks_observed
    avg_out = float(recent.loc[recent["amount"] < 0, "amount"].sum()) / weeks_observed
    avg_in *= 1 + revenue_change_pct / 100
    balance = float(df["amount"].sum())
    rows = []
    for w in range(1, weeks + 1):
        start = today + pd.Timedelta(weeks=w - 1)
        end = today + pd.Timedelta(weeks=w)
        expected = 0.0
        if invoices is not None and len(invoices):
            due = invoices["due_date"] + pd.Timedelta(days=client_delay_days)
            expected = float(invoices.loc[(due > start) & (due <= end), "amount"].sum())
        net = avg_in + avg_out + expected
        balance += net
        rows.append({"semaine": w, "debut": start, "encaissements_moyens": round(avg_in, 2),
                     "decaissements_moyens": round(avg_out, 2),
                     "factures_a_echoir": round(expected, 2),
                     "flux_net": round(net, 2), "solde_projete": round(balance, 2)})
    return pd.DataFrame(rows)


def health_indicators(df: pd.DataFrame, invoices: pd.DataFrame | None = None, today=None) -> dict:
    """Indicateurs de santé de trésorerie : runway, burn mensuel, DSO approximatif."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    monthly = monthly_cashflow(df)
    recent = monthly.tail(3)
    avg_out = float(recent["decaissements"].mean()) if len(recent) else 0.0
    avg_net = float(recent["net"].mean()) if len(recent) else 0.0
    balance = float(df["amount"].sum())
    runway = round(balance / abs(avg_out), 1) if avg_out else None
    dso = None
    if invoices is not None and len(invoices):
        overdue = invoices[invoices["due_date"] < today]
        if len(overdue):
            dso = int((today - overdue["due_date"]).dt.days.mean())
    return {"solde": round(balance, 2), "decaissements_mensuels_moyens": round(avg_out, 2),
            "flux_net_mensuel_moyen": round(avg_net, 2), "runway_mois": runway,
            "retard_moyen_jours": dso}


def period_delta(df: pd.DataFrame, start, end) -> dict:
    """Variation des encaissements/décaissements vs la période précédente de même durée."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    length = end - start
    current = df[(df["date"] >= start) & (df["date"] <= end)]
    previous = df[(df["date"] >= start - length) & (df["date"] < start)]
    def totals(frame):
        return (float(frame.loc[frame["amount"] > 0, "amount"].sum()),
                float(frame.loc[frame["amount"] < 0, "amount"].sum()))
    cur_in, cur_out = totals(current)
    prev_in, prev_out = totals(previous)
    pct = lambda cur, prev: round((cur - prev) / abs(prev) * 100, 1) if prev else None
    return {"encaissements_pct": pct(cur_in, prev_in), "decaissements_pct": pct(abs(cur_out), abs(prev_out))}
