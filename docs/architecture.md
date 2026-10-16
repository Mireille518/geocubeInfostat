# Architecture de l'orchestrateur ETL GeoCube → ClickHouse

## 1. État du dépôt au moment de la conception (2026-10-12)

Avant de proposer une architecture, voici ce qui existe réellement dans le dépôt :

| Élément | État |
|---|---|
| `audit/tables_sizes.csv` | 6 tables listées comme candidates POC (`valeurs_vinit_iris`, `valeurs_rang_iris_com`, `valeurs_repart_iris`, `valeurs_dens_iris`, `valeurs_vinit_uu`, `valeurs_evo_uu`). **Colonnes taille/lignes vides.** |
| `audit/column_profile.csv` | **Vide.** |
| `audit/geometry_profile.csv` | **Vide.** |
| `audit/rapport_audit.md` | Modèle de rapport, sections à compléter non remplies. |
| `sql/audit_tables.sql` | Requête d'inventaire de taille (fonctionnelle). |
| `sql/audit_columns.sql` | **Vide** malgré la référence dans la mission. |
| `sql/audit_geometry.sql` | Requête de profilage géométrique pour `geo.iris_geo` (fonctionnelle, mais portée limitée à une table). |
| `sql/benchmark_targets.sql`, `benchmark/README.md` | Benchmark PG ↔ ClickHouse sur `valeurs_vinit_iris` (~34,76 M lignes déjà chargées dans `geo.vinit_iris`). |
| `docs/architecture.md`, `docs/decisions.md`, `docs/planning.md` | Vides avant ce document. |
| `etl/README.md` | Description d'un pipeline simple en 5 étapes, sans code. |
| Code Python | **Aucun.** |
| Connectivité réseau PostgreSQL (`54.36.247.53:5432`) depuis cet environnement | **Timeout** (testé). |

**Conséquence directe** : le périmètre réel des tables, leurs schémas, et le profil des géométries ne sont pas encore connus avec certitude. L'architecture ci-dessous est donc conçue pour être **pilotée par introspection à l'exécution** (le programme interroge `information_schema`/`pg_catalog` lui-même) plutôt que de dépendre de CSV pré-remplis à la main. Les CSV d'audit restent utiles comme **cache/validation humaine**, pas comme source de vérité.

La table `public.valeurs_vinit_com` (~1,653 milliard de lignes, PK `(id_variables, id_par_annee, id_val_ug)`) mentionnée dans la mission n'apparaît pas encore dans `tables_sizes.csv` — elle y a été ajoutée comme candidate volumineuse prioritaire.

## 2. Vue d'ensemble

```text
                 ┌────────────────────────┐
                 │  PostgreSQL / PostGIS   │   lecture seule, jamais modifié
                 │  (geocube, 54.36.247.53)│
                 └───────────┬─────────────┘
                             │ introspection (catalog.py)
                             ▼
                 ┌────────────────────────┐
                 │   Catalogue de tables   │  schéma, colonnes, PK, volumétrie,
                 │   (catalog.py)          │  candidats de découpage
                 └───────────┬─────────────┘
                             ▼
                 ┌────────────────────────┐
                 │   Planificateur de lots │  stratégie par table, bornes
                 │   (planner.py)          │  disjointes, écrit dans le registre
                 └───────────┬─────────────┘
                             ▼
                 ┌────────────────────────┐
                 │   Registre de migration │  SQLite local (data/registry.db)
                 │   (checkpoint.py)       │  statuts, tentatives, reprise
                 └───────────┬─────────────┘
                             ▼
      ┌──────────────────────────────────────────┐
      │  Pour chaque lot planifié :                │
      │   extractor.py  → flux borné PostgreSQL    │
      │   loader.py     → staging ClickHouse       │
      │   validator.py  → comparaison source/dest  │
      │   loader.py     → publication contrôlée    │
      │   checkpoint.py → statut final              │
      └──────────────────┬───────────────────────┘
                          ▼
                 ┌────────────────────────┐
                 │  ClickHouse (MergeTree) │  tables finales + tables staging
                 └────────────────────────┘

orchestrator.py coordonne l'ensemble ; cli.py expose les commandes.
```

