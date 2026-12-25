-- Who may see and change which rows (as in sql_0001/4_row_rules.sql).
GRANT USAGE ON SCHEMA agents TO control_app, control_platform, agent_runtime;

ALTER TABLE control.agents ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.agent_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.skills ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.agent_schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE agents.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE agents.runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agents.steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE agents.memories ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT (id, team_id, name, title, runs_elsewhere, role_id), UPDATE (title, role_id, live_version_id)
  ON control.agents TO control_app;
CREATE POLICY app_own_team ON control.agents TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (
    team_id = (SELECT control.current_team()) AND control.role_fits_team(role_id, team_id)
    AND id IN (SELECT id FROM control.applications WHERE team_id = (SELECT control.current_team()))
  );
CREATE POLICY app_reads_shared ON control.agents FOR SELECT TO control_app
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));

GRANT SELECT, INSERT (
  agent_id, team_id, number, instructions, model, things, remembers, most_steps, most_seconds, most_tokens, note, created_by
) ON control.agent_versions TO control_app;
CREATE POLICY app_sees_its_own ON control.agent_versions FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_adds_its_own ON control.agent_versions FOR INSERT TO control_app WITH CHECK (
  team_id = (SELECT control.current_team()) AND created_by = (SELECT control.current_person())
  AND agent_id IN (SELECT id FROM control.agents WHERE team_id = (SELECT control.current_team()) AND NOT runs_elsewhere)
);

GRANT SELECT, DELETE, INSERT (team_id, name, description, content, changed_by),
  UPDATE (description, content, enabled, changed_by, changed_at) ON control.skills TO control_app;
CREATE POLICY app_own_team ON control.skills TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (team_id = (SELECT control.current_team()) AND changed_by = (SELECT control.current_person()));
CREATE POLICY app_reads_shared ON control.skills FOR SELECT TO control_app
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));

GRANT SELECT, DELETE, INSERT (agent_id, team_id, name, question, days, at_time, next_at, created_by),
  UPDATE (name, question, days, at_time, enabled, next_at) ON control.agent_schedules TO control_app;
CREATE POLICY app_own_team ON control.agent_schedules TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (
    team_id = (SELECT control.current_team())
    AND agent_id IN (SELECT id FROM control.agents WHERE team_id = (SELECT control.current_team()))
  );

-- The team of an agent sees what it did, and everybody sees what they asked for themselves. The control plane decides
-- which people of the team may read the words.
GRANT SELECT, INSERT (agent_id, team_id, asked_by_team, person_id, application, title), UPDATE (last_at)
  ON agents.sessions TO control_app;
CREATE POLICY app_sees_its_own ON agents.sessions FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()) OR person_id = (SELECT control.current_person()));
CREATE POLICY app_asks ON agents.sessions FOR INSERT TO control_app WITH CHECK (
  person_id = (SELECT control.current_person()) AND asked_by_team = (SELECT control.current_team())
  AND EXISTS (SELECT FROM control.agents WHERE agents.id = agent_id AND agents.team_id = sessions.team_id)
);
CREATE POLICY app_goes_on ON agents.sessions FOR UPDATE TO control_app
  USING (person_id = (SELECT control.current_person()) AND asked_by_team = (SELECT control.current_team()));

GRANT SELECT, INSERT (session_id, agent_id, team_id, version_id, began, question, question_shown), UPDATE (status, finished_at)
  ON agents.runs TO control_app;
CREATE POLICY app_sees_its_own ON agents.runs FOR SELECT TO control_app
  USING (session_id IN (SELECT id FROM agents.sessions));
CREATE POLICY app_asks ON agents.runs FOR INSERT TO control_app WITH CHECK (
  EXISTS (
    SELECT FROM agents.sessions
    WHERE sessions.id = session_id AND sessions.agent_id = runs.agent_id AND sessions.team_id = runs.team_id
      AND sessions.person_id = (SELECT control.current_person())
      AND sessions.asked_by_team = (SELECT control.current_team())
  )
);
-- From here one can only stop it.
CREATE POLICY app_stops ON agents.runs FOR UPDATE TO control_app
  USING (status IN ('queued', 'running', 'waiting') AND session_id IN (SELECT id FROM agents.sessions))
  WITH CHECK (status = 'stopped');

