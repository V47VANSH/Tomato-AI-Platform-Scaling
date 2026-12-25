-- One line of an access list: who may use, manage or approve a thing, and until when.

CREATE TABLE control.grants (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  thing_id uuid NOT NULL REFERENCES control.things (id) ON DELETE CASCADE,
  -- In the owner's team, a grant opens the thing. In any other team it opens nothing: it only chooses, among that
  -- team's own people, who gets a thing which the team has got and keeps for some.
  given_in_team_id uuid NOT NULL REFERENCES control.teams (id),
  may text NOT NULL DEFAULT 'use' CHECK (may IN ('use', 'manage', 'approve')),
  to_kind text NOT NULL CHECK (to_kind IN ('everyone', 'team', 'role', 'person', 'application', 'agent')),
  to_team_id uuid REFERENCES control.teams (id), -- where it counts, because each team pays for itself
  to_id uuid, -- which role, person, application or agent
  given_by uuid REFERENCES control.users (id), -- empty: a service did it
  ends_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (thing_id, given_in_team_id, may, to_kind, to_team_id, to_id),
  CONSTRAINT everyone_has_no_team CHECK ((to_kind = 'everyone') = (to_team_id IS NULL)),
  CONSTRAINT names_somebody CHECK ((to_kind IN ('everyone', 'team')) = (to_id IS NULL)),
  CONSTRAINT strangers_only_use CHECK (may = 'use' OR (to_team_id IS NOT NULL AND to_team_id = given_in_team_id))
);
CREATE INDEX grants_by_receiver ON control.grants (to_team_id, to_id);
CREATE INDEX grants_by_giver ON control.grants (given_in_team_id);

-- "In our team, only those whom we have chosen." Without a row, everybody in the team has what the team has.
CREATE TABLE control.kept_things (
  team_id uuid NOT NULL REFERENCES control.teams (id),
  thing_id uuid NOT NULL REFERENCES control.things (id) ON DELETE CASCADE,
  PRIMARY KEY (team_id, thing_id)
);
CREATE INDEX kept_things_by_thing ON control.kept_things (thing_id);

-- Such an application gets only what its team has chosen for it by name.
ALTER TABLE control.applications ADD COLUMN is_limited boolean NOT NULL DEFAULT false;

-- Until now every team could use everything that was approved. That stays.
INSERT INTO control.grants (thing_id, given_in_team_id, to_kind)
SELECT id, team_id, 'everyone' FROM control.things
WHERE is_approved AND box_id IS NULL AND team_id = control.platform_team()
  AND NOT EXISTS (SELECT FROM control.routes WHERE routes.id = things.id AND routes.team_id IS NOT NULL);

-- Whoever leaves a team loses what they had there, also if they come back one day. The same for a role that is gone.
CREATE FUNCTION control.forget_grants_of_a_member() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  DELETE FROM control.grants WHERE to_kind = 'person' AND to_team_id = OLD.team_id AND to_id = OLD.user_id;
  RETURN NULL;
END
$$;
CREATE FUNCTION control.forget_grants_of_a_role() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  DELETE FROM control.grants WHERE to_kind = 'role' AND to_id = OLD.id;
  RETURN NULL;
END
$$;
CREATE TRIGGER loses_access AFTER DELETE ON control.team_members
  FOR EACH ROW EXECUTE FUNCTION control.forget_grants_of_a_member();
CREATE TRIGGER loses_access AFTER DELETE ON control.roles
  FOR EACH ROW EXECUTE FUNCTION control.forget_grants_of_a_role();
