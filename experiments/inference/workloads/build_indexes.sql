-- Run only in one dedicated, freshly loaded workload schema.
DO $$
DECLARE
    key_col record;
BEGIN
    FOR key_col IN
        SELECT c.table_schema, c.table_name, c.column_name
        FROM information_schema.columns c
        JOIN information_schema.tables t
          USING (table_schema, table_name)
        WHERE c.table_schema = current_schema()
          AND t.table_type = 'BASE TABLE'
          AND c.data_type IN ('bigint', 'integer')
          AND c.column_name ~ '(key|_sk)$'
        ORDER BY c.table_name, c.ordinal_position
    LOOP
        EXECUTE format('CREATE INDEX ON %I.%I USING btree (%I)',
                       key_col.table_schema, key_col.table_name, key_col.column_name);
    END LOOP;
END
$$;
ANALYZE;
