"""Alignement feuilles/colonnes à l'import, façon Graneet.

Principe en deux temps, jamais automatique seul :
1. proposition automatique (feuille -> zone, colonne -> champ attendu)
   par alias normalisés (accents, casse, espaces, ponctuation) et
   synonymes métier type Graneet (Date pièce, Libellé, Échéance...) ;
2. vérification et correction par l'utilisateur dans l'interface,
   puis validation explicite : aucun import sans cette validation.

Ce module est de la logique pure (aucun Streamlit) : il propose,
diagnostique les colonnes obligatoires manquantes, applique un mapping
validé en renommant vers les en-têtes canoniques attendus par les
fonctions ``preprocess_*`` existantes, et génère les modèles
téléchargeables par zone. Données de test 100 % synthétiques.
"""
import io
import re
import unicodedata

import pandas as pd


# --- Normalisation des en-têtes : accents, casse, espaces, ponctuation ---
def normalize_header(text) -> str:
    """« Date d'Échéance » / « date_echeance » / « DATE  ECHEANCE » -> même clé."""
    raw = unicodedata.normalize("NFKD", str(text or ""))
    raw = "".join(c for c in raw if not unicodedata.combining(c))
    raw = raw.lower().replace("’", "'")
    raw = re.sub(r"[^a-z0-9]+", " ", raw)
    # Articles élidés ignorés : « date d'échéance » == « date_echeance ».
    tokens = [t for t in raw.split() if t not in ("d", "l")]
    return " ".join(tokens)


# --- Schémas des zones : champ -> libellé, obligatoire, en-tête canonique,
# --- alias acceptés (dont synonymes Graneet), exemple du modèle ---
def _field(label, required, canonical, aliases, example):
    # Fabrique un champ du schéma d'alignement.
    return {"label": label, "required": required, "canonical": canonical,
            "aliases": aliases, "example": example}


