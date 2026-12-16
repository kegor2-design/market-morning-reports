-- Research-only PostgreSQL 16 catalog inventory. Not a historical data audit.
-- Execute using the existing authenticated backtest_ro connection only.
\set ON_ERROR_STOP on
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL lock_timeout = '2s';
-- Fail rather than silently use a stronger role or a writable transaction.
SELECT 1 / CASE WHEN current_user = 'backtest_ro'
    AND current_setting('transaction_read_only') = 'on' THEN 1 ELSE 0 END AS guard;
SELECT current_user AS audit_role,
       current_setting('transaction_read_only') AS read_only,
       current_setting('server_version_num') AS version_num,
       current_timestamp AS observed_at;
-- Non-system schemas: identify candidates, not permission to read their rows.
SELECT n.nspname AS schema_name, count(*) AS relation_count
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r','p','m','f','v')
  AND n.nspname NOT IN ('pg_catalog','information_schema')
  AND n.nspname NOT LIKE 'pg_toast%'
  AND n.nspname NOT LIKE 'pg_temp_%'
GROUP BY n.nspname ORDER BY n.nspname;
-- Report metadata for only the explicitly scoped research schemas.
-- No row counts, data access, raw JSON, secrets, or backup extraction.
SELECT n.nspname AS schema_name, c.relname AS relation_name,
       c.relkind AS relation_type, c.relispartition AS is_partition,
       c.reltuples::bigint AS estimated_rows,
       c.relpages::bigint * current_setting('block_size')::bigint AS estimated_heap_bytes,
       t.spcname AS tablespace,
       has_table_privilege(c.oid, 'SELECT') AS select_granted
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_database d ON d.datname = current_database()
JOIN pg_catalog.pg_tablespace t ON t.oid =
    CASE WHEN c.reltablespace = 0 THEN d.dattablespace ELSE c.reltablespace END
WHERE n.nspname IN ('public','archive','eie') AND c.relkind IN ('r','p','m','f','v')
ORDER BY n.nspname, c.relname LIMIT 5000;
-- Total eligible metadata rows so truncation is observable.
SELECT count(*) AS scoped_relation_count, 5000 AS output_row_cap
FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('public','archive','eie') AND c.relkind IN ('r','p','m','f','v');
ROLLBACK;
