"""Formatage d'affichage pur, testable sans Streamlit (lot H)."""
import pandas as pd


# Clé de widget unique par facture, candidat/paiement et occurrence :
# deux candidats d'une même facture (même transaction, identifiant absent
# ou lignes strictement identiques) ne doivent jamais partager une clé,
# sinon Streamlit interrompt le rendu (DuplicateElementKey).
def widget_key(prefix, scope_index, invoice_id, item, item_index) -> str:
    """Clé Streamlit unique : préfixe + facture + transaction + occurrence."""
    item = item or {}
    parts = [str(prefix), str(scope_index), str(invoice_id or ""),
             str(item.get("transaction_id", "") or ""),
             str(item.get("date", "") or ""), str(item.get("montant", "") or ""),
             str(item.get("contrepartie", "") or ""),
             str(item.get("compte", "") or ""),
             str(item.get("reference_source", "") or ""), str(item_index)]
    return "|".join(parts)


def fmt_eur(value) -> str:
    """Montant au format français : espace insécable, virgule, € après."""
    return f"{value:,.0f} €".replace(",", "\u202f")


LABELS = {
    "month": "Mois", "encaissements": "Encaissements (€)", "decaissements": "Décaissements (€)",
    "net": "Flux net (€)", "solde_cumule": "Solde cumulé (€)", "category": "Catégorie",
    "total": "Total (€)", "operations": "Opérations", "counterparty": "Contrepartie",
    "amount": "Montant (€)", "date": "Date", "account": "Compte",
    "horizon_jours": "Horizon (jours)", "flux_net_mensuel_moyen": "Flux net mensuel moyen (€)",
    "encaissements_attendus": "Encaissements attendus (€)", "solde_projete": "Solde projeté (€)",
    "semaine": "Semaine", "debut": "Début de semaine", "encaissements_moyens": "Encaissements moyens (€)",
    "decaissements_moyens": "Décaissements moyens (€)", "factures_a_echoir": "Factures à échoir (€)",
    "flux_net": "Flux net (€)", "paie_programmee": "Paie programmée (€)",
    "months": "Mois de présence", "monthly_avg": "Moyenne mensuelle (€)",
    "last_amount": "Dernier mois (€)", "variation_pct": "Écart vs moyenne (%)",
    "client": "Client", "invoice": "Facture", "due_date": "Échéance", "status": "Statut",
    "days_late": "Jours de retard", "factures": "Factures", "rapprochee": "Rapprochée",
    "montant_initial": "Montant initial (€)", "montant_declare_regle": "Déjà déclaré réglé (€)",
    "montant_encaisse": "Encaissé banque (€)", "montant_regle": "Total réglé (€)",
    "solde_restant": "Solde restant (€)", "statut_libelle": "Rapprochement",
    "date_encaissement": "Date d'encaissement", "salarie": "Salarié", "niveau": "Niveau",
    "anomalie": "Anomalie", "alerte": "Alerte", "echeance": "Échéance",
    "nom": "Nom", "prenom": "Prénom", "poste": "Poste", "contrat": "Contrat",
    "date_entree": "Date d'entrée", "date_fin": "Date de fin",
    "salaire_brut": "Salaire brut (€)", "salaire_net": "Salaire net (€)",
    "date_audit": "Date", "heure_exacte": "Heure exacte", "utilisateur": "Utilisateur",
    "role": "Rôle", "action": "Action", "detail": "Détail",
    "poste_depense": "Poste de dépense", "moyenne_mensuelle": "Moyenne mensuelle (€)",
    "dernier_mois": "Dernier mois (€)", "tendance_pct": "Tendance vs moyenne (%)",
    "echeance_libelle": "Échéance", "categorie": "Catégorie", "date_echeance": "Date",
    "montant_estime": "Montant estimé (€)", "statut_echeance": "Statut",
    "demande": "Demande", "demandeur": "Demandeur", "montant_demande": "Montant (€)",
    "date_demande": "Date de demande", "valideur": "À valider par",
    "entite": "Entité", "documents_presents": "Documents présents",
    "documents_requis": "Documents requis", "completude_pct": "Complétude (%)",
    "manquants": "Documents manquants", "type": "Type", "statut_caution": "Statut",
    "commande": "Commandé (€)", "livre": "Livré (€)", "facture_achat": "Facturé (€)",
    "paye": "Payé (€)", "reste_a_payer": "Reste à payer (€)",
    "montant_du": "Montant dû (€)", "retard_max_jours": "Retard max (jours)",
    "niveau_relance": "Niveau", "prochaine_action": "Prochaine action",
    "chantier": "Chantier", "marche": "Marché (€)", "facture_ch": "Facturé (€)",
    "encaisse": "Encaissé (€)", "retenue": "Retenue de garantie (€)",
    "avancement": "Avancement (%)", "reste_a_facturer": "Reste à facturer (€)",
    "reste_a_encaisser": "Reste à encaisser (€)", "tresorerie_bloquee": "Trésorerie bloquée (€)",
    "pct_facture": "Facturé (%)",
    "nir": "NIR (masqué)", "iban": "IBAN (masqué)", "mediane_categorie": "Médiane catégorie (€)",
    # Colonnes brutes encore visibles : libellés français systématiques.
    "date_fin_essai": "Fin de période d'essai", "date_fin": "Date de fin",
    "raison_sociale": "Raison sociale", "contact": "Contact", "email": "E-mail",
    "telephone": "Téléphone", "ville": "Ville", "categorie": "Catégorie",
    "delai_paiement_jours": "Délai de paiement (jours)", "email_valide": "E-mail valide",
    "doublon_potentiel": "Doublon potentiel", "reference": "Référence",
    "adresse": "Adresse", "responsable": "Responsable", "avenants": "Avenants (€)",
    "marche_total": "Marché total (€)", "pct_facture": "Facturé (%)",
    "incoherences": "Incohérences", "fournisseur": "Fournisseur",
    "montant_commande": "Commandé (€)", "montant_livre": "Livré (€)",
    "montant_facture": "Facturé (€)", "montant_paye": "Payé (€)",
    "date_commande": "Date de commande", "date_livraison": "Date de livraison",
    "date_echeance": "Échéance", "utilisateur": "Utilisateur",
    "libelle_niveau": "Niveau d'accès", "composant": "Composant", "état": "État",
    "détail": "Détail", "ligne_source": "Ligne source", "motif": "Motif",
    "montant_brut": "Montant brut", "date_brute": "Date brute",
}


def format_frame(frame):
    """Tableau propre : en-têtes français, euros arrondis, dates lisibles."""
    out = frame.copy().reset_index(drop=True)
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].dt.strftime("%d/%m/%Y")
        elif pd.api.types.is_float_dtype(out[col]) or (
                pd.api.types.is_integer_dtype(out[col])
                and any(k in str(col) for k in ("montant", "salaire", "total", "solde", "marche"))):
            out[col] = out[col].map(
                lambda v: f"{v:,.2f}".replace(",", " ").replace(".", ",") if pd.notna(v) else "")
    out = out.rename(columns=LABELS)
    # Libellés français uniques : suffixe si deux colonnes partagent un nom.
    seen, columns = {}, []
    for col in out.columns:
        seen[col] = seen.get(col, 0) + 1
        columns.append(col if seen[col] == 1 else f"{col} ({seen[col]})")
    out.columns = columns
    return out
