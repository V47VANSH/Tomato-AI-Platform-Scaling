-- A knowledge base is a box of documents that agents, programs and people can search. It is a thing like a model or a route,
-- so the same lists say who may use it. A combined one is a team's own choice of documents from several
-- (docs/decisions/0057).

ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check
    CHECK (kind IN ('provider', 'model', 'route', 'guardrail', 'tool_server', 'tool', 'knowledge_base'));

CREATE TABLE knowledge.bases (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- whose it is
  name text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$'), -- part of its address, like that of a tool server
  description text NOT NULL DEFAULT '', -- a model reads it, to know when to look here
  is_combined boolean NOT NULL DEFAULT false,
  data_level text NOT NULL DEFAULT 'internal'
    CHECK (data_level IN ('public', 'internal', 'confidential', 'restricted')), -- of what is written in it
  enabled boolean NOT NULL DEFAULT true,
  created_by uuid NOT NULL REFERENCES control.users (id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX bases_by_team ON knowledge.bases (team_id);

CREATE TABLE knowledge.documents (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  base_id uuid NOT NULL REFERENCES knowledge.bases (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id), -- again, so that the row rules need no other table
  name text NOT NULL CHECK (name <> ''),
  enabled boolean NOT NULL DEFAULT true,
  responsible_id uuid REFERENCES control.users (id), -- whom one asks about it
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (base_id, name)
);

-- A document never changes. A new version of it is prepared, approved by a second person, and then counts.
CREATE TABLE knowledge.versions (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  document_id uuid NOT NULL REFERENCES knowledge.documents (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  number integer NOT NULL CHECK (number > 0),
  file_name text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('markdown', 'text', 'pdf', 'word')),
  content bytea NOT NULL, -- as it was uploaded
  valid_from date, -- null: as soon as it is approved
  valid_until date, -- the last day. null: it has no end
  uploaded_by uuid NOT NULL REFERENCES control.users (id),
  uploaded_at timestamptz NOT NULL DEFAULT now(),

  -- What the agent runtime makes of it.
  state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'reading', 'ready', 'failed')),
  begun_at timestamptz, -- if that takes too long, somebody else begins again
  problem text NOT NULL DEFAULT '',
  text text NOT NULL DEFAULT '', -- all that could be read in it
  findings jsonb NOT NULL DEFAULT '[]', -- [{"kind": "email", "count": 2, "example": "…write to [email] for…"}]
  answers jsonb NOT NULL DEFAULT '[]', -- to the saved questions: [{"question": "…", "is_found": true}]

  decision text NOT NULL DEFAULT 'waiting' CHECK (decision IN ('waiting', 'approved', 'refused')),
  decided_by uuid REFERENCES control.users (id),
  decided_at timestamptz,
  reason text NOT NULL DEFAULT '',
  UNIQUE (document_id, number),
  CONSTRAINT begins_before_it_ends CHECK (valid_from <= valid_until),
  CONSTRAINT nobody_approves_their_own CHECK (decision <> 'approved' OR decided_by <> uploaded_by),
  CONSTRAINT only_what_could_be_read CHECK (decision <> 'approved' OR state = 'ready')
);
CREATE INDEX versions_to_read ON knowledge.versions (uploaded_at) WHERE state IN ('queued', 'reading');

-- The parts that a search finds.
CREATE TABLE knowledge.passages (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  version_id uuid NOT NULL REFERENCES knowledge.versions (id) ON DELETE CASCADE,
  position integer NOT NULL,
  heading text NOT NULL, -- "Refunds > Cold food", or "Page 3"
  text text NOT NULL,
  model text NOT NULL, -- that made the next column. Only the same model can compare it
  meaning vector(384) NOT NULL,
  words tsvector NOT NULL GENERATED ALWAYS AS (to_tsvector('english', heading || ' ' || text)) STORED,
  UNIQUE (version_id, position)
);

