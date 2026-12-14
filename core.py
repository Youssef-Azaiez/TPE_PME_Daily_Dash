"""Logique métier du dashboard de trésorerie PME.

Aucune donnée d'entreprise réelle : la catégorisation repose sur des
règles par mots-clés génériques, modifiables dans rules.json.
"""
import json
import math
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


# Colonnes facultatives d'un export bancaire : compte et référence source.
# Elles servent uniquement à identifier chaque transaction de façon stable.
OPTIONAL_TX_ALIASES = {
    "account": ["compte bancaire", "compte", "account", "nom du compte"],
    "source_ref": ["reference operation", "reference de l'operation",
                   "identifiant operation", "id operation",
                   "numero operation", "transaction id", "reference", "ref"],
}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower()).strip()


def parse_date(value):
    """Parse ISO et formats de date français sans inverser jour et mois."""
    if pd.isna(value) or str(value).strip() == "":
        return pd.NaT
    raw = str(value).strip()
    if re.match(r"^[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}", raw):
        return pd.to_datetime(raw, errors="coerce", yearfirst=True, dayfirst=False)
    return pd.to_datetime(raw, errors="coerce", dayfirst=True)


def _date_series(series: pd.Series) -> pd.Series:
    return series.map(parse_date)

def load_rules(path: str | Path | None = None) -> dict:
    p = Path(path) if path is not None else Path(__file__).resolve().parent / "rules.json"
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




def _valid_thousands_groups(groups):
    """Groupes de milliers : premier de 1 à 3 chiffres, suivants de 3."""
    return bool(groups) and all(g.isdigit() for g in groups) \
        and 1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])


def parse_amount(value):
    """Convertit un montant FR/EN en nombre, sans deviner les formats ambigus.

    Acceptés : ``1 200,50 €``, ``1.200,50``, ``1200,50``, ``1,200.50``,
    ``1 200``, ``-250,00 €``, ``(250,00 €)`` (parenthèses comptables),
    espaces insécables et symboles monétaires. Un séparateur unique suivi
    d'exactement trois chiffres (``1,234`` / ``1.234``) est ambigu entre
    milliers et décimales : il est refusé (NaN) plutôt qu'interprété.
    Booléens, valeurs non finies et formats invalides donnent NaN.
    """
    if value is None or isinstance(value, bool):
        return float("nan")
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else float("nan")
    try:
        if pd.isna(value):
            return float("nan")
    except (TypeError, ValueError):
        return float("nan")
    raw = str(value).strip().translate({0x2212: "-", 0x2013: "-", 0x2014: "-"})
    if not raw:
        return float("nan")
    negative = False
    if raw.startswith("(") and raw.endswith(")"):
        negative, raw = True, raw[1:-1].strip()
    elif "(" in raw or ")" in raw:
        return float("nan")
    if raw.endswith("-") and not raw.startswith("-"):
        negative, raw = True, raw[:-1].strip()
    # Symbole monétaire en tête ou en queue, une seule fois.
    raw = re.sub(r"^(?:€|\$|£|EUR|USD|GBP)\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*(?:€|\$|£|EUR|USD|GBP)$", "", raw, flags=re.IGNORECASE).strip()
    if raw.endswith("-") and not raw.startswith("-"):
        negative, raw = True, raw[:-1].strip()
    if raw[:1] in "+-":
        negative = negative or raw[0] == "-"
        raw = raw[1:].strip()
    if not raw or any(c.isalpha() for c in raw) or "+" in raw or "-" in raw:
        return float("nan")
    # Espaces (classiques, insécables, fines) : uniquement en groupes de
    # milliers valides, sinon le format est refusé, pas recollé en silence.
    if re.search(r"[\s\u00a0\u202f\u2009']", raw):
        groups = re.split(r"[\s\u00a0\u202f\u2009']+", raw)
        if len(groups) < 2 or not _valid_thousands_groups(
                [re.split(r"[.,]", g)[0] if i == len(groups) - 1 else g
                 for i, g in enumerate(groups)]):
            return float("nan")
        if any(re.search(r"[.,]", g) for g in groups[:-1]):
            return float("nan")
        raw = "".join(groups)
    if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)*", raw):
        return float("nan")
    if "," in raw and "." in raw:
        decimal = "," if raw.rfind(",") > raw.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        integer, _, fraction = raw.rpartition(decimal)
        if thousands in fraction or not _valid_thousands_groups(integer.split(thousands)):
            return float("nan")
        number = integer.replace(thousands, "") + "." + fraction
    elif "," in raw or "." in raw:
        sep = "," if "," in raw else "."
        parts = raw.split(sep)
        if len(parts) > 2:
            if not _valid_thousands_groups(parts):
                return float("nan")
            number = "".join(parts)
        elif len(parts[1]) == 3 and 1 <= len(parts[0]) <= 3 and parts[0] != "0":
            return float("nan")  # ambigu : milliers ou décimales ?
        else:
            number = parts[0] + "." + parts[1]
    else:
        number = raw
    try:
        amount = float(number)
    except ValueError:
        return float("nan")
    if not math.isfinite(amount):
        return float("nan")
    return -amount if negative else amount


def classify_amount(value):
    """Classe une cellule montant : absent, valide, illisible ou négatif.

    Retourne ``(statut, montant)`` ; le montant vaut NaN si absent/illisible.
    Permet de distinguer un budget absent d'un budget illisible au lieu de
    transformer les deux en zéro.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return "absent", float("nan")
    try:
        if not isinstance(value, str) and pd.isna(value):
            return "absent", float("nan")
    except (TypeError, ValueError):
        pass
    amount = parse_amount(value)
    if math.isnan(amount):
        return "illisible", amount
    return ("négatif" if amount < 0 else "valide"), amount


def parse_percent(value):
    """Pourcentage d'avancement : ``55``, ``55 %``, ``55,5 %`` -> 55.0/55.5."""
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("%"):
            return parse_amount(text[:-1].strip())
    return parse_amount(value)

def preprocess(df: pd.DataFrame, rules: dict | None = None) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    mapping = {}
    for target, aliases in COLUMN_ALIASES.items():
        col = _find_column(df, aliases)
        if col is None:
            raise KeyError(f"Colonne introuvable pour « {target} » (attendu : {', '.join(aliases)})")
        mapping[col] = target
    for target, aliases in OPTIONAL_TX_ALIASES.items():
        col = _find_column(df, aliases)
        if col is not None and col not in mapping:
            mapping[col] = target
    df = df.rename(columns=mapping)
    keep = ["counterparty", "amount", "date"] + [c for c in OPTIONAL_TX_ALIASES if c in df.columns]
    df = df[keep]
    for col in OPTIONAL_TX_ALIASES:
        if col in df.columns:
            df[col] = df[col].fillna("").astype(str).str.strip()
    raw_amount, raw_date = df["amount"].copy(), df["date"].copy()
    df["counterparty"] = df["counterparty"].fillna("").astype(str).str.strip()
    df["amount"] = raw_amount.map(parse_amount)
    df["date"] = _date_series(raw_date)
    invalid_amount = df["amount"].isna()
    invalid_date = df["date"].isna()
    invalid_counterparty = df["counterparty"].eq("")
    invalid = invalid_amount | invalid_date | invalid_counterparty
    rejected = df.loc[invalid, ["counterparty"]].assign(
        ligne_source=[int(i) + 2 for i in df.index[invalid]],
        montant_brut=raw_amount[invalid],
        date_brute=raw_date[invalid],
        motif=[
            ", ".join(reason for flag, reason in (
                (bool(a), "montant illisible"),
                (bool(d), "date illisible"),
                (bool(p), "contrepartie absente"),
            ) if flag)
            for a, d, p in zip(invalid_amount[invalid], invalid_date[invalid], invalid_counterparty[invalid])
        ],
    )
    df = df.loc[~invalid].copy()
    df["category"] = [categorize(cp, amt, rules) for cp, amt in zip(df["counterparty"], df["amount"])]
    # Jeu vide ou tout rejeté : conserver des types exploitables en aval
    # (prévisions, indicateurs) au lieu de colonnes float64 vides.
    df["date"] = pd.to_datetime(df["date"])
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df["category"] = df["category"].astype(str) if len(df) else pd.Series(dtype=str, index=df.index)
    out = df.sort_values("date", kind="stable").reset_index(drop=True)
    out = assign_transaction_ids(out, force=True)
    out.attrs["rejected_rows"] = rejected.reset_index(drop=True).to_dict("records")
    return out


def kpis(df: pd.DataFrame) -> dict:
    received = float(df.loc[df["amount"] > 0, "amount"].sum())
    spent = float(df.loc[df["amount"] < 0, "amount"].sum())
    return {"received": received, "spent": spent, "net": received + spent, "count": len(df)}


def monthly_cashflow(df: pd.DataFrame, opening_balance: float = 0.0) -> pd.DataFrame:
    out = df.copy()
    out["month"] = out["date"].dt.to_period("M").dt.to_timestamp()
    g = out.groupby("month")["amount"].agg(
        encaissements=lambda s: s[s > 0].sum(),
        decaissements=lambda s: s[s < 0].sum(),
        net="sum",
    ).reset_index()
    g["solde_cumule"] = float(opening_balance) + g["net"].cumsum()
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
    # Une facture fournisseur mensuelle à montants variables n'est pas un
    # flux récurrent confirmé : stabilité exigée, sinon à confirmer.
    spread = charges.groupby(["counterparty", "category"])["amount"].agg(
        lambda v: (v.abs().max() - v.abs().min()) / v.abs().mean() if v.abs().mean() else 0)
    g["dispersion_pct"] = [round(float(spread.get((r.counterparty, r.category), 0)) * 100, 1)
                           for r in g.itertuples()]
    g["statut_recurrence"] = ["récurrent confirmé" if d <= 10 else "à confirmer"
                              for d in g["dispersion_pct"]]
    g["frequence_estimee"] = "mensuelle"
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
    "issue_date": ["date d'emission", "date emission", "date de facture",
                   "date facture", "date d'edition", "issue date"],
}



