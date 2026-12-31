\set ON_ERROR_STOP on
CREATE EXTENSION dblink;
CREATE EXTENSION pg_stat_statements;
CREATE EXTENSION pg_profile;
-- Each invocation runs in its own transaction. Sample times have second resolution.
SELECT 'SELECT result FROM take_sample();', 'SELECT pg_sleep(1.01);'
FROM generate_series(1,201)
\gexec
SELECT server_id, min(sample_id), max(sample_id), min(sample_time), max(sample_time)
FROM samples GROUP BY server_id;
DO $$
BEGIN
    IF (SELECT count(DISTINCT sample_time) FROM samples) <> 201 THEN
        RAISE EXCEPTION 'Each snapshot needs a different timestamp';
    END IF;
END
$$;
