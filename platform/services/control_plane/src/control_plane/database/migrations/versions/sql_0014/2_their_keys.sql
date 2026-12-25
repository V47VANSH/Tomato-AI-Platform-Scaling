-- Every key of an application belongs to it. Until now it only carried a name, and the terminal took any text for it.

UPDATE control.api_keys
SET application = coalesce(nullif(trim(BOTH '-' FROM regexp_replace(lower(application), '[^a-z0-9]+', '-', 'g')), ''), 'unnamed')
WHERE owner_kind = 'application';

INSERT INTO control.applications (team_id, name)
SELECT DISTINCT team_id, application FROM control.api_keys WHERE owner_kind = 'application';

ALTER TABLE control.api_keys ADD COLUMN application_id uuid;
UPDATE control.api_keys
SET application_id = applications.id
FROM control.applications
WHERE owner_kind = 'application' AND applications.team_id = api_keys.team_id AND applications.name = api_keys.application;

SET CONSTRAINTS ALL IMMEDIATE; -- the triggers of the lines above have to run before the table can be changed

ALTER TABLE control.api_keys
  ADD CONSTRAINT its_application FOREIGN KEY (application_id, team_id, application)
    REFERENCES control.applications (id, team_id, name),
  ADD CONSTRAINT applications_and_nobody_else CHECK ((owner_kind = 'application') = (application_id IS NOT NULL));
CREATE INDEX api_keys_by_application ON control.api_keys (application_id);