GRANT SELECT ON agents.steps TO control_app;
CREATE POLICY app_sees_its_own ON agents.steps FOR SELECT TO control_app
  USING (run_id IN (SELECT id FROM agents.runs));

-- What is noted about a person is for that person alone. Notes about its own work are for the team of the agent.
GRANT SELECT, DELETE ON agents.memories TO control_app;
CREATE POLICY app_about_oneself ON agents.memories TO control_app USING (
  person_id = (SELECT control.current_person())
  OR (person_id IS NULL AND agent_id IN (SELECT id FROM control.agents WHERE team_id = (SELECT control.current_team())))
);

-- The agent runtime reads settings and writes what happened. It cannot change an agent.
GRANT SELECT ON control.agents, control.agent_versions, control.skills, control.agent_schedules TO agent_runtime;
GRANT UPDATE (next_at) ON control.agent_schedules TO agent_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON agents.sessions, agents.runs, agents.memories TO agent_runtime;
GRANT SELECT, INSERT ON agents.steps TO agent_runtime;
GRANT SELECT (id, status, ends_at) ON control.tool_calls TO agent_runtime;
GRANT SELECT (id, kind, name, team_id, is_on) ON control.things TO agent_runtime;
CREATE POLICY runtime_reads ON control.things FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_reads ON control.agents FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_reads ON control.agent_versions FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_reads ON control.skills FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_all ON control.agent_schedules TO agent_runtime USING (true);
CREATE POLICY runtime_reads ON control.tool_calls FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_all ON agents.sessions TO agent_runtime USING (true);
CREATE POLICY runtime_all ON agents.runs TO agent_runtime USING (true);
CREATE POLICY runtime_all ON agents.steps TO agent_runtime USING (true);
CREATE POLICY runtime_all ON agents.memories TO agent_runtime USING (true);

GRANT SELECT ON control.agents TO control_snapshot, function_owner;
GRANT SELECT ON control.agent_versions TO function_owner;
GRANT SELECT (key_hash, team_id, role_id, owner_user_id, application_id, application, uses, revoked_at, expires_at)
  ON control.api_keys TO function_owner;
CREATE POLICY owner_reads ON control.api_keys FOR SELECT TO function_owner USING (true);
CREATE POLICY snapshot_reads ON control.agents FOR SELECT TO control_snapshot USING (true);
CREATE POLICY owner_reads ON control.agents FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.agent_versions FOR SELECT TO function_owner USING (true);

-- The Platform team sees how each agent is set up and how much it does, and nothing that was said.
GRANT SELECT ON control.agents, control.agent_versions, control.skills, control.agent_schedules TO control_platform;
GRANT SELECT (id, session_id, agent_id, team_id, version_id, began, status, steps, tokens, worked_ms, created_at, finished_at)
  ON agents.runs TO control_platform;
CREATE POLICY platform_reads ON control.agents FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.agent_versions FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.skills FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.agent_schedules FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON agents.runs FOR SELECT TO control_platform USING (true);

GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.keep_agent() OWNER TO function_owner;
ALTER FUNCTION control.keep_agent_of_application() OWNER TO function_owner;
ALTER FUNCTION control.keep_skill() OWNER TO function_owner;
ALTER FUNCTION control.find_caller_of_agents(text) OWNER TO function_owner;
ALTER FUNCTION control.next_time(integer[], time, timestamptz) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.keep_agent(), control.keep_agent_of_application(), control.keep_skill(),
  control.find_caller_of_agents(text), control.next_time(integer[], time, timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.next_time(integer[], time, timestamptz) TO control_app, agent_runtime;
GRANT EXECUTE ON FUNCTION control.usable_things(uuid, uuid, uuid, uuid, uuid) TO agent_runtime;
GRANT EXECUTE ON FUNCTION control.find_caller_of_agents(text) TO agent_runtime;
INSERT INTO audit.allowed_actions (service, kind) VALUES ('control_app', 'agent'), ('control_app', 'skill');
RESET ROLE;
