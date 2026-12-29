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
factures connues intégrées, alerte de tension nommant la semaine critique. Flux datés, non datés, dates invalides et opérations futures à confirmer sont distingués : les montants sans date sont signalés séparément et n'entrent dans aucun jour précis ; les flux récurrents explicites sont comptés occurrence par occurrence sans double comptage avec l'historique.

### 🧾 Impayés et recouvrement
Suivi des factures échues, rapprochement automatique factures/encaissements (identifiants stables par transaction, compte bancaire inclus, et par facture ; affectations plafonnées au montant disponible, trop-perçus et collisions d'identifiant signalés, décisions manuelles validées avant application)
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

### 🧩 Alignement des imports (façon Graneet)
Classeur unique multi-feuilles ou fichiers par zone : l'alignement
feuilles → zones (transactions, factures clients/fournisseurs, chantiers,
salariés, clients, fournisseurs) et colonnes → champs attendus est
**proposé automatiquement** (alias normalisés, synonymes type Date pièce,
Libellé, Échéance, Raison sociale), puis **vérifié et corrigé par
l'utilisateur** dans un écran obligatoire avec aperçu et diagnostic des
colonnes obligatoires manquantes. **Aucun import sans validation du
mapping.** Modèles téléchargeables par zone et classeur modèle complet ;
mapping mémorisé pour les imports suivants.

### ⚙️ Admin / Paramètres
Bouton Admin (rôle admin uniquement, invisible pour viewer/user) :
utilisateurs et niveaux d'accès viewer/user/admin (créer, désactiver,
changer de niveau, réinitialiser le mot de passe, dernier admin protégé),
paramètres entreprise, seuils d'alerte, modèle de relance, mapping
mémorisé, export/restauration de la configuration (hash uniquement),
journal d'audit, santé système et licence en placeholder honnête
(aucun paiement branché). Persistance de session + export JSON : sans
base configurée, rien n'est promis comme permanent côté serveur.

### 🧭 Navigation et design
Navigation principale en pilules regroupant les 13 onglets en entrées
simples (Accueil, Trésorerie, Prévision, Impayés, Chantiers, Équipe &
tiers, Suivi, Admin), état actif visible, icônes et libellés français,
responsive. Design sombre type Revolut/Sweatcoin, cartes arrondies
dégradées, gros chiffres jamais tronqués, montants au format français.

### 🔐 Accès, rôles et historique
Connexion sécurisée, droits par rôle (viewer : consultation ; user :
prévision, impayés, relances, validations, import ; admin : export,
sauvegarde/restauration, salariés, historique, paramètres),
verrouillage après échecs répétés, expiration de session, et historique
admin de chaque action avec date et heure exacte, filtrable par
utilisateur.

## Architecture

- `core.py` — logique métier pure (calculs, contrôles, prévisions),
  entièrement testée.
- `app.py` — interface Streamlit et visualisations Altair.
- `auth.py` — authentification, rôles, journal d'audit.
- `import_mapping.py` — alignement feuilles/colonnes, diagnostic, modèles.
- `admin.py` — utilisateurs, paramètres, santé, licence (logique pure).
- `demo_pilotage.py` et `data/` — données de démonstration fictives.
- `btp.py` — modules BTP réels (achats, cautions, documents,
  sous-traitants, échéances, validations) par imports CSV/XLSX validés.
- `dashboard.py` — dirigeant, centre de notifications, filtres transversaux.
- `backup.py` — sauvegarde et restauration locales JSON v2 avec SHA-256, chiffrement par mot de passe optionnel.
- `security.py` — purge de session, validation d'uploads, erreurs sans fuite.
- `tests/` — suite pytest complète (voir CI).

## Lancer en local

```bash
pip install -r requirements.txt
streamlit run app.py
```

Les comptes de démonstration ne sont jamais actifs par défaut : ils
exigent une activation explicite (`APP_ENV=demo` ou
`ALLOW_DEMO_USERS=true`, données fictives uniquement, avertissement
affiché) et sont refusés en production. Sinon, définir les comptes
dans `.streamlit/secrets.toml` (voir `.streamlit/secrets.toml.example`),
jamais dans le code ; sans comptes ni activation démo, le démarrage
est refusé avec la marche à suivre.

## Sécurité et limites

Données de démonstration fictives, fichiers importés traités en session
uniquement. Voir [`SECURITY.md`](SECURITY.md) pour le modèle de données,
l'authentification et les limites connues : pas de double
authentification, pas de base de données persistante, hébergement de
démonstration inadapté à de vraies données RH, pas de synchronisation
bancaire automatique ni de comptabilité intégrée.

## Lancement local et garde-fou production

Sous Windows, `run_local.ps1` crée l'environnement virtuel, installe les
dépendances et lance Streamlit. Les comptes de démonstration ne sont
JAMAIS actifs par défaut : il faut les activer explicitement avec
`APP_ENV=demo` ou `ALLOW_DEMO_USERS=true` (données fictives uniquement).
Sans comptes configurés ni activation démo, le démarrage est refusé.
En production, définir `APP_ENV=production` et les comptes dans les
secrets Streamlit, jamais dans le code. La démonstration publique doit
donc déclarer `APP_ENV=demo` dans ses secrets Streamlit pour continuer
à fonctionner après fusion de ce changement. Voir `SECURITY.md` et la checklist
d'ouverture publique avant tout usage avec des données réelles.

