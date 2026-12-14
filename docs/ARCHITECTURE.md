# Architecture — état après le lot H 1.0 (2026-12-14)

## Carte des modules
- `app.py` (~1 330 lignes) : point d'entrée Streamlit, session, vues, imports.
- `core.py` (~1 540 lignes) : métier financier pur et testé — import bancaire,
  catégorisation, KPI, rapprochement factures, prévisions, salariés, chantiers.
- `core_operations.py` : répertoires clients/fournisseurs, coûts chantiers.
- `btp.py` : imports validés et analyses BTP (achats, cautions, documents,
  sous-traitants, échéances, validations).
- `dashboard.py` : dirigeant, centre de notifications, filtres transversaux.
- `backup.py` : sauvegarde/restauration locale JSON v2, intégrité SHA-256,
  chiffrement par mot de passe optionnel (PBKDF2 + Fernet).
- `security.py` : purge de session, validation d'uploads, erreurs sûres.
- `auth.py` couvre aussi la matrice de rôles et les gardes logiques
  `require()` ; comptes démo jamais actifs par défaut (lot F 1.0).
- `formatting.py` : formatage français pur (montants, tableaux), extrait au lot H.
- `auth.py` : comptes, rôles, verrouillage, journal de session.
- `db.py` : Supabase facultatif (historique, sauvegarde métier), jamais requis.
- `demo_pilotage.py` : constantes de démonstration, étiquetées fictives dans l'UI.
- `tests/` : 178 tests pytest, données synthétiques uniquement.

## Flux de données
Import CSV/XLSX validé → structures pandas en session → moteurs purs
(core, btp, dashboard) → vues Streamlit. Sauvegarde locale JSON versionnée
avec empreinte ; restauration réinjectée et revalidée. Aucune donnée réelle
dans le dépôt ; `data/` ne contient que la démonstration fictive.

## Garantie filtres / prévisions (lot H 1.0)
Les filtres transversaux (période, chantier, client, fournisseur, statut,
catégorie) ne limitent que les cartes et alertes d'affichage du dirigeant
et du centre de notifications, qui affichent alors « Vue filtrée ». Le
solde, l'autonomie, la prévision 13 semaines et l'alerte de trésorerie
prévisionnelle négative sont toujours calculés sur les données complètes
dans `dashboard.py` : prouvé par `tests/test_dashboard_filtres.py`
(prévision strictement identique avec et sans filtre). Graphe d'imports
vérifié acyclique : `core` ne dépend d'aucun module local ; `btp`,
`core_operations`, `demo_pilotage` dépendent de `core` ; `dashboard`
dépend de `btp`, `core`, `core_operations` ; seul `app.py` assemble tout.
Pas de `services/`/`views/` : aucune nécessité démontrée, les moteurs
purs sont déjà séparés et testés.

## Choix du lot H (mission précédente)
Pas de dossiers `services/`/`views/` maintenant : les moteurs purs sont déjà
séparés et testés, et découper `app.py` en vues sans test visuel navigateur
risquerait des régressions d'interface pour un gain faible. Extraction sûre
réalisée : `formatting.py`. Optimisation : jeux de démonstration mis en cache
(`st.cache_data`, copies défensives), sorties prouvées identiques par tests.

## Branches anciennes
`hardening/v1-financial-security`, `feature/local-v1-phases-1-2-3`,
`feature/pre-merge-stabilization*` : déjà intégrées à `main` (PR 5, 6, 8),
ne pas refusionner. Dependabot : évaluer une par une.
`feature/daily-dash-stabilization` : stabilisation A-H puis Daily Dash
1.0 lots A-H, en attente de validation finale (lot I) avant toute fusion.

## Fusion future vers main (après validation utilisateur uniquement)
1. Relire le diff complet de la branche. 2. Activer le workflow CI via
l'interface GitHub et vérifier un run vert. 3. Test manuel local complet
(import, rapprochement, prévisions, sauvegarde/restauration). 4. Ouvrir la PR,
fusionner, vérifier la démo publique, fermer les anciennes PR devenues vides.

## Trajectoire
1. Lot I 1.0 : validation finale, parcours d'intégration complet, CI
activée via l'interface GitHub et premier run vert, bilan avant fusion.
2. Saisie manuelle ligne à ligne, stockage de pièces documentaires.
3. Vues par onglet si l'interface grossit, avec tests visuels.
4. Phase base de données après validation complète du local : corriger la
sauvegarde métier Supabase (erreur 400), persistance partagée, 2FA, hébergement UE.
Après fusion éventuelle, la démo publique exige `APP_ENV = "demo"` dans
ses secrets Streamlit, sinon elle refuse de démarrer explicitement.
