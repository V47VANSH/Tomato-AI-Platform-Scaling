-- What a team may spend, and what must not be talked about. Stage 3 enforces both; the test hook already stores them.

CREATE TABLE control.budgets (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  period text NOT NULL CHECK (period IN ('day', 'month', 'total')),
  limit_micro_inr bigint CHECK (limit_micro_inr >= 0), -- 0 is a real budget: nothing may be spent
  limit_tokens bigint CHECK (limit_tokens >= 0),
  ceiling_micro_inr bigint CHECK (ceiling_micro_inr >= 0), -- the cap, set by the Platform team
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, period),
  CONSTRAINT limits_something CHECK (limit_micro_inr IS NOT NULL OR limit_tokens IS NOT NULL),
  CONSTRAINT within_the_cap CHECK (
    ceiling_micro_inr IS NULL OR (limit_micro_inr IS NOT NULL AND limit_micro_inr <= ceiling_micro_inr)
  )
);

CREATE TABLE control.guardrail_policies (
  team_id uuid PRIMARY KEY REFERENCES control.teams (id),
  pii_mode text NOT NULL DEFAULT 'redact' CHECK (pii_mode IN ('redact', 'block')), -- there is no "off"
  blocked_topics jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(blocked_topics) = 'array'),
  schema_repair boolean NOT NULL DEFAULT true
);

ALTER TABLE control.budgets ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.guardrail_policies ENABLE ROW LEVEL SECURITY;

-- A team changes its own limits. The cap is not among the columns it may write.
GRANT SELECT, INSERT (team_id, period, limit_micro_inr, limit_tokens), UPDATE (limit_micro_inr, limit_tokens)
  ON control.budgets TO control_app;
GRANT SELECT, INSERT, UPDATE (pii_mode, blocked_topics, schema_repair) ON control.guardrail_policies TO control_app;
CREATE POLICY app_own_team ON control.budgets TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_own_team ON control.guardrail_policies TO control_app USING (team_id = (SELECT control.current_team()));

GRANT SELECT, INSERT, UPDATE (limit_micro_inr, limit_tokens, ceiling_micro_inr) ON control.budgets TO control_platform;
GRANT SELECT, INSERT ON control.guardrail_policies TO control_platform;
CREATE POLICY platform_all ON control.budgets TO control_platform USING (true);
CREATE POLICY platform_all ON control.guardrail_policies TO control_platform USING (true);

GRANT SELECT ON control.budgets, control.guardrail_policies TO control_snapshot;
CREATE POLICY snapshot_reads ON control.budgets FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.guardrail_policies FOR SELECT TO control_snapshot USING (true);