ZONES = {
    "transactions": {
        "label": "Transactions bancaires",
        "sheet_aliases": ["transactions", "transactions bancaires", "banque", "releve bancaire", "releve",
                          "mouvements", "operations", "ecritures", "journal de banque"],
        "fields": {
            "date": _field("Date de l'opération", True, "Date",
                           ["date", "date operation", "date de l operation", "date piece",
                            "date de piece", "date comptable", "date valeur"], "05/01/2027"),
            "counterparty": _field("Contrepartie / libellé", True, "Nom de la contrepartie",
                                   ["nom de la contrepartie", "contrepartie", "libelle",
                                    "libelle operation", "description", "tiers", "nom du tiers",
                                    "intitule"], "Client exemple"),
            "amount": _field("Montant TTC (signé)", True, "Montant total (TTC)",
                             ["montant total ttc", "montant ttc", "montant", "montant total",
                              "total ttc", "somme"], "1200,00"),
            "source_ref": _field("Référence", False, "Référence",
                                 ["reference", "ref", "numero piece", "piece", "numero operation",
                                  "identifiant operation"], "OP-001"),
            "account": _field("Compte bancaire", False, "Compte bancaire",
                              ["compte bancaire", "compte", "nom du compte", "iban"], "Compte courant"),
        },
    },
    "factures_clients": {
        "label": "Factures clients",
        "sheet_aliases": ["factures clients", "factures de vente", "ventes", "facturation clients",
                          "factures emises", "creances clients"],
        "fields": {
            "invoice": _field("Numéro de facture", False, "Numéro de facture",
                              ["numero de facture", "numero facture", "numero", "facture",
                               "numero piece", "piece", "reference facture", "reference"], "F-2027-001"),
            "client": _field("Client", True, "Client",
                             ["client", "nom du client", "raison sociale", "tiers", "contrepartie",
                              "maitre d ouvrage"], "Client exemple"),
            "chantier": _field("Chantier / affaire", False, "Chantier",
                               ["chantier", "affaire", "projet", "code chantier"], "Chantier exemple"),
            "amount_ht": _field("Montant HT", False, "Montant HT",
                                ["montant ht", "total ht", "ht"], "1000,00"),
            "vat_rate": _field("TVA %", False, "TVA %",
                               ["tva", "taux tva", "tva %"], "20"),
            "amount": _field("Montant TTC", True, "Montant TTC",
                             ["montant ttc", "total ttc", "montant total ttc", "montant",
                              "montant facture", "reste a payer"], "1200,00"),
            "issue_date": _field("Date de facture", False, "Date de facture",
                                 ["date de facture", "date facture", "date piece", "date d emission",
                                  "date emission", "date d edition"], "05/01/2027"),
            "due_date": _field("Date d'échéance", True, "Date d'échéance",
                               ["date d echeance", "echeance", "date echeance", "date limite de paiement",
                                "date de reglement prevue"], "04/02/2027"),
            "status": _field("Statut", False, "Statut",
                             ["statut", "etat", "etat de paiement", "statut paiement"], "À payer"),
            "paid_amount": _field("Montant réglé", False, "Montant réglé",
                                  ["montant regle", "montant paye", "deja regle", "regle", "encaisse"], "0,00"),
        },
    },
    "factures_fournisseurs": {
        "label": "Factures fournisseurs",
        "sheet_aliases": ["factures fournisseurs", "factures d achat", "achats", "facturation fournisseurs",
                          "factures recues", "dettes fournisseurs"],
        "fields": {
            "invoice": _field("Numéro de facture", False, "reference",
                              ["numero de facture", "numero facture", "numero", "facture",
                               "numero piece", "piece", "reference facture", "reference"], "FF-001"),
            "supplier": _field("Fournisseur", True, "fournisseur",
                               ["fournisseur", "nom du fournisseur", "raison sociale", "tiers",
                                "client", "contrepartie", "sous traitant"], "Fournisseur exemple"),
            "chantier": _field("Chantier / affaire", False, "chantier",
                               ["chantier", "affaire", "projet", "code chantier"], "Chantier exemple"),
            "amount_ht": _field("Montant HT", False, "montant_ht",
                                ["montant ht", "total ht", "ht"], "1000,00"),
            "vat_rate": _field("TVA %", False, "tva_pct",
                               ["tva", "taux tva", "tva %"], "20"),
            "amount": _field("Montant TTC facturé", True, "montant_facture",
                             ["montant ttc", "total ttc", "montant total ttc", "montant",
                              "montant facture", "montant facture ttc"], "1200,00"),
            "issue_date": _field("Date de facture", False, "date_facture",
                                 ["date de facture", "date facture", "date piece", "date d emission",
                                  "date emission"], "05/01/2027"),
            "due_date": _field("Date d'échéance", False, "date_echeance",
                               ["date d echeance", "echeance", "date echeance",
                                "date limite de paiement"], "04/02/2027"),
            "paid_amount": _field("Montant réglé", False, "montant_paye",
                                  ["montant regle", "montant paye", "deja regle", "regle", "paye"], "0,00"),
            "status": _field("Statut", False, "statut",
                             ["statut", "etat", "etat de paiement"], "À payer"),
        },
    },
    "chantiers": {
        "label": "Chantiers",
        "sheet_aliases": ["chantiers", "affaires", "projets", "suivi chantiers", "liste des chantiers"],
        "fields": {
            "chantier": _field("Chantier", True, "Chantier",
                               ["chantier", "affaire", "projet", "nom du chantier", "libelle chantier"],
                               "Chantier exemple"),
            "client": _field("Client / maître d'ouvrage", False, "Client",
                             ["client", "maitre d ouvrage", "raison sociale", "tiers"], "Client exemple"),
            "reference": _field("Référence / code", False, "Référence",
                                ["reference", "ref", "code chantier", "numero", "code affaire"], "CH-001"),
            "adresse": _field("Adresse", False, "Adresse",
                              ["adresse", "lieu", "adresse chantier"], "1 rue Exemple"),
            "marche": _field("Montant du marché", True, "Montant du marché",
                             ["montant du marche", "marche", "montant marche", "montant du contrat",
                              "budget", "montant prevu"], "50000,00"),
            "avenants": _field("Avenants", False, "Avenants",
                               ["avenants", "avenant", "montant des avenants"], "0,00"),
            "facture": _field("Facturé", False, "Facturé",
                              ["facture", "situe", "travaux factures", "montant facture", "cumule facture"],
                              "10000,00"),
            "encaisse": _field("Encaissé", False, "Encaissé",
                               ["encaisse", "montant encaisse", "regle"], "8000,00"),
            "retenue": _field("Retenue de garantie", False, "Retenue de garantie",
                              ["retenue de garantie", "retenue", "rg"], "500,00"),
            "avancement": _field("Avancement %", False, "Avancement %",
                                 ["avancement", "avancement %", "% avancement", "pourcentage avancement"], "25"),
            "date_debut": _field("Date de démarrage", False, "Date de démarrage",
                                 ["date de demarrage", "date debut", "debut", "date d ouverture"], "05/01/2027"),
            "date_fin_prevue": _field("Date de fin prévisionnelle", False, "Date de fin prévisionnelle",
                                      ["date de fin previsionnelle", "date fin", "fin prevue",
                                       "date de livraison prevue"], "30/06/2027"),
            "responsable": _field("Responsable", False, "Responsable",
                                  ["responsable", "conducteur de travaux", "chef de chantier"], "Nom exemple"),
            "statut": _field("Statut", False, "Statut",
                             ["statut", "etat"], "En cours"),
        },
    },
    "salaries": {
        "label": "Salariés",
        "sheet_aliases": ["salaries", "personnel", "effectif", "employes", "rh", "fiches salaries"],
        "fields": {
            "nom": _field("Nom", True, "Nom", ["nom", "nom de famille", "nom du salarie"], "Exemple"),
            "prenom": _field("Prénom", True, "Prénom", ["prenom", "prenom du salarie"], "Alex"),
            "poste": _field("Poste", False, "Poste", ["poste", "fonction", "emploi", "qualification"], "Maçon"),
            "contrat": _field("Type de contrat", False, "Contrat",
                              ["contrat", "type de contrat", "nature du contrat"], "CDI"),
            "date_entree": _field("Date d'entrée", False, "Date d'entrée",
                                  ["date d entree", "date embauche", "date d embauche", "anciennete"], "05/01/2027"),
            "date_fin": _field("Date de fin", False, "Date de fin",
                               ["date de fin", "fin de contrat", "date fin contrat"], ""),
            "date_fin_essai": _field("Fin de période d'essai", False, "Date fin période essai",
                                     ["date fin periode essai", "fin periode essai", "date fin essai"], ""),
            "salaire_brut": _field("Salaire brut mensuel", True, "Salaire brut",
                                   ["salaire brut", "brut mensuel", "salaire brut mensuel", "brut",
                                    "remuneration brute"], "2200,00"),
            "salaire_net": _field("Salaire net mensuel", False, "Salaire net",
                                  ["salaire net", "net mensuel", "salaire net mensuel", "net"], "1720,00"),
            "nir": _field("N° de sécurité sociale", False, "NIR",
                          ["nir", "numero de securite sociale", "n secu", "secu"], ""),
            "iban": _field("IBAN", False, "IBAN", ["iban", "coordonnees bancaires"], ""),
        },
    },
    "clients": {
        "label": "Répertoire clients",
        "sheet_aliases": ["clients", "repertoire clients", "liste des clients", "tiers clients"],
        "fields": {
            "raison_sociale": _field("Raison sociale", True, "raison_sociale",
                                     ["raison sociale", "societe", "entreprise", "nom", "client", "tiers"],
                                     "Client exemple"),
            "contact": _field("Contact", False, "contact", ["contact", "interlocuteur", "nom du contact"], "Alex Exemple"),
            "email": _field("E-mail", False, "email", ["email", "e mail", "courriel", "mail"], "contact@exemple.fr"),
            "telephone": _field("Téléphone", False, "telephone", ["telephone", "tel", "portable", "mobile"], "0600000000"),
            "ville": _field("Ville", False, "ville", ["ville", "commune"], "Paris"),
            "delai_paiement_jours": _field("Délai de paiement (jours)", False, "delai_paiement_jours",
                                           ["delai paiement jours", "delai de paiement", "delai paiement",
                                            "conditions de paiement", "echeance jours"], "30"),
            "statut": _field("Statut", False, "statut", ["statut", "etat", "actif"], "Actif"),
        },
    },
    "fournisseurs": {
        "label": "Répertoire fournisseurs",
        "sheet_aliases": ["fournisseurs", "repertoire fournisseurs", "liste des fournisseurs", "tiers fournisseurs"],
        "fields": {
            "raison_sociale": _field("Raison sociale", True, "raison_sociale",
                                     ["raison sociale", "societe", "entreprise", "nom", "fournisseur", "tiers"],
                                     "Fournisseur exemple"),
            "contact": _field("Contact", False, "contact", ["contact", "interlocuteur", "nom du contact"], "Alex Exemple"),
            "email": _field("E-mail", False, "email", ["email", "e mail", "courriel", "mail"], "contact@exemple.fr"),
            "telephone": _field("Téléphone", False, "telephone", ["telephone", "tel", "portable", "mobile"], "0600000000"),
            "ville": _field("Ville", False, "ville", ["ville", "commune"], "Paris"),
            "delai_paiement_jours": _field("Délai de paiement (jours)", False, "delai_paiement_jours",
                                           ["delai paiement jours", "delai de paiement", "delai paiement",
                                            "conditions de paiement", "echeance jours"], "45"),
            "categorie": _field("Catégorie", False, "categorie", ["categorie", "type", "famille", "activite"], "Matériaux"),
            "statut": _field("Statut", False, "statut", ["statut", "etat", "actif"], "Actif"),
        },
    },
}