-- What a combined base contains.
CREATE TABLE knowledge.chosen_documents (
  base_id uuid NOT NULL REFERENCES knowledge.bases (id) ON DELETE CASCADE,
  document_id uuid NOT NULL REFERENCES knowledge.documents (id) ON DELETE CASCADE,
  PRIMARY KEY (base_id, document_id)
);
CREATE INDEX chosen_documents_by_document ON knowledge.chosen_documents (document_id);

-- Questions that must find a certain document. They are asked again before a new version counts.
CREATE TABLE knowledge.questions (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  base_id uuid NOT NULL REFERENCES knowledge.bases (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  question text NOT NULL CHECK (question <> ''),
  document_id uuid NOT NULL REFERENCES knowledge.documents (id) ON DELETE CASCADE,
  UNIQUE (base_id, question)
);

-- Every search, for 90 days: what is asked, what nobody finds, and which documents nobody needs.
CREATE TABLE knowledge.searches (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  base_id uuid NOT NULL REFERENCES knowledge.bases (id) ON DELETE CASCADE,
  asked_by_team uuid NOT NULL REFERENCES control.teams (id),
  application text NOT NULL,
  question text NOT NULL, -- without personal data
  found uuid[] NOT NULL, -- the documents, the best first
  took_ms integer NOT NULL,
  searched_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX searches_by_base ON knowledge.searches (base_id, searched_at DESC);

-- What counts today, by the calendar of India: of each document the newest approved version that has begun, unless it is over.
CREATE VIEW knowledge.current_versions WITH (security_invoker = true) AS
SELECT * FROM (
  SELECT DISTINCT ON (document_id) id, document_id, number, valid_from, valid_until
  FROM knowledge.versions
  WHERE decision = 'approved' AND (valid_from IS NULL OR valid_from <= (now() AT TIME ZONE 'Asia/Kolkata')::date)
  ORDER BY document_id, number DESC
) AS newest
WHERE valid_until IS NULL OR valid_until >= (now() AT TIME ZONE 'Asia/Kolkata')::date;

CREATE FUNCTION control.keep_knowledge_base() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND (NEW.team_id, NEW.name, NEW.is_combined) IS DISTINCT FROM (OLD.team_id, OLD.name, OLD.is_combined) THEN
    RAISE EXCEPTION 'whose it is, its name and its kind stay' USING ERRCODE = 'check_violation';
  END IF;
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved)
  VALUES (NEW.id, 'knowledge_base', NEW.name, NEW.name, NEW.team_id, NEW.enabled, true)
  ON CONFLICT (id) DO UPDATE SET is_on = excluded.is_on;
  RETURN NULL;
END
$$;

-- A tool server and a knowledge base are found at the same kind of address, so they share their names.
GRANT CREATE ON SCHEMA control TO function_owner;
SET LOCAL ROLE function_owner;
CREATE OR REPLACE FUNCTION control.is_server_name_taken(p_name text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (SELECT FROM control.things WHERE kind IN ('tool_server', 'knowledge_base') AND name = p_name)
    OR EXISTS (SELECT FROM control.teams WHERE slug = p_name)
$$;
RESET ROLE;
REVOKE CREATE ON SCHEMA control FROM function_owner;

-- Has this team got that thing at this moment, as a whole or for some of its people? The gateway has already checked who is
-- asking. This is the second lock, for a mistake there: what another team has never reaches a search.
CREATE FUNCTION control.team_has(p_thing uuid, p_team uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (
    SELECT FROM control.things WHERE id = p_thing AND is_on AND (
      team_id = p_team OR EXISTS (
        SELECT FROM control.grants
        WHERE thing_id = p_thing AND given_in_team_id = things.team_id AND may = 'use'
          AND (ends_at IS NULL OR ends_at > now()) AND (to_kind = 'everyone' OR to_team_id = p_team)
      )
    )
  )
$$;

CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON knowledge.bases
  FOR EACH ROW EXECUTE FUNCTION control.keep_knowledge_base();
CREATE TRIGGER is_no_thing_any_more AFTER DELETE ON knowledge.bases
  FOR EACH ROW EXECUTE FUNCTION control.forget_thing();
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON knowledge.bases
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
-- A combined base is as sensitive as the most sensitive one in it.
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON knowledge.chosen_documents
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
