"""Lot G 1.0 : cohérence BTP, fiche chantier, dates ISO, trop-perçus."""
import pandas as pd

from btp import (achats_analysis, chantier_fiche, coherence_report,
                 normalize_btp, sous_traitants_analysis)
from core import chantier_analysis, preprocess_chantiers


def test_dates_iso_non_inversees():
    a = normalize_btp(pd.DataFrame([{"fournisseur": "F", "date_commande": "2026-06-01",
                                     "date_echeance": "01/07/2026"}]), "achats")
    assert str(a.iloc[0]["date_commande"].date()) == "2026-06-01"
    assert str(a.iloc[0]["date_echeance"].date()) == "2026-07-01"


def test_achats_trop_percu_et_incoherences_signales():
    a = normalize_btp(pd.DataFrame([{
        "fournisseur": "F", "chantier": "A", "montant_commande": 1000,
        "montant_livre": 1500, "montant_facture": 1200, "montant_paye": 2000,
        "date_commande": "2026-06-01", "date_echeance": "2026-01-01"}]), "achats")
    row = achats_analysis(a).iloc[0]
    assert row["reste_a_payer"] == 0
    for mot in ("Trop-perçu", "Livré supérieur", "Facturé supérieur",
                "Livraison non facturée", "Échéance antérieure"):
        assert mot in row["alerte"]


def test_caution_et_document_dates_incoherentes_rejetes():
    c = normalize_btp(pd.DataFrame([{"chantier": "A", "montant": 5000,
                                     "date_emission": "2026-06-01",
                                     "echeance": "2026-01-01"}]), "cautions")
    assert len(c) == 0 and "antérieure" in c.attrs["rejected_rows"][0]["raison"]
    d = normalize_btp(pd.DataFrame([{"entite": "S", "type_entite": "sous-traitant",
                                     "document": "URSSAF", "present": "oui",
                                     "date_emission": "2026-06-01",
                                     "date_expiration": "2026-01-01"}]), "documents")
    assert len(d) == 0 and d.attrs["rejected_rows"]


def test_sous_traitant_trop_percu_signale():
    s = normalize_btp(pd.DataFrame([{"raison_sociale": "ST", "montant_engage": 1000,
                                     "montant_facture": 2000, "montant_paye": 3000}]), "sous_traitants")
    row = sous_traitants_analysis(s).iloc[0]
    assert "Trop-perçu" in row["alerte"] and "supérieur à l'engagé" in row["alerte"]


def test_chantier_incoherences_signalees_pas_corrigees():
    ch = preprocess_chantiers(pd.DataFrame([{
        "chantier": "A", "marche": 5000, "facture": 8000, "encaisse": 9000,
        "retenue": -100, "avancement": 150,
        "date debut": "2026-06-01", "date fin": "2026-01-01"}]))
    row = chantier_analysis(ch).iloc[0]
    notes = " ; ".join(row["incoherences"])
    for mot in ("Avancement hors", "Fin prévisionnelle", "Encaissé supérieur",
                "Facturé supérieur", "Retenue de garantie négative"):
        assert mot in notes
    assert row["avancement"] == 150  # signalé, jamais corrigé en silence


def test_coherence_references_inconnues():
    ch = preprocess_chantiers(pd.DataFrame([{"chantier": "A", "marche": 1000}]))
    a = normalize_btp(pd.DataFrame([{"fournisseur": "F", "chantier": "Inconnu"}]), "achats")
    issues = coherence_report(ch, a)
    assert len(issues) == 1 and "Inconnu" in issues[0]
    a2 = normalize_btp(pd.DataFrame([{"fournisseur": "F", "chantier": "a"}]), "achats")
    assert coherence_report(ch, a2) == []


def test_fiche_chantier_reference():
    ch = chantier_analysis(preprocess_chantiers(pd.DataFrame([{
        "chantier": "A", "client": "Client X", "adresse": "1 rue Y",
        "responsable": "Mme Z", "marche": 100000, "avenants": 10000,
        "facture": 60000, "encaisse": 50000, "retenue": 3000,
        "avancement": 55}])))
    costs = pd.DataFrame([{"chantier": "A", "budget": 80000, "engage": 70000,
                           "reste_a_payer": 5000, "marge_previsionnelle": 30000}])
    achats = normalize_btp(pd.DataFrame([{"fournisseur": "F", "chantier": "A",
                                          "montant_facture": 4000, "montant_paye": 1000}]), "achats")
    fiche = chantier_fiche("A", ch, costs, achats)
    assert fiche["marche_total"] == 110000
    assert fiche["reste_a_facturer"] == 50000
    assert fiche["reste_a_encaisser"] == 10000
    assert fiche["achats_reste_a_payer"] == 3000
    assert fiche["client"] == "Client X" and fiche["avancement"] == 55
