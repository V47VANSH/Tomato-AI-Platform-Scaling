-- Only a note for people. A route does not look at it: "fastest" measures by itself.
ALTER TABLE control.models ADD COLUMN is_slow boolean NOT NULL DEFAULT false;
GRANT UPDATE (is_slow) ON control.models TO control_app;

-- The catalog adds what is missing and never changes a row, so the one that is there already is changed here.
UPDATE control.models SET is_slow = true WHERE alias = 'nemotron-3.5-lightning';
