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

## 11 décembre 2026 — Audit de reprise

- Passation relue. La première requête Graphify s’est terminée avec un code 1 et une sortie vide. Un index local est présent.
- L’audit couvre `factorio-learning-environment`, dont `main` pointe sur `6ea4de0b`. La copie de travail contient 33 fichiers suivis déjà modifiés et un répertoire `graphify-out` non suivi.
- La requête Graphify a abouti avec `python -X utf8 -m graphify query`. Les entrées Factorio, Gym et Inspect ont servi à répartir la revue avec les parcours CLI, déploiement et données.
- La venv Python 3.13.17 passe `uv pip check`. Le contrôle du verrou local signale un écart avec le manifeste de travail. Le moteur Docker Linux est arrêté au premier contrôle.
- La compilation couvre 550 fichiers Python suivis, sans erreur de syntaxe. L’aide de la CLI s’ouvre. La suite `tests/unit` donne 19 réussites et quatre tests ignorés dans la venv de travail.
- `graphify update` a revérifié les sources et régénéré la vue des communautés. La topologie reste à 8 594 nœuds.
- L’installation des dépendances dans un environnement isolé avec l’extra MCP permet d’exécuter les 23 tests unitaires. Tous passent. La roue se construit, et le contrôle depuis son contenu confirme que la CLI ne trouve pas le contexte Docker lors du premier lancement sandbox.
- La vue arborescente Graphify a été régénérée. Docker Desktop a été démarré pour les essais, avec deux serveurs Factorio 2.0.73 dans le projet Compose jetable `fle-audit-4d19e8`.
- Les revues ciblées ont confirmé sur des doubles les problèmes de reprise de conversation, de sélection des solveurs Inspect, de décodage RCON concurrent et d’import de plusieurs scripts de données et de recherche.
- Sur Factorio 2.0.73, la restauration a perdu 500 unités d’eau et un module de vitesse pourtant présents dans l’instantané. La lecture de l’observation Gym sans recherche active a échoué sur la valeur de progression.
- La sélection d’intégration a donné 28 réussites et un échec sur la production du four. L’échec se reproduit seul. Lors d’un essai instrumenté, `sleep(5)` a comptabilisé 300 ticks tandis que Factorio en a exécuté 130. Le four a ensuite produit trois plaques.
- Une évaluation Inspect via la CLI, avec un modèle simulé et un échantillon, a produit son résultat. Un dépôt MCP temporaire a confirmé que la restauration laisse les fichiers modifiés en place et que l’annulation après réouverture peut sauter le commit précédent.
- Le rapport priorise la fidélité des instantanés, l’attente en ticks réels, le décodage concurrent et la validité des scores. Deux observations secondaires concernent les durées `sleep` absentes des journaux Inspect et les guides marqués comme traités après un délai d’attente du modèle.
- La revue AWS et PostgreSQL est restée statique. Les deux serveurs et leur réseau ont été retirés et Docker Desktop a été arrêté. La politique d’exécution a refusé la suppression récursive du répertoire temporaire d’audit.
- L’index Graphify local vérifié compte 8 594 nœuds et 19 529 liens. Ses vues locale et arborescente sont à jour sur les sources auditées. La passation constitue le changement de cet audit à publier.

## 11 décembre 2026 — Corrections de l’audit de reprise

- Passation relue et Graphify consulté sur la simulation, Gym, Inspect, MCP et la reprise des trajectoires. Les corrections partent de `dd8858e7`. Les 33 modifications locales de départ ont été relevées pour préserver le travail en cours pendant la préparation des commits.
- Les lots simulation, Inspect et données/recherche avancent en parallèle. Deux serveurs Factorio 2.0.73 ont démarré dans un projet Compose jetable. Les premiers essais Gym confirment la progression vide, l’application conditionnelle de la pénalité et l’attente en ticks réels.
- La reprise conserve désormais les conversations et distingue les processus en base. L’écriture SQLite utilise une transaction, des tentatives bornées et une mise à niveau du schéma existant. MCP restaure le contenu des fichiers avant de déplacer la référence. Le classement affiche les données des soumissions sous forme de texte.
- Les neuf tests ciblés sur la persistance et les protocoles passent avec l’extra MCP. Un PostgreSQL 16 jetable a vérifié le filtrage des sauvegardes par processus et par agent sur le schéma par défaut. Un contrôle DOM vérifie les neuf cellules du classement avec des caractères spéciaux dans un libellé.
- Un essai Factorio restaure le réservoir historique, un second compartiment de fluide et les modules de l’assembleur et du laboratoire. Deux évaluations Inspect simulées du même type ont produit deux exports VQA distincts.
- Inspect rejette les solveurs incompatibles avec la tâche et conserve le serveur réservé jusqu’à la fin d’une opération interrompue. Une trajectoire hôte et une trajectoire sandbox ont enregistré une durée de sommeil positive. L’image `fle-sandbox:0.4.8-2` a été construite depuis la roue installée hors dépôt.
- Les premiers tours Beam et MCTS ont été vérifiés avec des doubles. Beam respecte son budget et reprend au dernier niveau enregistré. La classification des modèles est partagée. Les appels SDK des plans ont été rétablis et le collecteur conserve les guides à réessayer après un délai d’attente. La suite unitaire intermédiaire donne 52 réussites.
- Les instantanés de four actuels et historiques préservent le combustible en cours, le stock, la chaleur et l’énergie restante. Les tests d’attente ont été regroupés autour du nombre de ticks réellement exécutés.
- À deux travailleurs sur Factorio 2.0.73, 72 cas d’intégration passent. Deux assertions historiques sur les déplacements produisent les mêmes écarts chiffrés sur `dd8858e7`. Le test du four relevé lors de l’audit passe.
- Les 59 tests unitaires passent sur une archive du contenu indexé, sous Python 3.12 avec les extras MCP et évaluation. La roue a été construite à partir de cette archive. Les 10 tests des protocoles et de la persistance passent aussi sous Python 3.13 avec l’autre génération de FastMCP. Ruff passe sur les fichiers Python indexés.
- La carte Graphify et sa vue arborescente ont été régénérées avec 8 678 nœuds et 19 915 liens. Les conteneurs jetables ont été retirés et Docker Desktop a été arrêté. Le contrôle automatique a bloqué la suppression récursive d’un répertoire temporaire du premier test de roue.

## 11 décembre 2026 — Publication des modifications restantes

- Passation relue et Graphify consulté. Après `faefb5d1`, 30 fichiers de code ou de configuration restent modifiés et les sorties Graphify sont présentes localement. Le lot restant est vérifié avant publication.
- Les appels incompatibles dans les scripts ont été rétablis, le calcul UCT est isolé de NumPy global et le profil Claude utilise `claude-sonnet-4-6`. La documentation d’installation indique Python 3.12 et 3.13 conformément au manifeste.
- Les 59 tests unitaires passent sous Python 3.12 avec les dépendances mises à jour. Ruff passe sur les fichiers modifiés. La construction de l’archive source et de la roue confirme leur plage Python et l’exclusion des sorties Graphify.
- Les vues et l’index Graphify sont versionnés. Le graphe régénéré compte 8 678 nœuds et 19 918 liens. Git ignore le cache et les fichiers de travail du générateur.
