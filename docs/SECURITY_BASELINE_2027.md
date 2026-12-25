# Baseline sécurité et préparation 2027 — Daily Dash

**Statut : cible de conception, non-certification.** Date de référence : 25 décembre 2026.

Ce document définit une baseline ambitieuse pour les quatre pilotes privés. Il ne prétend pas que les contrôles listés sont déjà implémentés. Chaque contrôle doit être relié à un propriétaire, une preuve, un test et un statut.

## 1. Référentiels retenus

- OWASP ASVS 5.0.0 comme catalogue de contrôles applicatifs vérifiables ; cible de conception niveau 2 pour les données financières et administratives.
- NIST Cybersecurity Framework 2.0 pour la gouvernance : Govern, Identify, Protect, Detect, Respond, Recover.
- Guide CNIL de sécurité des données personnelles pour les comptes nominatifs, TLS, sauvegardes testées, journalisation, minimisation et protection des données.
- OWASP Top 10 et Cheat Sheet Series comme références complémentaires, sans les confondre avec une preuve de conformité.

Les référentiels sont des guides de conception et de vérification. Daily Dash ne doit jamais annoncer « certifié OWASP », « conforme NIST » ou « conforme RGPD » sur la seule base de ce document.

## 2. Modèle de déploiement des pilotes

Chaque entreprise reçoit une installation dédiée :
- un service applicatif distinct ;
- une base PostgreSQL/Supabase distincte ;
- un projet/compte de stockage distinct ;
- des secrets et clés distincts ;
- des comptes utilisateurs nominatifs distincts ;
- des sauvegardes distinctes ;
- un identifiant d'instance stable ;
- une procédure de mise à jour et de retour arrière indépendante.

Aucune base, clé service_role, sauvegarde ou espace de fichiers n'est partagé entre clients. Aucun compte administrateur client n'est partagé entre entreprises.

L'isolation par installation réduit le risque de fuite inter-client, mais ne dispense pas de contrôler les accès, les secrets, les sauvegardes et les privilèges du fournisseur d'hébergement.

## 3. Contrôles de sécurité obligatoires avant données réelles

### Identité et accès
- OIDC avec fournisseur d'identité maintenu, MFA obligatoire pour les administrateurs, WebAuthn/passkeys priorisés si disponibles.
- Comptes nominatifs ; aucun compte générique.
- RBAC avec refus par défaut et autorisation vérifiée côté serveur pour chaque action.
- Révocation des sessions et des comptes, rotation des secrets, procédure de récupération vérifiée.
- Rate limiting persistant et centralisé, pas uniquement en mémoire du processus.
- Sessions limitées, cookies sécurisés selon le mode de déploiement, protection CSRF adaptée aux endpoints.

### Secrets et chiffrement
- Secrets uniquement dans un gestionnaire de secrets ou variables protégées de l'hébergeur ; jamais dans Git, logs, diagnostics ou exports.
- TLS 1.2 minimum, TLS 1.3 préféré ; base non exposée publiquement si le fournisseur permet le réseau privé.
- Chiffrement au repos fourni par l'infrastructure et chiffrement applicatif des sauvegardes.
- Clés uniques par installation, séparation des clés de chiffrement et des clés d'accès, rotation documentée.
- Aucun chiffrement maison ; algorithmes et bibliothèques maintenus.

### Données et fichiers
- Validation taille, extension, signature et contenu ; limite de lignes/colonnes ; parser avec dépendances à jour.
- Analyse antivirus ou service de scan pour les fichiers persistés ; quarantaine avant disponibilité.
- Stockage privé ; accès via autorisation, liens signés de courte durée si nécessaire.
- Minimisation : ne pas collecter NIR, données de santé, bulletins de paie ou pièces d'identité pour le pilote.
- Classification, finalité, base légale, durée de conservation et procédure d'effacement documentées.

### Journalisation, détection et debug
- Journal d'audit durable, append-only ou protégé contre l'altération.
- Événements : authentification, autorisation refusée, import/export, sauvegarde/restauration, changement de rôle, configuration, action administrateur, incident.
- Chaque événement inclut timestamp UTC, identifiant d'instance, utilisateur, rôle, action, ressource technique, résultat et correlation_id.
- Aucun mot de passe, token, clé, IBAN complet, NIR, contenu de facture ou ligne bancaire dans les logs.
- Séparer audit métier, logs techniques et alertes de sécurité.
- Logs centralisés accessibles uniquement aux personnes autorisées ; rétention définie et documentée.
- Les erreurs visibles aux utilisateurs restent génériques ; détails techniques accessibles dans une console admin protégée, avec secrets et données personnelles expurgés.

