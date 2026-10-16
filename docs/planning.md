# Plan d'implémentation de l'orchestrateur ETL

Méthode : avancer étape par étape, ne jamais déclarer une étape terminée sans les vérifications correspondantes, conserver les résultats précédents.

| # | Étape | Statut | Livrables |
|---|---|---|---|
| 1 | Audit du dépôt et proposition d'architecture | **Fait** (2026-10-12) | [architecture.md](architecture.md), [decisions.md](decisions.md), ce fichier |
| 2 | Présentation des décisions techniques et des risques | **Fait** (2026-10-12) | §8 de [architecture.md](architecture.md) ; validation humaine en attente |
| 3 | Développement du registre et du planificateur de lots | **Fait** (2026-10-12), `catalog.py` restant à faire (nécessite `psycopg`) | `etl/checkpoint.py`, `etl/planner.py` |
| 4 | Tests unitaires du découpage (bornes, non-chevauchement, couverture) | **Fait** (2026-10-12) — 19 tests, `python3 -m unittest discover -s etl/tests`, tous verts | `etl/tests/test_planner.py`, `etl/tests/test_checkpoint.py` |
| 5 | Développement de l'extraction et du chargement | À faire | `etl/extractor.py`, `etl/loader.py` |
| 6 | Reprise, validation, journaux | À faire | `etl/validator.py`, intégration dans `orchestrator.py` |
| 7 | Tests d'intégration sur un lot autorisé | Bloqué — nécessite accès réseau PostgreSQL + identifiants (non disponibles dans cet environnement) | `etl/tests/` (marqués `integration`, ignorés par défaut) |
| 8 | Documentation et rapport de ce qui fonctionne réellement | À faire | mise à jour `etl/README.md`, rapport de migration |

## Prérequis externes avant l'étape 7

- Accès réseau depuis l'environnement d'exécution vers `54.36.247.53:5432` (actuellement en timeout depuis ce poste).
- Compte PostgreSQL dédié en lecture seule (recommandé, cf. architecture.md §8 risque n°3).
- Connexion ClickHouse cible confirmée (hôte/port/base/utilisateur), au-delà de l'instance locale `geo` déjà utilisée pour le benchmark.
- Variables d'environnement définies localement (`.env`, non commité) — jamais de mot de passe en argument de commande ou en dur dans le code.

## Journal des étapes

### Étape 1 — Audit et architecture (2026-10-12)

- Fichiers créés : `docs/architecture.md`, `docs/decisions.md`, `docs/planning.md`.
- Fichiers modifiés : `audit/tables_sizes.csv` (ajout de `valeurs_vinit_com`).
- Constat principal : l'audit existant est un squelette (CSV vides, `sql/audit_columns.sql` vide), pas une source de métadonnées exploitable. `catalog.py` devra faire l'introspection lui-même.
- Aucune extraction, aucune connexion en écriture, aucune modification de la source. Connexion réseau testée en lecture seule vers PostgreSQL : timeout.
- Limites : périmètre complet des tables GeoCube non confirmé ; représentation des géométries non validée par des données réelles.
- Prochaine étape proposée : développer `checkpoint.py` (registre SQLite) et `planner.py` (découpage) avec tests unitaires ne nécessitant pas d'accès réseau, une fois l'architecture validée par l'utilisateur.

### Étapes 3 et 4 — Registre, planificateur, tests unitaires (2026-10-12)

- Fichiers créés : `etl/checkpoint.py` (registre SQLite, API `Registry`), `etl/planner.py` (stratégies `pk_range` et `time_or_category_range`/`composite_key_range`, fonction `to_sql_predicate`), `etl/tests/test_checkpoint.py`, `etl/tests/test_planner.py`.
- Fichiers modifiés : `etl/README.md` (§11, état réel de l'implémentation et limite d'environnement), `audit/tables_sizes.csv` (ligne `valeurs_vinit_com`), `sql/audit_columns.sql` (rempli, était vide).
- Commande : `cd etl && python3 -m unittest discover -s tests -v`.
- Résultat des tests : **19/19 OK** — couvre le cas à valeur unique, le découpage par largeur égale sans histogramme, l'usage des bornes `pg_stats.histogram_bounds`, le rejet de `min > max`, la non-couverture par chevauchement (`gte` sur le premier lot, `gt` strict ensuite), la subdivision des catégories volumineuses (cas `valeurs_vinit_com`), le cycle de vie des statuts de lot dans le registre, le comptage des tentatives, l'enregistrement des validations, et la persistance SQLite sur disque entre deux connexions.
- Limites : `catalog.py` (introspection PostgreSQL réelle) n'est pas encore écrit — bloqué par l'absence de `psycopg` installable dans cet environnement (`pip`/`venv` non fonctionnels, voir `etl/README.md` §11). Aucune connexion réseau réelle testée à cette étape (conforme : ces deux modules sont purs/locaux par conception).
- Prochaine étape proposée : une fois `python3-pip`/`python3-venv` disponibles (ou un environnement Python fourni avec `psycopg`/`clickhouse-connect`), développer `catalog.py`, puis `extractor.py` et `loader.py` (étape 5).

