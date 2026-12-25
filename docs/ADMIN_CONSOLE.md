# Admin Ops — Console de supervision Daily Dash

## 1. Deux niveaux de contrôle

### Console locale par installation
La console Admin Ops accompagne chaque instance privée. Elle permet au propriétaire technique de vérifier l'environnement, la base, la version, les comptes et rôles, les compteurs de persistance, l'historique et un diagnostic exportable.

Le prototype actuel est lancé séparément :
```bash
streamlit run admin_console.py --server.port 8502
```

Accès réservé au rôle `admin` de l'installation. Il ne remplace pas un bastion d'administration ni un fournisseur d'identité MFA.

### Console centrale de flotte (phase ultérieure)
Un portail opérateur central sera nécessaire pour superviser les 3–4 installations depuis un seul endroit. Il ne doit pas se connecter aux bases clients ni recevoir de données métier.

Télémétrie minimale autorisée, avec opt-in :
- identifiant d'instance pseudonymisé ;
- version applicative et version de schéma ;
- heartbeat et état de santé ;
- état/âge de la dernière sauvegarde ;
- compteurs d'erreurs par code ;
- disponibilité et latence agrégée.

Jamais : transactions, factures, salariés, documents, noms de clients, IBAN/NIR, contenu d'audit métier, mots de passe ou clés.

## 2. Écrans requis

| Écran | Informations |
|---|---|
| Vue d'ensemble | santé, environnement, version, dernière activité |
| Installations | identifiant, version, statut, heartbeat, statut backup |
| Accès | comptes et rôles, MFA, sessions, révocations |
| Données | datasets attendus, lignes, fraîcheur, rejets, cohérence |
| Sauvegardes | dernière réussite, intégrité, dernière restauration testée |
| Historique | actions utilisateur et administrateur, UTC, résultat |
| Debug | erreurs expurgées, correlation_id, durée, module, version |
| Sécurité | dépendances, alertes, configuration, derniers contrôles |
| Releases | version déployée, migration, rollback, CI |
| Support | paquet diagnostic minimisé, ticket, consentement |

## 3. Contrôles critiques

- Les actions destructives sont désactivées par défaut.
- Les opérations de support sont nominatives, justifiées et journalisées.
- Les logs bruts ne sont jamais exposés au client ni envoyés au plan central.
- Les erreurs affichées sont corrélables via un identifiant technique.
- Les données métier ne sont pas incluses dans les bundles de diagnostic.
- Les vues sont protégées côté serveur, pas seulement cachées dans l'interface.

## 4. Limites du prototype

La première version locale affiche la connectivité DB, l'environnement, les versions, les comptes/rôles, les compteurs présents dans l'état sauvegardé, l'historique disponible et un export de métadonnées. Elle ne réalise pas encore :
- la restauration complète des 13 catégories depuis PostgreSQL ;
- la gestion OIDC/MFA ;
- la révocation centralisée des sessions ;
- la collecte de logs applicatifs structurés ;
- la supervision de plusieurs installations ;
- l'exécution distante de commandes ;
- la validation de sauvegardes par restauration.

Ne pas présenter ces fonctions comme disponibles tant qu'elles ne sont pas implémentées et testées.
