# Rapport d'audit GeoCube

## 1. Objectif

L'objectif de cet audit est de caractériser la base GeoCube
PostgreSQL/PostGIS avant la définition du sous-ensemble POC
destiné à l'évaluation de ClickHouse.

## 2. Environnement

- PostgreSQL :
- PostGIS :
- ClickHouse :
- DuckDB :
- RAM disponible :
- CPU disponibles :
- Stockage disponible :

## 3. Volume global

Volume estimé de GeoCube :

## 4. Inventaire des tables

Voir `tables_sizes.csv`.

Les tables sont classées selon :

- taille ;
- nombre de lignes ;
- rôle fonctionnel ;
- intérêt analytique ;
- intérêt pour le POC.

## 5. Tables candidates

### 5.1 Tables de faits

À compléter après analyse.

### 5.2 Dimensions / référentiels

À compléter après analyse.

### 5.3 Tables géographiques

À compléter après analyse.

## 6. Profilage des colonnes

Voir `column_profile.csv`.

Points analysés :

- types ;
- NULL ;
- cardinalité ;
- min/max ;
- distribution.

## 7. Profilage géométrique

Voir `geometry_profile.csv`.

Points analysés :

- type de géométrie ;
- SRID ;
- validité ;
- nombre de points ;
- taille moyenne.

## 8. Relations géographiques

Décrire ici les relations entre :

- table de faits ;
- identifiant géographique ;
- référentiel ;
- géométrie.

## 9. Requêtes cibles

Les premières familles identifiées sont :

1. COUNT
2. SUM
3. AVG
4. GROUP BY
5. filtres temporels
6. agrégations temporelles
7. jointures
8. requêtes géospatiales
9. filtres spatiaux
10. requêtes mixtes

## 10. Périmètre POC

Premier palier :

- volume cible : environ 3 Go ;
- données :
- critères de sélection :
- justification :

## 11. Conclusion de l'audit

À compléter après finalisation de l'analyse.

## 12. Décision de passage à la phase suivante

À compléter après validation du périmètre POC.
