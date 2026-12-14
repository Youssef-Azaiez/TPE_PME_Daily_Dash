"""Tableau de bord dirigeant, centre de notifications, filtres transversaux.

Fonctions pures, sans Streamlit ni base de données : elles agrègent les
données réelles déjà importées par les modules. Quand une donnée manque,
la valeur vaut None (« non renseigné » dans l'interface) : aucun chiffre
n'est inventé et aucune donnée de démonstration n'est présentée comme réelle.
"""
import pandas as pd

from btp import achats_analysis, documents_analysis, supplier_due, supplier_schedule
from core import (chantier_analysis, executive_summary, kpis, overdue_summary,
                  payroll_summary, weekly_forecast_with_payroll)
from core_operations import chantier_cost_control

# Colonnes reconnues par filtre transversal, selon le jeu de données.
FILTER_COLUMNS = {
    "chantier": ("chantier",),
    "client": ("client", "counterparty"),
    "fournisseur": ("fournisseur", "counterparty"),
    "statut": ("statut", "status", "statut_rapprochement"),
    "categorie": ("category", "categorie"),
}
DATE_COLUMNS = ("date", "due_date", "date_echeance", "echeance", "date_commande")


def _has(frame):
    return frame is not None and len(frame) > 0


def apply_cross_filters(frame, filters=None):
    """Applique les filtres transversaux aux colonnes présentes du jeu.

    filters : dict pouvant contenir periode=(début, fin), chantier, client,
    fournisseur, statut, categorie (listes de valeurs retenues). Un filtre
    dont la colonne est absente du jeu est ignoré pour ce jeu : chaque vue
    n'est filtrée que sur ce qu'elle connaît, sans casser les autres.
    """
    if frame is None:
        return None
    filters = filters or {}
    out = frame.copy()
    period = filters.get("periode")
    if period:
        start, end = pd.Timestamp(period[0]), pd.Timestamp(period[1])
        for col in DATE_COLUMNS:
            if col in out.columns:
                dates = pd.to_datetime(out[col], errors="coerce")
                out = out[(dates >= start) & (dates <= end + pd.Timedelta(days=1) - pd.Timedelta(seconds=1))]
                break
    for key, columns in FILTER_COLUMNS.items():
        values = filters.get(key)
        if not values:
            continue
        for col in columns:
            if col in out.columns:
                out = out[out[col].astype(str).isin([str(v) for v in values])]
                break
    return out.reset_index(drop=True)


def chantiers_a_risque(chantiers=None, chantier_costs=None):
    """Chantiers à risque : dépassement budget, trésorerie bloquée, marge négative."""
    rows = {}
    if _has(chantiers):
        try:
            analysis = chantier_analysis(chantiers)
        except (KeyError, ValueError):
            analysis = None
        if analysis is not None:
            for _, row in analysis.iterrows():
                motifs = []
                if row.get("tresorerie_bloquee", 0) > 0 and row.get("reste_a_encaisser", 0) > 0:
                    motifs.append(f"reste à encaisser {row['reste_a_encaisser']:,.0f} €".replace(",", " "))
                if row.get("reste_a_facturer", 0) < 0:
                    motifs.append("facturé supérieur au marché total")
                if motifs:
                    rows[str(row["chantier"])] = {"chantier": str(row["chantier"]),
                                                  "motifs": motifs,
                                                  "tresorerie_bloquee": float(row.get("tresorerie_bloquee", 0))}
    if _has(chantier_costs):
        try:
            costs = chantier_cost_control(chantier_costs)
        except (KeyError, ValueError):
            costs = None
        if costs is not None:
            for _, row in costs.iterrows():
                motifs = []
                if row.get("alerte_budget"):
                    motifs.append(f"dépassement budget {max(row.get('ecart_budget', 0), row.get('ecart_budget_revise', 0)):,.0f} €".replace(",", " "))
                if row.get("marge_reelle_estimee", 0) < 0:
                    motifs.append("marge réelle estimée négative")
                if motifs:
                    entry = rows.setdefault(str(row["chantier"]),
                                            {"chantier": str(row["chantier"]), "motifs": [],
                                             "tresorerie_bloquee": 0.0})
                    entry["motifs"].extend(motifs)
    return sorted(rows.values(), key=lambda r: -r["tresorerie_bloquee"])


def executive_dashboard(transactions, invoices=None, employees=None, achats=None,
                        chantiers=None, chantier_costs=None, opening_balance=0.0,
                        today=None):
    """Agrégation dirigeant depuis les modules réels ; None si non renseigné."""
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    ex = executive_summary(transactions, invoices, employees, today=today,
                           opening_balance=opening_balance,
                           supplier_payments=supplier_schedule(achats))
    period = kpis(transactions)
    result = {
        "solde_tresorerie": ex["solde"],
        "encaissements": round(period["received"], 2),
        "decaissements": round(abs(period["spent"]), 2),
        "autonomie_mois": ex["runway_mois"],
        "prevision_13_semaines": ex["solde_13_semaines"],
        "retard_moyen_jours": ex["retard_moyen_jours"],
        "prochaine_paie": ex["prochaine_paie"],
        "plus_gros_impaye": ex["plus_gros_impaye"],
        "alertes": ex["alertes"],
        "factures_clients_impayees": None,
        "factures_fournisseurs_a_payer": None,
        "masse_salariale_estimee": None,
        "chantiers_a_risque": chantiers_a_risque(chantiers, chantier_costs),
    }
    if _has(invoices):
        summary = overdue_summary(invoices, today=today)
        result["factures_clients_impayees"] = {
            "nombre": int(summary["overdue_count"]),
            "montant": summary["overdue_amount"],
            "a_echoir_30_jours": summary["upcoming_30d_amount"],
        }
    if _has(achats):
        due = supplier_due(achats, today=today)
        if due is not None:
            result["factures_fournisseurs_a_payer"] = due
    if _has(employees):
        result["masse_salariale_estimee"] = payroll_summary(employees)
    return result


