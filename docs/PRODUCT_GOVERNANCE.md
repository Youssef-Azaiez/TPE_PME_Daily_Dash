# Gouvernance produit, données et exploitation — Daily Dash

**Version :** 1.0 — 25 décembre 2026  
**Périmètre :** quatre premiers pilotes privés, une installation indépendante par entreprise.

## 1. Décision de produit

Daily Dash est un outil de pilotage administratif et financier pour petites PME du BTP. Le produit aide à consolider les imports, suivre les impayés, visualiser la trésorerie et piloter les chantiers. Il ne remplace ni un logiciel comptable, ni un logiciel de paie, ni une plateforme agréée de facturation électronique.

### Promesse client
« Comprendre chaque semaine la trésorerie, les impayés et les points de vigilance des chantiers sans consolider manuellement plusieurs fichiers. »

### Segment initial
PME BTP de 5 à 30 salariés : maçonnerie, gros œuvre, rénovation et entreprises générales.

## 2. Principes d'architecture

1. Une installation dédiée par entreprise, sans partage de base, secrets, fichiers ou comptes.
2. PostgreSQL est la source de vérité des données persistées.
3. Les fichiers importés sont conservés avec une politique explicite ; pas de stockage implicite dans le système de fichiers éphémère.
4. Les données originales importées restent immuables ; les corrections sont des décisions traçables.
5. Les calculs financiers sont versionnés, déterministes et testés.
6. La démo publique reste exclusivement fictive.
7. Le contrôle opérateur central ne reçoit pas de données métier.

## 3. Gouvernance des données

### Classification
- Public : documentation et captures de démonstration.
- Interne : configuration non sensible, métriques techniques.
- Confidentiel client : transactions, factures, fournisseurs, chantiers, contrats.
- Restreint : données RH identifiantes, NIR, IBAN, bulletins, pièces d'identité. Ces catégories sont exclues du pilote initial.

### Sources de vérité
| Objet | Source de vérité attendue | Règle |
|---|---|---|
| Transactions | Import bancaire validé + PostgreSQL | Source brute conservée, correction tracée |
| Factures | Import facture / registre client | Référence et statut explicites |
| Affectations | Décisions de rapprochement | Historique des modifications |
| Chantiers | Référentiel chantier client | Identifiant stable |
| Achats | Registre achats validé | Liens chantier/fournisseur contrôlés |
| Prévisions | Moteur versionné + hypothèses | Estimation, jamais solde certifié |
| Utilisateurs | Fournisseur d'identité / registre d'accès | Compte nominatif |

### Qualité et cohérence
- Définir les clés métier et règles de déduplication.
- Contrôler les dates, montants, devises, signes et références.
- Contrôler la cohérence facture/encaissement/chantier.
- Exposer les lignes rejetées et leurs motifs.
- Aucun rapprochement ambigu ne devient une vérité sans validation.
- Chaque KPI affiche période, source, date de mise à jour et hypothèses.

## 4. Gouvernance des accès

| Rôle | Droits |
|---|---|
| Owner opérateur Daily Dash | Exploitation technique autorisée, sans accès par défaut aux données métier |
| Admin client | Utilisateurs, paramètres métier, exports autorisés, sauvegarde client |
| Gestionnaire | Imports, opérations métier et validations autorisées |
| Lecteur | Consultation limitée |

L'accès support exceptionnel aux données client doit être approuvé, limité dans le temps, journalisé et révocable. Le support technique doit privilégier les diagnostics minimisés.

## 5. Gouvernance des changements

Toute évolution suit :
1. besoin client et problème mesuré ;
2. critères d'acceptation ;
3. impact données, sécurité, calculs et exploitation ;
4. branche dédiée ;
5. tests unitaires, intégration et non-régression ;
6. revue des changements sensibles ;
7. déploiement pilote ;
8. vérification et possibilité de rollback ;
9. mise à jour documentation et journal de version.

Aucune modification de schéma de production ne s'exécute sans validation explicite, sauvegarde vérifiée et plan de retour arrière.

## 6. Gouvernance des calculs

Chaque KPI financier doit avoir une fiche :
- nom et objectif ;
- formule ;
- source ;
- granularité ;
- exclusions ;
- hypothèses ;
- comportement en cas de donnée manquante ;
- tests de référence ;
- responsable de validation métier.

Les prévisions doivent distinguer les valeurs observées, les montants confirmés, les montants estimés et les scénarios. Les écarts réels/prévisionnels sont mesurés après chaque période.

## 7. Indicateurs produit des pilotes

- délai d'import et taux de lignes reconnues ;
- taux de lignes rejetées ;
- temps de rapprochement manuel économisé ;
- écart prévision/réalisé par semaine ;
- factures échues avec action attribuée ;
- chantiers avec données suffisamment complètes ;
- utilisateurs actifs par semaine ;
- incidents et temps de résolution ;
- taux de sauvegarde et restauration réussie ;
- volonté de renouvellement et montant accepté.

## 8. Comité de pilotage des quatre pilotes

Revue hebdomadaire courte :
- incidents et qualité des données ;
- actions réalisées grâce à Daily Dash ;
- calculs contestés et écarts ;
- demandes nouvelles classées par fréquence et valeur ;
- décisions de correction ;
- indicateurs d'usage et satisfaction.

Une fonctionnalité n'est prioritaire que si elle réduit une douleur observée, améliore une décision ou diminue un risque mesurable.