## 3. Composants

### 3.1 `catalog.py` — Inventaire et métadonnées

- Interroge `information_schema.tables/columns`, `pg_catalog` (taille, `n_live_tup`, PK via `pg_constraint`, colonnes géométriques via `geometry_columns`/`geography_columns`).
- Produit un objet `TableProfile` : schéma, table, colonnes (nom, type PG, nullable), clé primaire (ou absence), taille estimée, lignes estimées, colonnes candidates au découpage (numériques croissantes, temporelles, géométriques).
- Classe les tables : `fact` (gros volume, clé composite), `reference` (petite, peu de lignes), `geometry` (contient une colonne `geometry`/`geography`), `large` (> seuil configurable, ex. 50 M lignes ou 10 Go).
- **Ne suppose jamais** qu'une PK ou une colonne temporelle existe. Si aucune colonne stable n'est trouvée, la table est marquée `needs_manual_strategy` et exclue du plan automatique.
- Exclut par défaut les schémas système (`pg_catalog`, `information_schema`) et tout objet non listé explicitly dans la configuration de périmètre (`config/scope.yaml`).
- Résultat persisté dans le registre (table `source_tables`) pour audit humain — reproduit ce que `column_profile.csv`/`geometry_profile.csv` auraient dû contenir, mais généré par le code et donc toujours à jour.

### 3.2 `planner.py` — Découpage en lots disjoints

Stratégies, choisies automatiquement selon le profil de la table (mais surchageables par configuration explicite) :

| Stratégie | Quand | Méthode |
|---|---|---|
| `pk_range` | PK numérique simple ou composite avec premier segment numérique, pas de colonne temporelle fiable | Bornes `WHERE pk > :lo AND pk <= :hi`, calculées via les histogrammes `pg_stats.histogram_bounds` (pas de `COUNT`/`OFFSET` coûteux), ajustées pour viser N lignes/lot |
| `time_or_category_range` | Colonne temporelle ou catégorielle à cardinalité raisonnable et distribution connue | Un lot par valeur ou par intervalle ; les intervalles à fort volume sont **subdivisés récursivement** par une stratégie secondaire (ex. `pk_range` à l'intérieur d'une période) |
| `composite_key_range` | PK composite sans tête numérique utile | Découpe sur le dernier segment numérique de la clé, à l'intérieur de chaque valeur fixée des segments précédents |
| `manual` | Aucune clé stable détectée | Lot unique documenté « best effort », avec avertissement explicite dans le registre ; migration de cette table nécessite validation humaine avant exécution |

**Cas `valeurs_vinit_com`** (référence du cahier des charges) :
1. Segmentation de premier niveau par `id_par_annee` (traité comme catégorie, pas comme plage temporelle continue — la distribution est inégale).
2. `id_val_type_ug` écarté comme clé de répartition (constant à `11` dans les données auditées).
3. Pour chaque `id_par_annee` dont le nombre de lignes dépasse un seuil (ex. 20 M), subdivision par plages de `id_val_ug` calculées via `pg_stats.histogram_bounds` sur `(id_par_annee, id_val_ug)` ou, si l'histogramme est insuffisant, via une requête `PERCENTILE_DISC` bornée par index (jamais `OFFSET`).
4. Les bornes de chaque lot sont figées (valeurs exactes, pas de recalcul relatif) et stockées dans le registre avant toute extraction, afin que deux lots ne se chevauchent jamais et que l'union couvre exactement `(id_par_annee, id_val_ug)` du périmètre.

Chaque lot planifié est écrit dans le registre avec le statut `planned`. **Aucune extraction ne démarre automatiquement** après la planification — une commande explicite (`etl run` / `etl run-batch`) est requise.

### 3.3 Cohérence de la source pendant la migration

PostgreSQL continue d'être utilisé en production pendant la migration (hypothèse par défaut, à confirmer). Pour garantir que tous les lots d'une même table voient le même état :

