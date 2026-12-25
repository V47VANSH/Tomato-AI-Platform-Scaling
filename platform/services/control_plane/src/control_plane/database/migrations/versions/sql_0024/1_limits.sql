-- A limit is one more line that requests must not cross, besides the budgets of their team: "each person may spend ₹200 a
-- day". It is chosen like a policy: for whom, and for which requests (docs/decisions/0052).
CREATE TABLE control.limits (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- who made it
  name text NOT NULL,
  covers text NOT NULL DEFAULT 'own' CHECK (covers IN ('own', 'all', 'chosen')),
  chosen_teams uuid[] NOT NULL DEFAULT '{}',
  for_each text NOT NULL CHECK (for_each IN ('together', 'team', 'person', 'application', 'model')),
  period text NOT NULL CHECK (period IN ('minute', 'hour', 'day', 'week', 'month', 'quarter', 'total')),
  limit_micro_inr bigint CHECK (limit_micro_inr >= 0),
  limit_tokens bigint CHECK (limit_tokens >= 0),
  limit_requests bigint CHECK (limit_requests >= 0),
  only_warns boolean NOT NULL DEFAULT false, -- nobody is refused, but somebody is told
  only_for jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(only_for) = 'array'), -- all of these must hold
  exceptions jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(exceptions) = 'array'), -- one of these is enough
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, name),
  CONSTRAINT only_the_platform_covers_others CHECK (covers = 'own' OR team_id = control.platform_team()),
  CONSTRAINT teams_go_with_chosen CHECK ((covers = 'chosen') = (chosen_teams <> '{}')),
  CONSTRAINT limits_something CHECK (coalesce(limit_micro_inr, limit_tokens, limit_requests) IS NOT NULL)
);
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.limits
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();

-- What was used of a limit, by one person, team, application or model, in one period. The gateway counts the same in Redis,
-- and the ingester adds it here together with the ledger.
CREATE TABLE billing.limit_use (
  counter text PRIMARY KEY, -- limit, subject and period in one name, as the gateway has it
  limit_id uuid NOT NULL, -- without a reference: usage may still arrive when the limit is gone
  subject text NOT NULL,
  ends_at timestamptz, -- null: never
  micro_inr bigint NOT NULL,
  tokens bigint NOT NULL,
  requests bigint NOT NULL
);
CREATE INDEX limit_use_by_limit ON billing.limit_use (limit_id);

ALTER TABLE control.limits ENABLE ROW LEVEL SECURITY;
GRANT SELECT, DELETE,
  INSERT (
    team_id, name, covers, chosen_teams, for_each, period, limit_micro_inr, limit_tokens, limit_requests, only_warns,
    only_for, exceptions
  ),
  UPDATE (
    name, covers, chosen_teams, for_each, period, limit_micro_inr, limit_tokens, limit_requests, only_warns, only_for,
    exceptions
  )
  ON control.limits TO control_app;
GRANT SELECT ON control.limits TO control_platform, control_snapshot, function_owner;
CREATE POLICY app_own_team ON control.limits TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_reads ON control.limits FOR SELECT TO control_platform USING (true);
CREATE POLICY snapshot_reads ON control.limits FOR SELECT TO control_snapshot USING (true);
CREATE POLICY owner_reads ON control.limits FOR SELECT TO function_owner USING (true);

ALTER TABLE billing.limit_use OWNER TO function_owner;
SET LOCAL ROLE function_owner;
ALTER TABLE billing.limit_use ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON billing.limit_use TO control_app, control_platform;
CREATE POLICY app_own_limits ON billing.limit_use FOR SELECT TO control_app
  USING (limit_id IN (SELECT id FROM control.limits WHERE team_id = (SELECT control.current_team())));
CREATE POLICY platform_reads ON billing.limit_use FOR SELECT TO control_platform USING (true);
RESET ROLE;