### Sauvegarde et reprise
- Sauvegardes automatiques chiffrées, quotidiennes au minimum pendant les pilotes.
- Une copie séparée du système de production et une copie hors ligne ou immuable lorsque possible.
- RPO pilote cible : 24 heures maximum ; RTO cible : un jour ouvré, à confirmer contractuellement.
- Contrôle d'intégrité et restauration de test mensuelle au minimum.
- Un export client et une procédure de sortie/suppression documentés.
- Un succès de sauvegarde n'est jamais assimilé à une restauration réussie.

### Développement et chaîne de livraison
- Dépendances verrouillées avec versions et hashes ; Dependabot ou équivalent.
- SAST, SCA, secret scanning, tests, Bandit/Ruff, SBOM et vérification des licences.
- Actions CI épinglées par SHA lorsque possible ; permissions GitHub Actions minimales.
- Environnements test/staging/production séparés ; aucun secret de production en CI de test.
- Revue obligatoire des changements sensibles ; PR et CI verte avant fusion.
- Sauvegarde avant migration ; migrations réversibles ou procédure de restauration vérifiée.
- Test d'intrusion externe avant ouverture commerciale avec données sensibles.

## 4. Gouvernance opérationnelle

- Un registre des actifs, traitements, sous-traitants, risques et décisions.
- Un propriétaire produit et un propriétaire technique identifiés.
- Revue mensuelle des accès, dépendances, alertes et sauvegardes.
- Revue trimestrielle des risques et de la conservation des données.
- Registre des incidents et procédure de notification au client.
- Toute évolution de calcul financier comporte une définition, une hypothèse, un jeu de référence et un test de non-régression.
- Toute correction de données doit être traçable et ne jamais modifier silencieusement les montants importés.

## 5. Console Admin Ops et supervision de flotte

La console locale Admin Ops ne doit contrôler que l'installation sur laquelle elle est déployée. Elle peut exposer :
- état applicatif et environnement ;
- connectivité base et latence ;
- version et dépendances principales ;
- inventaire des catégories persistées par compte de lignes ;
- utilisateurs et rôles configurés ;
- historique des événements ;
- derniers états de sauvegarde et résultats des restaurations ;
- erreurs techniques expurgées et identifiants de corrélation ;
- export d'un paquet de diagnostic sans données métier.

Une future console centrale de flotte pourra agréger uniquement des métadonnées techniques explicitement autorisées : identifiant d'installation pseudonymisé, version, heartbeat, état de santé, version de schéma, statut du dernier backup, compteurs d'erreurs. Elle ne reçoit jamais les transactions, factures, salariés, documents, IBAN, NIR, noms de clients ou détails d'audit métier.

Toute télémétrie centrale doit être opt-in, chiffrée, authentifiée, documentée, désactivable et couverte par les engagements de traitement applicables. Aucune commande distante destructive ne doit être activée dans les pilotes.

## 6. Conditions de mise en service

Une installation ne reçoit pas de données réelles tant que :
1. le propriétaire et l'identifiant d'instance sont configurés ;
2. les comptes nominatifs et MFA administrateur sont opérationnels ;
3. la base et le stockage sont dédiés ;
4. l'isolation des secrets est vérifiée ;
5. les 13 catégories métier sont persistées et restaurables ;
6. une restauration complète a été exécutée et documentée ;
7. les journaux ne contiennent aucune donnée sensible ;
8. les tests d'accès et de permissions passent ;
9. le registre de traitement et les documents client sont prêts ;
10. les anomalies critiques et élevées sont fermées ou formellement acceptées.

## 7. Tableau de preuves

| Domaine | Preuve attendue | Statut initial |
|---|---|---|
| Instance dédiée | Inventaire infra + secrets séparés | À faire |
| MFA/OIDC | Tests de connexion et révocation | À faire |
| RBAC | Tests positifs/négatifs par rôle | Partiel |
| Chiffrement | Configuration fournisseur + test TLS | À vérifier |
| Persistance | Test aller-retour des 13 datasets | Bloquant |
| Sauvegarde | Restauration réelle documentée | Partiel |
| Audit | Tests d'intégrité, accès et rétention | Partiel |
| Logs sans secrets | Tests de redaction | À faire |
| CI sécurité | Rapport SAST/SCA/secrets/SBOM | Partiel |
| Incident response | Exercice de simulation | À faire |
| RGPD | Registre, DPA, durées, sous-traitants | À faire |
| Admin Ops | Tests d'accès, export diagnostic sans PII | Prototype |