def preprocess_invoices(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise les factures. Les statuts sont comparés exactement pour ne pas
    confondre « impayée » et « payée ». Le montant représente le montant restant
    dû lorsque la colonne « montant réglé » est fournie.
    """
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    aliases = dict(INVOICE_ALIASES)
    aliases["paid_amount"] = ["montant regle", "montant réglé", "montant paye", "montant payé", "deja regle"]
    mapping = {}
    for target, names in aliases.items():
        col = _find_column(df, names)
        if col is not None:
            mapping[col] = target
    for required in ("client", "amount", "due_date"):
        if required not in mapping.values():
            raise KeyError(f"Colonne facture introuvable : {required}")
    df = df.rename(columns=mapping)
    keep = [c for c in (*INVOICE_ALIASES.keys(), "paid_amount") if c in df.columns]
    df = df[keep].copy()
    raw_amount, raw_due = df["amount"].copy(), df["due_date"].copy()
    for col in ("amount", "paid_amount"):
        if col in df.columns:
            df[col] = df[col].map(parse_amount)
    df["due_date"] = _date_series(df["due_date"])
    if "issue_date" in df.columns:
        df["issue_date"] = _date_series(df["issue_date"])
    if "status" not in df.columns:
        df["status"] = "à payer"
    if "invoice" not in df.columns:
        df["invoice"] = ""
    # Aucune facture perdue en silence : rejets tracés avec valeurs sources,
    # en distinguant échéance absente (non datée) et échéance illisible.
    rejected = []
    for idx, row in df.iterrows():
        reasons = []
        if pd.isna(row["client"]) or not str(row["client"]).strip():
            reasons.append("client absent")
        if pd.isna(row["amount"]):
            reasons.append("montant illisible")
        elif row["amount"] <= 0:
            reasons.append("montant négatif ou nul")
        if pd.isna(row["due_date"]):
            reasons.append("échéance absente (non datée)"
                           if not str(raw_due.loc[idx]).strip()
                           or str(raw_due.loc[idx]).lower() in ("nan", "none", "nat")
                           else "échéance illisible (date invalide)")
        if reasons:
            rejected.append({"ligne_source": int(idx) + 2,
                             "client": "" if pd.isna(row["client"]) else str(row["client"]),
                             "montant_brut": raw_amount.loc[idx],
                             "echeance_brute": raw_due.loc[idx],
                             "motif": ", ".join(reasons)})
    df = df.dropna(subset=["client", "amount", "due_date"])
    df = df[df["amount"] > 0].copy()
    status = df["status"].map(normalize)
    paid_statuses = {"payee", "paye", "reglee", "regle", "encaissee", "encaisse", "soldee", "solde", "paid", "settled", "closed", "annulee", "annule", "cancelled", "canceled", "void"}
    df = df[~status.isin(paid_statuses)].copy()
    # Montant initial et part déjà déclarée réglée : conservés pour distinguer
    # initial / réglé / restant ; "amount" reste le restant dû (compatibilité).
    df["montant_initial"] = df["amount"].round(2)
    df["montant_declare_regle"] = 0.0
    if "paid_amount" in df.columns:
        df["paid_amount"] = df["paid_amount"].fillna(0).clip(lower=0)
        df["montant_declare_regle"] = df["paid_amount"].clip(upper=df["montant_initial"]).round(2)
        df["amount"] = (df["amount"] - df["paid_amount"]).clip(lower=0).round(2)
        df = df[df["amount"] > 0].copy()
    out = df.drop(columns=["paid_amount"], errors="ignore").reset_index(drop=True)
    out = assign_invoice_ids(out, force=True)
    out.attrs["rejected_rows"] = rejected
    return out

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




def _expected_invoices(invoices):
    """Factures encore attendues pour la prévision.

    Exclut les factures soldées (déjà encaissées, jamais recomptées) et en
    litige (encaissement incertain). Utilise le solde restant après
    paiements partiels/déclarés quand il est connu, sinon le montant.
    """
    if invoices is None or not len(invoices):
        return None
    inv = invoices.copy()
    if "statut_rapprochement" in inv.columns:
        inv = inv[~inv["statut_rapprochement"].isin(["soldee", "litige"])]
    if "solde_restant" in inv.columns:
        inv["amount"] = inv["solde_restant"].fillna(inv["amount"]).clip(lower=0)
    inv = inv[inv["amount"] > 0]
    return inv if len(inv) else None


def forecast_with_schedule(df: pd.DataFrame, invoices: pd.DataFrame | None = None,
                           horizons=(30, 60, 90), today=None,
                           opening_balance: float = 0.0) -> pd.DataFrame:
    """Prévision indicative depuis le solde d'ouverture + les mouvements importés."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    monthly = monthly_cashflow(df).tail(3) if len(df) else None
    avg_in = float(monthly["encaissements"].mean()) if monthly is not None and len(monthly) else 0.0
    avg_out = float(monthly["decaissements"].mean()) if monthly is not None and len(monthly) else 0.0
    avg_net = avg_in + avg_out
    current = float(opening_balance) + float(df["amount"].sum())
    rows = []
    for h in horizons:
        expected = 0.0
        pending = _expected_invoices(invoices)
        if pending is not None:
            # Les factures déjà en retard sont attendues dès maintenant,
            # jamais omises : échéance effective bornée à aujourd'hui.
            window = pending[pending["due_date"] <= today + pd.Timedelta(days=h)]
            expected = float(window["amount"].sum())
        # Anti double comptage : créances attendues vs moyenne historique, on retient le max.
        inflow = max(avg_in * h / 30, expected)
        rows.append({"horizon_jours": h, "flux_net_mensuel_moyen": round(avg_net, 2),
                     "encaissements_attendus": round(expected, 2),
                     "solde_projete": round(current + avg_out * h / 30 + inflow, 2)})
    return pd.DataFrame(rows)

def merge_accounts(frames: dict[str, pd.DataFrame], rules: dict | None = None) -> pd.DataFrame:
    """Consolide plusieurs exports bancaires (multi-comptes)."""
    parts, rejected = [], []
    for account, raw in frames.items():
        part = preprocess(raw, rules)
        part["account"] = account
        rejected.extend({**row, "account": account} for row in part.attrs.get("rejected_rows", []))
        part.attrs = {}
        parts.append(part)
    if not parts:
        raise ValueError("Aucun compte à consolider")
    out = pd.concat(parts, ignore_index=True).sort_values("date", kind="stable").reset_index(drop=True)
    # Le compte fait partie de l'identité : recalcul après consolidation,
    # deux opérations identiques sur deux comptes restent distinctes.
    out = assign_transaction_ids(out, force=True)
    out.attrs["rejected_rows"] = rejected
    return out


STATUTS_RAPPROCHEMENT = {
    "non_rapprochee": "Non rapprochée",
    "partielle": "Partiellement payée",
    "soldee": "Soldée",
    "a_valider": "À vérifier",
    "litige": "Litige",
}


def _id_part(value) -> str:
    """Fragment d'identifiant lisible, insensible casse/accents, sans séparateur."""
    return normalize(value).replace("|", "/").strip()


def _date_part(value) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d") if pd.notna(value) else ""


def _amount_part(value) -> str:
    try:
        return f"{round(float(value), 2):.2f}"
    except (TypeError, ValueError):
        return ""


def _transaction_base(row) -> str:
    """Identité déterministe d'une transaction, compte toujours inclus.

    Référence source si l'export en fournit une, sinon
    compte + date + montant + contrepartie. Jamais d'aléatoire : le même
    fichier réimporté retrouve les mêmes identifiants.
    """
    account = _id_part(row.get("account", ""))
    ref = _id_part(row.get("source_ref", "")).replace(" ", "")
    if ref:
        return f"txref:{account}|{ref}"
    return (f"tx:{account}|{_date_part(row.get('date'))}|"
            f"{_amount_part(row.get('amount'))}|{_id_part(row.get('counterparty', ''))}")


def _with_occurrences(bases: list) -> list:
    """Suffixe #2, #3… aux occurrences suivantes d'une même base.

    Deux lignes strictement identiques (même compte, même jour, même
    montant, même contrepartie, sans référence) restent ainsi distinctes,
    de façon déterministe à ordre de fichier égal.
    """
    seen, out = {}, []
    for base in bases:
        seen[base] = seen.get(base, 0) + 1
        out.append(base if seen[base] == 1 else f"{base}#{seen[base]}")
    return out


def assign_transaction_ids(df: pd.DataFrame, force: bool = False) -> pd.DataFrame:
    """Attribue un identifiant unique et stable à chaque transaction.

    Sans ``force``, des identifiants déjà présents et uniques (sauvegarde
    restaurée) sont conservés tels quels ; des doublons d'identifiant sont
    désambiguïsés par occurrence, jamais fusionnés.
    """
    out = df.copy()
    if not len(out):
        if "transaction_id" not in out.columns:
            out["transaction_id"] = pd.Series(dtype=str, index=out.index)
        return out
    existing = [str(v).strip() for v in out.get("transaction_id", [""] * len(out))]
    existing = ["" if v.lower() in ("nan", "none", "<na>") else v for v in existing]
    if not force and all(existing):
        out["transaction_id"] = _with_occurrences(existing)
        return out
    bases = [_transaction_base(row) for _, row in out.iterrows()]
    out["transaction_id"] = _with_occurrences(bases)
    return out


def _invoice_base(row) -> str:
    """Identité déterministe d'une facture, client toujours inclus.

    Avec référence : client + référence (deux clients peuvent réutiliser
    le même numéro). Sans référence : client + échéance + émission +
    montant initial + déjà réglé déclaré, jamais client + échéance seuls.
    """
    client = _id_part(row.get("client", ""))
    ref = _id_part(row.get("invoice", "")).replace(" ", "")
    if ref:
        return f"facture:{client}|ref:{ref}"
    declared = row.get("montant_declare_regle") or 0.0
    initial = row.get("montant_initial")
    if initial is None or (isinstance(initial, float) and math.isnan(initial)):
        try:
            initial = float(row.get("amount") or 0.0) + float(declared or 0.0)
        except (TypeError, ValueError):
            initial = 0.0
    return (f"facture:{client}|sansref:{_date_part(row.get('due_date'))}|"
            f"{_date_part(row.get('issue_date'))}|{_amount_part(initial)}|"
            f"{_amount_part(declared)}")


def assign_invoice_ids(df: pd.DataFrame, force: bool = False) -> pd.DataFrame:
    """Attribue un identifiant unique et stable à chaque facture.

    Deux factures indiscernables reçoivent des occurrences distinctes
    (#2…) ; leur collision de base reste détectable par le rapprochement,
    qui les soumet alors à validation manuelle au lieu de choisir seul.
    """
    out = df.copy()
    if not len(out):
        if "invoice_id" not in out.columns:
            out["invoice_id"] = pd.Series(dtype=str, index=out.index)
        return out
    existing = [str(v).strip() for v in out.get("invoice_id", [""] * len(out))]
    existing = ["" if v.lower() in ("nan", "none", "<na>") else v for v in existing]
    if not force and all(existing):
        out["invoice_id"] = _with_occurrences(existing)
        return out
    out["invoice_id"] = _with_occurrences([_invoice_base(row) for _, row in out.iterrows()])
    return out


def invoice_key(row) -> str:
    """Identifiant stable d'une facture pour les décisions manuelles."""
    existing = str(row.get("invoice_id", "") or "").strip()
    if existing and existing.lower() not in ("nan", "none", "<na>"):
        return existing
    return _invoice_base(row)


def _legacy_invoice_key(row) -> str:
    """Ancienne clé (avant lot 1) : uniquement pour relire les décisions
    sauvegardées, et seulement si elle désigne une seule facture."""
    ref = str(row.get("invoice", "") or "").strip()
    if ref:
        return f"ref:{normalize(ref).replace(' ', '')}"
    return f"client:{normalize(row.get('client', ''))}|{_date_part(row.get('due_date'))}"


def credit_key(date, montant, contrepartie, account: str = "",
               source_ref: str = "", transaction_id: str = "") -> str:
    """Identifiant stable d'un encaissement, compte bancaire inclus."""
    if transaction_id:
        return str(transaction_id)
    return _transaction_base({"account": account, "source_ref": source_ref,
                              "date": date, "amount": montant,
                              "counterparty": contrepartie})


def _legacy_credit_key(date, montant, contrepartie) -> str:
    """Ancienne clé sans compte (avant lot 1) : relecture des décisions
    sauvegardées uniquement si elle désigne un seul encaissement."""
    return f"{_date_part(date)}|{_amount_part(montant)}|{normalize(contrepartie)}"


def make_decision(action: str, facture: str, date, montant, contrepartie,
                  motif: str = "", account: str = "", source_ref: str = "",
                  transaction_id: str = "") -> dict:
    """Décision manuelle de rapprochement, sérialisable en JSON (sauvegarde).

    action : « affecter » (valider le candidat pour cette facture),
    « desaffecter » (corriger une affectation automatique erronée),
    « rejeter » (ne plus proposer ce candidat pour cette facture).
    L'encaissement est désigné par son identifiant de transaction
    (compte inclus) dès qu'il est connu.
    """
    if action not in ("affecter", "desaffecter", "rejeter"):
        raise ValueError(f"Action de rapprochement inconnue : {action}")
    return {"action": action, "facture": facture,
            "encaissement": credit_key(date, montant, contrepartie, account,
                                       source_ref, transaction_id),
            "date": _date_part(date),
            "montant": round(float(montant), 2),
            "contrepartie": str(contrepartie), "motif": motif,
            "compte": str(account or ""), "reference_source": str(source_ref or "")}


def decisions_to_json(decisions) -> list:
    """Structure de décisions prête pour la sauvegarde locale."""
    return [dict(d) for d in (decisions or [])]


def decisions_from_json(data) -> list:
    """Relit des décisions sauvegardées, en ignorant les entrées invalides.

    Les anciennes décisions (clés sans compte, sauvegardes V1/V2) sont
    conservées telles quelles : le rapprochement ne les applique que si
    elles désignent sans ambiguïté une facture et un encaissement.
    """
    out = []
    for d in data or []:
        if isinstance(d, dict) and d.get("action") in ("affecter", "desaffecter", "rejeter") \
                and isinstance(d.get("facture"), str) and d.get("facture") \
                and isinstance(d.get("encaissement"), str) and d.get("encaissement"):
            out.append(dict(d))
    return out


def match_invoices(transactions: pd.DataFrame, invoices: pd.DataFrame,
                   tolerance: float = 0.01, decisions=None,
                   fenetre_avant_jours: int = 180,
                   fenetre_apres_jours: int = 365) -> pd.DataFrame:
    """Rapproche les factures des encaissements, paiements partiels inclus.

    Garanties d'identité et d'affectation (lot 1) :
    - chaque transaction porte un identifiant stable incluant le compte
      (voir assign_transaction_ids) : deux opérations identiques sur deux
      comptes, ou deux occurrences identiques sur le même compte, ne
      partagent jamais un identifiant ;
    - chaque facture porte un identifiant stable incluant le client et,
      à défaut de référence, échéance/émission/montants (voir
      assign_invoice_ids) ; deux factures indiscernables sont signalées
      en collision et soumises à validation, jamais choisies au hasard ;
    - une transaction n'est jamais affectée au-delà de son montant
      disponible, toutes factures confondues : une affectation, manuelle
      ou automatique, est plafonnée au minimum du disponible et du solde
      restant, l'excédent éventuel est signalé en trop-perçu et reste
      disponible pour une autre facture ;
    - une facture soldée ne reçoit plus aucun paiement, même manuel :
      la décision est ignorée et signalée ;
    - les décisions manuelles sont validées avant application (facture
      et encaissement retrouvés sans ambiguïté, solde et disponible
      suffisants) ; rejet et désaffectation ne visent que le couple
      facture/transaction désigné ;
    - compatibilité : une ancienne décision (clés sans compte/client)
      n'est appliquée que si elle désigne exactement une facture et un
      encaissement ; ambiguë, elle n'est appliquée à aucun et les
      factures concernées sont signalées « À vérifier ».

    Autres règles inchangées : paiements partiels et multiples, montants
    exacts d'abord par échéance croissante, encaissement supérieur au
    restant ou pouvant solder plusieurs factures réservé « À vérifier »
    sans être compté, déjà-réglé déclaré préservé, litige jamais
    rapproché automatiquement, contrôle chronologique (émission et
    fenêtre autour de l'échéance) avec motif explicite.

    Colonnes ajoutées : identifiant_facture, collision_identifiant,
    alertes_rapprochement, montant_initial, montant_declare_regle,
    montant_encaisse (banque, plafonné au dû), montant_regle,
    solde_restant (jamais négatif), paiements (avec transaction_id,
    compte, excédent éventuel), paiements_a_rapprocher (candidats avec
    transaction_id et compte), statut_rapprochement, statut_libelle.
    """
    generic = {"client", "sarl", "sas", "sasu", "eurl", "sa", "sci", "entreprise", "societe", "groupe"}

    def tokens(value) -> set:
        return {t for t in normalize(value).split() if len(t) > 2} - generic

    tx = assign_transaction_ids(transactions) if len(transactions) else transactions.copy()
    credits = tx[tx["amount"] > 0].copy() if len(tx) else tx.copy()
    if "transaction_id" not in credits.columns:
        credits["transaction_id"] = pd.Series(dtype=str, index=credits.index)
    credits["montant_disponible"] = credits["amount"].astype(float).round(2) \
        if len(credits) else pd.Series(dtype=float, index=credits.index)
    reserved = set()  # candidats ambigus : réservés, comptés pour aucune facture
    credit_tokens = {idx: tokens(row["counterparty"]) for idx, row in credits.iterrows()}
    credit_ref = {idx: normalize(row["counterparty"]).replace(" ", "")
                  for idx, row in credits.iterrows()}
    credit_by_id = {row["transaction_id"]: idx for idx, row in credits.iterrows()}
    legacy_credit_count = {}
    for _, row in credits.iterrows():
        key = _legacy_credit_key(row["date"], row["amount"], row["counterparty"])
        legacy_credit_count[key] = legacy_credit_count.get(key, 0) + 1

    inv_frame = assign_invoice_ids(invoices) if len(invoices) else invoices.copy()
    if "invoice_id" not in inv_frame.columns:
        inv_frame["invoice_id"] = pd.Series(dtype=str, index=inv_frame.index)
    inv_rows = list(inv_frame.iterrows())
    order = sorted(range(len(inv_rows)),
                   key=lambda i: (pd.Timestamp(inv_rows[i][1]["due_date"])
                                  if pd.notna(inv_rows[i][1].get("due_date")) else pd.Timestamp.max, i))
    base_count, legacy_inv_count = {}, {}
    for _, inv in inv_rows:
        base_count[_invoice_base(inv)] = base_count.get(_invoice_base(inv), 0) + 1
        legacy_inv_count[_legacy_invoice_key(inv)] = \
            legacy_inv_count.get(_legacy_invoice_key(inv), 0) + 1

    state = {}
    for pos in order:
        _, inv = inv_rows[pos]
        declared = round(float(inv.get("montant_declare_regle") or 0.0), 2)
        initial = round(float(inv.get("montant_initial") or (float(inv["amount"]) + declared)), 2)
        status_raw = normalize(inv.get("status", ""))
        collision = base_count.get(_invoice_base(inv), 0) > 1
        state[pos] = {
            "pos": pos, "inv": inv, "declared": declared, "initial": initial,
            "remaining": round(float(inv["amount"]), 2),
            "payments": [], "candidates": [], "alertes": [],
            "tokens": tokens(inv["client"]),
            "ref": normalize(inv.get("invoice", "")).replace(" ", ""),
            "litige": any(w in status_raw for w in ("litige", "conteste", "contentieux")),
            "due": pd.Timestamp(inv["due_date"]) if pd.notna(inv.get("due_date")) else pd.NaT,
            "issue": pd.Timestamp(inv["issue_date"]) if pd.notna(inv.get("issue_date")) else pd.NaT,
            "key": invoice_key(inv), "legacy_key": _legacy_invoice_key(inv),
            "collision": collision,
        }
        if collision:
            state[pos]["alertes"].append(
                "Collision d'identifiant : une autre facture présente les mêmes "
                "caractéristiques (client, référence ou échéance/montants) ; "
                "validation manuelle requise, aucun choix automatique.")

    # Décisions : la dernière pour un couple (facture, encaissement) gagne.
    decisions = decisions_from_json(decisions)
    state_by_key = {st["key"]: st for st in state.values()}
    legacy_state = {st["legacy_key"]: st for st in state.values()
                    if legacy_inv_count.get(st["legacy_key"], 0) == 1}
    ambiguous_legacy_invoices = {st["legacy_key"] for st in state.values()
                                 if legacy_inv_count.get(st["legacy_key"], 0) > 1}

    def resolve_state(facture_key):
        if facture_key in state_by_key:
            return state_by_key[facture_key]
        return legacy_state.get(facture_key)  # None si ambigu ou inconnu

    def resolve_credit(encaissement_key):
        if encaissement_key in credit_by_id:
            return credit_by_id[encaissement_key]
        if legacy_credit_count.get(encaissement_key, 0) == 1:
            for idx, row in credits.iterrows():
                if _legacy_credit_key(row["date"], row["amount"],
                                      row["counterparty"]) == encaissement_key:
                    return idx
        return None  # ambigu ou inconnu : jamais appliqué à plusieurs

    # Couples résolus sans ambiguïté ; les décisions ambiguës sont signalées.
    dec_by_pair = {}
    for dec in decisions:
        st, idx = resolve_state(dec["facture"]), resolve_credit(dec["encaissement"])
        if st is None or idx is None:
            if dec["facture"] in ambiguous_legacy_invoices:
                for other in state.values():
                    if other["legacy_key"] == dec["facture"]:
                        other["alertes"].append(
                            "Ancienne décision manuelle ambiguë (plusieurs factures "
                            "partagent son ancienne clé) : non appliquée, à revalider.")
            continue
        dec_by_pair[(st["pos"], idx)] = dec["action"]

    def decision_for(st, idx):
        return dec_by_pair.get((st["pos"], idx))

    def available(idx) -> float:
        return round(float(credits.loc[idx, "montant_disponible"]), 2)

    def chrono_motif(st, idx):
        date = pd.Timestamp(credits.loc[idx, "date"])
        if pd.isna(date):
            return "Date d'encaissement illisible"
        if pd.notna(st["issue"]) and date < st["issue"]:
            return (f"Encaissement antérieur à l'émission de la facture "
                    f"({st['issue'].strftime('%d/%m/%Y')})")
        if pd.notna(st["due"]):
            if date < st["due"] - pd.Timedelta(days=fenetre_avant_jours):
                return (f"Encaissement très antérieur à l'échéance "
                        f"({st['due'].strftime('%d/%m/%Y')}, plus de "
                        f"{fenetre_avant_jours} jours avant)")
            if date > st["due"] + pd.Timedelta(days=fenetre_apres_jours):
                return (f"Encaissement très postérieur à l'échéance "
                        f"({st['due'].strftime('%d/%m/%Y')}, plus de "
                        f"{fenetre_apres_jours} jours après)")
        return None

    def matches(st, idx) -> bool:
        if st["tokens"] & credit_tokens[idx]:
            return True
        return bool(st["ref"]) and len(st["ref"]) > 3 and st["ref"] in credit_ref[idx]

    def candidate_dict(idx, motif):
        row = credits.loc[idx]
        return {"date": row["date"], "montant": round(float(row["amount"]), 2),
                "montant_disponible": available(idx),
                "contrepartie": row["counterparty"], "motif": motif,
                "transaction_id": row["transaction_id"],
                "compte": str(row.get("account", "") or ""),
                "reference_source": str(row.get("source_ref", "") or "")}

    def add_candidate(st, idx, motif):
        if any(c["transaction_id"] == credits.loc[idx, "transaction_id"]
               for c in st["candidates"]):
            return
        st["candidates"].append(candidate_dict(idx, motif))

    def allocate(st, idx, manuel=False) -> float:
        """Affecte au plus le disponible et au plus le solde restant.

        L'excédent d'un encaissement supérieur au dû est signalé en
        trop-perçu et reste disponible ; le solde ne devient jamais
        négatif et le total affecté d'une transaction ne dépasse jamais
        son montant.
        """
        row = credits.loc[idx]
        dispo, remaining = available(idx), round(st["remaining"], 2)
        amount = round(min(dispo, remaining), 2)
        if amount <= 0:
            return 0.0
        credits.loc[idx, "montant_disponible"] = round(dispo - amount, 2)
        excedent = round(dispo - amount, 2) if amount >= remaining - tolerance else 0.0
        st["payments"].append({
            "date": row["date"], "montant": amount,
            "montant_transaction": round(float(row["amount"]), 2),
            "contrepartie": row["counterparty"], "manuel": manuel,
            "transaction_id": row["transaction_id"],
            "compte": str(row.get("account", "") or ""),
            "reference_source": str(row.get("source_ref", "") or ""),
            "excedent": excedent})
        st["remaining"] = round(remaining - amount, 2)
        if excedent > tolerance:
            st["alertes"].append(
                f"Trop-perçu : encaissement de {float(row['amount']):.2f} € supérieur "
                f"au solde restant, excédent de {excedent:.2f} € non affecté à "
                "cette facture (reste disponible).")
        return amount

    active = [state[pos] for pos in order if not state[pos]["litige"]]

    # Passe 0 : affectations manuelles, dans l'ordre des décisions,
    # validées avant application. Une transaction déjà consommée, une
    # facture soldée ou en litige, un couple rejeté/désaffecté ensuite :
    # rien n'est appliqué, et le refus est signalé sur la facture.
    for dec in decisions:
        if dec["action"] != "affecter":
            continue
        st, idx = resolve_state(dec["facture"]), resolve_credit(dec["encaissement"])
        if st is None or idx is None or decision_for(st, idx) != "affecter":
            continue
        if st["litige"]:
            st["alertes"].append("Décision manuelle ignorée : facture en litige.")
        elif st["remaining"] <= tolerance:
            st["alertes"].append(
                "Décision manuelle ignorée : facture déjà soldée, "
                "aucun nouveau paiement affecté.")
        elif available(idx) <= tolerance:
            st["alertes"].append(
                "Décision manuelle ignorée : encaissement déjà affecté "
                "en totalité à une autre facture.")
        elif not matches(st, idx):
            st["alertes"].append(
                "Décision manuelle ignorée : l'encaissement ne correspond "
                "ni au client ni à la référence de la facture.")
        else:
            allocate(st, idx, manuel=True)

    def auto_candidates(st):
        """Encaissements éligibles à l'automatique pour cette facture."""
        for idx in credits.index:
            if idx in reserved or available(idx) <= tolerance:
                continue
            if not matches(st, idx):
                continue
            if decision_for(st, idx) in ("desaffecter", "rejeter"):
                continue
            yield idx

    # Factures en collision d'identité : aucun choix automatique, les
    # encaissements correspondants sont réservés et proposés à chacune.
    collided = [st for st in active if st["collision"] and st["remaining"] > tolerance]
    if collided:
        for idx in credits.index:
            if available(idx) <= tolerance:
                continue
            targets = [st for st in collided if matches(st, idx)
                       and decision_for(st, idx) not in ("desaffecter", "rejeter")]
            if targets:
                reserved.add(idx)
                for st in targets:
                    add_candidate(st, idx,
                                  "Factures indiscernables (collision d'identifiant) : "
                                  "choisir manuellement la facture concernée")

    # Passe 1 : montants exacts (sur le disponible). Si le même
    # encaissement peut solder plusieurs factures, il est réservé
    # « à vérifier » pour chacune, comptabilisé pour aucune.
    for st in active:
        if st["collision"] or st["remaining"] <= tolerance:
            continue
        for idx in auto_candidates(st):
            if abs(available(idx) - st["remaining"]) > tolerance:
                continue
            motif = chrono_motif(st, idx)
            if motif:
                add_candidate(st, idx, motif)
                continue
            rivals = [o for o in active if o is not st and not o["collision"]
                      and o["remaining"] > tolerance
                      and abs(available(idx) - o["remaining"]) <= tolerance
                      and matches(o, idx) and chrono_motif(o, idx) is None
                      and decision_for(o, idx) not in ("desaffecter", "rejeter")]
            if rivals:
                reserved.add(idx)
                for target in [st, *rivals]:
                    add_candidate(target, idx,
                                  "Peut solder plusieurs factures du même client")
            else:
                allocate(st, idx)
            break

    # Passe 2 : paiements partiels, puis candidats supérieurs au restant.
    for st in active:
        if st["collision"] or st["remaining"] <= tolerance:
            continue
        for idx in list(auto_candidates(st)):
            if st["remaining"] <= tolerance:
                break
            motif = chrono_motif(st, idx)
            if motif:
                add_candidate(st, idx, motif)
                continue
            if available(idx) <= st["remaining"] + tolerance:
                allocate(st, idx)
            else:
                add_candidate(st, idx, "Encaissement supérieur au solde restant")

    # Nettoyage des candidats : affectés en totalité ailleurs, rejetés ou
    # désaffectés pour ce couple précis, ils ne sont plus à vérifier ici.
    for st in state.values():
        kept = []
        for cand in st["candidates"]:
            idx = credit_by_id.get(cand["transaction_id"])
            if idx is None or decision_for(st, idx) in ("desaffecter", "rejeter"):
                continue
            if available(idx) <= tolerance and idx not in reserved:
                continue
            cand = {**cand, "montant_disponible": available(idx)}
            kept.append(cand)
        st["candidates"] = kept

    results = []
    for pos, (_, inv) in enumerate(inv_rows):
        st = state[pos]
        bank_paid = round(sum(p["montant"] for p in st["payments"]), 2)
        settled = not st["litige"] and st["remaining"] <= tolerance
        if st["litige"]:
            status = "litige"
        elif settled:
            status = "soldee"
        elif st["candidates"] or st["collision"]:
            status = "a_valider"
        elif st["payments"] or st["declared"] > 0:
            status = "partielle"
        else:
            status = "non_rapprochee"
        results.append({**inv.to_dict(), "rapprochee": settled,
                        "identifiant_facture": st["key"],
                        "collision_identifiant": st["collision"],
                        "alertes_rapprochement": st["alertes"],
                        "date_encaissement": st["payments"][-1]["date"] if settled and st["payments"] else pd.NaT,
                        "montant_initial": st["initial"],
                        "montant_declare_regle": st["declared"],
                        "montant_encaisse": bank_paid,
                        "montant_regle": round(st["declared"] + bank_paid, 2),
                        "solde_restant": max(st["remaining"], 0.0),
                        "paiements": st["payments"],
                        "paiements_a_rapprocher": [] if settled else st["candidates"],
                        "statut_rapprochement": status,
                        "statut_libelle": STATUTS_RAPPROCHEMENT[status]})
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



# --- Lot 4 : qualité des flux de prévision, récurrents explicites ---

def _finite_number(value, name):
    """Paramètre financier explicite : booléen, NaN et infini refusés."""
    if isinstance(value, bool):
        raise ValueError(f"{name} doit être un nombre fini")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} doit être un nombre fini") from None
    if not math.isfinite(number):
        raise ValueError(f"{name} doit être un nombre fini")
    return number


