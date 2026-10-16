# Décisions d'architecture (ADR courtes)

Chaque décision indique le contexte, le choix retenu, et ce qui pourrait le remettre en cause.

## ADR-001 — Registre de migration en SQLite local

**Contexte** : il faut un suivi durable des lots (statut, tentatives, volumes) qui survive aux redémarrages, sans dépendre de la disponibilité de ClickHouse pour savoir où on en est.

**Décision** : le registre vit dans un fichier SQLite local (`etl/data/registry.db`, déjà couvert par les règles `*.db` et `data/` du `.gitignore`), pas dans ClickHouse ni PostgreSQL.

**Pourquoi pas ClickHouse** : ClickHouse n'a pas de transactions multi-lignes ni de contraintes d'unicité fiables — mauvais candidat pour un registre qui doit refléter un état précis (évite le piège « registre incohérent avec la réalité »).

**Pourquoi pas PostgreSQL** : la source doit rester strictement en lecture seule ; y ajouter un registre créerait une dépendance d'écriture sur la base source, contraire à la règle impérative du cahier des charges.

**Revisiter si** : la migration doit être pilotée par plusieurs machines simultanément sans système de fichiers partagé — il faudrait alors un registre centralisé (ex. PostgreSQL applicatif séparé, pas la source GeoCube).

## ADR-002 — Cohérence de lecture via `pg_export_snapshot()` par table

**Contexte** : la source continue d'être utilisée en production ; plusieurs lots lisent la même table à des moments différents.

**Décision** : un instantané PostgreSQL est exporté une fois par migration de table (`pg_export_snapshot()`), puis chaque lot l'utilise via `SET TRANSACTION SNAPSHOT`.

**Compromis accepté** : la connexion exportatrice doit rester ouverte pendant toute la durée de la migration de la table, ce qui peut retarder l'autovacuum côté source pour les tables très longues à migrer (cf. [architecture.md](architecture.md) §3.3, risque n°6).

**Revisiter si** : le DBA source signale un impact mesurable sur l'autovacuum — passer alors à des sous-instantanés successifs par sous-ensemble de lots, avec cohérence « par sous-ensemble » documentée au lieu de cohérence globale par table.

## ADR-003 — Pattern staging + publication contrôlée dans ClickHouse

**Contexte** : `INSERT` répété dans ClickHouse ne garantit pas l'absence de doublons ; une reprise après échec ne doit pas dupliquer les données déjà chargées.

**Décision** : chaque lot est chargé dans une table de staging dédiée, validé, puis publié par une opération explicite vers la table finale. Un lot `published` n'est jamais rejoué sans commande explicite et confirmation.

**Pourquoi pas `ReplacingMergeTree` par défaut** : la déduplication par `ReplacingMergeTree` est asynchrone (au moment des merges) et ne garantit pas l'absence de doublons au moment de la lecture — elle masquerait des doublons plutôt que de les empêcher. Réservé aux tables ayant un besoin métier explicite documenté.

**Revisiter si** : le volume de tables de staging simultanées devient un problème opérationnel — envisager une table de staging partagée partitionnée par `batch_id` plutôt qu'une table par lot.

## ADR-004 — Représentation des géométries : WKB + bbox/centroïde précalculés

**Contexte** : `geometry_profile.csv` est vide — aucune donnée réelle sur les types de géométrie, SRID ou validité utilisés dans GeoCube.

**Décision provisoire** : stocker le WKB hexadécimal dans une colonne `String`, plus une bbox et un centroïde précalculés pour le filtrage grossier. Les prédicats spatiaux exacts restent en PostGIS, cohérent avec la conclusion déjà actée dans `benchmark/README.md` (ClickHouse pour l'analytique massive, PostGIS pour le géospatial).

**Statut** : hypothèse non validée (cf. [architecture.md](architecture.md) §8, risque n°5). À reconsidérer après un vrai `etl inventory` sur les colonnes géométriques réelles.

## ADR-005 — Streaming direct par lots, pas de Parquet par défaut

**Contexte** : le cahier des charges autorise Parquet uniquement s'il facilite réellement la reprise/transformation.

**Décision** : extraction en flux PostgreSQL → chargement direct ClickHouse par blocs bornés en mémoire, sans fichier intermédiaire. La reprise est gérée par le registre (bornes de lot rejouables), pas par des fichiers Parquet persistés.

**Revisiter si** : un besoin apparaît de réutiliser un même extrait pour plusieurs destinations, ou si le débit réseau PostgreSQL→Python→ClickHouse devient le goulot d'étranglement et qu'un détour par fichier compressé local accélère le chargement.

## ADR-006 — Découpage de `valeurs_vinit_com` par `id_par_annee` puis plages de `id_val_ug`

**Contexte** : ~1,653 milliard de lignes, PK `(id_variables, id_par_annee, id_val_ug)`, `id_val_type_ug` constant (`11`, inutile pour répartir), distribution de `id_par_annee` très inégale.

**Décision** : premier niveau de découpage par `id_par_annee` (traité comme catégorie) ; les périodes volumineuses sont subdivisées par plages de `id_val_ug` calculées via les histogrammes `pg_stats`, jamais par `OFFSET` ni `ctid`.

**Revisiter si** : le profilage réel montre que `id_variables` serait un meilleur premier niveau de découpage (distribution plus homogène) — décision à confirmer une fois `etl inventory` exécuté sur cette table.

## ADR-007 — `MergeTree` par défaut, variantes seulement si justifiées

**Contexte** : le cahier des charges interdit la déduplication automatique des données sources.

**Décision** : toute table cible utilise `MergeTree` sauf besoin métier documenté explicitement dans `migration_tables.engine` (ex. `ReplacingMergeTree` seulement si la source a un concept métier de version/remplacement ligne à ligne).
