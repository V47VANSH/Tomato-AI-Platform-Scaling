-- An agent is an application whose program we run ourselves (docs/decisions/0059). So it has the same id as its application: the
-- lists that say what an application may use, its limits, its traces and its off switch are those of the agent too.

ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check CHECK (
    kind IN ('provider', 'model', 'route', 'guardrail', 'tool_server', 'tool', 'knowledge_base', 'agent', 'skill')
  );

CREATE TABLE control.agents (
  id uuid PRIMARY KEY REFERENCES control.applications (id),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- again, so that the row rules need no other table
  name text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$'), -- part of its address. The same as its application's
  title text NOT NULL CHECK (title <> ''), -- for people: "Travel helper"
  runs_elsewhere boolean NOT NULL DEFAULT false, -- then its program has keys of its application, and no versions here
  role_id uuid NOT NULL REFERENCES control.roles (id), -- what it may do. What it may do it with is in the access lists
  live_version_id uuid, -- NULL: people can only try it so far
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agents_by_team ON control.agents (team_id);

-- Never changed. Going back means that an older one is live again.
CREATE TABLE control.agent_versions (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  agent_id uuid NOT NULL REFERENCES control.agents (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  number integer NOT NULL CHECK (number > 0),
  instructions text NOT NULL CHECK (instructions <> ''),
  model text NOT NULL, -- the name of a model or a route, as in any request
  things uuid[] NOT NULL DEFAULT '{}', -- the tools, knowledge bases, skills and other agents that it uses
  remembers boolean NOT NULL DEFAULT false, -- things about a person, from one conversation to the next
  most_steps integer NOT NULL CHECK (most_steps BETWEEN 1 AND 100), -- questions to the model in one run
  most_seconds integer NOT NULL CHECK (most_seconds BETWEEN 5 AND 3600), -- of work, without the time in which it waits
  most_tokens integer NOT NULL CHECK (most_tokens > 0),
  note text NOT NULL DEFAULT '', -- what is new
  created_by uuid NOT NULL REFERENCES control.users (id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (agent_id, number)
);
ALTER TABLE control.agents
  ADD CONSTRAINT live_version_exists FOREIGN KEY (live_version_id) REFERENCES control.agent_versions (id);

-- Instructions for one kind of work, written once for many agents. An agent sees the description of each, and reads one when it
-- needs it. So ten skills cost a few words in each question and not ten pages.
CREATE TABLE control.skills (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  name text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  description text NOT NULL CHECK (description <> ''), -- when an agent should read it
  content text NOT NULL CHECK (content <> ''),
  enabled boolean NOT NULL DEFAULT true,
  changed_by uuid NOT NULL REFERENCES control.users (id),
  changed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX skills_by_team ON control.skills (team_id);

-- A timetable: what an agent does by itself, such as "every morning at eight".
CREATE TABLE control.agent_schedules (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  agent_id uuid NOT NULL REFERENCES control.agents (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  name text NOT NULL CHECK (name <> ''),
  question text NOT NULL CHECK (question <> ''), -- what it is asked each time
  days integer[] NOT NULL CHECK (cardinality(days) > 0 AND days <@ ARRAY[1, 2, 3, 4, 5, 6, 7]), -- 1 is Monday
  at_time time NOT NULL, -- in India
  enabled boolean NOT NULL DEFAULT true,
  next_at timestamptz NOT NULL,
  created_by uuid NOT NULL REFERENCES control.users (id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agent_schedules_by_agent ON control.agent_schedules (agent_id);

-- The next time after a moment, by the clock of India.
CREATE FUNCTION control.next_time(p_days integer[], p_at time, p_after timestamptz) RETURNS timestamptz
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
  SELECT min(moment AT TIME ZONE 'Asia/Kolkata')
  FROM generate_series(0, 7) AS later
  CROSS JOIN LATERAL (SELECT (p_after AT TIME ZONE 'Asia/Kolkata')::date + later + p_at) AS moments (moment)
  WHERE extract(isodow FROM moment) = ANY (p_days) AND moment AT TIME ZONE 'Asia/Kolkata' > p_after
$$;

CREATE FUNCTION control.keep_agent() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND (NEW.team_id, NEW.name, NEW.runs_elsewhere) IS DISTINCT FROM (OLD.team_id, OLD.name, OLD.runs_elsewhere) THEN
    RAISE EXCEPTION 'whose it is, its name and where it runs stay' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.live_version_id IS NOT NULL AND NOT EXISTS (
    SELECT FROM control.agent_versions WHERE id = NEW.live_version_id AND agent_id = NEW.id
  ) THEN
    RAISE EXCEPTION 'this is a version of another agent' USING ERRCODE = 'check_violation';
  END IF;
  -- One that runs elsewhere has no address here, so there is nothing that could be given to others.
  IF NOT NEW.runs_elsewhere THEN
    INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved)
    SELECT NEW.id, 'agent', NEW.name, NEW.name, NEW.team_id, disabled_at IS NULL AND NEW.live_version_id IS NOT NULL, true
    FROM control.applications WHERE id = NEW.id
    ON CONFLICT (id) DO UPDATE SET is_on = excluded.is_on;
  END IF;
  RETURN NULL;
END
$$;

-- Its off switch is that of its application.
CREATE FUNCTION control.keep_agent_of_application() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  UPDATE control.things SET is_on = NEW.disabled_at IS NULL AND agents.live_version_id IS NOT NULL
  FROM control.agents WHERE agents.id = NEW.id AND things.id = NEW.id;
  RETURN NULL;
END
$$;

CREATE FUNCTION control.keep_skill() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND (NEW.team_id, NEW.name) IS DISTINCT FROM (OLD.team_id, OLD.name) THEN
    RAISE EXCEPTION 'whose it is and its name stay' USING ERRCODE = 'check_violation';
  END IF;
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved)
  VALUES (NEW.id, 'skill', NEW.name, NEW.name, NEW.team_id, NEW.enabled, true)
  ON CONFLICT (id) DO UPDATE SET is_on = excluded.is_on;
  RETURN NULL;
END
$$;

CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.agents
  FOR EACH ROW EXECUTE FUNCTION control.keep_agent();
CREATE TRIGGER is_an_agent AFTER UPDATE OF disabled_at ON control.applications
  FOR EACH ROW EXECUTE FUNCTION control.keep_agent_of_application();
CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.skills
  FOR EACH ROW EXECUTE FUNCTION control.keep_skill();
CREATE TRIGGER is_no_thing_any_more AFTER DELETE ON control.skills
  FOR EACH ROW EXECUTE FUNCTION control.forget_thing();
-- The gateways know who may come as which agent.
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.agents
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