def classify_flow_dates(df, today=None, date_col="date", amount_col="amount",
                        ref_col=None):
    """Classe chaque flux : daté, non daté, date invalide ou à confirmer.

    Daté passé/aujourd'hui = intégrable au solde ; daté futur = échéance
    individuelle à confirmer, jamais dans le solde actuel ; sans date ou
    date illisible = jamais intégré à un jour précis, montant séparé.
    """
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    result = {"dates": 0, "non_dates": 0, "dates_invalides": 0, "a_confirmer": 0,
              "montant_non_date": 0.0, "montant_date_invalide": 0.0,
              "montant_a_confirmer": 0.0, "anomalies": []}
    if df is None or not len(df) or date_col not in df.columns:
        result["prevision_incomplete"] = False
        return result
    for idx, row in df.iterrows():
        raw = row.get(date_col)
        amount = row.get(amount_col)
        amount = float(amount) if pd.notna(amount) and math.isfinite(float(amount)) else 0.0
        ref = str(row.get(ref_col, "")) if ref_col else str(row.get("counterparty", idx))
        if pd.isna(raw) or (isinstance(raw, str) and not raw.strip()):
            statut, motif = "non daté", "date absente"
            result["non_dates"] += 1
            result["montant_non_date"] += amount
        else:
            parsed = raw if isinstance(raw, pd.Timestamp) else parse_date(raw)
            if pd.isna(parsed):
                statut, motif = "date invalide", "date illisible"
                result["dates_invalides"] += 1
                result["montant_date_invalide"] += amount
            elif pd.Timestamp(parsed).normalize() > today:
                statut, motif = "à confirmer", "opération datée dans le futur"
                result["a_confirmer"] += 1
                result["montant_a_confirmer"] += amount
            else:
                result["dates"] += 1
                continue
        result["anomalies"].append({"reference": ref, "montant": round(amount, 2),
                                    "date": "" if pd.isna(raw) else str(raw),
                                    "motif": motif, "statut": statut})
    for key in ("montant_non_date", "montant_date_invalide", "montant_a_confirmer"):
        result[key] = round(result[key], 2)
    result["prevision_incomplete"] = bool(
        result["montant_non_date"] or result["montant_date_invalide"])
    return result


