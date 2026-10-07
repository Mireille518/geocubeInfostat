# GeoCube Benchmark

## Migration PostgreSQL/PostGIS → ClickHouse

### 1. Contexte

GeoCube est une base de données géographique d'environ 1,2 To,
actuellement stockée sous PostgreSQL/PostGIS.

Ce projet vise à étudier la faisabilité d'une migration vers
ClickHouse afin d'évaluer les gains potentiels pour les traitements
analytiques et géospatiaux.

### 2. Objectif

Le projet consiste à :

- auditer la base GeoCube ;
- sélectionner un sous-ensemble représentatif ;
- concevoir un modèle ClickHouse adapté aux requêtes analytiques ;
- construire un pipeline d'extraction et de chargement reproductible ;
- vérifier l'intégrité des données ;
- comparer PostgreSQL/PostGIS et ClickHouse ;
- mesurer les performances, le stockage et les ressources ;
- extrapoler les résultats au volume complet de GeoCube.

### 3. Architecture étudiée

PostgreSQL/PostGIS
        ↓
Extraction par lots
        ↓
Python / DuckDB
        ↓
Parquet / GeoParquet
        ↓
ClickHouse
        ↓
Validation
        ↓
Benchmark

### 4. Organisation du dépôt

- `audit/` : résultats et rapport d'audit PostgreSQL/PostGIS
- `sql/` : scripts SQL utilisés pour l'audit et le benchmark
- `etl/` : scripts d'extraction, transformation et chargement
- `benchmark/` : requêtes et résultats de benchmark
- `docs/` : documentation technique et décisions d'architecture

### 5. État actuel

Phase 1 — Audit : en cours

Les premières investigations ont permis d'identifier les tables
volumineuses et plusieurs tables de faits géographiques, notamment
autour des données IRIS.

Un premier jeu de données a également été chargé dans ClickHouse
afin de valider les premiers tests analytiques.

### 6. Environnement

- PostgreSQL 16
- PostGIS 3.4
- ClickHouse
- DuckDB
- Python
- Ubuntu 24.04 LTS

### 7. Méthodologie

Le projet suit progressivement les phases suivantes :

1. Cadrage
2. Audit
3. Sous-ensemble POC
4. Modélisation ClickHouse
5. ETL
6. Validation
7. Optimisation
8. Benchmark
9. Industrialisation
10. Documentation finale
