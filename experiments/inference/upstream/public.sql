-- setup
-- The harness wraps all cases in one transaction. Two reports both call
-- their table t. Use fujii_t for one of them and retain each projection.
-- https://www.postgresql.org/message-id/19619-fc646db1c6b2dc90@postgresql.org
CREATE TEMP TABLE nums (n numeric);
INSERT INTO nums VALUES (1.0), (1.00), (1.000);
ANALYZE nums;

-- https://www.postgresql.org/message-id/19713-635b8656d07464df@postgresql.org
CREATE TEMP TABLE bugseer_postgres_00010_window_scale (x numeric);
INSERT INTO bugseer_postgres_00010_window_scale VALUES (1.0), (1.00);
CREATE FUNCTION bugseer_postgres_00010_identity_numeric_window(numeric)
RETURNS numeric LANGUAGE plpgsql VOLATILE STRICT AS 'BEGIN RETURN $1; END';

-- https://www.postgresql.org/message-id/19649-2cabf1440793cc71@postgresql.org
CREATE TEMP TABLE t(id int primary key, j jsonb);
INSERT INTO t VALUES (1,'1'),(2,'1.0');

-- https://www.postgresql.org/message-id/CAHGQGwGnPNX=nK+nXL0ihh+8WObQnFWjnPi5uvxBFvbtqN9WmQ@mail.gmail.com
CREATE TEMP TABLE fujii_t (id int, num numeric);
INSERT INTO fujii_t VALUES (1, numeric '1.0'), (2, numeric '1.00');

-- PostgreSQL 18.6 src/test/regress/sql/{subselect,collate.icu.utf8}.sql.
-- https://github.com/postgres/postgres/commit/44fb59fc605ea0eabd58029bb8dc2c2416c42c3c
CREATE TYPE t_rec AS (x numeric);
CREATE TEMP TABLE pdt (id int, a t_rec);
INSERT INTO pdt VALUES
  (1, ROW(1.00)::t_rec),
  (2, ROW(1.0)::t_rec),
  (3, ROW(2)::t_rec);
CREATE COLLATION case_sensitive (provider = icu, locale = '');
CREATE COLLATION case_insensitive (provider = icu, locale = '@colStrength=secondary', deterministic = false);
CREATE TEMP TABLE pushdown_ci (id int, x text COLLATE case_insensitive);
INSERT INTO pushdown_ci VALUES (1, 'ABC'), (2, 'abc'), (3, 'def');

-- case 19619-window
SELECT n, c FROM (
  SELECT n, COUNT(*) OVER (PARTITION BY n) AS c
  FROM nums
) s
WHERE scale(n) = 1
ORDER BY 1;

-- case 19619-window-barrier
SELECT n, c FROM (
  SELECT n, COUNT(*) OVER (PARTITION BY n) AS c
  FROM nums
  OFFSET 0
) s
WHERE scale(n) = 1
ORDER BY 1;

-- case 19619-group
SELECT c FROM (
  SELECT n, COUNT(*)::int AS c FROM nums GROUP BY n
) s
WHERE scale(n) = 1;

-- case 19619-group-barrier
SELECT c FROM (
  SELECT n, COUNT(*)::int AS c FROM nums GROUP BY n OFFSET 0
) s
WHERE scale(n) = 1;

-- case 19619-having
SELECT n, COUNT(*)::int AS c FROM nums GROUP BY n HAVING scale(n) = 1;

-- case 19713-window
SELECT n
FROM
(
  SELECT x, count(*) OVER (PARTITION BY x) AS n
  FROM bugseer_postgres_00010_window_scale
) s
WHERE scale(x) = 1;

-- case 19713-window-barrier
SELECT n
FROM
(
  SELECT x, count(*) OVER (PARTITION BY x) AS n
  FROM bugseer_postgres_00010_window_scale
) s
WHERE scale(bugseer_postgres_00010_identity_numeric_window(x)) = 1;

-- case 19649-integer
SELECT j, c FROM (SELECT j, count(*) c FROM t GROUP BY j) s WHERE j::text = '1';

-- case 19649-decimal
SELECT j, c FROM (SELECT j, count(*) c FROM t GROUP BY j) s WHERE j::text = '1.0';

-- case 19649-equal
SELECT j, c FROM (SELECT j, count(*) c FROM t GROUP BY j) s WHERE j = '1'::jsonb;

-- case fujii-first
SELECT * FROM (
    SELECT DISTINCT ON (num) id, num FROM fujii_t ORDER BY num, id
) s WHERE scale(num) = 2;

-- case 44fb59fc-record-first
SELECT * FROM (SELECT DISTINCT ON (a) id, a FROM pdt ORDER BY a, id) s
WHERE a *= ROW(1.0)::t_rec;

-- case 44fb59fc-record-window
SELECT * FROM (
  SELECT id, a, count(*) OVER (PARTITION BY a) AS cnt FROM pdt
) s
WHERE a *= ROW(1.0)::t_rec;

-- case 44fb59fc-record-positive
SELECT * FROM (SELECT DISTINCT ON (a) id, a FROM pdt ORDER BY a, id) s
WHERE a = ROW(1.0)::t_rec;

-- case 44fb59fc-text-first
SELECT * FROM (SELECT DISTINCT ON (x) id, x FROM pushdown_ci ORDER BY x, id) s
WHERE x = 'abc' COLLATE case_sensitive;

-- case 44fb59fc-text-window
SELECT * FROM (
  SELECT id, x, count(*) OVER (PARTITION BY x) AS cnt FROM pushdown_ci
) s
WHERE x = 'abc' COLLATE case_sensitive;

-- case 44fb59fc-text-positive
SELECT * FROM (SELECT DISTINCT ON (x) id, x FROM pushdown_ci ORDER BY x, id) s
WHERE x = 'abc' COLLATE case_insensitive;

-- case 44fb59fc-text-ascii
SELECT * FROM (
  SELECT id, x, count(*) OVER (PARTITION BY x) AS cnt FROM pushdown_ci
) s
WHERE ascii(x) = 97;

-- case 264ddc9a-relabel
-- https://github.com/postgres/postgres/commit/264ddc9a678c41fca3435f26d7c581fd2b034cf8
SELECT * FROM (SELECT DISTINCT id FROM pdt) s
WHERE (CASE id::oid WHEN 1 THEN 1 ELSE 0 END) = 1;

-- case 264ddc9a-positive
SELECT * FROM (SELECT DISTINCT id FROM pdt) s
WHERE (CASE id WHEN 1 THEN 1 ELSE 0 END) = 1;