_FREQUENCES = {"hebdomadaire": ("weeks", 1), "mensuelle": ("months", 1),
               "trimestrielle": ("months", 3), "annuelle": ("months", 12)}


def recurring_occurrences(flows, today=None, weeks=13):
    """Occurrences futures de flux récurrents explicites, chacune une fois.

    Chaque flux : libelle, montant signé, frequence, date_debut, date_fin
    éventuelle, actif, occurrences_comptabilisees (dates déjà importées,
    jamais regénérées). Inactif = aucune occurrence. Flux invalide =
    anomalie tracée, jamais deviné. Horizon [aujourd'hui, +weeks).
    """
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    horizon_end = today + pd.Timedelta(weeks=weeks)
    rows, anomalies = [], []
    if flows is None:
        return pd.DataFrame(columns=["date", "amount", "libelle"])
    records = flows.to_dict("records") if isinstance(flows, pd.DataFrame) else list(flows)
    for flow in records:
        label = str(flow.get("libelle", flow.get("counterparty", "Flux récurrent")))
        if flow.get("actif", True) is False:
            continue
        freq = normalize(flow.get("frequence", "mensuelle"))
        start = parse_date(flow.get("date_debut"))
        end_raw = flow.get("date_fin")
        end = parse_date(end_raw) if end_raw not in (None, "") else pd.NaT
        try:
            amount = _finite_number(flow.get("montant", flow.get("amount")), "montant récurrent")
        except ValueError:
            amount = None
        if freq not in _FREQUENCES or pd.isna(start) or amount in (None, 0.0) \
                or (pd.notna(end) and end < start):
            anomalies.append({"reference": label, "montant": amount or 0.0,
                              "date": str(flow.get("date_debut", "")),
                              "motif": "flux récurrent invalide (fréquence, dates ou montant)",
                              "statut": "à confirmer"})
            continue
        accounted = {pd.Timestamp(parse_date(d)).normalize()
                     for d in (flow.get("occurrences_comptabilisees") or [])
                     if pd.notna(parse_date(d))}
        unit, step = _FREQUENCES[freq]
        current, guard = pd.Timestamp(start).normalize(), 0
        while current < horizon_end and guard < 600:
            guard += 1
            if current >= today and (pd.isna(end) or current <= end) \
                    and current not in accounted:
                rows.append({"date": current, "amount": round(amount, 2),
                             "libelle": label,
                             "counterparty": str(flow.get("counterparty", "")),
                             "category": str(flow.get("category", ""))})
            if unit == "weeks":
                current = current + pd.Timedelta(weeks=step)
            else:
                # Ancrage sur le jour de départ, borné au dernier jour du mois.
                target = current + pd.offsets.MonthBegin(step)
                last_day = (target + pd.offsets.MonthEnd(0)).day
                current = target.replace(day=min(pd.Timestamp(start).day, last_day))
            if pd.notna(end) and current > end and current >= horizon_end:
                break
    out = pd.DataFrame(rows, columns=["date", "amount", "libelle", "counterparty", "category"])
    if len(out):
        out = out.sort_values("date", kind="stable").reset_index(drop=True)
    out.attrs["anomalies"] = anomalies
    return out