## Modules opérationnels

Répertoires clients et fournisseurs importables en CSV/XLSX avec contrôle
des emails et doublons, et contrôle des coûts par chantier : budget,
engagé, facturé, payé, reste à payer et écart budgétaire.

## Utilisation locale (sans base de données)

L'application fonctionne intégralement en local, sans Supabase :

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows ; source .venv/bin/activate sous Linux/macOS
pip install -r requirements.txt
streamlit run app.py
```

Imports CSV/XLSX : exports bancaires, factures clients, fiches salariés,
chantiers, coûts par chantier, répertoires clients/fournisseurs. Les lignes
illisibles sont rejetées avec un motif et leur numéro de ligne source ;
aucun montant invalide ou non fini n'entre dans les indicateurs.

Sauvegarde locale (format v2, les sauvegardes v1 restent lisibles) :
bouton « Sauvegarde locale complète (JSON) » dans la barre latérale —
13 catégories de données (transactions, factures, salariés, chantiers,
clients, fournisseurs, coûts, achats, cautions, documents,
sous-traitants, échéances, validations), règles de catégorisation,
décisions de rapprochement et de détection, solde d'ouverture et
paramètres de prévision, date, somme de contrôle SHA-256.
Restauration : réimporter le fichier, vérifier le récapitulatif,
sauvegarder l'état actuel si besoin (bouton dédié), confirmer
explicitement le remplacement. Une sauvegarde altérée est refusée.
Chiffrement optionnel par mot de passe (8 caractères minimum) :
PBKDF2-HMAC-SHA256, 600 000 itérations, sel aléatoire, puis Fernet
(AES-128-CBC + HMAC) via la bibliothèque `cryptography`, seule
dépendance ajoutée pour ce chiffrement, sans aucun service réseau.
Le mot de passe n'est ni stocké ni journalisé ; sans lui, une
sauvegarde chiffrée est irrécupérable.

Supabase est facultatif : s'il est configuré dans les secrets Streamlit
(`SUPABASE_URL` en https et `SUPABASE_KEY`), l'historique des actions est
permanent et partagé. Sans lui, l'historique reste en session et tout le
reste fonctionne à l'identique. Variables reconnues : `APP_ENV` (`demo` pour activer explicitement les
comptes de démonstration, `production` pour les interdire et exiger des
comptes en secrets ; sans valeur, aucun compte démo), `ALLOW_DEMO_USERS`,
`SUPABASE_URL`, `SUPABASE_KEY`.

Modules BTP réels par import CSV/XLSX : achats, cautions et retenues,
documents (salariés, fournisseurs, sous-traitants, chantiers),
sous-traitants, échéances administratives, validations internes. Hors
démonstration, un module sans import affiche « non renseigné » ; la
démonstration reste étiquetée 🧪 fictive. Le dirigeant agrège les
modules réels, le centre de notifications priorise factures en retard,
échéances, documents expirés, dépassements et validations, et les
filtres transversaux (période, chantier, client, fournisseur, statut,
catégorie) s'appliquent aux cartes et alertes du dirigeant, qui affiche
alors explicitement « Vue filtrée » ; le solde et la prévision
13 semaines restent toujours calculés sur les données complètes, un
filtre d'affichage ne modifie jamais les prévisions globales (prouvé
par tests).

Qualité : 255 tests unitaires et d'intégration (`pytest tests/ -q`), `ruff check .`,
`bandit -r app.py auth.py backup.py btp.py core.py core_operations.py dashboard.py db.py security.py -ll`
(0 high, 0 medium), compilation Python vérifiée.

CI : le workflow `.github/workflows/tests.yml` de cette branche décrit
compilation, Ruff, Bandit et pytest sur `main`, `feature/**` et les
pull requests. Il n'est pas encore actif sur GitHub : le connecteur de
publication refuse les fichiers workflow (403). Pour l'activer, créer ou
remplacer le fichier via l'interface GitHub (Actions ou édition du
fichier dans le dépôt) avec le contenu exact de cette branche, puis
vérifier le premier run. Ne pas considérer la CI comme verte tant que
ce run n'a pas eu lieu.


## Indicateurs de gestion BTP

Les marges, écarts budgétaires, restes à payer et avancements des modules
Chantiers, Achats, Cautions, Documents et Sous-traitants sont des
**indicateurs de gestion et de pilotage**, calculés depuis vos imports.
Ce ne sont pas des indicateurs comptables certifiés et ils ne remplacent
ni la comptabilité ni les situations de travaux validées. Les incohérences
détectées (trop-perçus, avancement hors 0-100 %, dates incohérentes,
chantier référencé inconnu) sont signalées avec leur raison, jamais
corrigées en silence.
