# Provisionnement d'une installation PME dédiée

## Principe non négociable

Chaque entreprise cliente reçoit une installation indépendante. Aucun identifiant d'entreprise ne doit être ajouté dans une base mutualisée pour simuler l'isolation : l'isolation est obtenue par séparation des ressources.

Pour chaque client, créer et documenter :
- un déploiement applicatif distinct ;
- un projet/base PostgreSQL-Supabase distincts ;
- des secrets propres à cette installation ;
- un identifiant `DAILY_DASH_INSTANCE_ID` unique ;
- un domaine et une configuration TLS propres ;
- un responsable client et un compte administrateur nominatif ;
- une politique de sauvegarde et une procédure de restauration testée.

## Variables obligatoires

| Variable | Règle |
|---|---|
| `APP_ENV` | `production` |
| `DAILY_DASH_INSTANCE_ID` | 3–63 caractères, minuscules, chiffres et tirets |
| `DAILY_DASH_VERSION` | version immuable déployée |\n| `AUTH_MODE` | `oidc` obligatoire en production |\n| `OIDC_PROVIDER` | nom du fournisseur configuré, `microsoft` pour Entra ID |\n| `OIDC_EXPECTED_ISSUER` | issuer HTTPS exact du tenant |\n| `OIDC_ALLOWED_TENANTS` | liste explicite des tenants autorisés |\n| `[auth]` et `[auth.<provider>]` | redirect URI HTTPS, cookie secret fort et client OIDC |\n| `[oidc_roles]` | mapping explicite des identités vers admin/user/viewer |
| `SUPABASE_URL` | URL HTTPS du projet dédié |
| `SUPABASE_KEY` | clé gardée dans le gestionnaire de secrets du déploiement |
| `[users]` | comptes nominatifs, mots de passe hachés uniquement tant que l'ancien mode reste actif |

Ne jamais committer `.streamlit/secrets.toml`, les clés Supabase, les mots de passe, les fichiers de données ou les sauvegardes.

## Préflight avant ouverture

Depuis l'environnement du déploiement, exécuter :

```bash
python scripts/preflight_instance.py
```

Le contrôle échoue si l'environnement n'est pas production, si l'identifiant ou la version manque, si les comptes de démonstration sont activés, si OIDC/issuer/tenant/mapping de rôles ne sont pas configurés ou si la configuration Supabase HTTPS est absente. Il n'effectue aucune écriture ni migration SQL.

Ce contrôle confirme la présence de la configuration, pas que la base est réellement dédiée. Cette dernière preuve doit être enregistrée dans le dossier d'exploitation du client : projet Supabase distinct, URL/projet vérifié par l'opérateur, accès restreints, sauvegarde et test de restauration.

## Matrice des quatre premières installations

| Installation | Identifiant | Projet DB | Déploiement | Statut |
|---|---|---|---|---|
| Interne / pilote | `internal-pilot` | projet dédié | instance dédiée | à provisionner |
| Client 1 | `client-01` | projet dédié #1 | instance dédiée #1 | à provisionner |
| Client 2 | `client-02` | projet dédié #2 | instance dédiée #2 | à provisionner |
| Client 3 | `client-03` | projet dédié #3 | instance dédiée #3 | à provisionner |

Les noms ci-dessus sont des exemples de convention, pas des ressources déjà créées.

## Contrôles de sortie obligatoires

- [ ] préflight valide ;
- [ ] TLS actif et redirection HTTPS vérifiée ;
- [ ] MFA activé chez le fournisseur d'identité ;
- [ ] comptes nominatifs et rôles validés ;
- [ ] accès public de démonstration désactivé ;
- [ ] sauvegarde chiffrée, copie isolée et restauration testée ;
- [ ] journaux UTC, expurgés, avec rétention documentée ;
- [ ] données fictives remplacées seulement après validation du pilote ;
- [ ] contrat de support, sous-traitance et responsabilités RGPD validés.

## Limites

Le préflight ne prouve ni l'isolation effective, ni la sécurité du fournisseur, ni la restauration. Aucun schéma distant n'est modifié par ce script. Les migrations éventuelles restent une opération séparée, revue et autorisée explicitement.
