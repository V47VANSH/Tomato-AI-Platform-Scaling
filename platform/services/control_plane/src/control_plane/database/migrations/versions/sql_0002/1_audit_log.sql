-- The audit log: who changed or approved what. It can only grow (docs/decisions/0026).
--
-- No service can write to the table. They call audit.append, in the same transaction as the change it describes, so a
-- change and its record are saved together or not at all.

CREATE TABLE audit.audit_log (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, -- a counter and not a UUID: the chain needs an exact order
  team_id uuid, -- empty for actions that concern the whole platform. No foreign key: the log depends on nothing
  written_by text NOT NULL, -- the database user that called
  actor_kind text NOT NULL CHECK (actor_kind IN ('person', 'application', 'agent', 'service')),
  actor_id text NOT NULL,
  on_behalf_of text,
  request_id uuid,
  action text NOT NULL CHECK (action ~ '^[a-z_]+\.[a-z_]+$'), -- key.created
  entity text NOT NULL, -- api_keys
  entity_id text NOT NULL,
  before jsonb,
  after jsonb,
  outcome text NOT NULL CHECK (outcome IN ('done', 'refused', 'failed')),
  source_ip inet,
  created_at timestamptz NOT NULL,
  previous_hash text, -- row_hash of the entry before it in the same chain. Empty only for the first
  row_hash text NOT NULL
);
CREATE INDEX audit_log_by_team ON audit.audit_log (team_id, id);

-- Which kinds of action each service may record. The kind is the part before the dot: "key" in "key.created".
CREATE TABLE audit.allowed_actions (
  service text NOT NULL,
  kind text NOT NULL,
  PRIMARY KEY (service, kind)
);
INSERT INTO audit.allowed_actions (service, kind) VALUES
  ('control_app', 'team'), ('control_app', 'member'), ('control_app', 'role'), ('control_app', 'key'),
  ('control_app', 'route'), ('control_app', 'message'),
  ('control_platform', 'team'), ('control_platform', 'member'), ('control_platform', 'role'),
  ('control_platform', 'key'), ('control_platform', 'route'), ('control_platform', 'user'),
  ('control_platform', 'provider'), ('control_platform', 'model'), ('control_platform', 'price'),
  ('agent_runtime', 'approval'), ('agent_runtime', 'refund'), ('agent_runtime', 'tool');