def forecast_quality_report(df, invoices=None, supplier_payments=None,
                            recurring_flows=None, today=None, weeks=13):
    """Anomalies de prévision consultables, montants non datés séparés."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    tx = classify_flow_dates(df, today=today)
    anomalies = list(tx["anomalies"])
    undated_in = undated_out = 0.0
    if invoices is not None and len(invoices) and "due_date" in invoices.columns:
        pending = _expected_invoices(invoices)
        if pending is not None:
            bad = pending[pd.to_datetime(pending["due_date"], errors="coerce").isna()]
            for _, row in bad.iterrows():
                undated_in += float(row["amount"])
                anomalies.append({"reference": str(row.get("invoice") or row.get("client", "")),
                                  "montant": round(float(row["amount"]), 2), "date": "",
                                  "motif": "facture client sans échéance",
                                  "statut": "non daté"})
    if supplier_payments is not None and len(supplier_payments):
        dates = pd.to_datetime(supplier_payments["date"], errors="coerce")
        amounts = pd.to_numeric(supplier_payments["amount"], errors="coerce")
        for (_, row), date, amount in zip(supplier_payments.iterrows(), dates, amounts):
            if pd.isna(date) and pd.notna(amount) and amount > 0:
                undated_out += float(amount)
                anomalies.append({"reference": "Échéance fournisseur",
                                  "montant": round(float(amount), 2), "date": "",
                                  "motif": "facture fournisseur sans échéance",
                                  "statut": "non daté"})
            elif pd.isna(amount) or not math.isfinite(float(amount)) or amount <= 0:
                anomalies.append({"reference": "Échéance fournisseur",
                                  "montant": 0.0 if pd.isna(amount) else round(float(amount), 2),
                                  "date": "" if pd.isna(date) else str(date.date()),
                                  "motif": "montant fournisseur invalide ou négatif",
                                  "statut": "à confirmer"})
        undated_out += float(supplier_payments.attrs.get("montant_non_date", 0.0) or 0.0)
    occ = recurring_occurrences(recurring_flows, today=today, weeks=weeks)
    anomalies.extend(occ.attrs.get("anomalies", []))
    incomplete = bool(tx["prevision_incomplete"] or undated_in or undated_out)
    return {"transactions": tx, "anomalies": anomalies,
            "encaissements_non_dates": round(undated_in, 2),
            "decaissements_non_dates": round(undated_out, 2),
            "occurrences_recurrentes": int(len(occ)),
            "prevision_incomplete": incomplete,
            "alerte": ("Prévision incomplète : des montants sans date sont "
                       "signalés séparément et n'entrent dans aucun jour précis."
                       if incomplete else None)}



def weekly_forecast(df: pd.DataFrame, invoices: pd.DataFrame | None = None, weeks: int = 13,
                    today=None, client_delay_days: int = 0, revenue_change_pct: float = 0.0,
                    opening_balance: float = 0.0,
                    exclude_payroll_from_history: bool = False,
                    inflow_factor: float = 1.0, outflow_factor: float = 1.0,
                    supplier_payments: pd.DataFrame | None = None,
                    transfers: pd.DataFrame | None = None,
                    transfer_decisions: dict | None = None,
                    recurring_flows=None) -> pd.DataFrame:
    """Prévision glissante sur horizon [aujourd'hui, aujourd'hui + weeks).

    Solde actuel = solde d'ouverture explicite + opérations datées jusqu'à
    aujourd'hui. Opérations futures = échéances individuelles dans leur
    semaine, jamais dans le solde actuel. Non datées/invalides = exclues
    de tout jour précis, tracées dans attrs["qualite"]. Récurrents
    explicites comptés occurrence par occurrence, historique correspondant
    exclu de la moyenne pour éviter le double comptage. Sources jamais
    modifiées.
    """
    if isinstance(weeks, bool) or int(weeks) != weeks or weeks <= 0:
        raise ValueError("weeks doit être un entier strictement positif")
    opening_balance = _finite_number(opening_balance, "solde d'ouverture")
    revenue_change_pct = _finite_number(revenue_change_pct, "revenue_change_pct")
    inflow_factor = _finite_number(inflow_factor, "inflow_factor")
    outflow_factor = _finite_number(outflow_factor, "outflow_factor")
    if revenue_change_pct < -100 or inflow_factor < 0 or outflow_factor < 0:
        raise ValueError("facteurs de scénario négatifs interdits")
    if isinstance(client_delay_days, bool) or client_delay_days < 0:
        raise ValueError("client_delay_days ne peut pas être négatif")
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    df = df.copy() if df is not None else pd.DataFrame(
        columns=["date", "amount", "counterparty", "category"])
    if transfers is not None and len(transfers):
        df = consolidated_transactions(df, transfers, transfer_decisions)
    quality = forecast_quality_report(df, invoices, supplier_payments,
                                      recurring_flows, today=today, weeks=weeks)
    dates = pd.to_datetime(df["date"], errors="coerce") if len(df) else pd.Series(dtype="datetime64[ns]")
    amounts = pd.to_numeric(df["amount"], errors="coerce") if len(df) else pd.Series(dtype=float)
    valid = dates.notna() & amounts.notna() & amounts.map(math.isfinite)
    past = df[valid & (dates <= today)].copy()
    future = df[valid & (dates > today)].copy()
    future_dates = dates[valid & (dates > today)]
    recent = past[(pd.to_datetime(past["date"]) > today - pd.Timedelta(weeks=12))].copy() \
        if len(past) else past
    if exclude_payroll_from_history and "category" in recent.columns and len(recent):
        recent = recent[recent["category"].map(normalize)
                        != normalize("Salaires et charges sociales")]
    occurrences = recurring_occurrences(recurring_flows, today=today, weeks=weeks)
    if len(recent) and len(occurrences):
        # Historique du même flux explicite exclu de la moyenne : seule
        # l'occurrence future compte, une fois, à sa date.
        for _, occ in occurrences.drop_duplicates(["counterparty", "category"]).iterrows():
            mask = pd.Series(False, index=recent.index)
            if occ["counterparty"] and "counterparty" in recent.columns:
                mask |= recent["counterparty"].map(normalize) == normalize(occ["counterparty"])
            if occ["category"] and "category" in recent.columns:
                mask |= recent["category"].map(normalize) == normalize(occ["category"])
            recent = recent[~mask]
    first_date = pd.to_datetime(past["date"]).min() if len(past) else today
    observed_days = max(1, (today - first_date).days)
    weeks_observed = max(1, min(12, (observed_days + 6) // 7))
    avg_in = float(recent.loc[recent["amount"] > 0, "amount"].sum()) / weeks_observed if len(recent) else 0.0
    avg_out = float(recent.loc[recent["amount"] < 0, "amount"].sum()) / weeks_observed if len(recent) else 0.0
    avg_in *= 1 + revenue_change_pct / 100
    balance = opening_balance + float(past["amount"].sum()) if len(past) else opening_balance
    pending = _expected_invoices(invoices)
    if pending is not None:
        pending = pending[pd.to_datetime(pending["due_date"], errors="coerce").notna()].copy()
        pending["due_date"] = pd.to_datetime(pending["due_date"])
        pending = pending if len(pending) else None
    supplier = None
    if supplier_payments is not None and len(supplier_payments):
        s_dates = pd.to_datetime(supplier_payments["date"], errors="coerce")
        s_amounts = pd.to_numeric(supplier_payments["amount"], errors="coerce")
        ok = s_dates.notna() & s_amounts.notna() & (s_amounts > 0)
        supplier = pd.DataFrame({"date": s_dates[ok].clip(lower=today),
                                 "amount": s_amounts[ok].astype(float)})
    rows = []
    for w in range(1, weeks + 1):
        start = today + pd.Timedelta(weeks=w - 1)
        end = today + pd.Timedelta(weeks=w)
        expected = 0.0
        if pending is not None:
            due = (pending["due_date"] + pd.Timedelta(days=client_delay_days)).clip(lower=today)
            expected = float(pending.loc[(due >= start) & (due < end), "amount"].sum())
        future_in = float(future.loc[(future_dates >= start) & (future_dates < end)
                                     & (future["amount"] > 0), "amount"].sum()) if len(future) else 0.0
        future_out = float(future.loc[(future_dates >= start) & (future_dates < end)
                                      & (future["amount"] < 0), "amount"].sum()) if len(future) else 0.0
        occ_in = float(occurrences.loc[(occurrences["date"] >= start)
                                       & (occurrences["date"] < end)
                                       & (occurrences["amount"] > 0), "amount"].sum()) if len(occurrences) else 0.0
        occ_out = float(occurrences.loc[(occurrences["date"] >= start)
                                        & (occurrences["date"] < end)
                                        & (occurrences["amount"] < 0), "amount"].sum()) if len(occurrences) else 0.0
        # Échéances connues et occurrences remplacent la moyenne quand
        # elles la dépassent, jamais ajoutées à elle : aucun double comptage.
        inflow = max(avg_in, expected + future_in + occ_in) * inflow_factor \
            if (expected + future_in + occ_in) else avg_in * inflow_factor
        # Cas de référence sans historique : l'échéance datée compte seule.
        if avg_in == 0:
            inflow = (expected + future_in + occ_in) * inflow_factor
        supplier_due_week = float(supplier.loc[(supplier["date"] >= start)
                                               & (supplier["date"] < end), "amount"].sum()) \
            if supplier is not None and len(supplier) else 0.0
        known_out = -supplier_due_week + future_out + occ_out
        outflow = min(avg_out * outflow_factor, known_out) if known_out else avg_out * outflow_factor
        if avg_out == 0:
            outflow = known_out * outflow_factor
        net = inflow + outflow
        balance += net
        rows.append({"semaine": w, "debut": start, "encaissements_moyens": round(avg_in, 2),
                     "decaissements_moyens": round(avg_out * outflow_factor, 2),
                     "factures_a_echoir": round(expected, 2),
                     "echeances_individuelles": round(future_in + future_out, 2),
                     "flux_recurrents": round(occ_in + occ_out, 2),
                     "encaissement_retenu": round(inflow, 2),
                     "factures_fournisseurs_a_echoir": round(supplier_due_week, 2),
                     "decaissement_retenu": round(outflow, 2),
                     "flux_net": round(net, 2), "solde_projete": round(balance, 2)})
    out = pd.DataFrame(rows)
    out.attrs["qualite"] = quality
    out.attrs["solde_actuel"] = round(opening_balance
                                      + (float(past["amount"].sum()) if len(past) else 0.0), 2)
    out.attrs["solde_ouverture"] = round(opening_balance, 2)
    return out

def health_indicators(df: pd.DataFrame, invoices: pd.DataFrame | None = None, today=None,
                      opening_balance: float = 0.0) -> dict:
    """Indicateurs calculés sur l'ensemble de la période importée, hors filtre UI."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    monthly = monthly_cashflow(df)
    recent = monthly.tail(3)
    avg_out = float(recent["decaissements"].mean()) if len(recent) else 0.0
    avg_net = float(recent["net"].mean()) if len(recent) else 0.0
    opening_balance = _finite_number(opening_balance, "solde d'ouverture")
    _dates = pd.to_datetime(df["date"], errors="coerce") if len(df) else pd.Series(dtype="datetime64[ns]")
    _past = df[_dates <= today] if len(df) else df
    balance = opening_balance + float(_past["amount"].sum())
    runway = round(balance / abs(avg_out), 1) if avg_out < 0 and balance > 0 else None
    dso = None
    if invoices is not None and len(invoices):
        overdue = invoices[invoices["due_date"] < today]
        if len(overdue):
            dso = int((today - overdue["due_date"]).dt.days.mean())
    fresh = data_freshness(df, today=today)
    return {"solde": round(balance, 2), "decaissements_mensuels_moyens": round(avg_out, 2),
            "flux_net_mensuel_moyen": round(avg_net, 2), "runway_mois": runway,
            "retard_moyen_jours": dso,
            "derniere_operation": fresh["derniere_operation"],
            "donnees_obsoletes": fresh["obsolete"],
            "anciennete_donnees_jours": fresh["jours"],
            "qualite_flux": classify_flow_dates(df, today=today)}

def period_delta(df: pd.DataFrame, start, end) -> dict:
    """Compare deux périodes de même durée, bornes inclusives."""
    start, end = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    end_exclusive = end + pd.Timedelta(days=1)
    length = end_exclusive - start
    previous_start = start - length
    current = df[(df["date"] >= start) & (df["date"] < end_exclusive)]
    previous = df[(df["date"] >= previous_start) & (df["date"] < start)]

    def totals(frame):
        return (float(frame.loc[frame["amount"] > 0, "amount"].sum()),
                float(frame.loc[frame["amount"] < 0, "amount"].sum()))

    cur_in, cur_out = totals(current)
    prev_in, prev_out = totals(previous)

    def pct(current_value, previous_value):
        return round((current_value - previous_value) / abs(previous_value) * 100, 1) if previous_value else None

    return {"encaissements_pct": pct(cur_in, prev_in),
            "decaissements_pct": pct(abs(cur_out), abs(prev_out))}

# --- Fiches salariés : validation et masse salariale ---

EMPLOYEE_ALIASES = {
    "nom": ["nom", "nom de famille"],
    "prenom": ["prenom", "prénom"],
    "poste": ["poste", "fonction", "emploi"],
    "contrat": ["contrat", "type de contrat"],
    "date_entree": ["date d'entree", "date d'entrée", "date embauche"],
    "date_fin": ["date de fin", "fin de contrat"],
    "date_fin_essai": ["date fin periode essai", "fin periode essai", "date fin essai"],
    "salaire_brut": ["salaire brut", "brut mensuel", "salaire brut mensuel"],
    "salaire_net": ["salaire net", "net mensuel", "salaire net mensuel"],
    "nir": ["nir", "numero de securite sociale", "n° secu", "secu"],
    "iban": ["iban"],
}


def iban_valid(iban: str) -> bool:
    iban = re.sub(r"\s+", "", str(iban)).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban):
        return False
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(int(c, 36)) for c in rearranged)
    return int(numeric) % 97 == 1


def nir_valid(nir: str) -> bool:
    """Contrôle de format et de clé du numéro de sécurité sociale (13 chiffres + clé)."""
    digits = re.sub(r"\D", "", str(nir))
    if len(digits) != 15:
        return False
    number, key = digits[:13], int(digits[13:])
    return 97 - (int(number) % 97) == key


