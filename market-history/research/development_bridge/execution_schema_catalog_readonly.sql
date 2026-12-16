-- Candidate fixed read-only execution-evidence catalog; PostgreSQL 16.
-- No user-table row access, dynamic SQL, index creation, or table scan.
-- Run only through independently approved backtest_ro connection.
\set ON_ERROR_STOP on
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '15s';
SET LOCAL lock_timeout = '2s';
SET LOCAL search_path = pg_catalog;
SELECT 1 / CASE WHEN current_user = 'backtest_ro'
    AND current_database() = 'trading'
    AND current_setting('transaction_read_only') = 'on'
    THEN 1 ELSE 0 END AS guard;
WITH matched AS (
    SELECT c.oid, n.nspname, c.relname, c.relkind
    FROM pg_catalog.pg_class c
    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind IN ('r','p','m','v')
      AND (
        (n.nspname = 'public' AND c.relname IN (
          'second_data','five_sec_data','orderbook_l1','orderbook_depth_snapshot',
          'paper_trade','paper_branch_decision_log','trade_signal',
          'domestic_daily_price','ranking_rest_final'))
        OR (n.nspname = 'archive' AND (
          c.relname IN ('second_data_history','five_sec_data_history',
                        'orderbook_l1_history','orderbook_depth_snapshot_history')
          OR c.relname ~ '^(orderbook_l1_history|orderbook_depth_snapshot_history)_[0-9]{4}_(0[1-9]|1[0-2])$'))
      )
), scoped AS (
    SELECT * FROM matched ORDER BY nspname, relname LIMIT 64
), report AS (
    SELECT s.nspname AS schema_name, s.relname AS relation_name, s.relkind AS kind,
           pg_catalog.has_table_privilege(s.oid, 'SELECT') AS select_granted,
           (SELECT count(*) FROM pg_catalog.pg_attribute a
              WHERE a.attrelid = s.oid AND a.attnum > 0 AND NOT a.attisdropped) AS column_count,
           (SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.attnum), '[]'::jsonb)
              FROM (SELECT a.attnum, a.attname AS column_name,
                           pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
                           a.attnotnull AS not_null
                    FROM pg_catalog.pg_attribute a
                    WHERE a.attrelid = s.oid AND a.attnum > 0 AND NOT a.attisdropped
                    ORDER BY a.attnum LIMIT 200) x) AS columns,
           (SELECT count(*) FROM pg_catalog.pg_index i WHERE i.indrelid = s.oid) AS index_count,
           (SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.index_name), '[]'::jsonb)
              FROM (SELECT ic.relname AS index_name, am.amname AS access_method,
                           i.indkey::text AS attribute_numbers,
                           i.indnkeyatts AS key_column_count,
                           i.indisprimary AS is_primary, i.indisunique AS is_unique,
                           i.indisvalid AS is_valid, i.indisready AS is_ready,
                           i.indpred IS NOT NULL AS is_partial,
                           i.indexprs IS NOT NULL AS has_expression
                    FROM pg_catalog.pg_index i
                    JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid
                    JOIN pg_catalog.pg_am am ON am.oid = ic.relam
                    WHERE i.indrelid = s.oid
                    ORDER BY ic.relname LIMIT 64) x) AS indexes
    FROM scoped s
)
SELECT jsonb_build_object(
    'schema',1,'classification','EXECUTION_CATALOG_METADATA_ONLY',
    'role',current_user,'read_only',current_setting('transaction_read_only'),
    'matched_relations',(SELECT count(*) FROM matched),
    'relation_cap',64,'column_cap_per_relation',200,'index_cap_per_relation',64,
    'relations',coalesce(jsonb_agg(to_jsonb(report) ORDER BY schema_name,relation_name),'[]'::jsonb)
)
FROM report;
ROLLBACK;
