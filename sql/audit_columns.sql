-- ============================================================
-- GeoCube Benchmark
-- Audit des colonnes (types, nullabilité, clés)
-- ============================================================
-- Usage manuel / ad hoc. L'orchestrateur (etl/catalog.py) fera
-- cette introspection par programme ; ce script sert à l'audit
-- humain et à la validation croisée.

-- ============================================================
-- 1. Colonnes de toutes les tables utilisateur (schema public)
-- ============================================================

SELECT
    c.table_schema,
    c.table_name,
    c.column_name,
    c.ordinal_position,
    c.data_type,
    c.udt_name,
    c.is_nullable,
    c.character_maximum_length,
    c.numeric_precision,
    c.numeric_scale
FROM information_schema.columns c
WHERE c.table_schema = 'public'
ORDER BY c.table_name, c.ordinal_position;

-- ============================================================
-- 2. Clés primaires par table
-- ============================================================

SELECT
    tc.table_schema,
    tc.table_name,
    kcu.column_name,
    kcu.ordinal_position
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
    ON tc.constraint_name = kcu.constraint_name
    AND tc.table_schema = kcu.table_schema
WHERE tc.constraint_type = 'PRIMARY KEY'
    AND tc.table_schema = 'public'
ORDER BY tc.table_name, kcu.ordinal_position;

-- ============================================================
-- 3. Colonnes géométriques (PostGIS)
-- ============================================================

SELECT
    f_table_schema,
    f_table_name,
    f_geometry_column,
    coord_dimension,
    srid,
    type
FROM geometry_columns
WHERE f_table_schema = 'public';

-- ============================================================
-- 4. Distribution approximative d'une colonne candidate au
--    découpage (histogramme pg_stats, sans scan complet)
--    -- adapter :schema/:table/:column avant exécution.
-- ============================================================

SELECT
    schemaname,
    tablename,
    attname,
    n_distinct,
    most_common_vals,
    histogram_bounds
FROM pg_stats
WHERE schemaname = 'public'
    AND tablename = :'table'
    AND attname = :'column';
