"""Tableau de bord dirigeant, centre de notifications, filtres transversaux.

Fonctions pures, sans Streamlit ni base de données : elles agrègent les
données réelles déjà importées par les modules. Quand une donnée manque,
la valeur vaut None (« non renseigné » dans l'interface) : aucun chiffre
n'est inventé et aucune donnée de démonstration n'est présentée comme réelle.
"""
import unicodedata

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
# Colonne de période par jeu : transaction, commande achat, échéance facture,
# échéance administrative, expiration document, demande de validation.
DATE_COLUMNS = ("date", "date_commande", "due_date", "date_echeance",
                "echeance", "date_expiration", "date_demande")
FILTER_LABELS = {"periode": "période", "chantier": "chantier", "client": "client",
                 "fournisseur": "fournisseur", "statut": "statut",
                 "categorie": "catégorie"}


def _has(frame):
    return frame is not None and len(frame) > 0


def _norm(value):
    """Comparaison insensible à la casse et aux accents, comme la cohérence BTP."""
    text = unicodedata.normalize("NFKD", str(value))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold().strip()


def active_filters(filters=None):
    """Liste lisible des filtres réellement actifs (valeurs non vides)."""
    filters = filters or {}
    active = []
    for key, label in FILTER_LABELS.items():
        values = filters.get(key)
        if not values:
            continue
        if key == "periode":
            active.append(f"{label} {values[0]} → {values[1]}")
        else:
            active.append(f"{label} : {', '.join(str(v) for v in values)}")
    return active


def filter_notice(filters=None):
    """Mention explicite quand une vue est filtrée, sinon None.

    Garantie lot H : un filtre d'affichage ne fausse jamais une alerte ou
    une prévision globale en silence — la vue le dit, et les prévisions
    globales restent calculées sur les données complètes.
    """
    active = active_filters(filters)
    if not active:
        return None
    return ("🔎 Vue filtrée (" + " ; ".join(active) + ") : les cartes et "
            "alertes ci-dessous sont limitées à cette sélection. Le solde et "
            "la prévision 13 semaines restent calculés sur les données "
            "complètes, filtres ignorés.")