# --- Feuilles à ignorer d'office (mode d'emploi, sommaire...) ---
IGNORED_SHEETS = {"lisez moi", "lisezmoi", "readme", "mode d emploi", "sommaire", "aide", "notice"}


# --- Proposition colonne -> champ pour une zone donnée ---
def propose_column_mapping(frame: pd.DataFrame, zone: str) -> dict:
    """Propose {champ: colonne source ou None} par alias normalisés.

    Chaque colonne source n'est attribuée qu'à un seul champ : les champs
    obligatoires sont servis d'abord, puis les facultatifs, dans l'ordre
    du schéma. La proposition reste à vérifier/corriger par l'utilisateur.
    """
    fields = ZONES[zone]["fields"]
    by_norm = {}
    for col in frame.columns:
        by_norm.setdefault(normalize_header(col), col)
    mapping, used = {}, set()
    ordered = sorted(fields, key=lambda f: (not fields[f]["required"], list(fields).index(f)))
    for field in ordered:
        found = None
        for alias in fields[field]["aliases"]:
            candidate = by_norm.get(normalize_header(alias))
            if candidate is not None and candidate not in used:
                found = candidate
                break
        mapping[field] = found
        if found is not None:
            used.add(found)
    return {field: mapping[field] for field in fields}


# --- Diagnostic d'un mapping : obligatoires manquants, colonnes libres ---
def mapping_diagnostic(frame: pd.DataFrame, zone: str, mapping: dict) -> dict:
    """Diagnostic clair avant validation : ce qui bloque, ce qui est libre."""
    fields = ZONES[zone]["fields"]
    missing_required = [f for f, spec in fields.items()
                        if spec["required"] and not mapping.get(f)]
    missing_optional = [f for f, spec in fields.items()
                        if not spec["required"] and not mapping.get(f)]
    used = {c for c in mapping.values() if c}
    duplicates = sorted({c for c in used if list(mapping.values()).count(c) > 1})
    return {
        "zone": zone,
        "label": ZONES[zone]["label"],
        "missing_required": missing_required,
        "missing_required_labels": [fields[f]["label"] for f in missing_required],
        "missing_optional_labels": [fields[f]["label"] for f in missing_optional],
        "unmapped_columns": [str(c) for c in frame.columns if c not in used],
        "duplicate_columns": duplicates,
        "ready": not missing_required and not duplicates,
    }