- Au démarrage de la migration d'une table, une connexion dédiée ouvre une transaction `REPEATABLE READ` et exporte un instantané via `pg_export_snapshot()`.
- Chaque lot de cette table est extrait par une connexion séparée qui exécute `SET TRANSACTION SNAPSHOT '<id>'` avant sa lecture, garantissant une vue identique pour tous les lots.
- La connexion exportatrice reste ouverte jusqu'à la fin de la migration de la table, puis se termine (`COMMIT`/`ROLLBACK` — lecture seule, aucun effet).
- **Risque identifié** : pour les tables très volumineuses (`valeurs_vinit_com`, plusieurs heures de migration), garder un instantané ouvert longtemps peut retarder l'`autovacuum` côté source (horizon `xmin`). À valider avec l'administrateur de la base source ; alternative possible : migrer ces tables par sous-ensembles avec un nouvel instantané à chaque sous-ensemble, en acceptant une cohérence « par sous-ensemble » plutôt que globale — **décision à valider humainement avant toute migration réelle de grande table**.

### 3.4 `extractor.py` — Lecture PostgreSQL

- Lecture en flux via curseur serveur (`cursor.itersize` / `fetchmany`), jamais `fetchall`.
- Une requête par lot, utilisant exactement les bornes planifiées (pas de `LIMIT/OFFSET`, pas de `ctid`).
- Conversion des géométries en sortie de requête (`ST_AsBinary(geom)` → WKB) plutôt que manipulation du type `geometry` côté Python.
- Timeout de requête (`statement_timeout`), tentatives limitées avec backoff exponentiel sur erreurs transitoires (perte réseau, timeout), jamais sur erreurs de requête (bug de requête = échec immédiat, pas de retry).

### 3.5 `loader.py` — Chargement ClickHouse

- Connexion via `clickhouse-connect` (HTTP) avec insertion par blocs bornés en mémoire (taille configurable, ex. 100k lignes ou X Mo).
- **Pattern staging + publication** pour l'idempotence (ClickHouse ne garantit pas l'absence de doublons sur un `INSERT` répété) :
  1. Chaque lot est chargé dans une table de staging dédiée au lot (`stg.<table>__<batch_id>`, moteur `MergeTree` simple).
  2. `validator.py` compare staging vs attendu (voir §3.6).
  3. Si validation OK : publication par `INSERT INTO <table_finale> SELECT * FROM stg.<table>__<batch_id>` dans une opération atomique côté registre (le statut passe à `published` seulement après confirmation que l'insertion a réussi), puis la table de staging est supprimée.
  4. Une reprise sur un lot déjà `staged` mais non `published` **retronque** (`TRUNCATE`) sa table de staging avant de réextraire — jamais de ré-insertion cumulative.
  5. Un lot déjà `published` n'est **jamais** rejoué automatiquement ; le republier exige une commande explicite avec confirmation (et documente qu'un doublon est alors possible, à gérer manuellement — ex. `ALTER TABLE ... DELETE` ciblé avant republication).
- Pas de déduplication automatique des données sources (`ReplacingMergeTree` seulement si une table a un besoin métier documenté de remplacement, jamais par défaut).

### 3.6 `validator.py` — Contrôles source/destination

Pour chaque lot, après chargement en staging :
- Nombre de lignes (source vs staging).
- Min/max de la ou des colonnes de découpage.
- Sommes/moyennes des colonnes numériques pertinentes (configurable par table).
- Taux de valeurs NULL par colonne, comparé.
- Unicité de la clé logique dans le staging (si clé définie).
- Pour les tables géométriques : nombre de géométries valides/invalides, cohérence du SRID, comparaison du nombre de points agrégé (évite de comparer binaire à binaire, trop coûteux).

Un lot `loaded` (chargé en staging, non encore validé) est distinct d'un lot `validated` (contrôles réussis) et d'un lot `published` (visible dans la table finale). Le `COUNT` identique seul n'est **jamais** suffisant.

### 3.7 `checkpoint.py` — Registre de migration

Choix : **SQLite local** (`data/registry.db`, exclu de Git via `.gitignore` existant qui ignore déjà `*.db` et `data/`). Voir [decisions.md](decisions.md) ADR-001 pour la justification.

Schéma (voir aussi §4).

### 3.8 `orchestrator.py` et `cli.py`