def preprocess_employees(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    mapping = {}
    for target, aliases in EMPLOYEE_ALIASES.items():
        col = _find_column(df, aliases)
        if col is not None:
            mapping[col] = target
    for required in ("nom", "prenom", "salaire_brut"):
        if required not in mapping.values():
            raise KeyError(f"Colonne salarié introuvable : {required}")
    df = df.rename(columns=mapping)
    for col in EMPLOYEE_ALIASES:
        if col not in df.columns:
            df[col] = ""
    for col in ("salaire_brut", "salaire_net"):
        df[col] = pd.to_numeric(df[col].astype(str).str.replace(" ", "").str.replace(",", "."),
                                errors="coerce")
    for col in ("date_entree", "date_fin", "date_fin_essai"):
        df[col] = _date_series(df[col])
    return df[list(EMPLOYEE_ALIASES)].reset_index(drop=True)


def validate_employees(df: pd.DataFrame, today=None) -> pd.DataFrame:
    """Contrôles de cohérence des fiches salariés. Une ligne = une anomalie."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    issues = []
    seen_nir = {}
    for _, row in df.iterrows():
        who = f"{row['prenom']} {row['nom']}"
        def add(level, message):
            issues.append({"salarie": who, "niveau": level, "anomalie": message})
        if pd.isna(row["salaire_brut"]) or row["salaire_brut"] <= 0:
            add("Erreur", "Salaire brut manquant ou invalide")
        if pd.notna(row["salaire_net"]) and pd.notna(row["salaire_brut"]) and row["salaire_brut"] > 0:
            ratio = row["salaire_net"] / row["salaire_brut"]
            if ratio > 1:
                add("Erreur", "Salaire net supérieur au brut")
            elif not 0.70 <= ratio <= 0.85:
                add("À vérifier", f"Ratio net/brut inhabituel : {ratio:.0%} (attendu environ 75-80 %)")
        if str(row["nir"]).strip() and not nir_valid(row["nir"]):
            add("Erreur", "Numéro de sécurité sociale invalide (format ou clé)")
        nir_digits = re.sub(r"\D", "", str(row["nir"]))
        if nir_digits:
            if nir_digits in seen_nir:
                add("Erreur", f"NIR en double avec {seen_nir[nir_digits]}")
            seen_nir[nir_digits] = who
        if str(row["iban"]).strip() and not iban_valid(row["iban"]):
            add("Erreur", "IBAN invalide (clé de contrôle)")
        contract = normalize(row["contrat"])
        if contract and contract not in ("cdi", "cdd", "alternance", "stage", "interim", "freelance"):
            add("À vérifier", f"Type de contrat non reconnu : {row['contrat']}")
        if pd.notna(row["date_fin"]) and row["date_fin"] < today and contract != "cdi":
            add("À vérifier", f"Contrat terminé le {row['date_fin'].strftime('%d/%m/%Y')} : salarié encore dans l'effectif ?")
        if pd.notna(row["date_entree"]) and row["date_entree"] > today:
            add("À vérifier", "Date d'entrée dans le futur")
    return pd.DataFrame(issues, columns=["salarie", "niveau", "anomalie"])


def payroll_summary(df: pd.DataFrame, charges_rate: float = 0.42) -> dict:
    """Estimation indicative du coût employeur, avec taux contrôlé."""
    if not 0 <= charges_rate <= 1:
        raise ValueError("charges_rate doit être compris entre 0 et 1")
    brut = float(df["salaire_brut"].sum(skipna=True))
    net = float(df["salaire_net"].sum(skipna=True))
    employer_cost = brut * (1 + charges_rate)
    return {"effectif": len(df), "brut_mensuel": round(brut, 2), "net_mensuel": round(net, 2),
            "cout_employeur_mensuel": round(employer_cost, 2),
            "cout_employeur_annuel": round(employer_cost * 12, 2)}

def contract_alerts(df: pd.DataFrame, today=None, within_days: int = 60) -> pd.DataFrame:
    """Alertes fondées sur les dates de fin de contrat et d’essai fournies explicitement."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    alerts = []
    for _, row in df.iterrows():
        who = str(row["prenom"]) + " " + str(row["nom"]) + " (" + str(row["poste"]) + ")"
        if pd.notna(row["date_fin"]):
            days = (row["date_fin"] - today).days
            if days < 0:
                alerts.append({"salarie": who, "alerte": f"Contrat terminé depuis {-days} jours", "echeance": row["date_fin"]})
            elif days <= within_days:
                alerts.append({"salarie": who, "alerte": f"Fin de contrat dans {days} jours : renouvellement ou sortie à préparer", "echeance": row["date_fin"]})
        trial_end = row.get("date_fin_essai", pd.NaT)
        if pd.notna(trial_end):
            days = (trial_end - today).days
            if 0 <= days <= within_days:
                alerts.append({"salarie": who, "alerte": f"Fin de période d’essai contractuelle dans {days} jours : vérifier le contrat et la convention collective", "echeance": trial_end})
    return pd.DataFrame(alerts, columns=["salarie", "alerte", "echeance"]).sort_values("echeance").reset_index(drop=True)

def weekly_forecast_with_payroll(df: pd.DataFrame, invoices: pd.DataFrame | None = None,
                                 employees: pd.DataFrame | None = None, weeks: int = 13,
                                 today=None, client_delay_days: int = 0,
                                 revenue_change_pct: float = 0.0,
                                 charges_rate: float = 0.42,
                                 opening_balance: float = 0.0,
                                 inflow_factor: float = 1.0,
                                 outflow_factor: float = 1.0,
                                 supplier_payments: pd.DataFrame | None = None,
                                 transfers: pd.DataFrame | None = None,
                                 transfer_decisions: dict | None = None,
                                 recurring_flows=None) -> pd.DataFrame:
    """Prévision 13 semaines incluant la paie comme décaissement programmé.

    Le coût employeur estimé est réparti sur les semaines contenant le
    28 du mois (hypothèse de démonstration). Les mouvements classés dans
    « Salaires et charges sociales » sont exclus de la moyenne historique
    par weekly_forecast afin d'éviter le double comptage avec cette estimation.
    """
    base = weekly_forecast(df, invoices, weeks, today, client_delay_days, revenue_change_pct, opening_balance=opening_balance, exclude_payroll_from_history=employees is not None and len(employees) > 0, inflow_factor=inflow_factor, outflow_factor=outflow_factor, supplier_payments=supplier_payments, transfers=transfers, transfer_decisions=transfer_decisions, recurring_flows=recurring_flows)
    if employees is None or not len(employees):
        base["paie_programmee"] = 0.0
        return base
    monthly_cost = payroll_summary(employees, charges_rate)["cout_employeur_mensuel"]
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    payroll = []
    for _, row in base.iterrows():
        start, end = row["debut"], row["debut"] + pd.Timedelta(weeks=1)
        paydays = [d for d in pd.date_range(start, end - pd.Timedelta(days=1), freq="D") if d.day == 28]
        payroll.append(-monthly_cost if paydays else 0.0)
    base["paie_programmee"] = payroll
    base["flux_net"] = (base["flux_net"] + base["paie_programmee"]).round(2)
    start_balance = float(base.attrs.get("solde_actuel", opening_balance))
    base["solde_projete"] = (start_balance + base["flux_net"].cumsum()).round(2)
    return base


# --- Mode dirigeant, recouvrement, chantiers, import intelligent ---


def executive_summary(df: pd.DataFrame, invoices: pd.DataFrame | None = None,
                      employees: pd.DataFrame | None = None, today=None,
                      opening_balance: float = 0.0,
                      supplier_payments: pd.DataFrame | None = None,
                      transfers: pd.DataFrame | None = None,
                      transfer_decisions: dict | None = None) -> dict:
    """Synthèse dirigeant basée sur les mouvements complets et un solde d'ouverture explicite."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    health = health_indicators(df, invoices, today=today, opening_balance=opening_balance)
    alerts = []
    biggest_overdue = None
    if invoices is not None and len(invoices):
        summary = overdue_summary(invoices, today=today)
        if summary["overdue_count"]:
            alerts.append(f"{summary['overdue_count']} facture(s) impayée(s) pour {summary['overdue_amount']:,.0f} €".replace(",", " "))
            if len(summary["by_client"]):
                top = summary["by_client"].iloc[0]
                biggest_overdue = {"client": top["client"], "montant": float(top["total"])}
    next_payroll = None
    if employees is not None and len(employees):
        cost = payroll_summary(employees)["cout_employeur_mensuel"]
        payday = today.replace(day=28)
        if payday <= today:
            payday = (today + pd.offsets.MonthBegin(1)).replace(day=28)
        next_payroll = {"date": payday, "montant": cost}
        if health["solde"] < cost:
            alerts.append("Le solde ne couvre pas la prochaine paie")
    if health["runway_mois"] is not None and health["runway_mois"] < 2:
        alerts.append(f"Autonomie faible : {health['runway_mois']} mois de décaissements")
    weekly = weekly_forecast_with_payroll(df, invoices, employees, today=today, opening_balance=opening_balance, supplier_payments=supplier_payments, transfers=transfers, transfer_decisions=transfer_decisions)
    negative = weekly[weekly["solde_projete"] < 0]
    if len(negative):
        alerts.append(f"Solde projeté négatif en semaine {int(negative['semaine'].iloc[0])}")
    return {"solde": health["solde"], "runway_mois": health["runway_mois"],
            "flux_net_mensuel_moyen": health["flux_net_mensuel_moyen"],
            "retard_moyen_jours": health["retard_moyen_jours"],
            "prochaine_paie": next_payroll, "plus_gros_impaye": biggest_overdue,
            "alertes": alerts, "solde_13_semaines": float(weekly["solde_projete"].iloc[-1])}

def collection_plan(invoices: pd.DataFrame, today=None) -> pd.DataFrame:
    """Plan de recouvrement : prochaine action par client selon l'ancienneté."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    overdue = invoices[(today - invoices["due_date"]).dt.days > 0].copy()
    if overdue.empty:
        return pd.DataFrame(columns=["client", "montant_du", "factures", "retard_max_jours",
                                     "niveau", "prochaine_action"])
    overdue["days_late"] = (today - overdue["due_date"]).dt.days
    rows = []
    for client, group in overdue.groupby("client"):
        max_late = int(group["days_late"].max())
        level = reminder_level(max_late)
        action = {"Relance courtoise": "Envoyer la relance courtoise par e-mail",
                  "Relance ferme": "Appeler le client, puis envoyer la relance ferme",
                  "Mise en demeure": "Envoyer la mise en demeure en recommandé, préparer le dossier contentieux"}[level]
        rows.append({"client": client, "montant_du": round(float(group["amount"].sum()), 2),
                     "factures": len(group), "retard_max_jours": max_late,
                     "niveau": level, "prochaine_action": action})
    return pd.DataFrame(rows).sort_values("montant_du", ascending=False).reset_index(drop=True)


def parse_date_fr(value):
    """Date ISO (AAAA-MM-JJ) jamais inversée, sinon format français jour/mois."""
    text = str(value).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return pd.to_datetime(text, errors="coerce", format="ISO8601")
    return pd.to_datetime(text, errors="coerce", dayfirst=True, format="mixed")


CHANTIER_ALIASES = {
    "reference": ["reference", "ref", "code chantier", "numero"],
    "chantier": ["chantier", "affaire", "projet", "nom du chantier"],
    "adresse": ["adresse", "lieu"],
    "date_debut": ["date de demarrage", "date de démarrage", "date debut", "date début", "debut"],
    "date_fin_prevue": ["date de fin previsionnelle", "date de fin prévisionnelle", "date fin", "fin prevue"],
    "avenants": ["avenants", "avenant", "montant des avenants"],
    "responsable": ["responsable", "conducteur de travaux", "chef de chantier"],
    "statut": ["statut", "etat", "état"],
    "client": ["client", "maitre d'ouvrage", "maître d'ouvrage"],
    "marche": ["montant du marche", "montant du marché", "marche", "marché"],
    "facture": ["facture", "situe", "situé", "travaux factures"],
    "encaisse": ["encaisse", "encaissé"],
    "retenue": ["retenue de garantie", "retenue"],
    "avancement": ["avancement", "avancement %", "% avancement"],
}



def preprocess_chantiers(df: pd.DataFrame) -> pd.DataFrame:
    """Import chantiers validé : aucun montant invalide transformé en zéro.

    Montants via ``parse_amount``, avancement via ``parse_percent``.
    Lignes rejetées (chantier absent, marché absent/illisible, montant ou
    date illisible) exclues des calculs et tracées dans
    ``attrs['rejected_rows']`` avec ligne, raison et valeurs sources.
    Montants négatifs, avancement hors 0-100 et dates incohérentes :
    ligne conservée, anomalie tracée dans ``attrs['anomalies']`` et
    signalée par ``chantier_analysis``. Résumé dans ``attrs['quality']``.
    """
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    mapping = {}
    for target, aliases in CHANTIER_ALIASES.items():
        col = _find_column(df, aliases)
        if col is not None and col not in mapping:
            mapping[col] = target
    for required in ("chantier", "marche"):
        if required not in mapping.values():
            raise KeyError(f"Colonne chantier introuvable : {required}")
    present = set(mapping.values())
    df = df.rename(columns=mapping)
    text_fields = ("chantier", "client", "reference", "adresse", "responsable", "statut")
    amount_fields = ("marche", "avenants", "facture", "encaisse", "retenue")
    rejected, anomalies, rows = [], [], []
    counts = {"montants_invalides": 0, "montants_negatifs": 0, "dates_invalides": 0,
              "montants_absents": 0}
    for idx, raw_row in df.iterrows():
        line = int(idx) + 2 if isinstance(idx, int) else str(idx)
        source = {str(k): (None if pd.isna(v) else v) for k, v in raw_row.items()
                  if k in CHANTIER_ALIASES}
        row, reasons = {}, []
        for field in text_fields:
            value = raw_row.get(field)
            row[field] = "" if value is None or pd.isna(value) else str(value).strip()
        if not row["chantier"]:
            reasons.append("chantier manquant")
        for field in amount_fields:
            if field not in present:
                row[field] = 0.0
                continue
            status, amount = classify_amount(raw_row.get(field))
            if status == "illisible":
                counts["montants_invalides"] += 1
                reasons.append(f"{field} illisible : {raw_row.get(field)!r}")
                row[field] = float("nan")
            elif status == "absent":
                if field == "marche":
                    reasons.append("marche manquant")
                row[field] = 0.0
                counts["montants_absents"] += 1
            else:
                row[field] = amount
                if status == "négatif":
                    counts["montants_negatifs"] += 1
                    anomalies.append({"ligne": line, "chantier": row["chantier"],
                                      "champ": field, "valeur_source": raw_row.get(field),
                                      "anomalie": "montant négatif, conservé tel quel"})
        if "avancement" in present:
            status, avancement = classify_amount(
                str(raw_row.get("avancement")).strip().rstrip("%").strip()
                if isinstance(raw_row.get("avancement"), str)
                else raw_row.get("avancement"))
            if status == "illisible":
                counts["montants_invalides"] += 1
                reasons.append(f"avancement illisible : {raw_row.get('avancement')!r}")
                row["avancement"] = float("nan")
            elif status == "absent":
                row["avancement"] = 0.0
                counts["montants_absents"] += 1
            else:
                row["avancement"] = avancement
                if not 0 <= avancement <= 100:
                    anomalies.append({"ligne": line, "chantier": row["chantier"],
                                      "champ": "avancement",
                                      "valeur_source": raw_row.get("avancement"),
                                      "anomalie": f"avancement hors 0-100 % : {avancement}"})
        else:
            row["avancement"] = 0.0
        for field in ("date_debut", "date_fin_prevue"):
            value = raw_row.get(field) if field in present else None
            if value is None or pd.isna(value) or str(value).strip() == "":
                row[field] = pd.NaT
                continue
            parsed = parse_date_fr(value)
            if pd.isna(parsed):
                counts["dates_invalides"] += 1
                reasons.append(f"{field} invalide : {value!r}")
            row[field] = parsed
        debut, fin = row["date_debut"], row["date_fin_prevue"]
        if pd.notna(debut) and pd.notna(fin) and fin < debut:
            anomalies.append({"ligne": line, "chantier": row["chantier"],
                              "champ": "date_fin_prevue",
                              "valeur_source": raw_row.get("date_fin_prevue"),
                              "anomalie": "fin prévisionnelle antérieure au démarrage"})
        if reasons:
            rejected.append({"ligne": line, "chantier": row["chantier"],
                             "raison": " ; ".join(reasons),
                             "valeurs_sources": source})
        else:
            rows.append(row)
    out = pd.DataFrame(rows, columns=list(CHANTIER_ALIASES))
    for col in amount_fields + ("avancement",):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    for col in ("date_debut", "date_fin_prevue"):
        out[col] = pd.to_datetime(out[col], errors="coerce")
    out.attrs["rejected_rows"] = rejected
    out.attrs["anomalies"] = anomalies
    out.attrs["quality"] = {
        "lignes_importees": int(len(df)), "lignes_valides": int(len(out)),
        "lignes_rejetees": int(len(rejected)), **counts,
        "factures_sans_echeance": 0, "incoherences": int(len(anomalies)),
    }
    return out.reset_index(drop=True)

def chantier_analysis(df: pd.DataFrame) -> pd.DataFrame:
    """Trésorerie par chantier : reste à facturer, reste à encaisser, retenues."""
    out = df.copy()
    if "avenants" not in out.columns:
        out["avenants"] = 0.0
    out["marche_total"] = (out["marche"] + out["avenants"].fillna(0)).round(2)
    out["reste_a_facturer"] = (out["marche_total"] - out["facture"]).round(2)
    out["reste_a_encaisser"] = (out["facture"] - out["encaisse"]).round(2)
    out["tresorerie_bloquee"] = (out["reste_a_encaisser"] + out["retenue"]).round(2)
    out["pct_facture"] = (out["facture"].div(out["marche_total"].where(out["marche_total"] != 0)) * 100).round(1).fillna(0)

    def _incoherences(row):
        notes = []
        if row["marche"] < 0 or row.get("avenants", 0) < 0:
            notes.append("Marché ou avenants négatifs")
        if not 0 <= row["avancement"] <= 100:
            notes.append(f"Avancement hors 0-100 % : {row['avancement']}")
        debut, fin = row.get("date_debut"), row.get("date_fin_prevue")
        if pd.notna(debut) and pd.notna(fin) and pd.Timestamp(fin) < pd.Timestamp(debut):
            notes.append("Fin prévisionnelle antérieure au démarrage")
        if row["encaisse"] > row["facture"]:
            notes.append("Encaissé supérieur au facturé")
        if row["marche_total"] > 0 and row["facture"] > row["marche_total"]:
            notes.append("Facturé supérieur au marché total")
        if row["retenue"] < 0:
            notes.append("Retenue de garantie négative")
        elif row["facture"] > 0 and row["retenue"] > row["facture"]:
            notes.append("Retenue supérieure au facturé")
        return notes

    out["incoherences"] = out.apply(_incoherences, axis=1)
    return out.sort_values("tresorerie_bloquee", ascending=False).reset_index(drop=True)


def detect_columns(df: pd.DataFrame) -> dict:
    """Import intelligent : rapport de reconnaissance des colonnes d'un fichier."""
    report = {}
    for target, aliases in {**COLUMN_ALIASES, **INVOICE_ALIASES}.items():
        col = _find_column(df, aliases)
        if col is not None:
            report[target] = col
    return report


# --- Pilotage assistant de direction : chantiers, documents, sous-traitants ---

CHANTIER_DOCS = ["Marché signé", "Ordre de service", "Attestation d'assurance",
                 "Plan de prévention", "Caution", "PV de réception", "DGD"]
SOUS_TRAITANT_DOCS = ["Kbis", "Attestation URSSAF", "Attestation assurance décennale",
                      "Contrat de sous-traitance", "Agrément du maître d'ouvrage",
                      "Attestation de vigilance"]
SALARIE_DOCS = ["Contrat signé", "Pièce d'identité", "RIB", "Carte Vitale",
                "Visite médicale", "Attestation de formation sécurité"]


def document_completeness(rows: list[dict], required: list[str]) -> pd.DataFrame:
    """Mesure la complétude documentaire sans échouer sur une liste vide."""
    columns = ["entite", "documents_presents", "documents_requis", "completude_pct", "manquants"]
    out = []
    for row in rows:
        docs = row.get("documents", {})
        present = [doc for doc in required if docs.get(doc)]
        missing = [doc for doc in required if not docs.get(doc)]
        out.append({"entite": row["entite"], "documents_presents": len(present),
                    "documents_requis": len(required),
                    "completude_pct": round(len(present) / len(required) * 100) if required else 100,
                    "manquants": ", ".join(missing) if missing else "Dossier complet"})
    return pd.DataFrame(out, columns=columns).sort_values("completude_pct").reset_index(drop=True)

def caution_alerts(cautions: list[dict], today=None, within_days: int = 60) -> pd.DataFrame:
    """Alertes sur cautions et retenues, y compris si aucune donnée n’est fournie."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    rows = []
    for item in cautions:
        expiry = pd.Timestamp(item["echeance"])
        days = (expiry - today).days
        if days < 0:
            status = f"Expirée depuis {-days} jours"
        elif days <= within_days:
            status = f"Expire dans {days} jours"
        else:
            status = "En cours"
        rows.append({"chantier": item["chantier"], "type": item.get("type", "Caution"),
                     "montant": item["montant"], "echeance": expiry, "statut": status})
    columns = ["chantier", "type", "montant", "echeance", "statut"]
    return pd.DataFrame(rows, columns=columns).sort_values("echeance").reset_index(drop=True)

def purchase_summary(achats: list[dict]) -> pd.DataFrame:
    """Achats par chantier et par statut (commandé, livré, facturé, payé)."""
    if not achats:
        return pd.DataFrame(columns=["chantier", "commande", "livre", "facture", "paye", "reste_a_payer"])
    df = pd.DataFrame(achats)
    pivot = df.pivot_table(index="chantier", columns="statut", values="montant",
                           aggfunc="sum", fill_value=0).reset_index()
    for col in ("commande", "livre", "facture", "paye"):
        if col not in pivot.columns:
            pivot[col] = 0
    pivot["reste_a_payer"] = (pivot["facture"] - pivot["paye"]).round(2)
    return pivot[["chantier", "commande", "livre", "facture", "paye", "reste_a_payer"]]


# --- Échéances administratives et validations internes ---

def admin_deadlines(items: list[dict], today=None) -> pd.DataFrame:
    """Échéances administratives triées par urgence, liste vide acceptée."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    rows = []
    for item in items:
        due = pd.Timestamp(item["echeance"])
        days = (due - today).days
        if days < 0:
            status, urgency = f"En retard de {-days} jours", 0
        elif days <= 7:
            status, urgency = f"Dans {days} jours", 1
        elif days <= 30:
            status, urgency = f"Dans {days} jours", 2
        else:
            status, urgency = f"Dans {days} jours", 3
        rows.append({"echeance_libelle": item["libelle"], "categorie": item.get("categorie", ""),
                     "date_echeance": due, "montant_estime": item.get("montant"),
                     "statut_echeance": status, "_urgence": urgency})
    columns = ["echeance_libelle", "categorie", "date_echeance", "montant_estime", "statut_echeance"]
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows).sort_values(["_urgence", "date_echeance"]).drop(columns="_urgence").reset_index(drop=True)

