SET CONSTRAINTS ALL IMMEDIATE; -- Postgres refuses to change a table that still has something to check
DROP TABLE control.opinions;
ALTER TABLE control.applications DROP COLUMN text_readers, DROP COLUMN keeps_texts;
ALTER TABLE control.teams DROP COLUMN text_days;
