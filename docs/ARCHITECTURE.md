# Architecture — état et trajectoire

## État actuel
- `app.py` (~850 lignes) : vues Streamlit, session, imports, affichage.
- `core.py` (~950 lignes) : logique métier pure et testée (import,
  catégorisation, KPI, prévisions, rapprochement, salariés, chantiers).
- `core_operations.py` : répertoires clients/fournisseurs, coûts chantiers.
- `auth.py` : comptes, rôles, verrouillage, journal d'audit de session.
- `db.py` : persistance Supabase facultative (historique, sauvegarde métier).
- `backup.py` : sauvegarde/restauration locale JSON avec intégrité SHA-256.
- `demo_pilotage.py` : constantes de démonstration étiquetées dans l'UI.
- `tests/` : 54 tests (43 historiques + 11 de stabilisation).

## Branches anciennes
`hardening/v1-financial-security`, `feature/local-v1-phases-1-2-3` et
`feature/pre-merge-stabilization*` ont déjà été intégrées à `main`
(PR 5, 6 et 8 fusionnées le 2026-12-14) ; ne pas les refusionner.
Les branches Dependabot restent à évaluer une par une.

## Trajectoire sans réécriture
1. Extraire de `core.py` : `imports.py`, `forecast.py`, `matching.py`.
2. Extraire de `app.py` : vues par onglet dans `views/`.
3. Imports réels pour les modules encore en démonstration.
4. Base de données seulement après validation complète du local.