def _alert(priority, kind, message, tab):
    return {"priorite": priority, "type": kind, "message": message, "onglet": tab,
            "cle": f"{kind}|{message}"}


def notifications(transactions=None, invoices=None, employees=None, achats=None,
                  chantiers=None, chantier_costs=None, documents=None,
                  echeances=None, validations=None, opening_balance=0.0,
                  today=None, horizon_days=30):
    """Centre de notifications : alertes triées par priorité, dédupliquées.

    Priorités : 1 critique, 2 importante, 3 à surveiller. Chaque alerte
    indique l'onglet du module concerné.
    """
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    alerts = []
    if _has(invoices):
        summary = overdue_summary(invoices, today=today)
        for _, row in summary["overdue"].iterrows():
            late = int((today - pd.Timestamp(row["due_date"])).days)
            alerts.append(_alert(1 if late > 45 else 2, "Facture client en retard",
                                 f"{row['client']} : {float(row['amount']):,.0f} €, {late} jour(s) de retard".replace(",", " "),
                                 "⏰ Impayés"))
    if _has(achats):
        analysis = achats_analysis(achats, today=today)
        for _, row in analysis[analysis["reste_a_payer"] > 0].iterrows():
            due = row.get("date_echeance")
            overdue = pd.notna(due) and pd.Timestamp(due) < today
            alerts.append(_alert(1 if overdue else 3, "Facture fournisseur à payer",
                                 f"{row['fournisseur']} : {row['reste_a_payer']:,.0f} €"
                                 f"{' (échéance dépassée)' if overdue else ''}".replace(",", " "),
                                 "🏗️ Chantiers"))
    if _has(echeances) and "echeance" in echeances.columns:
        for _, row in echeances.iterrows():
            due = pd.to_datetime(row["echeance"], errors="coerce")
            if pd.isna(due):
                continue
            days = (due - today).days
            statut = str(row.get("statut", "")).lower()
            if days <= horizon_days and statut not in ("fait", "termine", "terminé", "valide", "validé"):
                alerts.append(_alert(1 if days < 0 else 2, "Échéance proche",
                                     f"{row.get('libelle', 'Échéance')} : "
                                     f"{'en retard de ' + str(-days) + ' jour(s)' if days < 0 else 'dans ' + str(days) + ' jour(s)'}",
                                     "📅 Échéances"))
    if _has(documents):
        for _, row in documents_analysis(documents, today=today).iterrows():
            if row["expires"] > 0:
                alerts.append(_alert(2, "Documents expirés",
                                     f"{row['entite']} ({row['type_entite']}) : {row['detail']}",
                                     "🏗️ Chantiers"))
            elif row["manquants"] > 0:
                alerts.append(_alert(3, "Documents manquants",
                                     f"{row['entite']} ({row['type_entite']}) : {row['detail']}",
                                     "🏗️ Chantiers"))
    for risque in chantiers_a_risque(chantiers, chantier_costs):
        for motif in risque["motifs"]:
            priority = 1 if "dépassement" in motif or "négative" in motif else 2
            alerts.append(_alert(priority, "Chantier à risque",
                                 f"{risque['chantier']} : {motif}", "🏗️ Chantiers"))
    if _has(validations) and "statut" in validations.columns:
        pending = validations[validations["statut"].astype(str).str.lower()
                              .isin(["en attente", "a valider", "à valider", ""])]
        for _, row in pending.iterrows():
            alerts.append(_alert(2, "Validation en attente",
                                 f"{row.get('libelle', 'Demande')} — demandeur : {row.get('demandeur', 'non renseigné')}",
                                 "📅 Échéances"))
    if _has(transactions):
        weekly = weekly_forecast_with_payroll(transactions, invoices, employees,
                                              today=today, opening_balance=opening_balance,
                                              supplier_payments=supplier_schedule(achats))
        negative = weekly[weekly["solde_projete"] < 0]
        if len(negative):
            first = negative.iloc[0]
            alerts.append(_alert(1, "Trésorerie prévisionnelle négative",
                                 f"Solde projeté négatif dès la semaine {int(first['semaine'])} "
                                 f"({first['solde_projete']:,.0f} €)".replace(",", " "),
                                 "🔮 Prévision et alertes"))
    seen, unique = set(), []
    for alert in sorted(alerts, key=lambda a: (a["priorite"], a["type"], a["message"])):
        if alert["cle"] not in seen:
            seen.add(alert["cle"])
            unique.append(alert)
    return unique
