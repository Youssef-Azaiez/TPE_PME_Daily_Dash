# 🧭 TPE_PME_Daily_Dash — Pilotage PME pour assistant de direction

Application Streamlit qui donne à un assistant de direction **une seule vue**
sur la gestion quotidienne d'une PME : trésorerie, impayés, salariés,
chantiers, documents, échéances et validations, sans jongler entre Excel,
la banque, les dossiers papier et les e-mails.

**▶️ Démonstration en ligne : https://dashboard-tresorerie-pme.streamlit.app/**
(comptes de démonstration publics, données 100 % fictives :
`admin / admin-demo`, `user / user-demo`, `viewer / viewer-demo`)

Conçu à partir d'un besoin réel de gestion administrative et financière en
PME du BTP : suivre la trésorerie, les chantiers et les dossiers sans
retraiter les exports à la main chaque mois.

## Fonctionnalités

### 🧭 Mode dirigeant
L'essentiel en 10 secondes : solde, autonomie de trésorerie (runway),
solde projeté à 13 semaines avec courbe, prochaine paie, plus gros impayé,
alertes.

### 💰 Trésorerie
- Import flexible d'exports bancaires Excel/CSV, colonnes reconnues
  automatiquement (y compris exports de type Qonto), rapport de
  reconnaissance affiché.
- Catégorisation automatique par règles de mots-clés modifiables dans
  [`rules.json`](rules.json).
- Indicateurs, flux mensuels, courbe de solde cumulé, analyse par
  catégorie (donut) et par contrepartie (barres entrées/sorties),
  export Excel de la sélection filtrée.
- Charges récurrentes détectées avec écart à la moyenne, opérations
  inhabituelles signalées.
- Dépenses du bureau par poste (loyer, énergie, fournitures, assurances…)
  avec coût mensuel moyen et tendance.

### 📈 Prévision à 13 semaines
Projection hebdomadaire du solde avec scénarios interactifs (délai de
paiement client, variation de chiffre d'affaires), paie programmée,
factures connues intégrées, alerte de tension nommant la semaine critique.

### 🧾 Impayés et recouvrement
Suivi des factures échues, rapprochement automatique factures/encaissements
bancaires, part des impayés par client, plan d'action de recouvrement par
ancienneté et lettres de relance générées (courtoise, ferme, mise en
demeure), téléchargeables.

### 👥 Salariés
Fiches salariés importables (Excel/CSV) avec contrôles automatiques :
salaire sous le SMIC, ratio net/brut incohérent, clés de contrôle NIR et
IBAN, doublons, contrats échus. Masse salariale, coût employeur estimé,
alertes RH (fins de contrat, périodes d'essai) et complétude documentaire
des dossiers (contrat, pièce d'identité, RIB, Carte Vitale, visite
médicale, formation sécurité). NIR et IBAN masqués à l'affichage.

### 🏗️ Chantiers et sous-traitants
Trésorerie par chantier (reste à facturer, reste à encaisser, trésorerie
bloquée, retenues de garantie), achats par chantier (commandé, livré,
facturé, payé, reste à payer), cautions et retenues avec alertes
d'échéance, complétude documentaire des dossiers chantiers (marché, ordre
de service, assurance, plan de prévention, caution, PV de réception, DGD)
et des sous-traitants (Kbis, URSSAF, décennale, contrat, agrément,
attestation de vigilance).

### 📅 Échéances et validations
Échéances administratives récurrentes triées par urgence (URSSAF, TVA,
paie, assurances, contrôles) et file des validations internes en attente
(demandes d'achat, locations, congés).

### 🔐 Accès, rôles et historique
Connexion sécurisée, droits par rôle (viewer : consultation ; user :
prévision, impayés, relances, export ; admin : salariés et historique),
verrouillage après échecs répétés, expiration de session, et historique
admin de chaque action avec date et heure exacte, filtrable par
utilisateur.

## Architecture

- `core.py` — logique métier pure (calculs, contrôles, prévisions),
  entièrement testée.
- `app.py` — interface Streamlit et visualisations Altair.
- `auth.py` — authentification, rôles, journal d'audit.
- `demo_pilotage.py` et `data/` — données de démonstration fictives.
- `tests/test_core.py` — 20 tests unitaires, lancés automatiquement par
  GitHub Actions à chaque modification.

## Lancer en local

```bash
pip install -r requirements.txt
streamlit run app.py
```

Les comptes de démonstration sont actifs par défaut. En production,
définir les comptes dans `.streamlit/secrets.toml` (voir
`.streamlit/secrets.toml.example`), jamais dans le code.

## Sécurité et limites

Données de démonstration fictives, fichiers importés traités en session
uniquement. Voir [`SECURITY.md`](SECURITY.md) pour le modèle de données,
l'authentification et les limites connues : pas de double
authentification, pas de base de données persistante, hébergement de
démonstration inadapté à de vraies données RH, pas de synchronisation
bancaire automatique ni de comptabilité intégrée.

## Lancement local et garde-fou production

Sous Windows, `run_local.ps1` crée l'environnement virtuel, installe les
dépendances et lance Streamlit en mode développement. Les comptes de
démonstration ne sont actifs qu'en mode développement explicite ; en
production, définir `APP_ENV=production` et les comptes dans les secrets
Streamlit, jamais dans le code. Voir `SECURITY.md` et la checklist
d'ouverture publique avant tout usage avec des données réelles.

## Modules opérationnels

Répertoires clients et fournisseurs importables en CSV/XLSX avec contrôle
des emails et doublons, et contrôle des coûts par chantier : budget,
engagé, facturé, payé, reste à payer et écart budgétaire.
