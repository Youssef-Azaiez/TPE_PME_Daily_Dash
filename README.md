# 💰 Dashboard de trésorerie PME

Application Streamlit qui transforme un export bancaire Excel ou CSV en
tableau de bord de trésorerie lisible en 30 secondes : encaissements,
décaissements, solde net, flux mensuels, catégories de charges et
principales contreparties.

**▶️ Démonstration en ligne : https://dashboard-tresorerie-pme.streamlit.app/**

Conçu à partir d'un besoin réel de gestion administrative et financière
en PME : suivre la trésorerie sans retraiter l'export bancaire à la main
dans Excel chaque mois.

## Fonctionnalités

- **Import flexible** : exports Excel (.xlsx, .xls) et CSV, colonnes
  reconnues automatiquement (contrepartie, montant, date), y compris
  les exports de type Qonto.
- **Catégorisation automatique** par règles de mots-clés modifiables dans
  [`rules.json`](rules.json) : salaires et charges sociales, impôts,
  loyer, transport, assurances, énergie et télécoms, sous-traitance…
- **Indicateurs clés** : total encaissé, total décaissé, solde net,
  nombre d'opérations, sur la période et les catégories choisies.
- **Flux mensuels** : encaissements et décaissements par mois, avec
  courbe de solde cumulé.
- **Analyse par catégorie et par contrepartie**, export Excel de la
  sélection filtrée.
- **Prévision de trésorerie** à 30/60/90 jours à partir du flux net
  moyen des 3 derniers mois.
- **Charges récurrentes** détectées automatiquement, avec écart du
  dernier mois par rapport à la moyenne mensuelle.
- **Opérations inhabituelles** signalées (montant supérieur à 3 fois
  la médiane de leur catégorie).
- **Suivi des impayés** : import des factures clients, montant en
  retard, impayés par client, échéances des 30 prochains jours.
- **Prévision intégrant les échéances connues** : les factures à
  échoir s'ajoutent au flux moyen projeté.
- **Multi-comptes** : consolidation de plusieurs exports bancaires
  en une seule vue.
- **Rapprochement automatique** factures / encaissements bancaires
  (montant et client), les factures retrouvées sortent des impayés.
- **Relances clients générées automatiquement**, une lettre par
  client en retard, ton adapté à l'ancienneté de la dette
  (courtoise, ferme, mise en demeure), téléchargeable.
- **Prévision glissante sur 13 semaines avec scénarios** : retard de
  paiement client, variation d'activité, alerte si le solde projeté
  devient négatif — le standard des outils payants de cash management.
- **Indicateurs de santé** : autonomie de trésorerie (runway en mois),
  retard moyen de paiement, variations vs la période précédente.
- **Connexion sécurisée et droits d'accès par rôle** : viewer
  (consultation du tableau de bord), user (+ prévision, impayés et
  relances), admin (+ fiches salariés). Mots de passe hachés en
  PBKDF2, comptes définis dans les secrets, jamais dans le code.
  Comptes de démonstration : `admin / admin-demo`,
  `user / user-demo`, `viewer / viewer-demo`.
- **Fiches salariés (admin uniquement)** : effectif, masse salariale,
  coût employeur estimé, et **contrôle automatique des données** :
  salaire inférieur au SMIC, ratio net/brut inhabituel, net supérieur
  au brut, NIR invalide (clé de contrôle) ou en double, IBAN invalide,
  contrat terminé encore dans l'effectif. NIR et IBAN sont masqués à
  l'affichage.
- **Paie intégrée à la prévision** : le coût employeur mensuel est
  programmé dans la prévision à 13 semaines, avec alertes RH (fins de
  contrat proches, périodes d'essai à confirmer).
- **Mode dirigeant** : l'essentiel en 10 secondes — solde, autonomie,
  solde projeté à 13 semaines, prochaine paie, plus gros impayé, alertes.
- **Plan de recouvrement** : prochaine action par client selon
  l'ancienneté de la dette, de la relance courtoise au contentieux.
- **Trésorerie par chantier** (BTP) : reste à facturer, reste à
  encaisser, retenues de garantie, trésorerie bloquée par affaire.
- **Import intelligent** : reconnaissance automatique des colonnes des
  fichiers importés, rapport affiché à l'utilisateur.
- **Mode démonstration** intégré, avec 212 transactions, 18 factures et 8 fiches salariés
  entièrement fictifs sur 12 mois, pour tester sans données réelles.

## Confidentialité

Aucune donnée d'entreprise réelle dans ce dépôt. Les règles de
catégorisation sont génériques et les données de démonstration sont
fictives. L'application traite le fichier importé dans la session de
l'utilisateur, sans envoi à un service tiers.

## Lancer en local

```bash
pip install -r requirements.txt
streamlit run app.py
```

Puis cliquez sur « Lancer la démonstration » ou importez votre export.

## Tests

```bash
pip install pytest
pytest tests -q
```

La logique métier (catégorisation, nettoyage, indicateurs, flux
mensuels) est isolée dans [`core.py`](core.py) et testée
indépendamment de l'interface.

## Structure

| Fichier | Rôle |
|---|---|
| `app.py` | Interface Streamlit |
| `core.py` | Logique métier testable |
| `rules.json` | Règles de catégorisation modifiables |
| `data/demo_transactions.csv` | Données fictives de démonstration |
| `tests/test_core.py` | Tests unitaires |

## Pistes d'évolution

- Rapprochement avec les factures clients et suivi des impayés
- Prévision affinée intégrant les échéances connues (factures à échoir)
- Import multi-comptes et consolidation

---

Projet personnel de Youssef Azaiez — gestion administrative et
financière, back-office et systèmes d'information.
