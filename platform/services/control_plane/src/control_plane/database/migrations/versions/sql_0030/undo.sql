SET CONSTRAINTS ALL IMMEDIATE; -- Postgres refuses to change a table that still has something to check
ALTER TABLE control.tool_servers DROP COLUMN result_level;
