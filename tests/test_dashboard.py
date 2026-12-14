"""Lot F : dirigeant, notifications, filtres transversaux (données synthétiques)."""
import pandas as pd

from dashboard import (apply_cross_filters, chantiers_a_risque,
                       executive_dashboard, notifications)

TODAY = pd.Timestamp("2026-12-14")


def transactions():
    return pd.DataFrame({
        "date": pd.to_datetime(["2026-11-01", "2026-11-15", "2026-12-01"]),
        "amount": [10000.0, -4000.0, -2000.0],
        "counterparty": ["Client A", "Fournisseur X", "Client A"],
        "category": ["Encaissements clients", "Achats", "Achats"],
    })


def invoices():
    return pd.DataFrame({
        "client": ["Client A", "Client B"],
        "amount": [3000.0, 1500.0],
        "due_date": pd.to_datetime(["2026-10-01", "2026-12-20"]),
        "status": ["à payer", "à payer"], "invoice": ["F1", "F2"],
    })


def achats():
    return pd.DataFrame({
        "reference": ["BC1"], "fournisseur": ["Fournisseur X"], "chantier": ["Chantier 1"],
        "montant_commande": [5000.0], "montant_livre": [5000.0],
        "montant_facture": [5000.0], "montant_paye": [1000.0],
        "date_commande": pd.to_datetime(["2026-11-01"]),
        "date_echeance": pd.to_datetime(["2026-12-01"]), "statut": ["en cours"],
    })


def chantiers():
    return pd.DataFrame({
        "chantier": ["Chantier 1"], "client": ["Client A"], "marche": [100000.0],
        "avenants": [0.0], "facture": [60000.0], "encaisse": [40000.0],
        "retenue": [3000.0], "avancement": [60.0],
    })


def costs():
    return pd.DataFrame({
        "chantier": ["Chantier 1"], "poste": ["Gros oeuvre"], "budget": [50000.0],
        "budget_revise": [50000.0], "engage": [70000.0], "facture": [65000.0],
        "paye": [60000.0], "marche": [100000.0],
    })


def test_dirigeant_agregation_et_non_renseigne():
    d = executive_dashboard(transactions(), invoices(), None, achats(),
                            chantiers(), costs(), opening_balance=1000.0, today=TODAY)
    assert d["solde_tresorerie"] == 5000.0
    assert d["encaissements"] == 10000.0 and d["decaissements"] == 6000.0
    assert d["factures_clients_impayees"]["montant"] == 3000.0
    assert d["factures_fournisseurs_a_payer"]["total"] == 4000.0
    assert d["factures_fournisseurs_a_payer"]["en_retard"] == 4000.0
    assert d["masse_salariale_estimee"] is None  # non renseigné, pas inventé
    assert d["prevision_13_semaines"] is not None
    assert d["chantiers_a_risque"] and d["chantiers_a_risque"][0]["chantier"] == "Chantier 1"


def test_chantiers_a_risque_motifs():
    risques = chantiers_a_risque(chantiers(), costs())
    motifs = " ".join(risques[0]["motifs"])
    assert "reste à encaisser" in motifs and "dépassement budget" in motifs
    assert chantiers_a_risque(None, None) == []


def test_notifications_tri_dedup_et_onglets():
    echeances = pd.DataFrame({"libelle": ["URSSAF", "URSSAF"],
                              "echeance": pd.to_datetime(["2026-12-10", "2026-12-10"]),
                              "statut": ["", ""]})
    documents = pd.DataFrame({"entite": ["Salarié 1"], "type_entite": ["salarié"],
                              "document": ["Visite médicale"], "present": [True],
                              "date_expiration": pd.to_datetime(["2026-11-01"])})
    validations = pd.DataFrame({"libelle": ["Achat grue"], "demandeur": ["Karim"],
                                "statut": ["en attente"]})
    alerts = notifications(transactions(), invoices(), None, achats(), chantiers(),
                           costs(), documents, echeances, validations,
                           opening_balance=-20000.0, today=TODAY)
    types = [a["type"] for a in alerts]
    assert "Facture client en retard" in types
    assert "Facture fournisseur à payer" in types
    assert "Documents expirés" in types
    assert "Validation en attente" in types
    assert "Trésorerie prévisionnelle négative" in types
    assert types.count("Échéance proche") == 1  # dédupliquée
    assert [a["priorite"] for a in alerts] == sorted(a["priorite"] for a in alerts)
    assert all(a["onglet"] for a in alerts)


def test_filtres_transversaux():
    tx = apply_cross_filters(transactions(), {"client": ["Client A"],
                                              "categorie": ["Encaissements clients"]})
    assert len(tx) == 1 and tx.iloc[0]["amount"] == 10000.0
    inv = apply_cross_filters(invoices(), {"client": ["Client B"],
                                           "periode": ("2026-12-01", "2026-12-31")})
    assert len(inv) == 1
    ach = apply_cross_filters(achats(), {"chantier": ["Autre"], "fournisseur": ["Fournisseur X"]})
    assert len(ach) == 0
    # Colonne absente : filtre ignoré pour ce jeu, pas d'erreur.
    assert len(apply_cross_filters(invoices(), {"chantier": ["Chantier 1"]})) == 2
    assert apply_cross_filters(None, {"client": ["X"]}) is None
