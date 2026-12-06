# Passation

## 6 décembre 2026 — Audit du dépôt

- Périmètre retenu : la copie de travail de `factorio-learning-environment`, sur `main` à partir de `e2a829d2`. Le dépôt contenait déjà des modifications locales au début de l’audit.
- La première consultation de Graphify a constaté l’absence d’un index local. Aucun fichier de passation n’était présent.
- Graphify a ensuite indexé 775 fichiers de code. La requête sur la CLI, l’instance Factorio et l’environnement Gym a guidé la revue des chemins d’exécution. Le graphe local compte 8 519 nœuds et 19 493 liens. Trois fichiers ont fait l’objet d’une extraction incomplète.
- Les quatre tests unitaires de sérialisation passent avec Python 3.13.17. La compilation des 546 fichiers Python suivis a relevé cinq erreurs de syntaxe dans la copie de travail.
- Les cinq fichiers en erreur compilent dans `e2a829d2`. La commande `python -m fle --help` confirme un échec avant le démarrage de la CLI.
- Une sélection de tests hors serveur donne 34 succès, trois échecs et deux erreurs de collecte. Le rapport et la vue arborescente Graphify ont été générés dans `graphify-out`.
- Les 20 tests de `tests/actions/test_get_entities.py` passent sur un conteneur Factorio 2.0.73 jetable. Un contrôle ciblé confirme la perte de variables Python ordinaires lors de la capture d’un instantané.
- Les vérifications d’import isolent des blocages dans Gym, l’intégration A2A, MCP et le chargement de la configuration des clés. `node --check` détecte aussi une erreur de syntaxe dans le script du site documentaire.
- Les prochaines corrections à traiter concernent le démarrage de la CLI et des interfaces, la conservation de l’état du jeu et le calcul des scores d’évaluation. La revue des configurations de déploiement est restée statique.
