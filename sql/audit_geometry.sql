-- ============================================================
-- GeoCube Benchmark
-- Audit des géométries
-- ============================================================

SELECT
    GeometryType(the_geom_3857) AS geometry_type,
    ST_SRID(the_geom_3857) AS srid,
    COUNT(*) AS row_count
FROM geo.iris_geo
GROUP BY
    GeometryType(the_geom_3857),
    ST_SRID(the_geom_3857)
ORDER BY row_count DESC;
SELECT
    COUNT(*) AS total_geometries,
    COUNT(*) FILTER (
        WHERE ST_IsValid(the_geom_3857)
    ) AS valid_geometries,
    COUNT(*) FILTER (
        WHERE NOT ST_IsValid(the_geom_3857)
    ) AS invalid_geometries
FROM geo.iris_geo;
SELECT
    AVG(ST_NPoints(the_geom_3857)) AS avg_points,
    AVG(pg_column_size(the_geom_3857)) AS avg_size_bytes
FROM geo.iris_geo;