### Reprise (2026-10-15) — Phase 1 : audit de l'existant

- Examiné : `git status`/`git diff` (rien perdu : `docs/*`, `etl/README.md`, `sql/audit_columns.sql` modifiés et non commités ; `etl/checkpoint.py`, `etl/planner.py`, `etl/tests/` non suivis), `etl/planner.py`, `etl/checkpoint.py`, `etl/tests/`, `.gitignore`, `.env` (absent), `.venv` (présent, fonctionnel).
- Tests exécutés : `cd etl && ../.venv/bin/python3 -m unittest discover -s tests -v` → **19/19 OK**.
- Constats :
  - `audit/tables_sizes.csv` n'a en réalité jamais été suivi par Git (bloqué par la règle `*.csv` du `.gitignore` dès le départ) — ses modifications sont locales uniquement, aucun conflit.
  - Environnement `.venv` opérationnel : `psycopg` 3.3.6, `clickhouse-connect` 1.10.1, `python-dotenv` installés. La remarque précédente sur l'absence de `pip`/`venv` ne s'applique plus ; corrigée dans `etl/README.md` §11.
  - Réseau vers PostgreSQL (`54.36.247.53:5432`) désormais joignable (le `psql` de test obtient une demande de mot de passe, alors qu'il expirait auparavant). Aucun identifiant testé (aucun mot de passe saisi).
  - ClickHouse local (`clickhouse-server` actif) : base `geo` avec `geo.vinit_iris` (0 ligne) et `geo.val_ug_geo` (échantillon de 10 000 géométries) ; l'utilisateur `default` a un mot de passe non fourni.
  - Aucun fichier `.env` n'existe encore à la racine du dépôt — nécessaire avant tout code de connexion réel (Phase 2).
  - Divergence de nommage à lever : la nouvelle mission cite `valeurs_evo_iris`, alors que l'audit précédent référence `valeurs_evo_uu` — à confirmer s'il s'agit de la même table ou de deux tables distinctes avant de les ajouter au périmètre.
  - `etl/catalog.py`, `extractor.py`, `transform.py`, `loader.py`, `validator.py`, `orchestrator.py`, `cli.py` restent à écrire ; `transform.py` est une addition par rapport à l'organisation initiale de `docs/architecture.md` §6 (qui prévoyait la conversion de types/géométrie directement dans `extractor.py`) — à traiter comme une séparation des responsabilités (E/S vs transformations pures), pas une contradiction, et à documenter dans une prochaine mise à jour de `docs/architecture.md`.
- Rien n'a été modifié côté PostgreSQL ou ClickHouse (aucune requête d'écriture, aucune suppression/recréation de table).
- Prochaine étape proposée : Phase 2 — créer `.env` (utilisateur) avec les identifiants PostgreSQL (idéalement un compte dédié lecture seule) et ClickHouse, puis écrire un script de contrôle de connexion en lecture seule pour les deux systèmes avant tout développement de `catalog.py`.

### Phase 2 — Contrôle de connexion (2026-10-15)

- Constat avant toute action : `etl/check_connections.py` et `etl/pilot_transfer.py` existaient déjà dans l'arborescence (non créés dans cette conversation). `geo.vinit_iris` contenait déjà 10 000 lignes — `pilot_transfer.py` avait donc déjà été exécuté en dehors de cet échange, écrivant réellement dans ClickHouse. Signalé à l'utilisateur ; ni exécuté ni modifié `pilot_transfer.py`.
- Fichiers modifiés : `etl/check_connections.py` (réécrit pour `SELECT 1` strict, validation explicite des variables manquantes sans fuite de secret, structure testable).
- Fichiers créés : `etl/tests/test_check_connections.py`.
- Tests exécutés : `cd etl && ../.venv/bin/python3 -m unittest discover -s tests -v` → **32/32 OK** (0,16 s, aucune connexion réseau). A révélé un vrai piège de test : `main()` appelle `load_dotenv()`, qui sans précaution relirait le vrai `.env` du dépôt même avec `os.environ` vidé par le test — corrigé en patchant `check_connections.load_dotenv` dans tous les tests de `main()`.
- Aucune connexion réelle testée depuis ce code (script non exécuté, conformément à la demande).
- Limites : origine de `pilot_transfer.py` et de son exécution non confirmée par l'utilisateur.
- Prochaine étape proposée : l'utilisateur exécute manuellement `check_connections.py` ; en attente de son retour avant toute autre étape.
