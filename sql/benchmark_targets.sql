-- =====================================================
-- GeoCube Benchmark
-- Requêtes cibles
-- =====================================================

-- Table PostgreSQL de référence :
-- valeurs_vinit_iris
--
-- Table ClickHouse correspondante :
-- geo.vinit_iris
--
-- Échantillon benchmark :
-- ~34,76 millions de lignes


-- =====================================================
-- Q01 : comptage global
-- =====================================================

SELECT COUNT(*) AS nb_lignes
FROM valeurs_vinit_iris;


-- =====================================================
-- Q02 : somme globale
-- =====================================================

SELECT SUM(valeur) AS somme
FROM valeurs_vinit_iris;


-- =====================================================
-- Q03 : moyenne globale
-- =====================================================

SELECT AVG(valeur) AS moyenne
FROM valeurs_vinit_iris;


-- =====================================================
-- Q04 : agrégation par variable
-- =====================================================

SELECT
    id_variables,
    COUNT(*) AS nb_lignes,
    SUM(valeur) AS somme,
    AVG(valeur) AS moyenne
FROM valeurs_vinit_iris
GROUP BY id_variables
ORDER BY id_variables;


-- =====================================================
-- Q05 : agrégation par unité géographique
-- =====================================================

SELECT
    id_val_ug,
    COUNT(*) AS nb_lignes,
    SUM(valeur) AS somme,
    AVG(valeur) AS moyenne
FROM valeurs_vinit_iris
GROUP BY id_val_ug
ORDER BY id_val_ug;


-- =====================================================
-- Q06 : filtre temporel
-- =====================================================

SELECT COUNT(*) AS nb_lignes
FROM valeurs_vinit_iris
WHERE id_par_annee = 2020;


-- =====================================================
-- Q07 : filtre temporel + agrégation
-- =====================================================

SELECT
    id_variables,
    COUNT(*) AS nb_lignes,
    SUM(valeur) AS somme,
    AVG(valeur) AS moyenne
FROM valeurs_vinit_iris
WHERE id_par_annee = 2020
GROUP BY id_variables
ORDER BY id_variables;


-- =====================================================
-- Q08 : jointure avec référentiel géographique
-- =====================================================

-- À compléter après vérification des clés
-- entre valeurs_vinit_iris et le référentiel géographique.


-- =====================================================
-- Q09 : requête géospatiale
-- =====================================================

-- À compléter après vérification de la géométrie
-- et de la table de référence utilisée.


-- =====================================================
-- Q10 : filtre spatial + temporel + agrégation
-- =====================================================

-- À compléter après validation de Q08 et Q09.-- ============================================================
-- GeoCube Benchmark
-- Requêtes cibles
-- ============================================================

-- Q01 : comptage global
-- Q02 : somme globale
-- Q03 : moyenne globale
-- Q04 : agrégation par variable
-- Q05 : agrégation par unité géographique
-- Q06 : filtre temporel
-- Q07 : filtre temporel + agrégation
-- Q08 : jointure avec référentiel géographique
-- Q09 : requête géospatiale
-- Q10 : filtre spatial + temporel + agrégation