def validation_queue(requests: list[dict]) -> pd.DataFrame:
    """Demandes internes en attente de validation, plus anciennes d'abord."""
    pending = [r for r in requests if normalize(r.get("statut", "en attente")) == "en attente"]
    rows = [{"demande": r["libelle"], "demandeur": r.get("demandeur", ""),
             "montant_demande": r.get("montant"), "date_demande": pd.Timestamp(r["date"]),
             "valideur": r.get("valideur", "Direction")} for r in pending]
    if not rows:
        return pd.DataFrame(columns=["demande", "demandeur", "montant_demande", "date_demande", "valideur"])
    return pd.DataFrame(rows).sort_values("date_demande").reset_index(drop=True)


def office_expenses(df: pd.DataFrame) -> pd.DataFrame:
    """Dépenses du bureau par poste, avec moyenne mensuelle et tendance."""
    office_categories = ["Loyer et charges locatives", "Énergie et télécoms",
                         "Fournitures et bureau", "Assurances", "Frais bancaires",
                         "Restauration", "Transport et carburant"]
    office = df[df["category"].isin(office_categories) & (df["amount"] < 0)].copy()
    if office.empty:
        return pd.DataFrame(columns=["poste_depense", "total", "moyenne_mensuelle", "dernier_mois", "tendance_pct"])
    office["month"] = office["date"].dt.to_period("M")
    rows = []
    for poste, group in office.groupby("category"):
        monthly = group.groupby("month")["amount"].sum()
        avg = float(monthly.mean())
        last = float(monthly.iloc[-1])
        rows.append({"poste_depense": poste, "total": round(float(group["amount"].sum()), 2),
                     "moyenne_mensuelle": round(avg, 2), "dernier_mois": round(last, 2),
                     "tendance_pct": round((abs(last) - abs(avg)) / abs(avg) * 100, 1) if avg else 0})
    return pd.DataFrame(rows).sort_values("total").reset_index(drop=True)


def data_freshness(df: pd.DataFrame, today=None, stale_after_days: int = 14) -> dict:
    """Fraîcheur des données bancaires : dernière opération et ancienneté."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    if df is None or not len(df):
        return {"derniere_operation": None, "jours": None, "obsolete": True}
    _max = pd.to_datetime(df["date"], errors="coerce").max()
    if pd.isna(_max):
        return {"derniere_operation": None, "jours": None, "obsolete": True}
    last = pd.Timestamp(_max).normalize()
    days = int((today - last).days)
    return {"derniere_operation": last, "jours": days, "obsolete": days > stale_after_days}


def _stable_id(text: str) -> str:
    """Identifiant stable et court d'une détection (décisions conservées)."""
    import hashlib
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:12]


_LEGAL_FORMS = {"sarl", "sas", "sasu", "sa", "eurl", "sci", "snc", "gie", "ei", "eirl"}


def _counterparty_key(text) -> str:
    """Clé contrepartie pour doublons : casse, accents, ponctuation et forme
    juridique ignorés ("FOURNISSEUR X SARL" = "Fournisseur X")."""
    words = re.sub(r"[^a-z0-9 ]", " ", normalize(text)).split()
    return " ".join(w for w in words if w not in _LEGAL_FORMS)


