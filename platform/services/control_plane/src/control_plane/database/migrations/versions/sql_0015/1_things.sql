-- Everything that somebody can be given access to: a provider account, a model, a route, and whatever follows
-- (docs/decisions/0041). A thing has a row in the table of its own kind and one here, with the same id. The rows here
-- are written by triggers, so no code can forget them.

CREATE TABLE control.things (
  id uuid PRIMARY KEY,
  kind text NOT NULL CHECK (kind IN ('provider', 'model', 'route')),
  name text NOT NULL,
  name_for_others text NOT NULL, -- "refunds/chat": two teams may both have a route "chat". A team's short name stays
  team_id uuid NOT NULL REFERENCES control.teams (id), -- its owner. The Platform team owns what is for all teams
  box_id uuid REFERENCES control.things (id) ON DELETE CASCADE, -- a model is in an account. Who has the box has the thing
  -- The next three also look at the box: a model in an account that is switched off is off.
  is_on boolean NOT NULL DEFAULT true,
  is_approved boolean NOT NULL DEFAULT true, -- false: only its own team can use it, whatever its access list says
  is_test boolean NOT NULL DEFAULT false, -- it only pretends, so only teams that test can use it
  is_listed boolean NOT NULL DEFAULT false -- others may see that it exists, and ask for it
);
CREATE INDEX things_by_team ON control.things (team_id);
CREATE INDEX things_by_box ON control.things (box_id);

CREATE FUNCTION control.keep_provider() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved, is_test)
  VALUES (NEW.id, 'provider', NEW.name, NEW.name, control.platform_team(), NEW.enabled, NEW.is_approved, NEW.is_test)
  ON CONFLICT (id) DO UPDATE SET name = excluded.name, name_for_others = excluded.name, is_on = excluded.is_on,
    is_approved = excluded.is_approved;

  UPDATE control.things
  SET is_on = models.enabled AND NEW.enabled, is_approved = NEW.is_approved
  FROM control.models
  WHERE models.id = things.id AND models.provider_id = NEW.id;

  -- What the Platform team approves is for all teams. Whoever wants it for a few takes this line back.
  IF NEW.is_approved AND (TG_OP = 'INSERT' OR NOT OLD.is_approved) THEN
    INSERT INTO control.grants (thing_id, given_in_team_id, to_kind)
    VALUES (NEW.id, control.platform_team(), 'everyone') ON CONFLICT DO NOTHING;
  END IF;
  RETURN NULL;
END
$$;

CREATE FUNCTION control.keep_model() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, box_id, is_on, is_approved, is_test)
  SELECT NEW.id, 'model', NEW.alias, NEW.alias, box.team_id, box.id, NEW.enabled AND box.is_on, box.is_approved,
    box.is_test
  FROM control.things AS box WHERE box.id = NEW.provider_id
  ON CONFLICT (id) DO UPDATE SET name = excluded.name, name_for_others = excluded.name, is_on = excluded.is_on;
  RETURN NULL;
END
$$;

CREATE FUNCTION control.keep_route() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id)
  SELECT NEW.id, 'route', NEW.name, CASE WHEN is_platform THEN NEW.name ELSE slug || '/' || NEW.name END, teams.id
  FROM control.teams WHERE teams.id = coalesce(NEW.team_id, control.platform_team())
  ON CONFLICT (id) DO UPDATE SET name = excluded.name, name_for_others = excluded.name_for_others;
  IF TG_OP = 'INSERT' AND NEW.team_id IS NULL THEN -- a route that all teams share
    INSERT INTO control.grants (thing_id, given_in_team_id, to_kind) VALUES (NEW.id, control.platform_team(), 'everyone');
  END IF;
  RETURN NULL;
END
$$;

-- A route whose models all pretend is itself one for tests.
CREATE FUNCTION control.keep_route_targets() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  v_route uuid := coalesce(NEW.route_id, OLD.route_id);
  v_is_test boolean := (
    SELECT coalesce(bool_and(models.is_test), false)
    FROM control.route_targets JOIN control.things AS models ON models.id = model_id WHERE route_id = v_route
  );
BEGIN
  UPDATE control.things SET is_test = v_is_test WHERE id = v_route AND is_test <> v_is_test;
  RETURN NULL;
END
$$;

CREATE FUNCTION control.forget_thing() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  DELETE FROM control.things WHERE id = OLD.id; -- its access list goes with it
  RETURN NULL;
END
$$;

CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.providers
  FOR EACH ROW EXECUTE FUNCTION control.keep_provider();
CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.models
  FOR EACH ROW EXECUTE FUNCTION control.keep_model();
CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.routes
  FOR EACH ROW EXECUTE FUNCTION control.keep_route();
CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE OR DELETE ON control.route_targets
  FOR EACH ROW EXECUTE FUNCTION control.keep_route_targets();
CREATE TRIGGER is_no_thing_any_more AFTER DELETE ON control.routes
  FOR EACH ROW EXECUTE FUNCTION control.forget_thing();

-- What exists already.
INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved, is_test)
SELECT id, 'provider', name, name, control.platform_team(), enabled, is_approved, is_test FROM control.providers;
INSERT INTO control.things (id, kind, name, name_for_others, team_id, box_id, is_on, is_approved, is_test)
SELECT models.id, 'model', alias, alias, control.platform_team(), provider_id, models.enabled AND providers.enabled,
  is_approved, is_test
FROM control.models JOIN control.providers ON providers.id = provider_id;
INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_test)
SELECT routes.id, 'route', routes.name, CASE WHEN is_platform THEN routes.name ELSE slug || '/' || routes.name END,
  teams.id, coalesce((
  SELECT bool_and(is_test) FROM control.route_targets JOIN control.things AS models ON models.id = model_id
  WHERE route_id = routes.id
), false)
FROM control.routes JOIN control.teams ON teams.id = coalesce(routes.team_id, control.platform_team());
