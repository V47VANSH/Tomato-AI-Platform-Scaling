-- Takes back what the other files did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE;
GRANT CREATE ON SCHEMA control TO function_owner;
SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE kind = 'knowledge';
CREATE OR REPLACE FUNCTION control.is_server_name_taken(p_name text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (SELECT FROM control.things WHERE kind = 'tool_server' AND name = p_name)
    OR EXISTS (SELECT FROM control.teams WHERE slug = p_name)
$$;
RESET ROLE;
REVOKE CREATE ON SCHEMA control FROM function_owner;
DROP VIEW knowledge.current_versions;
DROP TABLE knowledge.searches, knowledge.questions, knowledge.chosen_documents, knowledge.passages, knowledge.versions,
  knowledge.documents, knowledge.bases;
SET LOCAL ROLE function_owner;
DROP FUNCTION control.keep_knowledge_base(), control.team_has(uuid, uuid);
RESET ROLE;
DELETE FROM control.things WHERE kind = 'knowledge_base';
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check
    CHECK (kind IN ('provider', 'model', 'route', 'guardrail', 'tool_server', 'tool'));
REVOKE EXECUTE ON FUNCTION control.new_id() FROM agent_runtime;
REVOKE USAGE ON SCHEMA control FROM agent_runtime;
REVOKE USAGE ON SCHEMA knowledge FROM control_app, control_platform, control_snapshot, agent_runtime;
