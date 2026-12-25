-- Some calls of tools need a person: because the tool is marked so, or because a rule says so, such as "refunds above ₹500".
-- The call then waits here, and somebody else decides about exactly these values (docs/decisions/0056).

-- A rule only makes things stricter. Whom it covers is chosen as for a policy.
CREATE TABLE control.tool_rules (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- who made it
  name text NOT NULL,
  covers text NOT NULL DEFAULT 'own' CHECK (covers IN ('own', 'all', 'chosen')),
  chosen_teams uuid[] NOT NULL DEFAULT '{}',
  outcome text NOT NULL CHECK (outcome IN ('ask', 'refuse')),
  tools text[] NOT NULL DEFAULT '{}', -- "orders-shop/cancel_order" or "orders-shop/*". None: all tools
  effects text[] NOT NULL DEFAULT '{}' CHECK (effects <@ ARRAY['read', 'write', 'destroy', 'unknown']), -- none: whatever it does
  arguments jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(arguments) = 'array'), -- [{"name": "amount", "is": "over", "value": "500"}]
  only_for jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(only_for) = 'array'), -- all of these must hold
  exceptions jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(exceptions) = 'array'), -- one of these is enough
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, name),
  CONSTRAINT only_the_platform_covers_others CHECK (covers = 'own' OR team_id = control.platform_team()),
  CONSTRAINT teams_go_with_chosen CHECK ((covers = 'chosen') = (chosen_teams <> '{}'))
);
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.tool_rules
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();

ALTER TABLE control.tool_rules ENABLE ROW LEVEL SECURITY;
GRANT SELECT, DELETE,
  INSERT (team_id, name, covers, chosen_teams, outcome, tools, effects, arguments, only_for, exceptions),
  UPDATE (name, covers, chosen_teams, outcome, tools, effects, arguments, only_for, exceptions)
  ON control.tool_rules TO control_app;
GRANT SELECT ON control.tool_rules TO control_platform, control_snapshot, function_owner;
CREATE POLICY app_own_team ON control.tool_rules TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_reads ON control.tool_rules FOR SELECT TO control_platform USING (true);
CREATE POLICY snapshot_reads ON control.tool_rules FOR SELECT TO control_snapshot USING (true);
CREATE POLICY owner_reads ON control.tool_rules FOR SELECT TO function_owner USING (true);

CREATE TABLE control.tool_calls (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- whose key asked. Somebody of this team decides
  fingerprint text NOT NULL, -- of who asks, the tool and the exact values. The next call with the same one is this call again
  tool_id uuid NOT NULL, -- without a reference: what was decided stays when the tool is gone
  tool text NOT NULL, -- "orders-shop/cancel_order"
  effect text NOT NULL,
  arguments text NOT NULL, -- as JSON, with a sign in place of each piece of personal data
  why text NOT NULL, -- the name of the rule. Empty: the tool is marked so
  person_id uuid REFERENCES control.users (id), -- who asked. Null: an application
  application text NOT NULL,
  request_id text NOT NULL, -- its trace
  status text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'approved', 'refused', 'used')),
  created_at timestamptz NOT NULL DEFAULT now(),
  ends_at timestamptz NOT NULL DEFAULT now() + interval '1 day', -- after that it is as if nobody had asked or decided
  decided_by uuid REFERENCES control.users (id),
  decided_at timestamptz,
  reason text NOT NULL DEFAULT '', -- why somebody refused it. The model reads it
  CONSTRAINT nobody_decides_about_themselves CHECK (decided_by <> person_id)
);
CREATE INDEX tool_calls_by_team ON control.tool_calls (team_id, created_at DESC);
CREATE INDEX tool_calls_by_fingerprint ON control.tool_calls (team_id, fingerprint);
-- Two calls at the same moment are one question.
CREATE UNIQUE INDEX one_waiting_call ON control.tool_calls (team_id, fingerprint) WHERE status = 'waiting';

ALTER TABLE control.tool_calls ENABLE ROW LEVEL SECURITY;
GRANT SELECT, UPDATE (status, ends_at, decided_by, decided_at, reason) ON control.tool_calls TO control_app;
CREATE POLICY app_sees_its_team ON control.tool_calls FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_decides ON control.tool_calls FOR UPDATE TO control_app
  USING (
    team_id = (SELECT control.current_team()) AND status = 'waiting' AND ends_at > now()
    AND person_id IS DISTINCT FROM (SELECT control.current_person())
  )
  WITH CHECK (status IN ('approved', 'refused') AND decided_by = (SELECT control.current_person()));
-- For the questions of the gateway.
GRANT SELECT, DELETE, INSERT, UPDATE (status) ON control.tool_calls TO control_platform;
CREATE POLICY platform_all ON control.tool_calls TO control_platform USING (true);

-- What a team is told about the rules of the company.
CREATE FUNCTION control.company_tool_rules(p_team uuid) RETURNS TABLE (
  id uuid, name text, outcome text, tools text[], effects text[], arguments jsonb
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT id, name, outcome, tools, effects, arguments FROM control.tool_rules
  WHERE (covers = 'all' OR (covers = 'chosen' AND p_team = ANY (chosen_teams)))
    AND (session_user <> 'control_app' OR p_team = control.current_team())
  ORDER BY name
$$;
GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.company_tool_rules(uuid) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.company_tool_rules(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.company_tool_rules(uuid) TO control_app, control_platform;
RESET ROLE;
