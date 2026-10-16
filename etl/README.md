# ETL GeoCube → ClickHouse

## 1. Objectif

Mettre en place un processus ETL permettant d'extraire les données depuis PostgreSQL/GeoCube, de les préparer si nécessaire, puis de les charger dans ClickHouse.

L'objectif est de disposer d'une procédure reproductible pour transférer les données GeoCube vers ClickHouse tout en conservant l'intégrité des données.

## 2. Architecture

Le processus ETL suit les étapes suivantes :

```text
PostgreSQL / GeoCube
        │
        │ Extraction
        ▼
Données extraites
        │
        │ Transformation / contrôle
        ▼
Données préparées
        │
        │ Chargement
        ▼
ClickHouse
```

## 3. Source des données

### PostgreSQL

Serveur :

`54.36.247.53`

Port :

`5432`

Base :

`geocube`

Utilisateur :

`postgres`

La table principale étudiée est :

`valeurs_vinit_iris`

Colonnes principales :

* `id_variables`
* `id_par_annee`
* `id_val_type_ug`
* `id_val_ug`
* `valeur`
* `id_type_annee`

## 4. Destination

### ClickHouse

La base de destination utilisée pour les données GeoCube est :

`geo`

La table de destination prévue est :

`geo.vinit_iris`

Le schéma ClickHouse devra conserver les informations nécessaires provenant de PostgreSQL tout en utilisant des types adaptés au stockage orienté colonnes.

## 5. Étapes de l'ETL

### Étape 1 — Analyse

Avant l'extraction :

* vérifier le nombre de lignes ;
* vérifier les types des colonnes ;
* identifier les valeurs NULL ;
* vérifier les valeurs minimales et maximales ;
* identifier les éventuelles valeurs aberrantes.

### Étape 2 — Extraction

Extraire les données depuis PostgreSQL.

L'extraction devra être réalisée progressivement afin d'éviter une consommation excessive de mémoire et d'espace disque.

Pour les gros volumes, l'extraction pourra être réalisée par lots.

### Étape 3 — Transformation

Les transformations doivent rester minimales afin de conserver les données originales.

Les opérations possibles sont :

* conversion des types ;
* traitement des valeurs NULL ;
* renommage éventuel des colonnes ;
* contrôle des doublons ;
* vérification de la cohérence des valeurs.

### Étape 4 — Chargement

Les données préparées sont chargées dans ClickHouse.

Le chargement doit permettre de contrôler :

* le nombre de lignes insérées ;
* les types des colonnes ;
* les valeurs NULL ;
* les éventuelles erreurs d'insertion.

### Étape 5 — Validation

Après le chargement, comparer PostgreSQL et ClickHouse sur :

* nombre total de lignes ;
* nombre de lignes par variable ;
* nombre de lignes par unité géographique ;
* valeurs minimales ;
* valeurs maximales ;
* somme des valeurs ;
* moyenne des valeurs.

## 6. Gestion des gros volumes

Le volume complet des données GeoCube pouvant être important, l'ETL ne doit pas charger toutes les données en mémoire simultanément.

La stratégie privilégiée est :

```text
PostgreSQL
    │
    ├── Lot 1 ──► ClickHouse
    ├── Lot 2 ──► ClickHouse
    ├── Lot 3 ──► ClickHouse
    └── ...
```

La taille des lots sera déterminée en fonction des ressources disponibles et des résultats des premiers essais.

## 7. Contrôles d'intégrité

Après chaque transfert, vérifier :

```text
Nombre de lignes PostgreSQL
            =
Nombre de lignes ClickHouse
```

Des contrôles supplémentaires seront réalisés sur les agrégations afin de détecter d'éventuelles pertes ou modifications de données.

## 8. Traçabilité

Chaque étape importante de l'ETL devra être documentée :

* date de l'extraction ;
* volume extrait ;
* volume chargé ;
* durée de l'opération ;
* erreurs éventuelles ;
* méthode utilisée ;
* configuration utilisée.

## 9. Progression prévue

L'ETL sera testé progressivement :

1. petit échantillon ;
2. quelques millions de lignes ;
3. volume intermédiaire ;
4. volume important ;
5. volume complet lorsque les ressources le permettent.

Cette progression permet de détecter les problèmes avant de lancer un transfert de grande taille.

## 10. Résultat attendu

À la fin de cette étape, les données GeoCube devront être disponibles dans ClickHouse avec :

* une structure cohérente ;
* un nombre de lignes vérifié ;
* des types correctement définis ;
* des contrôles d'intégrité réalisés ;
* une procédure d'import reproductible.

## 11. Implémentation (orchestrateur multi-tables)

Ce document décrivait initialement un pipeline simple pour une seule table.
L'architecture complète (inventaire, découpage par lots, registre,
reprise, validation) est détaillée dans
[`docs/architecture.md`](../docs/architecture.md) et les décisions
associées dans [`docs/decisions.md`](../docs/decisions.md). L'avancement
réel est suivi dans [`docs/planning.md`](../docs/planning.md).

### Modules disponibles

| Module | Rôle | Dépendances externes |
|---|---|---|
| `checkpoint.py` | Registre de migration (SQLite, stdlib uniquement) | aucune |
| `planner.py` | Découpage en lots disjoints (pur, sans I/O) | aucune |
| `catalog.py`, `extractor.py`, `transform.py`, `loader.py`, `validator.py`, `orchestrator.py`, `cli.py` | À venir | `psycopg`, `clickhouse-connect` |

### Environnement Python

Un environnement virtuel `.venv` (à la racine du dépôt) fournit `pip` et les
dépendances nécessaires : `psycopg`, `clickhouse-connect`, `python-dotenv`.
La remarque précédente sur l'absence de `pip`/`venv` fonctionnel ne
s'applique plus à cet environnement — elle ne concernait que la sandbox de
développement initiale.

### Lancer les tests actuels

```bash
cd etl
../.venv/bin/python3 -m unittest discover -s tests -v
```

`checkpoint.py` et `planner.py` ne dépendent que de la bibliothèque standard
(aucun accès réseau requis pour ces tests) ; `.venv` n'est nécessaire que
pour les modules à venir qui parlent réellement à PostgreSQL/ClickHouse.

### Variables d'environnement (jamais de secret en dur)

À placer dans un fichier `.env` local à la racine du dépôt (déjà exclu par
`.gitignore`), jamais en argument de commande ni dans le code :

```bash
GEOCUBE_PG_HOST=54.36.247.53
GEOCUBE_PG_PORT=5432
GEOCUBE_PG_DB=geocube
GEOCUBE_PG_USER=<compte lecture seule dédié, recommandé>
GEOCUBE_PG_PASSWORD=<à définir localement, jamais commité>
GEOCUBE_CH_HOST=localhost
GEOCUBE_CH_PORT=8123
GEOCUBE_CH_DB=geo
GEOCUBE_CH_USER=default
GEOCUBE_CH_PASSWORD=<mot de passe de l'utilisateur ClickHouse local, jamais commité>
```

Aucune valeur ne doit jamais apparaître dans le code, les commits, ou les
journaux d'erreur du registre.
