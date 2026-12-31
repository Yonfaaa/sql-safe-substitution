-- psql -XqAt -v ON_ERROR_STOP=1 -f export.sql
SET TIME ZONE 'UTC';
SET search_path = public;
CREATE TEMP TABLE targets AS
  SELECT relname, oid AS relid, relkind FROM pg_class
  WHERE relnamespace = 'public'::regnamespace AND relname IN
     ('samples', 'sample_stat_database', 'sample_stat_io', 'sample_statements_total',
      'sample_stat_cluster', 'wait_sampling_total', 'sample_stat_activity_cnt',
      'session_attr', 'last_stat_activity_count', 'sample_stat_wal', 'sample_settings',
      'sample_stat_tables', 'sample_stat_tables_total', 'sample_stat_archiver', 'last_stat_tables');
DO $$
BEGIN
    IF (SELECT count(*) FROM targets) <> 15 THEN
        RAISE EXCEPTION 'Missing application table';
    END IF;
END $$;
SELECT '\set ON_ERROR_STOP on';
SELECT 'BEGIN;';
SELECT 'SET LOCAL TIME ZONE ''UTC'';';
SELECT format('CREATE TABLE %I (%s)%s;',t.relname,
           string_agg(format('%I %s%s',a.attname,format_type(a.atttypid,a.atttypmod),
                    CASE WHEN a.attnotnull THEN ' NOT NULL' ELSE '' END),', ' ORDER BY attnum),
           CASE WHEN t.relkind='p' THEN ' PARTITION BY ' || pg_get_partkeydef(relid) ELSE '' END)
FROM targets t JOIN pg_attribute a ON t.relid=a.attrelid
WHERE a.attnum>0 AND NOT a.attisdropped GROUP BY t.relname, t.relid, t.relkind ORDER BY t.relname;
SELECT format('CREATE TABLE %I PARTITION OF %I %s;', c.relname, t.relname, pg_get_expr(c.relpartbound,c.oid))
FROM targets t JOIN pg_inherits i ON i.inhparent=t.relid
JOIN pg_class c ON i.inhrelid=c.oid ORDER BY t.relname;
SELECT format('SELECT %L',format('COPY %I FROM stdin;',relname)),
       format('COPY (SELECT * FROM %I) TO STDOUT',relname),
       format('SELECT %L','\.')
FROM targets ORDER BY relname
\gexec
SELECT format('ALTER TABLE %I ADD CONSTRAINT %I %s;',t.relname,c.conname,pg_get_constraintdef(c.oid))
FROM targets t JOIN pg_constraint c ON c.conrelid=t.relid
WHERE c.contype IN ('c','p','u') ORDER BY t.relname,c.conname;
SELECT pg_get_indexdef(i.indexrelid) || ';'
FROM pg_index i JOIN targets t ON t.relid=i.indrelid
WHERE NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid=i.indexrelid AND c.contype IN ('p','u'))
ORDER BY t.relname,i.indexrelid;
SELECT 'CREATE VIEW v_sample_settings AS '||pg_get_viewdef('v_sample_settings'::regclass);
SELECT pg_get_functiondef('settings_and_changes(int,int,int)'::regprocedure)||';';
SELECT 'COMMIT;';
SELECT 'ANALYZE;';
