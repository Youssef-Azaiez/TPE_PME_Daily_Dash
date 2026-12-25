# Authentification OIDC et MFA — implémentation initiale

## Décision

Daily Dash utilise l'authentification native Streamlit via OpenID Connect :
- `st.login()` pour lancer le flux ;
- `st.user` pour lire les claims ;
- `st.logout()` pour fermer la session.

Microsoft Entra ID est le fournisseur de première intégration (`OIDC_PROVIDER=microsoft`). Le résolveur reste compatible avec tout fournisseur OIDC supporté par Streamlit, sous réserve de claims compatibles. Google, Okta et Auth0 restent possibles par configuration.

Références officielles :
- https://docs.streamlit.io/develop/concepts/connections/authentication
- https://docs.streamlit.io/develop/api-reference/user/st.login
- https://docs.streamlit.io/develop/api-reference/user/st.user

## Configuration d'une installation

Dans le gestionnaire de secrets du déploiement, et jamais dans Git :

```toml
APP_ENV = "production"
AUTH_MODE = "oidc"
OIDC_PROVIDER = "microsoft"
DAILY_DASH_INSTANCE_ID = "client-01"
DAILY_DASH_VERSION = "1.0.0"
OIDC_EXPECTED_ISSUER = "https://login.microsoftonline.com/<TENANT_ID>/v2.0"
OIDC_ALLOWED_TENANTS = "<TENANT_ID>"

[auth]
redirect_uri = "https://<DOMAINE_CLIENT>/oauth2callback"
cookie_secret = "<SECRET_ALEATOIRE_LONG_ET_UNIQUE>"

[auth.microsoft]
client_id = "<CLIENT_ID>"
client_secret = "<CLIENT_SECRET>"
server_metadata_url = "https://login.microsoftonline.com/<TENANT_ID>/v2.0/.well-known/openid-configuration"

[oidc_roles]
# Clé = SHA-256 de issuer + caractère NUL + subject (sub).
# Valeur = rôle local explicitement attribué : admin, user ou viewer.
"<IDENTITY_SHA256>" = "admin"
```

Les marqueurs entre chevrons sont des placeholders, pas des valeurs à copier. Chaque installation possède son propre client OIDC, son secret, son cookie secret, son tenant/issuer autorisé et sa liste de rôles.

Calculer la clé de rôle sans enregistrer l'email :
```bash
python -c "from oidc_auth import identity_digest; print(identity_digest('https://login.microsoftonline.com/<TENANT_ID>/v2.0', '<SUBJECT_CLAIM>'))"
```

Ne pas utiliser l'adresse email comme identifiant d'autorisation. Le résolveur utilise `iss + sub`, vérifie les horodatages `iat/exp`, l'issuer attendu si configuré, le tenant autorisé et la présence d'un rôle explicite. Une identité non mappée est refusée. Aucun token n'est exposé à l'application.

## MFA et accès privilégiés

Le MFA est imposé dans la politique Microsoft Entra (Conditional Access ou politique équivalente), pas implémenté par un code MFA maison dans Daily Dash. Les administrateurs doivent être couverts par une politique MFA forte ; privilégier des méthodes résistantes au phishing quand disponibles. Vérifier la politique réellement appliquée dans le tenant du client avant l'ouverture de l'application.

## RBAC

OIDC authentifie l'identité, mais ne confère aucun rôle. Le mapping local `[oidc_roles]` attribue exclusivement :
- `admin` : administration de l'installation ;
- `user` : opérations métier autorisées ;
- `viewer` : lecture seule.

L'application principale et la console Admin Ops utilisent le même résolveur. La console reste accessible uniquement si le rôle calculé est exactement `admin`.

## Mode de transition

- `AUTH_MODE=oidc` active OIDC.
- `AUTH_MODE=password` conserve le login PBKDF2 historique pour le développement et les environnements de transition contrôlés.
- Une valeur inconnue échoue en mode fermé.
- Ne pas laisser `AUTH_MODE=password` sur une installation client de production.

## Limites et contrôles avant production

- Le MFA n'est pas activé automatiquement par le code : la politique doit être créée et vérifiée dans Entra.
- Les secrets OIDC ne sont pas créés par ce dépôt et ne doivent jamais être commités.
- Streamlit ne vérifie pas automatiquement toutes les règles d'expiration des ID tokens ; le résolveur vérifie `iat/exp` à chaque exécution, avec une tolérance limitée. La durée du cookie Streamlit et les sessions multi-onglets restent à traiter dans les contrôles d'exploitation.
- Logout OIDC termine la session courante ; les autres sessions Streamlit déjà ouvertes doivent être considérées séparément.
- OIDC ne remplace ni RBAC, ni audit, ni contrôle d'accès à la base.
- Ne pas activer `expose_tokens` sans besoin documenté et validation sécurité.
- Avant données réelles : tester login, logout, identité non mappée, mauvais tenant, mauvais issuer, jeton expiré, compte désactivé côté IdP, rôle retiré et accès Admin Ops.
