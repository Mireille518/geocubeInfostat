-- ============================================================
-- GeoCube Benchmark
-- Audit des tables PostgreSQL
-- ============================================================

-- Date d'exécution
SELECT NOW();

-- ============================================================
-- 1. Inventaire des tables utilisateur
-- ============================================================

SELECT
    schemaname,
    relname AS table_name,
    pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
    pg_size_pretty(pg_relation_size(relid)) AS table_size,
    pg_size_pretty(
        pg_total_relation_size(relid)
        - pg_relation_size(relid)
    ) AS index_toast_size,
    n_live_tup AS estimated_rows
FROM pg_stat_user_tables
ORDER BY pg_total_relation_size(relid) DESC;