-- The hash covers every column except the id. Whoever edits an entry must also change its hash, and then the next entry
-- no longer fits. The time is written in UTC, because its normal form depends on the settings of the connection.
CREATE FUNCTION audit.hash_entry(entry audit.audit_log) RETURNS text
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
  SELECT encode(sha256(convert_to(jsonb_build_array(
    entry.previous_hash, entry.team_id, entry.written_by, entry.actor_kind, entry.actor_id, entry.on_behalf_of,
    entry.request_id, entry.action, entry.entity, entry.entity_id, entry.before, entry.after, entry.outcome,
    host(entry.source_ip), to_char(entry.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.US')
  )::text, 'UTF8')), 'hex')
$$;

-- SECURITY DEFINER: runs with the rights of its owner, who may write to the table, and not of the caller. The fixed
-- search_path makes sure that a caller cannot slip in a function or table of its own.
CREATE FUNCTION audit.append(
  p_action text,
  p_team uuid,
  p_actor_kind text,
  p_actor_id text,
  p_entity text,
  p_entity_id text,
  p_on_behalf_of text DEFAULT NULL,
  p_request_id uuid DEFAULT NULL,
  p_before jsonb DEFAULT NULL,
  p_after jsonb DEFAULT NULL,
  p_outcome text DEFAULT 'done',
  p_source_ip inet DEFAULT NULL
) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  -- session_user is who logged in. current_user would be the owner of this function.
  service text := session_user;
  entry audit.audit_log;
BEGIN
  IF NOT EXISTS (
    SELECT FROM audit.allowed_actions AS allowed
    WHERE allowed.service = session_user AND allowed.kind = split_part(p_action, '.', 1)
  ) THEN
    RAISE EXCEPTION '% may not record the action %', service, p_action USING ERRCODE = 'insufficient_privilege';
  END IF;

  -- Only control_platform works on all teams. The others must name the team their transaction has set. The first
  -- condition matters: without it, "no team set" and "no team named" would count as equal.
  IF service <> 'control_platform' AND (p_team IS NULL OR p_team IS DISTINCT FROM control.current_team()) THEN
    RAISE EXCEPTION '% may only record for the current team', service USING ERRCODE = 'insufficient_privilege';
  END IF;

  -- One writer at a time for each chain, until its transaction ends. Otherwise two entries could follow the same one.
  PERFORM pg_advisory_xact_lock(hashtextextended('audit chain ' || coalesce(p_team::text, 'platform'), 0));

  SELECT log.row_hash INTO entry.previous_hash
  FROM audit.audit_log AS log
  WHERE log.team_id IS NOT DISTINCT FROM p_team
  ORDER BY log.id DESC
  LIMIT 1;

  entry.team_id := p_team;
  entry.written_by := service;
  entry.actor_kind := p_actor_kind;
  entry.actor_id := p_actor_id;
  entry.on_behalf_of := p_on_behalf_of;
  entry.request_id := p_request_id;
  entry.action := p_action;
  entry.entity := p_entity;
  entry.entity_id := p_entity_id;
  entry.before := p_before;
  entry.after := p_after;
  entry.outcome := p_outcome;
  entry.source_ip := p_source_ip;
  entry.created_at := clock_timestamp();
  entry.row_hash := audit.hash_entry(entry);

  INSERT INTO audit.audit_log (
    team_id, written_by, actor_kind, actor_id, on_behalf_of, request_id, action, entity, entity_id, before, after,
    outcome, source_ip, created_at, previous_hash, row_hash
  ) VALUES (
    entry.team_id, entry.written_by, entry.actor_kind, entry.actor_id, entry.on_behalf_of, entry.request_id,
    entry.action, entry.entity, entry.entity_id, entry.before, entry.after, entry.outcome, entry.source_ip,
    entry.created_at, entry.previous_hash, entry.row_hash
  ) RETURNING id INTO entry.id;
  RETURN entry.id;
END
$$;

-- Returns the first entry of a chain that was edited, or whose predecessor was removed. Nothing means that the chain is
-- whole. It cannot notice that the newest entries were removed; for that, the latest hash is also kept elsewhere.
-- It runs with the rights of the caller, so a team can check only its own chain.
CREATE FUNCTION audit.first_broken_entry(p_team uuid) RETURNS bigint
LANGUAGE sql STABLE AS $$
  SELECT min(id)
  FROM (
    SELECT
      log.id,
      log.previous_hash IS NOT DISTINCT FROM lag(log.row_hash) OVER (ORDER BY log.id) AS follows_the_one_before,
      log.row_hash = audit.hash_entry(log) AS is_unchanged
    FROM audit.audit_log AS log
    WHERE log.team_id IS NOT DISTINCT FROM p_team
  ) AS checked
  WHERE NOT (follows_the_one_before AND is_unchanged)
$$;

-- Nobody can log in as function_owner, so nobody can use its right to write.
GRANT USAGE ON SCHEMA control TO function_owner;
GRANT EXECUTE ON FUNCTION control.current_team() TO function_owner;
ALTER TABLE audit.audit_log OWNER TO function_owner;
ALTER TABLE audit.allowed_actions OWNER TO function_owner;
ALTER FUNCTION audit.hash_entry(audit.audit_log) OWNER TO function_owner;
ALTER FUNCTION audit.append(text, uuid, text, text, text, text, text, uuid, jsonb, jsonb, text, inet) OWNER TO function_owner;

SET LOCAL ROLE function_owner; -- only an owner may give rights

ALTER TABLE audit.audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.allowed_actions ENABLE ROW LEVEL SECURITY;
CREATE POLICY app_own_team ON audit.audit_log FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_reads ON audit.audit_log FOR SELECT TO control_platform USING (true);
GRANT SELECT ON audit.audit_log TO control_app, control_platform;

REVOKE ALL ON FUNCTION audit.hash_entry(audit.audit_log) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit.append(text, uuid, text, text, text, text, text, uuid, jsonb, jsonb, text, inet) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.hash_entry(audit.audit_log) TO control_app, control_platform;
GRANT EXECUTE ON FUNCTION audit.append(text, uuid, text, text, text, text, text, uuid, jsonb, jsonb, text, inet)
  TO control_app, control_platform, agent_runtime;

RESET ROLE;

REVOKE ALL ON FUNCTION audit.first_broken_entry(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.first_broken_entry(uuid) TO control_app, control_platform;
GRANT USAGE ON SCHEMA audit TO control_app, control_platform, agent_runtime;
