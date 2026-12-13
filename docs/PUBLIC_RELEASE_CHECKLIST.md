# Checklist avant ouverture publique

Les éléments non cochés ne sont pas considérés comme implémentés.

## Produit et données
- [ ] Définir les cas d'usage et catégories de données autorisées.
- [ ] Persister les chantiers, achats, cautions et dossiers documentaires.
- [ ] Modéliser organisations, utilisateurs, comptes, transactions, factures, chantiers et documents.
- [ ] Définir export, suppression, rétention et traçabilité.
- [ ] Créer des jeux synthétiques reproductibles sans données réelles.

## Finance
- [ ] Réconcilier le solde d'ouverture avec un relevé de référence.
- [ ] Tester transferts internes, doublons, rejets, remboursements et dates de valeur.
- [ ] Prendre en charge paiements partiels, avoirs et références de facture.
- [ ] Séparer flux récurrents estimés et échéances certaines.
- [ ] Documenter les hypothèses et faire valider les calculs par un professionnel.

## Sécurité
- [ ] OIDC et MFA.
- [ ] Isolation multi-tenant testée contre les accès horizontaux et verticaux.
- [ ] Contrôle d'accès serveur sur chaque objet.
- [ ] Chiffrement en transit et au repos, gestion et rotation des clés.
- [ ] Limites de fichiers, validation de contenu et antivirus.
- [ ] Journal d'audit persistant et centralisé.
- [ ] Sauvegardes chiffrées et restauration testée.
- [ ] Tests SAST, dépendances, secrets, DAST et test d'intrusion.
- [ ] Procédure de réponse aux incidents.

## Exploitation et conformité
- [ ] Évaluer hébergement et sous-traitants.
- [ ] Registre des traitements et contrats de sous-traitance.
- [ ] Politique de confidentialité, CGU et politique de conservation.
- [ ] Processus d'exercice des droits RGPD.
- [ ] Supervision, alertes, disponibilité et support.
- [ ] Plan de migration et de retour arrière.
- [ ] Revue juridique et sécurité indépendante.

## Publication
- [ ] Secrets absents de Git et rotation effectuée.
- [ ] Démonstration isolée des environnements réels.
- [ ] Documentation des limites et des données traitées.
- [ ] CI verte et version taguée.
- [ ] Validation explicite du propriétaire avant déploiement public.