Coordonnent catalogue → plan → exécution lot par lot → validation → publication, avec concurrence configurable (par défaut faible, ex. 2 lots en parallèle) et limitation de débit. `cli.py` expose les commandes listées en §6.

## 4. Schéma du registre de migration (SQLite)

```sql
-- Catalogue des tables sources (cache d'introspection, régénérable)
CREATE TABLE source_tables (
    schema_name TEXT NOT NULL,
    table_name TEXT NOT NULL,
    row_estimate INTEGER,
    size_bytes INTEGER,
    pk_columns TEXT,            -- JSON
    columns TEXT,               -- JSON: [{name, pg_type, nullable}]
    geometry_columns TEXT,      -- JSON, vide si aucune
    category TEXT,              -- fact | reference | geometry | large | needs_manual_strategy
    profiled_at TEXT,
    PRIMARY KEY (schema_name, table_name)
);

-- Configuration de migration par table (déclarative, éditable)
CREATE TABLE migration_tables (
    schema_name TEXT NOT NULL,
    table_name TEXT NOT NULL,
    target_database TEXT NOT NULL,
    target_table TEXT NOT NULL,
    engine TEXT NOT NULL DEFAULT 'MergeTree',
    order_by TEXT,
    partition_by TEXT,
    split_strategy TEXT NOT NULL,   -- pk_range | time_or_category_range | composite_key_range | manual
    target_batch_rows INTEGER NOT NULL DEFAULT 5000000,
    enabled INTEGER NOT NULL DEFAULT 0,   -- migration désactivée par défaut, activation explicite
    PRIMARY KEY (schema_name, table_name)
);

-- Instantanés de cohérence par table
CREATE TABLE table_runs (
    run_id TEXT PRIMARY KEY,
    schema_name TEXT NOT NULL,
    table_name TEXT NOT NULL,
    snapshot_id TEXT,
    started_at TEXT,
    finished_at TEXT,
    status TEXT NOT NULL   -- planning | running | completed | failed | aborted
);

-- Lots
CREATE TABLE batches (
    batch_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES table_runs(run_id),
    schema_name TEXT NOT NULL,
    table_name TEXT NOT NULL,
    batch_index INTEGER NOT NULL,
    strategy TEXT NOT NULL,
    bounds TEXT NOT NULL,          -- JSON, prédicat exact et bornes
    status TEXT NOT NULL,          -- planned | extracting | staged | validated | published | failed
    rows_extracted INTEGER,
    rows_loaded INTEGER,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,               -- jamais de secret stocké ici
    started_at TEXT,
    finished_at TEXT
);

-- Résultats de validation détaillés
CREATE TABLE batch_validations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    check_name TEXT NOT NULL,
    source_value TEXT,
    dest_value TEXT,
    passed INTEGER NOT NULL,
    checked_at TEXT NOT NULL
);
```

Une relance relit toujours `batches.status` **et** revérifie l'état réel côté ClickHouse (existence/contenu de la table de staging ou présence effective dans la table finale) avant de décider de l'action suivante — le registre accélère la reprise, il ne la remplace pas.

## 5. Représentation des géométries (hypothèse à valider)

Aucune donnée réelle de `geometry_profile.csv` n'étant disponible, la représentation suivante est une **hypothèse par défaut**, à confirmer une fois le profilage réel exécuté :

- Colonne géométrique PostGIS → `String` ClickHouse contenant le **WKB en hexadécimal** (`ST_AsBinary` côté extraction), plus :
  - `bbox_minx/miny/maxx/maxy Float64` (via `ST_XMin/ST_YMin/ST_XMax/ST_YMax`) pour un filtrage approximatif bon marché dans ClickHouse.
  - `centroid_x/centroid_y Float64` optionnel si utile aux agrégations.
- SRID conservé comme métadonnée de colonne dans `migration_tables` (pas dans chaque ligne).
- Les prédicats spatiaux exacts (`ST_Intersects`, etc.) restent exécutés côté PostgreSQL/PostGIS, conformément à la conclusion déjà actée dans `benchmark/README.md`. ClickHouse ne reçoit la géométrie que pour affichage/export et filtrage grossier par bbox.

## 6. Organisation du code (`etl/`)

