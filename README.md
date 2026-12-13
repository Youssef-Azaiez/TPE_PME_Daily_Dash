# PME Pilot — Dashboard de trésorerie et de pilotage BTP

Prototype personnel de démonstration destiné à tester des flux de trésorerie, le recouvrement et des indicateurs de gestion de PME, avec des jeux de données fictifs.

> **Statut : prototype personnel / environnement de test. Pas un logiciel comptable, pas un moteur de paie et pas un service public prêt à accueillir des données réelles.**

## Fonctionnalités présentes

- Import CSV/XLSX et reconnaissance de colonnes.
- Catégorisation configurable, analyse des encaissements/décaissements et consolidation multi-comptes.
- Solde d'ouverture explicite ajouté aux mouvements importés.
- Prévisions indicatives à 30/60/90 jours et sur 13 semaines, scénarios de retard client et de variation des encaissements.
- Exclusion des mouvements catégorisés « Salaires et charges sociales » de la moyenne historique lorsque la paie est ajoutée séparément.
- Import de factures avec statuts normalisés : « impayée » n'est pas confondue avec « payée ».
- Montant restant dû calculé si une colonne « montant réglé » est fournie.
- Rapprochement simple par montant et nom du client : résultat indicatif, validation humaine requise.
- Relances textuelles non envoyées automatiquement.
- Contrôles RH indicatifs et exemples fictifs de chantiers, cautions, achats, documents et échéances.

## Données et confidentialité

- Les fichiers du dossier `data/` sont fictifs.
- Ne commitez jamais de relevés réels, IBAN, NIR, bulletins de paie, factures réelles, documents clients ou secrets.
- Un fichier importé dans une application Streamlit hébergée est transmis au serveur qui exécute l'application, même si le traitement est effectué en mémoire.
- Pour tester avec des données personnelles, privilégiez une exécution locale sur un appareil maîtrisé et des fichiers expurgés. Ne réutilisez pas les données d'un employeur sans autorisation explicite.
- L'absence de persistance en base ne signifie pas absence de transmission à l'hébergeur.

## Lancement local simplifié (Windows)

Depuis PowerShell, après avoir cloné le dépôt et choisi la branche de travail :

```powershell
.\run_local.ps1
```

Le script crée l'environnement virtuel s'il manque, installe les dépendances puis lance Streamlit en mode développement. Pour ne pas réinstaller les dépendances à chaque fois : ` .\run_local.ps1 -SkipInstall `.

## Lancer localement en mode démonstration

PowerShell :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
$env:APP_ENV = "development"
streamlit run app.py
```

Comptes fictifs : `admin / admin-demo`, `user / user-demo`, `viewer / viewer-demo`. Ne déployez pas le mode développement sur une instance publique.

## Garde-fou production

Définissez `APP_ENV=production` et configurez les comptes dans les secrets Streamlit. Exemple :

```toml
[users.admin]
password_hash = "pbkdf2_sha256$600000$<salt-hex>$<digest-hex>"
role = "admin"
```

Le hash doit être généré avec `auth.hash_password`, jamais écrit en clair dans le dépôt. Cette authentification minimale ne rend pas l'application prête à la production : MFA, stockage persistant, isolation des organisations, journalisation durable, gestion des sessions et revue de sécurité restent à implémenter.

## Tests et qualité

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m compileall -q .
ruff check core.py auth.py tests
pytest -q
bandit -q -r auth.py core.py -ll -s B105
```

GitHub Actions exécute compilation, lint, tests et analyse statique sur les branches de travail et les Pull Requests vers `main`.

## Structure

| Fichier | Rôle |
|---|---|
| `app.py` | Interface Streamlit |
| `core.py` | Calculs métier |
| `auth.py` | Authentification minimale et rôles |
| `demo_pilotage.py` | Jeux de démonstration fictifs |
| `data/` | Jeux de données fictifs |
| `tests/test_core.py` | Tests unitaires et régressions |
| `SECURITY.md` | Modèle de menace et limites |
| `docs/PUBLIC_RELEASE_CHECKLIST.md` | Conditions avant ouverture publique |

## Modules opérationnels locaux

- Répertoires clients et fournisseurs : import CSV/XLSX, contrôle des emails et doublons potentiels, export CSV.
- Contrôle des coûts par chantier : budget, engagements, factures fournisseurs, paiements, reste à payer et écart budgétaire.
- Les répertoires importés sont traités en mémoire. Les exports sont déclenchés explicitement par téléchargement ; aucune persistance automatique n'est mise en place.
- Les marges affichées sont des estimations de pilotage fondées sur le marché et le budget de coûts, pas des marges comptables certifiées.

## Limites connues

1. Pas de base de données ni de persistance multi-utilisateur.
2. Pas d'isolation multi-tenant : plusieurs entreprises ne doivent pas utiliser cette version comme un SaaS.
3. Pas de connexion bancaire automatique ni d'API bancaire.
4. Le solde d'ouverture est saisi manuellement et n'est pas vérifié auprès de la banque.
5. Les prévisions sont des estimations et doivent être validées.
6. Le rapprochement est heuristique et peut manquer des paiements partiels.
7. Le module RH est indicatif, non destiné à la paie ni au traitement de NIR en production.
8. Les modules documentaires BTP reposent encore sur des exemples en mémoire.
9. Le journal d'audit et la limitation de tentatives sont liés à la session.
10. Pas de MFA, de chiffrement applicatif des fichiers, de sauvegardes ni de procédure de restauration.

Voir [la checklist avant ouverture publique](docs/PUBLIC_RELEASE_CHECKLIST.md).

Projet personnel — Youssef Azaiez.