def find_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """Transactions potentiellement dupliquées (même date, montant, contrepartie).

    Détection uniquement : aucune suppression automatique, validation manuelle.
    """
    if df is None or not len(df):
        return pd.DataFrame(columns=[*df.columns, "empreinte", "occurrences"]) if df is not None else pd.DataFrame()
    out = df.copy()
    out["empreinte"] = (out["date"].astype(str) + "|" + out["amount"].round(2).astype(str)
                        + "|" + out["counterparty"].map(_counterparty_key)
                        + "|" + (out["account"].astype(str) if "account" in out.columns else ""))
    counts = out.groupby("empreinte")["amount"].transform("count")
    out["occurrences"] = counts
    exact = out[counts > 1].copy()
    exact["confiance"] = "Élevée"
    exact["type_detection"] = "Doublon exact"
    # Quasi-doublons : même montant et contrepartie, dates à 2 jours près,
    # mais empreinte différente (date ou compte différent).
    quasi_rows = []
    seen = set(exact.index)
    ordered = out.sort_values("date")
    for idx, row in ordered.iterrows():
        if idx in seen:
            continue
        near = ordered[(ordered.index != idx)
                       & (ordered["amount"].round(2) == round(row["amount"], 2))
                       & (ordered["counterparty"].map(_counterparty_key) == _counterparty_key(row["counterparty"]))
                       & ((ordered["date"] - row["date"]).abs().dt.days.between(1, 2))]
        if len(near):
            quasi_rows.append(idx)
    quasi = out.loc[quasi_rows].copy() if quasi_rows else out.iloc[0:0].copy()
    if len(quasi):
        quasi["confiance"] = "Moyenne"
        quasi["type_detection"] = "Quasi-doublon (dates proches)"
    result = pd.concat([exact, quasi]).sort_values(["empreinte", "date"]).reset_index(drop=True)
    ids = []
    for _, row in result.iterrows():
        if row["type_detection"] == "Doublon exact":
            ids.append("dup-" + _stable_id(row["empreinte"]))
        else:
            # Un quasi-doublon est une paire/grappe : même identifiant pour
            # toutes ses lignes, sinon la décision se prend ligne par ligne.
            cluster = result[(result["type_detection"] != "Doublon exact")
                             & (result["amount"].round(2) == round(row["amount"], 2))
                             & (result["counterparty"].map(_counterparty_key)
                                == _counterparty_key(row["counterparty"]))]
            key = (f"quasi|{round(row['amount'], 2)}|{_counterparty_key(row['counterparty'])}"
                   f"|{cluster['date'].min()}")
            ids.append("dup-" + _stable_id(key))
    result["detection_id"] = ids
    return result


def find_internal_transfers(df: pd.DataFrame, window_days: int = 3) -> pd.DataFrame:
    """Paires débit/crédit de même montant entre comptes différents.

    Signalées comme transferts internes probables à valider ; elles ne sont
    ni supprimées ni exclues automatiquement des totaux consolidés.
    """
    cols = ["detection_id", "date_debit", "compte_debit", "date_credit", "compte_credit", "montant", "contrepartie", "confiance", "debit_index", "credit_index"]
    if df is None or not len(df) or "account" not in df.columns:
        return pd.DataFrame(columns=cols)
    debits = df[df["amount"] < 0].sort_values(["date"])
    credits = df[df["amount"] > 0]
    used, rows = set(), []
    for _, debit in debits.iterrows():
        candidates = []
        for idx, credit in credits.iterrows():
            if idx in used or credit["account"] == debit["account"]:
                continue
            if abs(abs(debit["amount"]) - credit["amount"]) > 0.01:
                continue
            delta = abs((credit["date"] - debit["date"]).days)
            if delta > window_days:
                continue
            candidates.append((delta, str(idx), idx, credit))
        if not candidates:
            continue
        candidates.sort(key=lambda c: (c[0], c[1]))
        delta, _, idx, credit = candidates[0]
        used.add(idx)
        internal_words = ("virement", "transfert", "compte", "interne", "treasury")
        looks_internal = any(w in normalize(debit["counterparty"]) or w in normalize(credit["counterparty"])
                             for w in internal_words)
        same_party = _counterparty_key(debit["counterparty"]) == _counterparty_key(credit["counterparty"])
        if delta == 0 and (looks_internal or same_party):
            confiance = "Élevée"
        elif looks_internal or same_party:
            confiance = "Moyenne"
        else:
            # Deux contreparties externes différentes : faux positif probable
            # (paiement fournisseur + encaissement client de même montant).
            confiance = "Faible"
        rows.append({"detection_id": "trf-" + _stable_id(
                         f"{debit['date']}|{debit['account']}|{credit['account']}|{abs(debit['amount']):.2f}"),
                     "date_debit": debit["date"], "compte_debit": debit["account"],
                     "date_credit": credit["date"], "compte_credit": credit["account"],
                     "montant": abs(debit["amount"]), "contrepartie": debit["counterparty"],
                     "confiance": confiance,
                     "debit_index": debit.name, "credit_index": idx})
    # Deux transferts identiques le même jour partagent la même empreinte :
    # suffixer les occurrences suivantes pour que confirmer l'un n'exclue
    # jamais l'autre (et que les clés d'interface restent uniques).
    seen_ids: dict[str, int] = {}
    for row in rows:
        seen_ids[row["detection_id"]] = seen_ids.get(row["detection_id"], 0) + 1
        if seen_ids[row["detection_id"]] > 1:
            row["detection_id"] = f"{row['detection_id']}-{seen_ids[row['detection_id']]}"
    return pd.DataFrame(rows, columns=cols)


def consolidated_transactions(df: pd.DataFrame, transfers: pd.DataFrame,
                              decisions: dict | None = None) -> pd.DataFrame:
    """Transactions consolidées après validation manuelle des transferts.

    Seuls les transferts explicitement confirmés par l'utilisateur sont
    exclus (les deux jambes). Sans décision, ou si rejeté, rien n'est
    exclu : la détection ne modifie jamais les indicateurs d'elle-même.
    Réversible : changer la décision réintègre les lignes.
    """
    decisions = decisions or {}
    if df is None or transfers is None or not len(transfers):
        return df
    excluded = set()
    for _, tr in transfers.iterrows():
        if decisions.get(tr.get("detection_id")) == "confirme":
            excluded.update([tr.get("debit_index"), tr.get("credit_index")])
    excluded.discard(None)
    return df.drop(index=[i for i in excluded if i in df.index])


# --- Lot D : scénarios et décomposition des flux de prévision ---

SCENARIOS_PREVISION = {
    "prudent": {"inflow_factor": 0.8, "outflow_factor": 1.1,
                "hypotheses": "Encaissements retenus à 80 % (factures attendues jamais garanties), décaissements récurrents majorés de 10 %, échéances fournisseurs connues comptées une fois, paie programmée inchangée, transferts internes validés exclus."},
    "realiste": {"inflow_factor": 1.0, "outflow_factor": 1.0,
                 "hypotheses": "Moyennes historiques des 12 dernières semaines, factures clients à échoir (retards inclus en semaine 1) et échéances fournisseurs comptées une seule fois, paie programmée le 28, transferts internes validés exclus."},
    "optimiste": {"inflow_factor": 1.1, "outflow_factor": 0.95,
                  "hypotheses": "Encaissements majorés de 10 % (estimation optimiste, pas une garantie), décaissements récurrents réduits de 5 %, échéances fournisseurs connues comptées une fois, paie programmée inchangée, transferts internes validés exclus."},
}


def forecast_scenarios(df: pd.DataFrame, invoices: pd.DataFrame | None = None,
                       employees: pd.DataFrame | None = None, weeks: int = 13,
                       today=None, opening_balance: float = 0.0,
                       supplier_payments: pd.DataFrame | None = None,
                       transfers: pd.DataFrame | None = None,
                       transfer_decisions: dict | None = None,
                       recurring_flows=None) -> dict:
    """Trois scénarios ordonnés prudent <= réaliste <= optimiste, hypothèses incluses.

    Estimations uniquement : aucun solde projeté n'est un solde bancaire garanti.
    """
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    fresh = data_freshness(df, today=today)
    out = {}
    for name, params in SCENARIOS_PREVISION.items():
        frame = weekly_forecast_with_payroll(
            df, invoices, employees, weeks=weeks, today=today,
            opening_balance=opening_balance,
            inflow_factor=params["inflow_factor"],
            outflow_factor=params["outflow_factor"],
            supplier_payments=supplier_payments, transfers=transfers,
            transfer_decisions=transfer_decisions, recurring_flows=recurring_flows)
        out[name] = {"prevision": frame, "hypotheses": params["hypotheses"],
                     "solde_final_estime": float(frame["solde_projete"].iloc[-1]) if len(frame) else None}
    out["fraicheur"] = fresh
    out["qualite"] = forecast_quality_report(df, invoices, supplier_payments,
                                             recurring_flows, today=today, weeks=weeks)
    warnings = []
    if fresh["obsolete"] and fresh["jours"] is not None:
        warnings.append(f"Données bancaires anciennes : dernière opération il y a {fresh['jours']} jours, "
                        "prévisions à interpréter avec prudence.")
    if out["qualite"]["alerte"]:
        warnings.append(out["qualite"]["alerte"])
    out["avertissement"] = " ".join(warnings) or None
    out["mention"] = "Projections estimées à partir des données importées, pas des soldes bancaires garantis."
    return out


def forecast_breakdown(df: pd.DataFrame, invoices: pd.DataFrame | None = None,
                       employees: pd.DataFrame | None = None, today=None,
                       opening_balance: float = 0.0, supplier_due: dict | None = None,
                       transfers: pd.DataFrame | None = None,
                       transfer_decisions: dict | None = None) -> dict:
    """Décomposition explicite des flux utilisés par la prévision.

    Distingue solde actuel, historique, récurrents, factures à échoir,
    factures déjà encaissées (exclues), paie, fournisseurs et exceptionnel.
    Les échéances fournisseurs ne sont pas renseignées dans les données
    actuelles : valeur None explicite plutôt qu'un zéro trompeur.
    """
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    recent = df[(df["date"] > today - pd.Timedelta(weeks=12)) & (df["date"] <= today)] if len(df) else df
    hist_in = float(recent.loc[recent["amount"] > 0, "amount"].sum()) if len(recent) else 0.0
    payroll_cat = normalize("Salaires et charges sociales")
    recurring_out = recent[(recent["amount"] < 0)
                           & (recent["category"].map(normalize) != payroll_cat)] if len(recent) and "category" in recent.columns else recent[recent["amount"] < 0] if len(recent) else recent
    pending = _expected_invoices(invoices)
    already_collected = 0.0
    if invoices is not None and len(invoices):
        if "montant_regle" in invoices.columns:
            already_collected = float(invoices["montant_regle"].fillna(0).sum())
        elif "montant_declare_regle" in invoices.columns:
            already_collected = float(invoices["montant_declare_regle"].fillna(0).sum())
    exceptional = 0.0
    if len(recent) and "category" in recent.columns:
        flagged = anomalies(recent)
        exceptional = float(flagged.loc[flagged["amount"] < 0, "amount"].sum()) if len(flagged) else 0.0
    return {
        "solde_actuel_estime": round(_finite_number(opening_balance, "solde d'ouverture")
            + float(df.loc[pd.to_datetime(df["date"], errors="coerce") <= today, "amount"].sum())
            if len(df) else _finite_number(opening_balance, "solde d'ouverture"), 2),
        "solde_ouverture": round(float(opening_balance), 2),
        "encaissements_historiques_12_semaines": round(hist_in, 2),
        "encaissements_recurrents_hebdomadaires": round(hist_in / 12, 2),
        "factures_clients_a_echoir": round(float(pending["amount"].sum()), 2) if pending is not None else 0.0,
        "factures_deja_encaissees_exclues": round(already_collected, 2),
        "decaissements_recurrents_12_semaines_hors_paie": round(float(recurring_out["amount"].sum()), 2) if len(recurring_out) else 0.0,
        "salaires_charges_mensuels_estimes": payroll_summary(employees)["cout_employeur_mensuel"] if employees is not None and len(employees) else None,
        "echeances_fournisseurs": supplier_due,
        "echeances_fournisseurs_note": (
            f"Factures fournisseurs non réglées : {supplier_due['total']:,.0f} € "
            f"(dont {supplier_due['en_retard']:,.0f} € en retard, "
            f"{supplier_due['sous_30_jours']:,.0f} € sous 30 jours), d'après le module Achats."
            if supplier_due else
            "Non renseignées : importez le module Achats pour les inclure dans la prévision."),
        "depenses_exceptionnelles_12_semaines": round(exceptional, 2),
        "transferts_internes_valides_exclus": _validated_transfers_summary(transfers, transfer_decisions),
        "fraicheur": data_freshness(df, today=today),
        "qualite": forecast_quality_report(df, invoices, None, None, today=today),
        "mention": "Estimations, pas des soldes bancaires garantis.",
    }


def _validated_transfers_summary(transfers, decisions) -> dict:
    """Flux 9 : transferts internes validés, exclus des flux consolidés."""
    decisions = decisions or {}
    if transfers is None or not len(transfers):
        return {"nombre": 0, "montant": 0.0,
                "note": "Aucun transfert interne validé : rien n'est exclu des flux."}
    confirmed = transfers[transfers["detection_id"].map(
        lambda i: decisions.get(i) == "confirme")] if "detection_id" in transfers.columns else transfers.iloc[0:0]
    return {"nombre": int(len(confirmed)),
            "montant": round(float(confirmed["montant"].sum()), 2) if len(confirmed) else 0.0,
            "note": ("Transferts internes validés manuellement, exclus des encaissements "
                     "et décaissements consolidés (réversible)." if len(confirmed) else
                     "Aucun transfert interne validé : rien n'est exclu des flux.")}
