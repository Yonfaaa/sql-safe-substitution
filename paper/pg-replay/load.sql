\set ON_ERROR_STOP on
SELECT version(), datcollate, current_setting('server_encoding') FROM pg_database WHERE datname=current_database();
CREATE DATABASE tpch;
CREATE DATABASE tpcds;
CREATE DATABASE pgexercises;
CREATE DATABASE profile;
\c tpch
\cd /inputs/data/tpch
\i load.sql
\i /inputs/build_indexes.sql
\echo loaded tpch
\c tpcds
\cd /inputs/data/tpcds
\i load.sql
\i /inputs/build_indexes.sql
\echo loaded tpcds
\c pgexercises
\cd /inputs/data/pgexercises
\i load.sql
\echo loaded pgexercises
\c profile
\i /inputs/extra/data/repository.sql
ANALYZE;
\echo loaded profile
