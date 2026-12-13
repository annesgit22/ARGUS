-- Remove the ARGUS schema-drift event triggers from this database.
-- ARGUS falls back to checking the catalog before every question once they
-- are gone.

DROP EVENT TRIGGER IF EXISTS argus_ddl_end;
DROP EVENT TRIGGER IF EXISTS argus_sql_drop;
DROP FUNCTION IF EXISTS argus_notify_ddl_end();
DROP FUNCTION IF EXISTS argus_notify_sql_drop();
