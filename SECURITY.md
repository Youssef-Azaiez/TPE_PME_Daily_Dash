# Sécurité et limites de traitement

## Classification

Prototype personnel pour tests sur données fictives. Ce dépôt n'est ni un SaaS sécurisé, ni un logiciel comptable, ni un outil de paie.

## Données

- Les données dans `data/` sont fictives.
- Aucun relevé bancaire réel, fichier RH, NIR, IBAN, bulletin de paie, document client ou secret ne doit être committé.
- Les fichiers importés depuis le navigateur sont transmis au serveur Streamlit qui exécute l'application, même si le traitement est effectué en mémoire.
- Pour des tests privés, privilégier une exécution locale sur un appareil maîtrisé. Ne pas importer des données appartenant à un employeur sans autorisation explicite.
- Les imports ne sont pas persistés dans une base métier ; cela ne signifie pas qu'ils ne sont pas transmis à l'hébergeur.

## Authentification actuelle

- PBKDF2-HMAC-SHA256 à 600 000 itérations pour les nouveaux hashes ; compatibilité avec les anciens hashes à 200 000.
- Comptes fictifs jamais actifs par défaut : activation explicite
  `APP_ENV=demo` ou `ALLOW_DEMO_USERS=true`, données fictives uniquement,
  avertissement affiché à la connexion.
- Sans comptes en secrets ni activation démo, le démarrage échoue
  (fail-closed), y compris en `APP_ENV=production`.
- Matrice de rôles : admin gestion complète (import/export, paramétrage,
  utilisateurs, sauvegarde/restauration, salariés, historique) ; user
  modules autorisés et gestion opérationnelle (import, validations,
  décisions), sans sauvegarde, restauration, export ni paramètres
  sensibles ; viewer consultation uniquement, aucune modification.
- Chaque opération sensible est contrôlée côté logique métier par une
  garde `require()` testée, pas seulement masquée dans l'interface.
- Le verrouillage et le journal sont conservés dans la session Streamlit : ils peuvent disparaître au redémarrage ou être contournés par une nouvelle session.
- Pas de MFA ni de fournisseur d'identité.

## Risques à traiter avant tout usage public

1. PostgreSQL avec isolation tenant testée contre les accès inter-organisations.
2. OIDC, MFA, récupération de compte et révocation de sessions.
3. Autorisations serveur sur chaque ressource.
4. Chiffrement au repos et en transit, gestion et rotation des clés.
5. Stockage objet privé, URLs signées, validation de contenu et antivirus.
6. Journal d'audit durable et protégé contre l'altération.
7. Rate limiting centralisé, surveillance et alertes.
8. Sauvegardes chiffrées et restauration testée.
9. Revue RGPD : finalités, minimisation, durées, sous-traitants, hébergement, transferts, droits et analyse d'impact si nécessaire.
10. Revue juridique et test d'intrusion indépendant.

## Calculs financiers

Les indicateurs et prévisions sont des aides à la décision, pas des soldes certifiés. Le solde d'ouverture est fourni manuellement et doit être cohérent avec les mouvements importés. Le rapprochement est heuristique et exige une validation humaine.

## Signalement

Signaler les vulnérabilités au mainteneur sans publier de données sensibles ni d'exploit opérationnel dans une issue publique.

## Limites des contrôles

- Paie : contrôles de cohérence indicatifs (SMIC, ratio net/brut), pas un
  calcul de paie réglementaire.
- IBAN/NIR : vérification des clés de contrôle uniquement, pas de
  l'existence du compte ni de l'identité.
- Indicateurs financiers : dépendent de la qualité des imports ; les
  prévisions sont des estimations avec hypothèses affichées, pas des
  soldes bancaires.
- Sauvegardes locales JSON : contiennent les données importées, à stocker
  comme des documents sensibles ; elles sont exclues de Git. Le
  chiffrement par mot de passe (PBKDF2-HMAC-SHA256 600 000 itérations,
  sel aléatoire, Fernet AES-128-CBC + HMAC via `cryptography`) est
  recommandé dès que la sauvegarde contient des données salariales ou
  bancaires réelles. Le mot de passe n'est ni stocké ni journalisé ;
  sa perte rend la sauvegarde chiffrée irrécupérable.

## Durcissement lot G (branche de stabilisation)

- Permissions granulaires par rôle : import et validations pour admin et
  user ; export (transactions, clients, fournisseurs, coûts), sauvegarde,
  restauration, paramètres, salariés et historique réservés à admin ;
  viewer en consultation seule, sans prévision ni données salariales dans
  le tableau de bord dirigeant. Chaque export, import et téléchargement
  vérifie la permission au moment de l'exécution (`require()`), et le
  bouton de téléchargement intégré aux tableaux est masqué hors admin.
- Purge complète de la session à la déconnexion et à l'expiration
  (30 minutes) : seule la clé du compteur anti-force-brute survit.
- Uploads validés sur taille, extension et signature de contenu
  (XLSX = archive ZIP, CSV = texte sans octet nul, sauvegarde = JSON),
  archive XLSX contrôlée (macros et liens externes refusés, taille
  décompressée bornée), dimensions de tableau bornées, et formules
  neutralisées dans tous les exports CSV/XLSX (injection de formule).
- Session revalidée à chaque passage contre les comptes configurés
  (compte supprimé ou rôle modifié = session invalidée), expiration
  d'inactivité 30 minutes et absolue 8 heures.
- Messages d'erreur sans détail technique ni secret ; les données
  dynamiques injectées en HTML sont échappées.
- `.venv/` et `venv/`, secrets, sauvegardes locales et fichiers de
  données sont exclus de Git par `.gitignore`.
- Contrôles IBAN/NIR : format et clés de contrôle uniquement, jamais une
  vérification d'identité ni de l'existence d'un compte.
- Charges patronales et coût employeur : estimations indicatives, pas
  des calculs de paie officiels.
- CI : workflow GitHub Actions actif sur `main` et les pull requests
  (compilation, Ruff, Bandit, pytest).