# --- Message de diagnostic lisible, jamais un refus générique ---
def diagnostic_message(frame: pd.DataFrame, zone: str, mapping: dict) -> str:
    """Texte prêt à afficher : colonnes obligatoires attendues et alias."""
    diag = mapping_diagnostic(frame, zone, mapping)
    if diag["ready"]:
        return f"{diag['label']} : alignement complet, prêt à valider."
    parts = []
    for field in diag["missing_required"]:
        spec = ZONES[zone]["fields"][field]
        parts.append(f"« {spec['label']} » introuvable (en-têtes acceptés : "
                     f"{', '.join(spec['aliases'][:5])}…)")
    if diag["duplicate_columns"]:
        parts.append("colonne(s) utilisée(s) deux fois : " + ", ".join(diag["duplicate_columns"]))
    return f"{diag['label']} — import bloqué : " + " ; ".join(parts) + "."


# --- Détection feuille -> zone : nom de feuille puis colonnes obligatoires ---
def detect_sheet_zone(sheet_name: str, frame: pd.DataFrame) -> tuple[str | None, int]:
    """Retourne (zone proposée, score). Score 0 = aucune zone crédible.

    Le nom de feuille pèse fort ; à défaut, la couverture des champs
    obligatoires départage. Les feuilles d'aide sont ignorées.
    """
    norm_name = normalize_header(sheet_name)
    if norm_name in IGNORED_SHEETS:
        return None, 0
    best, best_score = None, 0
    for zone, spec in ZONES.items():
        score = 0
        if norm_name in {normalize_header(a) for a in spec["sheet_aliases"]}:
            score += 100
        elif any(normalize_header(a) in norm_name or norm_name in normalize_header(a)
                 for a in spec["sheet_aliases"] if len(normalize_header(a)) >= 5):
            score += 40
        mapping = propose_column_mapping(frame, zone)
        required = [f for f, s in spec["fields"].items() if s["required"]]
        score += 10 * sum(1 for f in required if mapping.get(f))
        score += sum(1 for f, s in spec["fields"].items()
                     if not s["required"] and mapping.get(f))
        if score > best_score:
            best, best_score = zone, score
    # Sans nom reconnu, exiger tous les champs obligatoires couverts.
    if best_score < 100:
        mapping = propose_column_mapping(frame, best) if best else {}
        required = [f for f, s in ZONES[best]["fields"].items() if s["required"]] if best else []
        if not best or any(not mapping.get(f) for f in required):
            return None, best_score
    return best, best_score