```text
etl/
├── README.md              (à mettre à jour une fois le code en place)
├── config/
│   ├── scope.example.yaml     # périmètre de tables, sans secrets
│   └── connections.example.yaml  # noms de variables d'env, pas de valeurs
├── catalog.py
├── planner.py
├── extractor.py
├── loader.py
├── checkpoint.py
├── validator.py
├── orchestrator.py
├── cli.py
└── tests/
    ├── test_planner.py
    ├── test_checkpoint.py
    ├── test_validator.py
    └── fixtures/
```

Variables d'environnement (jamais de valeur en dur, jamais commitée) :
`GEOCUBE_PG_HOST`, `GEOCUBE_PG_PORT`, `GEOCUBE_PG_DB`, `GEOCUBE_PG_USER`, `GEOCUBE_PG_PASSWORD`, `GEOCUBE_CH_HOST`, `GEOCUBE_CH_PORT`, `GEOCUBE_CH_DB`, `GEOCUBE_CH_USER`, `GEOCUBE_CH_PASSWORD` — chargées via un fichier `.env` local (déjà exclu par `.gitignore`) ou l'environnement du serveur d'exécution.

## 7. Commandes CLI prévues

```text
etl inventory                  # introspecte PostgreSQL, remplit source_tables
etl plan <schema.table>        # calcule les lots, écrit en statut 'planned'
etl plan --all --dry-run       # affiche le plan sans rien écrire
etl schema-init                # crée/vérifie les tables ClickHouse cibles
etl run-batch <batch_id>       # exécute un lot explicite
etl run <schema.table>         # exécute tous les lots planned d'une table (concurrence configurable)
etl resume                     # reprend tous les lots failed/incomplets
etl status [<schema.table>]    # progression, volumes, erreurs
etl validate <batch_id|table>  # relance uniquement les contrôles
etl report --format md|csv     # rapport d'avancement
etl publish <batch_id> --force # republication explicite d'un lot déjà publié (confirmation requise)
```

Aucune commande ne déclenche de migration de masse sans plan préalable explicite. Les opérations destructrices (`publish --force`, suppression de staging) exigent une confirmation interactive.

## 8. Risques et décisions nécessitant une validation humaine

1. **Audit incomplet** : `column_profile.csv`, `geometry_profile.csv` et `sql/audit_columns.sql` sont vides ; aucune métadonnée réelle de colonnes/géométries n'est disponible. `catalog.py` comblera cela à l'exécution, mais un premier `etl inventory` réel (depuis un poste ayant accès réseau à `54.36.247.53:5432`) est nécessaire avant toute décision fine de découpage.
2. **Connectivité réseau** : cet environnement ne peut pas atteindre `54.36.247.53:5432` (timeout testé). Le développement et les tests unitaires se feront sans connexion réelle ; les tests d'intégration nécessiteront un accès réseau et des identifiants fournis séparément (jamais en clair ici).
3. **Compte PostgreSQL dédié lecture seule** : non confirmé comme existant. Recommandation forte de le créer (`CREATEROLE`/`GRANT SELECT` uniquement) avant toute exécution réelle, même en développement.
4. **Ressources du serveur ClickHouse cible final** : non confirmées. La concurrence et la taille de lot par défaut seront conservatrices et configurables ; à ajuster une fois les ressources connues.
5. **Représentation des géométries** (§5) : hypothèse par défaut, à valider dès que `geometry_profile.csv` contiendra des données réelles.
6. **Fenêtre de cohérence pour les très grandes tables** (§3.3) : impact potentiel sur l'autovacuum source pendant une migration longue ; stratégie de repli (sous-instantanés successifs) à valider avec l'administrateur PostgreSQL.
7. **Périmètre exact des tables** : seules 6 tables + `valeurs_vinit_com` sont identifiées à ce stade ; le périmètre complet « GeoCube » reste à confirmer avec le métier avant d'activer `migration_tables.enabled` au-delà du POC.
8. **Connexion ClickHouse cible** : aucune information fournie (hôte/port/base/utilisateur) au-delà de la base `geo` déjà utilisée pour le benchmark local. À confirmer avant toute exécution réelle hors benchmark.
