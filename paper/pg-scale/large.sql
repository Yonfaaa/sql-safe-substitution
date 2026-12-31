\set ON_ERROR_STOP on
-- The two relations used by dashboard slot 147, with the original indexes.
CREATE SCHEMA :"scope";
SET search_path = :"scope",public;
CREATE TABLE samples (LIKE public.samples INCLUDING ALL);
CREATE TABLE sample_stat_database (LIKE public.sample_stat_database INCLUDING ALL);
INSERT INTO samples
SELECT 1,i,timestamptz '2026-10-01 00:00:00+00'+i*interval '1 minute'
FROM generate_series(1,:last) i;
-- Keep the two templates and the single non-template, and add 97 databases.
-- Cycle through the source counters. Vary temp_files, the metric read by 147.
SET maintenance_work_mem='256MB';
SELECT format($fmt$
  INSERT INTO sample_stat_database
  SELECT %s
  FROM (SELECT * FROM samples ORDER BY sample_id) s
  CROSS JOIN LATERAL (
    SELECT src.*,dbnum FROM generate_series(1,100) dbnum
      JOIN public.sample_stat_database src
        ON src.server_id=1 AND src.sample_id=2+((s.sample_id-1)%%200)
       AND src.datid=(CASE dbnum WHEN 1 THEN 1 WHEN 2 THEN 4 ELSE 5 END)::oid
    ORDER BY dbnum LIMIT 100
  ) orig
$fmt$,string_agg(CASE attname
    WHEN 'sample_id' THEN 's.sample_id'
    WHEN 'datid' THEN 'CASE WHEN dbnum<=3 THEN orig.datid ELSE (50000+dbnum)::oid END'
    WHEN 'datname' THEN 'CASE WHEN dbnum<=3 THEN orig.datname ELSE (''synthetic_''||dbnum)::name END'
    WHEN 'temp_files' THEN '((s.sample_id*17+dbnum*11)%127)::bigint'
    ELSE format('orig.%I',attname) END,', ' ORDER BY attnum))
FROM pg_attribute WHERE attrelid='public.sample_stat_database'::regclass AND attnum>0 AND NOT attisdropped
\gexec
VACUUM ANALYZE samples;
VACUUM ANALYZE sample_stat_database;
SELECT count(*),pg_total_relation_size('sample_stat_database') FROM sample_stat_database;
SELECT count(DISTINCT datid) FROM sample_stat_database WHERE sample_id=1;