# --- Proposition complète pour un classeur multi-feuilles ---
def propose_workbook_mapping(sheets: dict) -> dict:
    """Propose l'alignement de tout un classeur, à vérifier par l'utilisateur.

    Retourne {zones: {zone: {sheet, mapping, diagnostic, rows}},
    unassigned_sheets: [...], ignored_sheets: [...]}. Une zone n'est
    proposée qu'une fois (meilleur score) ; les autres feuilles restent
    non attribuées et l'utilisateur peut les réattribuer dans l'écran.
    """
    candidates = {}
    ignored, unassigned = [], []
    for sheet, frame in sheets.items():
        if normalize_header(sheet) in IGNORED_SHEETS:
            ignored.append(sheet)
            continue
        zone, score = detect_sheet_zone(sheet, frame)
        if zone is None:
            unassigned.append(sheet)
            continue
        if zone not in candidates or score > candidates[zone][1]:
            if zone in candidates:
                unassigned.append(candidates[zone][0])
            candidates[zone] = (sheet, score)
        else:
            unassigned.append(sheet)
    zones = {}
    for zone, (sheet, score) in candidates.items():
        frame = sheets[sheet]
        mapping = propose_column_mapping(frame, zone)
        zones[zone] = {
            "sheet": sheet, "score": score, "mapping": mapping, "rows": len(frame),
            "diagnostic": mapping_diagnostic(frame, zone, mapping),
        }
    return {"zones": zones, "unassigned_sheets": unassigned, "ignored_sheets": ignored}


# --- Application d'un mapping VALIDÉ par l'utilisateur ---
def apply_mapping(frame: pd.DataFrame, zone: str, mapping: dict) -> pd.DataFrame:
    """Renomme les colonnes validées vers les en-têtes canoniques attendus.

    Lève ValueError avec le diagnostic complet si un champ obligatoire
    n'est pas aligné : jamais d'import partiel silencieux.
    """
    diag = mapping_diagnostic(frame, zone, mapping)
    if not diag["ready"]:
        raise ValueError(diagnostic_message(frame, zone, mapping))
    fields = ZONES[zone]["fields"]
    rename = {source: fields[field]["canonical"]
              for field, source in mapping.items() if source}
    out = frame.rename(columns=rename)
    keep = [fields[f]["canonical"] for f in fields if mapping.get(f)]
    return out[keep].copy()


# --- Lecture d'un classeur en feuilles (CSV = une feuille) ---
def read_sheets(data: bytes, filename: str) -> dict:
    """Lit toutes les feuilles d'un XLSX, ou le CSV comme feuille unique."""
    if str(filename).lower().endswith(".csv"):
        frame = pd.read_csv(io.BytesIO(data), sep=None, engine="python", on_bad_lines="error")
        return {str(filename).rsplit(".", 1)[0]: frame}
    return pd.read_excel(io.BytesIO(data), engine="openpyxl", sheet_name=None)


# --- Modèles téléchargeables par zone (en-têtes + ligne d'exemple) ---
def template_frame(zone: str) -> pd.DataFrame:
    """Modèle d'une zone : en-têtes libellés français + exemple synthétique."""
    fields = ZONES[zone]["fields"]
    return pd.DataFrame([{spec["label"]: spec["example"] for spec in fields.values()}])


def template_csv_bytes(zone: str) -> bytes:
    """Modèle CSV d'une zone, séparateur point-virgule (Excel FR)."""
    return template_frame(zone).to_csv(index=False, sep=";").encode("utf-8-sig")


def template_workbook_bytes(zones=None) -> bytes:
    """Classeur modèle multi-feuilles, une feuille par zone demandée."""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for zone in (zones or list(ZONES)):
            sheet = ZONES[zone]["label"][:31]
            template_frame(zone).to_excel(writer, sheet_name=sheet, index=False)
    return buffer.getvalue()
