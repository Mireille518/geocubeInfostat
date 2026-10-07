# Benchmark PostgreSQL ↔ ClickHouse

## 1. Objectif

Comparer les performances de PostgreSQL/PostGIS et ClickHouse sur des traitements analytiques appliqués aux données GeoCube.

Le benchmark mesure :

* le temps d'exécution ;
* les agrégations ;
* les regroupements (`GROUP BY`) ;
* les filtrages ;
* les tris ;
* les traitements géographiques lorsque cela est possible ;
* la taille des données stockées.

L'objectif est d'identifier les traitements pour lesquels PostgreSQL/PostGIS ou ClickHouse est le plus adapté.

## 2. Données utilisées

Le jeu de données principal est un extrait des données GeoCube.

### Table principale

`valeurs_vinit_iris`

Colonnes :

* `id_variables`
* `id_par_annee`
* `id_val_type_ug`
* `id_val_ug`
* `valeur`
* `id_type_annee`

### Échantillon

Le benchmark utilise actuellement environ **34,76 millions de lignes** provenant de PostgreSQL et importées dans ClickHouse.

### PostgreSQL

Base : `geocube`

Table : `valeurs_vinit_iris`

### ClickHouse

Base : `geo`

Table : `vinit_iris`

## 3. Tests prévus

### Test 1 — Comptage

```sql
SELECT COUNT(*)
FROM valeurs_vinit_iris;
```

Équivalent ClickHouse :

```sql
SELECT COUNT(*)
FROM geo.vinit_iris;
```

### Test 2 — Agrégation simple

```sql
SELECT
    COUNT(*) AS nb_lignes,
    SUM(valeur) AS somme,
    AVG(valeur) AS moyenne,
    MIN(valeur) AS minimum,
    MAX(valeur) AS maximum
FROM valeurs_vinit_iris;
```

### Test 3 — GROUP BY

```sql
SELECT
    id_variables,
    COUNT(*) AS nb_lignes,
    SUM(valeur) AS somme,
    AVG(valeur) AS moyenne
FROM valeurs_vinit_iris
GROUP BY id_variables
ORDER BY id_variables;
```

### Test 4 — GROUP BY multiple

```sql
SELECT
    id_variables,
    id_par_annee,
    COUNT(*) AS nb_lignes,
    SUM(valeur) AS somme,
    AVG(valeur) AS moyenne
FROM valeurs_vinit_iris
GROUP BY id_variables, id_par_annee
ORDER BY id_variables, id_par_annee;
```

### Test 5 — Filtrage

```sql
SELECT *
FROM valeurs_vinit_iris
WHERE id_variables = 1;
```

La valeur du filtre sera adaptée aux données réellement présentes.

### Test 6 — Filtrage + agrégation

```sql
SELECT
    id_variables,
    COUNT(*) AS nb_lignes,
    SUM(valeur) AS somme,
    AVG(valeur) AS moyenne
FROM valeurs_vinit_iris
WHERE id_variables = 1
GROUP BY id_variables;
```

### Test 7 — Plusieurs filtres

```sql
SELECT
    COUNT(*) AS nb_lignes,
    SUM(valeur) AS somme,
    AVG(valeur) AS moyenne
FROM valeurs_vinit_iris
WHERE id_variables = 1
  AND id_par_annee = 2020;
```

Les valeurs de filtre seront adaptées aux données disponibles.

## 4. Tests géographiques

Les tests géographiques seront réalisés principalement avec PostgreSQL/PostGIS.

Fonctions envisagées :

* `ST_Within`
* `ST_Intersects`
* `ST_Contains`
* `ST_DWithin`
* calcul de distance ;
* calcul de surface ;
* jointures spatiales.

Lorsque cela est possible, des fonctions géographiques équivalentes de ClickHouse seront utilisées.

Les fonctions qui ne sont pas strictement équivalentes seront documentées séparément.

## 5. Mesure des performances

Pour chaque test, enregistrer :

| Test                  | PostgreSQL | ClickHouse | Résultat identique | Gain |
| --------------------- | ---------: | ---------: | ------------------ | ---: |
| COUNT                 |            |            |                    |      |
| Agrégation            |            |            |                    |      |
| GROUP BY              |            |            |                    |      |
| GROUP BY multiple     |            |            |                    |      |
| Filtrage              |            |            |                    |      |
| Filtrage + agrégation |            |            |                    |      |
| Plusieurs filtres     |            |            |                    |      |
| Géographique          |            |            |                    |      |

Les temps seront exprimés en secondes.

## 6. Conditions expérimentales

Les tests seront réalisés dans des conditions aussi similaires que possible :

* même machine ;
* même jeu de données ;
* même nombre de lignes ;
* requêtes équivalentes ;
* plusieurs exécutions lorsque nécessaire ;
* temps d'importation exclu des mesures ;
* distinction entre premier lancement et exécutions suivantes lorsque le cache peut influencer les résultats.

## 7. Résultats attendus

Le benchmark doit permettre de déterminer :

1. les performances de ClickHouse sur les agrégations massives ;
2. les performances des `GROUP BY` ;
3. les performances des filtrages ;
4. l'intérêt du stockage orienté colonnes ;
5. les limites de ClickHouse pour les traitements géospatiaux ;
6. les cas dans lesquels PostgreSQL/PostGIS reste préférable ;
7. l'architecture la plus adaptée au projet GeoCube.

## 8. Conclusion

Le benchmark ne vise pas à remplacer automatiquement PostgreSQL par ClickHouse.

L'objectif est d'identifier une architecture adaptée aux différents traitements :

* **PostgreSQL/PostGIS** pour les données relationnelles et les traitements géographiques ;
* **ClickHouse** pour les analyses massives et les agrégations ;
* **architecture hybride** lorsque celle-ci apporte un avantage mesurable.

Les conclusions seront basées sur les résultats expérimentaux obtenus.
