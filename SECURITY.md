# Sécurité, confidentialité et gouvernance

## Modèle de données

- Aucune donnée réelle dans ce dépôt : démonstration 100 % fictive.
- Les fichiers importés (banque, factures, salariés) sont traités en
  mémoire, dans la session de l'utilisateur uniquement. Rien n'est
  stocké sur disque, rien n'est transmis à un service tiers.
- NIR et IBAN sont masqués à l'affichage et ne sont jamais journalisés.

## Authentification et droits

- Mots de passe hachés en PBKDF2-HMAC-SHA256 (200 000 itérations, sel
  aléatoire), jamais en clair dans le code.
- Comptes définis dans les secrets Streamlit en production ; les
  comptes de démonstration publics ne donnent accès qu'aux données
  fictives et doivent être désactivés dès que des secrets sont définis.
- Trois rôles au moindre privilège : viewer (consultation), user
  (+ prévision, impayés, relances, export), admin (+ fiches salariés,
  journal d'audit).
- Verrouillage après 5 échecs de connexion (5 minutes), expiration de
  session après 30 minutes d'inactivité, journal d'audit de session
  visible par l'admin.

## Limites connues (honnêteté)

- Pas de double authentification (2FA) : à ajouter avant tout usage
  avec des données réelles sensibles.
- Pas de journalisation persistante ni d'alerte en cas d'intrusion :
  le journal est limité à la session.
- Hébergement Streamlit Community Cloud : adapté à la démonstration,
  pas à des données RH réelles. Pour un usage réel : hébergement
  maîtrisé (UE), base de données chiffrée, sauvegardes, DPO/RGPD.
- Dépendances Python mises à jour via Dependabot (hebdomadaire).

## Gouvernance

- Toute évolution passe par des tests unitaires avant publication.
- Aucune donnée personnelle réelle ne doit être committée : le
  .gitignore exclut les fichiers Excel et les secrets.
- En cas de faille découverte : corriger, publier, puis documenter ici.
