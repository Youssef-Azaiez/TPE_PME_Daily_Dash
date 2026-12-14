# Architecture — état après les lots A-H (2026-12-14)

## Carte des modules
- `app.py` (~1 150 lignes) : point d'entrée Streamlit, session, vues, imports.
- `core.py` (~1 280 lignes) : métier financier pur et testé — import bancaire,
  catégorisation, KPI, rapprochement factures, prévisions, salariés, chantiers.
- `core_operations.py` : répertoires clients/fournisseurs, coûts chantiers.
- `btp.py` : imports validés et analyses BTP (achats, cautions, documents,
  sous-traitants, échéances, validations).
- `dashboard.py` : dirigeant, centre de notifications, filtres transversaux.
- `backup.py` : sauvegarde/restauration locale JSON, intégrité SHA-256.
- `security.py` : purge de session, validation d'uploads, erreurs sûres.
- `formatting.py` : formatage français pur (montants, tableaux), extrait au lot H.
- `auth.py` : comptes, rôles, verrouillage, journal de session.
- `db.py` : Supabase facultatif (historique, sauvegarde métier), jamais requis.
- `demo_pilotage.py` : constantes de démonstration, étiquetées fictives dans l'UI.
- `tests/` : 102 tests pytest, données synthétiques uniquement.

## Flux de données
Import CSV/XLSX validé → structures pandas en session → moteurs purs
(core, btp, dashboard) → vues Streamlit. Sauvegarde locale JSON versionnée
avec empreinte ; restauration réinjectée et revalidée. Aucune donnée réelle
dans le dépôt ; `data/` ne contient que la démonstration fictive.

## Choix du lot H
Pas de dossiers `services/`/`views/` maintenant : les moteurs purs sont déjà
séparés et testés, et découper `app.py` en vues sans test visuel navigateur
risquerait des régressions d'interface pour un gain faible. Extraction sûre
réalisée : `formatting.py`. Optimisation : jeux de démonstration mis en cache
(`st.cache_data`, copies défensives), sorties prouvées identiques par tests.

## Branches anciennes
`hardening/v1-financial-security`, `feature/local-v1-phases-1-2-3`,
`feature/pre-merge-stabilization*` : déjà intégrées à `main` (PR 5, 6, 8),
ne pas refusionner. Dependabot : évaluer une par une.
`feature/daily-dash-stabilization` : lots A-H, en attente de validation.

## Fusion future vers main (après validation utilisateur uniquement)
1. Relire le diff complet de la branche. 2. Activer le workflow CI via
l'interface GitHub et vérifier un run vert. 3. Test manuel local complet
(import, rapprochement, prévisions, sauvegarde/restauration). 4. Ouvrir la PR,
fusionner, vérifier la démo publique, fermer les anciennes PR devenues vides.

## Trajectoire
1. Affectation manuelle des rapprochements « À vérifier », saisie manuelle.
2. Vues par onglet si l'interface grossit, avec tests visuels.
3. Phase base de données après validation complète du local : corriger la
sauvegarde métier Supabase (erreur 400), persistance partagée, 2FA, hébergement UE.