def _effective_invoices(invoices):
    """Factures au solde restant : un partiel n'est jamais compté en entier."""
    if invoices is None or not len(invoices):
        return invoices
    inv = invoices.copy()
    if "statut_rapprochement" in inv.columns:
        inv = inv[inv["statut_rapprochement"] != "soldee"]
    if "solde_restant" in inv.columns and "amount" in inv.columns:
        restant = pd.to_numeric(inv["solde_restant"], errors="coerce")
        inv["amount"] = restant.where(restant.notna(), inv["amount"])
        inv = inv[inv["amount"] > 0]
    return inv.reset_index(drop=True)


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
                out = out[out[col].map(_norm).isin([_norm(v) for v in values])]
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
                    _ecarts = [float(row.get(k) or 0) for k in
                               ("ecart_budget", "ecart_budget_revise")
                               if row.get(k) is not None and row.get(k) == row.get(k)]
                    motifs.append(f"dépassement budget {max(_ecarts or [0]):,.0f} €".replace(",", " "))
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
                        today=None, filters=None, transfers=None,
                        transfer_decisions=None):
    """Agrégation dirigeant depuis les modules réels ; None si non renseigné.

    Les filtres transversaux ne limitent que les cartes d'affichage
    (encaissements/décaissements de la sélection, impayés, fournisseurs,
    chantiers à risque). Le solde, l'autonomie et la prévision 13 semaines
    sont toujours calculés sur les données complètes : un filtre
    d'affichage ne modifie jamais les prévisions globales.
    """
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    if transactions is None:
        transactions = pd.DataFrame({
            "date": pd.Series(dtype="datetime64[ns]"),
            "amount": pd.Series(dtype="float64"),
            "counterparty": pd.Series(dtype="object"),
            "category": pd.Series(dtype="object")})
    invoices_eff = _effective_invoices(invoices)
    ex = executive_summary(transactions, invoices_eff, employees, today=today,
                           opening_balance=opening_balance,
                           supplier_payments=supplier_schedule(achats),
                           transfers=transfers,
                           transfer_decisions=transfer_decisions)
    period = kpis(apply_cross_filters(transactions, filters))
    invoices_f = apply_cross_filters(invoices_eff, filters)
    achats_f = apply_cross_filters(achats, filters)
    chantiers_f = apply_cross_filters(chantiers, filters)
    costs_f = apply_cross_filters(chantier_costs, filters)
    result = {
        "solde_ouverture": round(float(opening_balance or 0.0), 2),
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
        "situation_chantiers": None,
        "chantiers_a_risque": chantiers_a_risque(chantiers_f, costs_f),
        "filtres_actifs": active_filters(filters),
        "vue_filtree": bool(active_filters(filters)),
        "notice_filtres": filter_notice(filters),
    }
    if invoices is not None:
        # Jeu fourni mais vide ou tout soldé : zéro renseigné, pas « inconnu ».
        if _has(invoices_f):
            summary = overdue_summary(invoices_f, today=today)
            result["factures_clients_impayees"] = {
                "nombre": int(summary["overdue_count"]),
                "montant": summary["overdue_amount"],
                "a_echoir_30_jours": summary["upcoming_30d_amount"],
            }
        else:
            result["factures_clients_impayees"] = {
                "nombre": 0, "montant": 0.0, "a_echoir_30_jours": 0.0}
    if achats is not None:
        if _has(achats_f):
            due = supplier_due(achats_f, today=today)
            result["factures_fournisseurs_a_payer"] = due if due is not None else {
                "total": 0.0, "en_retard": 0.0, "sous_30_jours": 0.0, "lignes": 0}
        else:
            result["factures_fournisseurs_a_payer"] = {
                "total": 0.0, "en_retard": 0.0, "sous_30_jours": 0.0, "lignes": 0}
    if employees is not None and {"salaire_brut", "salaire_net"} <= set(employees.columns):
        result["masse_salariale_estimee"] = payroll_summary(employees)
    if chantiers is not None:
        if _has(chantiers_f):
            try:
                analysis = chantier_analysis(chantiers_f)
                result["situation_chantiers"] = {
                    "nombre": int(len(analysis)),
                    "marche_total": round(float(analysis["marche_total"].sum()), 2),
                    "reste_a_facturer": round(float(analysis["reste_a_facturer"].sum()), 2),
                    "reste_a_encaisser": round(float(analysis["reste_a_encaisser"].sum()), 2),
                    "tresorerie_bloquee": round(float(analysis["tresorerie_bloquee"].sum()), 2),
                    "a_risque": len(result["chantiers_a_risque"]),
                }
            except (KeyError, ValueError):
                result["situation_chantiers"] = None
        else:
            result["situation_chantiers"] = {
                "nombre": 0, "marche_total": 0.0, "reste_a_facturer": 0.0,
                "reste_a_encaisser": 0.0, "tresorerie_bloquee": 0.0, "a_risque": 0}
    return result


def _alert(priority, kind, message, tab):
    return {"priorite": priority, "type": kind, "message": message, "onglet": tab,
            "cle": f"{kind}|{message}"}


def notifications(transactions=None, invoices=None, employees=None, achats=None,
                  chantiers=None, chantier_costs=None, documents=None,
                  echeances=None, validations=None, opening_balance=0.0,
                  today=None, horizon_days=30, filters=None, transfers=None,
                  transfer_decisions=None):
    """Centre de notifications : alertes triées par priorité, dédupliquées.

    Priorités : 1 critique, 2 importante, 3 à surveiller. Chaque alerte
    indique l'onglet du module concerné.
    """
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    alerts = []
    # Alertes de sélection filtrées ; prévision globale jamais filtrée.
    invoices_global = _effective_invoices(invoices)
    achats_global = achats
    invoices = apply_cross_filters(invoices_global, filters)
    achats = apply_cross_filters(achats, filters)
    chantiers = apply_cross_filters(chantiers, filters)
    chantier_costs = apply_cross_filters(chantier_costs, filters)
    documents = apply_cross_filters(documents, filters)
    echeances = apply_cross_filters(echeances, filters)
    validations = apply_cross_filters(validations, filters)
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
            # Échéance lointaine : pas d'alerte, ce n'est pas un retard.
            if pd.notna(due) and pd.Timestamp(due) > today + pd.Timedelta(days=horizon_days):
                continue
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
        weekly = weekly_forecast_with_payroll(
            transactions, invoices_global, employees,
            today=today, opening_balance=opening_balance,
            supplier_payments=supplier_schedule(achats_global),
            transfers=transfers, transfer_decisions=transfer_decisions)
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
