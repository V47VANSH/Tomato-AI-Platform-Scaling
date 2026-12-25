-- Somebody answers for an application, access can be given to it, and all its keys stop together
-- (docs/decisions/0024). Its name never changes: costs and traces are found by it.

CREATE TABLE control.applications (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  name text NOT NULL CHECK (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$'), -- refund-agent
  description text NOT NULL DEFAULT '',
  owner_user_id uuid REFERENCES control.users (id), -- who answers for it. Empty: nobody has said so yet
  disabled_at timestamptz, -- none of its keys works
  created_by uuid REFERENCES control.users (id), -- empty: made by a service, not by a person
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, name),
  UNIQUE (id, team_id, name) -- lets a key prove that it carries the right name
);

ALTER TABLE control.applications ENABLE ROW LEVEL SECURITY;
GRANT SELECT, INSERT, UPDATE (description, owner_user_id, disabled_at) ON control.applications
  TO control_app, control_platform;
GRANT SELECT ON control.applications TO control_snapshot;
CREATE POLICY app_own_team ON control.applications TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_all ON control.applications TO control_platform USING (true);
CREATE POLICY snapshot_reads ON control.applications FOR SELECT TO control_snapshot USING (true);

-- Switching one off changes which keys work, so the gateways have to hear of it. From now on the migrator may attach
-- this function to new tables. Nobody can call it otherwise: it only runs as a trigger.
SET LOCAL ROLE function_owner;
GRANT EXECUTE ON FUNCTION control.note_settings_change() TO migrator;
INSERT INTO audit.allowed_actions (service, kind) VALUES
  ('control_app', 'application'), ('control_platform', 'application');
RESET ROLE;
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.applications
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
