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

## 6 décembre 2026 — Corrections après audit

- Passation relue et Graphify consulté sur les entrées de la CLI, de Gym et de Factorio. La copie de travail part de `80c21318`, avec 43 fichiers déjà modifiés et aucun changement indexé.
- Les cinq expressions Python invalides, l’import Tenacity des exemples et l’accolade du site ont été corrigés. La découverte locale renvoie une structure cohérente en l’absence de conteneurs.
- La CLI passe par le gestionnaire Docker Python. Le guide et la CI utilisent le parcours Inspect et Python 3.12. RCON est lié à la boucle locale en Docker et exige un réseau d’administration et une référence Secrets Manager sur AWS.
- Le cluster jetable a démarré via la CLI sur `127.0.0.1`. L’authentification avec un mot de passe configuré et la préservation du fichier de mods ont été vérifiées. Le parcours MCP a conservé un coffre, le personnage, l’inventaire et l’état de pause de la partie existante.
- Le lot Inspect en sandbox transmet la tâche par échantillon. L’image `fle-sandbox:0.4.8` force la construction de la version compatible au premier lancement. Les dépendances de rapport des séries sont dans l’extra `eval`.
- La restauration d’un coffre à 520 cases et de variables Python a été vérifiée sur Factorio 2.0.73. `gym.make("iron_ore_throughput")` accepte désormais une action sous forme de dictionnaire. Les tests ciblés de MCP, A2A et Inspect passent avec les deux générations de dépendances vérifiées.
- Le point d’entrée de la tâche ECS a été démarré localement avec un secret de test. Le déploiement CloudFormation n’a pas été exécuté.
- Les deux essais Inspect via la CLI ont abouti avec un modèle simulé et un seul serveur. Les métriques affichent séparément le quota atteint et sa proportion. La suite ciblée donne 95 réussites, dont 21 sur Factorio. Les tests des protocoles requérant l’extra MCP ont aussi été exécutés dans les environnements compatibles.
- Le paquet a été construit à partir du contenu indexé. Ruff et le contrôle de syntaxe JavaScript passent. Le serveur jetable a été arrêté. La carte Graphify locale contient 8 594 nœuds et 19 529 liens. Le commit conserve la plage de versions du manifeste publié et y applique les corrections de dépendances nécessaires.
