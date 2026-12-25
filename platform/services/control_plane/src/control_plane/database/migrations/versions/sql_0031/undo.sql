-- Takes back what the other files did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE; -- Postgres refuses to change a table that still has something to check
SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE kind IN ('agent', 'skill');
DROP FUNCTION control.find_caller_of_agents(text), control.next_time(integer[], time, timestamptz);
REVOKE EXECUTE ON FUNCTION control.usable_things(uuid, uuid, uuid, uuid, uuid) FROM agent_runtime;
RESET ROLE;
DROP POLICY runtime_reads ON control.tool_calls;
REVOKE SELECT (id, status, ends_at) ON control.tool_calls FROM agent_runtime;
DROP POLICY runtime_reads ON control.things;
REVOKE SELECT (id, kind, name, team_id, is_on) ON control.things FROM agent_runtime;
DROP POLICY owner_reads ON control.api_keys;
REVOKE SELECT (key_hash, team_id, role_id, owner_user_id, application_id, application, uses, revoked_at, expires_at)
  ON control.api_keys FROM function_owner;
DROP TABLE agents.memories, agents.steps, agents.runs, agents.sessions;
DROP TRIGGER is_an_agent ON control.applications;
ALTER TABLE control.agents DROP CONSTRAINT live_version_exists;
DROP TABLE control.agent_schedules, control.agent_versions, control.agents, control.skills;
SET LOCAL ROLE function_owner;
DROP FUNCTION control.keep_agent(), control.keep_agent_of_application(), control.keep_skill();
RESET ROLE;
DELETE FROM control.things WHERE kind IN ('agent', 'skill');
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check
    CHECK (kind IN ('provider', 'model', 'route', 'guardrail', 'tool_server', 'tool', 'knowledge_base'));
REVOKE USAGE ON SCHEMA agents FROM control_app, control_platform, agent_runtime;
