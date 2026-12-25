# Authentification OIDC et MFA — décision d'architecture

## Décision technique

Utiliser l'authentification native Streamlit via OpenID Connect :
- `st.login()` pour déléguer l'authentification ;
- `st.user` pour lire les claims d'identité ;
- `st.logout()` pour fermer la session.

La documentation Streamlit indique que cette intégration accepte les fournisseurs OIDC tels que Microsoft Entra ID, Google Identity, Okta et Auth0. Elle gère les mécanismes OIDC state/nonce. La configuration doit rester dans le gestionnaire de secrets, jamais dans Git.

Références :
- https://docs.streamlit.io/develop/concepts/connections/authentication
- https://docs.streamlit.io/develop/api-reference/user/st.login
- https://docs.streamlit.io/develop/api-reference/user/st.user

## Authentification ≠ autorisation

OIDC identifie une personne, mais ne lui attribue pas automatiquement les droits métier. Le mapping vers les rôles Daily Dash doit rester explicite et fail-closed :
- admin : administration de l'installation ;
- user : opérations métier autorisées ;
- viewer : lecture seule.

L'adresse email seule n'est pas une preuve suffisante d'autorisation. Le mapping doit utiliser une identité stable (issuer + subject) ou un identifiant de groupe validé, avec liste d'accès autorisée par le client. Tout compte absent/inconnu est refusé.

## MFA

Le MFA est imposé dans la politique du fournisseur d'identité (par exemple Microsoft Entra Conditional Access ou politique équivalente), pas codé dans l'application. Les comptes privilégiés doivent être protégés par MFA résistant au phishing si le fournisseur et le contexte le permettent.

## Phasage d'implémentation

1. Choisir le fournisseur avec le client (Entra ID si environnement Microsoft 365 déjà administré ; sinon Google Workspace/Identity ou autre OIDC).
2. Créer une application OIDC distincte pour chaque installation, avec redirect URI exacte et secrets indépendants.
3. Ajouter `streamlit[auth]` (Authlib requis par Streamlit) et tester la version résolue en CI.
4. Implémenter une couche `identity_provider` qui transforme les claims OIDC en identité stable ; ne jamais exposer les tokens.
5. Implémenter un mapping local des rôles et une liste d'accès autorisée ; aucun rôle par défaut.
6. Remplacer progressivement le login PBKDF2 de l'app et de la console Admin Ops ; conserver un mode de secours uniquement pour développement local.
7. Ajouter tests d'accès refusé, compte supprimé, rôle modifié, issuer incorrect, session expirée, logout et redirection.
8. Activer MFA côté IdP, vérifier les journaux d'authentification et documenter la procédure de récupération.

## Bloqueurs avant implémentation

Le choix de fournisseur n'est pas encore confirmé. Ne pas coder une intégration spécifique ou créer des clients OAuth sans décision. Les secrets, redirect URI et politiques MFA sont propres à chaque client.

## Risques à traiter

- Streamlit précise que les horodatages d'émission et d'expiration des ID tokens ne sont pas automatiquement contrôlés pour toutes les règles métier : prévoir une politique de durée de session et une vérification explicite.
- La déconnexion locale ne garantit pas la déconnexion globale de tous les onglets déjà ouverts.
- OIDC ne remplace ni RBAC, ni audit, ni contrôle d'accès à la base.
- Ne pas activer `expose_tokens` sauf besoin documenté et validé.
