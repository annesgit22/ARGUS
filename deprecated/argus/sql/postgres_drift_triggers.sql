-- ARGUS schema-drift event triggers: one-time setup by a database administrator.
--
-- ARGUS itself never runs this. It is strictly read-only: it only LISTENs on
-- the channel below and reads the catalog. Creating event triggers needs
-- superuser, so this is an installation step, the same as granting ARGUS its
-- read-only login.
--
-- Event triggers are per database: run this once in every database ARGUS
-- will connect to, e.g.
--
--     psql -U postgres -d olist -f postgres_drift_triggers.sql
--
-- After every DDL command commits, one notification per affected table is sent
-- on channel 'argus_schema_drift' with a JSON payload:
--
--     {"event": "ddl_command_end" | "sql_drop", "tag": "ALTER TABLE",
--      "schema": "public", "table": "orders"}
--
-- "table" is null when the affected table cannot be named (DROP INDEX, for
-- instance); ARGUS then re-reads the whole catalog instead.
--
-- NOTIFY is transactional, so a rolled-back migration sends nothing. Both
-- functions swallow their own errors: a fault here must never block DDL.
--
-- Safe to re-run. To remove: postgres_drift_triggers_uninstall.sql.

-- Remove the trigger older ARGUS demo builds installed on their own.
DROP EVENT TRIGGER IF EXISTS argus_ddl_watcher;
DROP FUNCTION IF EXISTS argus_notify_ddl();

CREATE OR REPLACE FUNCTION argus_notify_ddl_end()
RETURNS event_trigger
LANGUAGE plpgsql
AS $$
DECLARE
    cmd record;
    rel oid;
    sch text;
    tbl text;
BEGIN
    FOR cmd IN SELECT * FROM pg_event_trigger_ddl_commands() LOOP
        BEGIN
            rel := NULL;
            sch := NULL;
            tbl := NULL;

            -- Resolve whatever was touched (table, column, index, constraint)
            -- to the table it belongs to.
            IF cmd.classid = 'pg_class'::regclass THEN
                SELECT CASE WHEN c.relkind IN ('i', 'I')
                            THEN (SELECT i.indrelid FROM pg_index i WHERE i.indexrelid = c.oid)
                            ELSE c.oid END
                  INTO rel
                  FROM pg_class c
                 WHERE c.oid = cmd.objid;
            ELSIF cmd.classid = 'pg_constraint'::regclass THEN
                SELECT con.conrelid INTO rel FROM pg_constraint con WHERE con.oid = cmd.objid;
            END IF;

            IF rel IS NOT NULL AND rel <> 0 THEN
                SELECT n.nspname, c.relname
                  INTO sch, tbl
                  FROM pg_class c
                  JOIN pg_namespace n ON n.oid = c.relnamespace
                 WHERE c.oid = rel
                   AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
                   AND n.nspname NOT LIKE 'pg_temp%';
            END IF;

            IF tbl IS NOT NULL THEN
                PERFORM pg_notify(
                    'argus_schema_drift',
                    json_build_object(
                        'event', 'ddl_command_end',
                        'tag', cmd.command_tag,
                        'schema', sch,
                        'table', tbl
                    )::text
                );
            END IF;
        EXCEPTION WHEN OTHERS THEN
            RAISE WARNING 'argus_notify_ddl_end: %', SQLERRM;
        END;
    END LOOP;
EXCEPTION WHEN OTHERS THEN
    RAISE WARNING 'argus_notify_ddl_end: %', SQLERRM;
END;
$$;

CREATE OR REPLACE FUNCTION argus_notify_sql_drop()
RETURNS event_trigger
LANGUAGE plpgsql
AS $$
DECLARE
    obj record;
    sch text;
    tbl text;
BEGIN
    FOR obj IN SELECT * FROM pg_event_trigger_dropped_objects() LOOP
        CONTINUE WHEN obj.is_temporary;
        sch := NULL;
        tbl := NULL;

        IF obj.object_type IN ('table', 'view', 'materialized view', 'foreign table') THEN
            sch := obj.schema_name;
            tbl := obj.object_name;
        ELSIF obj.object_type IN ('table column', 'table constraint') THEN
            -- address_names is {schema, table, column-or-constraint}
            sch := obj.address_names[1];
            tbl := obj.address_names[2];
        ELSIF obj.object_type = 'index' AND obj.original THEN
            -- An explicit DROP INDEX. The index is already gone, so its table
            -- cannot be looked up: send a null table and let ARGUS re-read
            -- the catalog. (Indexes dropped along with their table or
            -- constraint are not "original" and are covered by that event.)
            sch := obj.schema_name;
        ELSE
            CONTINUE;
        END IF;

        PERFORM pg_notify(
            'argus_schema_drift',
            json_build_object(
                'event', 'sql_drop',
                'tag', TG_TAG,
                'schema', sch,
                'table', tbl
            )::text
        );
    END LOOP;
EXCEPTION WHEN OTHERS THEN
    RAISE WARNING 'argus_notify_sql_drop: %', SQLERRM;
END;
$$;

DROP EVENT TRIGGER IF EXISTS argus_ddl_end;
CREATE EVENT TRIGGER argus_ddl_end
    ON ddl_command_end
    EXECUTE FUNCTION argus_notify_ddl_end();

DROP EVENT TRIGGER IF EXISTS argus_sql_drop;
CREATE EVENT TRIGGER argus_sql_drop
    ON sql_drop
    EXECUTE FUNCTION argus_notify_sql_drop();
