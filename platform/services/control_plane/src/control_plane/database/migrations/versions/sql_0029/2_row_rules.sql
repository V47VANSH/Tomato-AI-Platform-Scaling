-- Who may see and change which rows (as in sql_0001/4_row_rules.sql).
GRANT USAGE ON SCHEMA knowledge TO control_app, control_platform, control_snapshot, agent_runtime;
GRANT USAGE ON SCHEMA control TO agent_runtime;
GRANT EXECUTE ON FUNCTION control.new_id() TO agent_runtime;

ALTER TABLE knowledge.bases ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge.versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge.passages ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge.chosen_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge.questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge.searches ENABLE ROW LEVEL SECURITY;

GRANT SELECT, DELETE, INSERT (team_id, name, description, is_combined, data_level, created_by),
  UPDATE (description, data_level, enabled) ON knowledge.bases TO control_app;
CREATE POLICY app_own_team ON knowledge.bases TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_reads_shared ON knowledge.bases FOR SELECT TO control_app
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));

GRANT SELECT, DELETE, INSERT (base_id, team_id, name, responsible_id), UPDATE (enabled, responsible_id)
  ON knowledge.documents TO control_app;
CREATE POLICY app_own_team ON knowledge.documents TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (
    team_id = (SELECT control.current_team())
    AND base_id IN (SELECT id FROM knowledge.bases WHERE team_id = (SELECT control.current_team()) AND NOT is_combined)
  );
-- The names of the documents in what others have shared, so that a team can choose from them.
CREATE POLICY app_reads_shared ON knowledge.documents FOR SELECT TO control_app
  USING (base_id IN (SELECT thing_id FROM control.opened_things((SELECT control.current_team()))));

GRANT SELECT, INSERT (document_id, team_id, number, file_name, kind, content, valid_from, valid_until, uploaded_by),
  UPDATE (decision, decided_by, decided_at, reason) ON knowledge.versions TO control_app;
CREATE POLICY app_sees_its_own ON knowledge.versions FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_adds_its_own ON knowledge.versions FOR INSERT TO control_app WITH CHECK (
  team_id = (SELECT control.current_team()) AND uploaded_by = (SELECT control.current_person())
  AND document_id IN (SELECT id FROM knowledge.documents WHERE team_id = (SELECT control.current_team()))
);
CREATE POLICY app_decides ON knowledge.versions FOR UPDATE TO control_app
  USING (team_id = (SELECT control.current_team()) AND decision = 'waiting')
  WITH CHECK (decided_by = (SELECT control.current_person()));

GRANT SELECT, INSERT, DELETE ON knowledge.chosen_documents TO control_app;
CREATE POLICY app_own_team ON knowledge.chosen_documents TO control_app
  USING (base_id IN (SELECT id FROM knowledge.bases WHERE team_id = (SELECT control.current_team())))
  WITH CHECK (
    base_id IN (SELECT id FROM knowledge.bases WHERE team_id = (SELECT control.current_team()) AND is_combined)
    AND document_id IN (SELECT id FROM knowledge.documents) -- those that this team can see
  );

GRANT SELECT, DELETE, INSERT (base_id, team_id, question, document_id) ON knowledge.questions TO control_app;
CREATE POLICY app_own_team ON knowledge.questions TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (
    team_id = (SELECT control.current_team())
    AND base_id IN (SELECT id FROM knowledge.bases WHERE team_id = (SELECT control.current_team()))
    AND document_id IN (SELECT id FROM knowledge.documents)
  );

GRANT SELECT ON knowledge.searches TO control_app;
CREATE POLICY app_sees_its_own ON knowledge.searches FOR SELECT TO control_app
  USING (base_id IN (SELECT id FROM knowledge.bases WHERE team_id = (SELECT control.current_team())));

GRANT SELECT ON knowledge.current_versions TO control_app, agent_runtime;

-- The agent runtime reads files and searches. It cannot approve anything, and writes no settings.
GRANT SELECT ON knowledge.bases, knowledge.documents, knowledge.chosen_documents, knowledge.questions TO agent_runtime;
GRANT SELECT, UPDATE (state, begun_at, problem, text, findings, answers) ON knowledge.versions TO agent_runtime;
GRANT SELECT, INSERT (version_id, position, heading, text, model, meaning), DELETE ON knowledge.passages TO agent_runtime;
GRANT SELECT, INSERT, DELETE ON knowledge.searches TO agent_runtime;
CREATE POLICY runtime_reads ON knowledge.bases FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_reads ON knowledge.documents FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_reads ON knowledge.chosen_documents FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_reads ON knowledge.questions FOR SELECT TO agent_runtime USING (true);
CREATE POLICY runtime_all ON knowledge.versions TO agent_runtime USING (true);
CREATE POLICY runtime_all ON knowledge.passages TO agent_runtime USING (true);
CREATE POLICY runtime_all ON knowledge.searches TO agent_runtime USING (true);

GRANT SELECT ON knowledge.bases, knowledge.chosen_documents, knowledge.documents TO control_snapshot;
CREATE POLICY snapshot_reads ON knowledge.bases FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON knowledge.documents FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON knowledge.chosen_documents FOR SELECT TO control_snapshot USING (true);
-- The Platform team sees which bases a team has, and nothing that is written in them.
GRANT SELECT ON knowledge.bases, knowledge.documents, knowledge.chosen_documents, knowledge.current_versions TO control_platform;
GRANT SELECT (id, document_id, number, valid_from, valid_until, state, decision) ON knowledge.versions TO control_platform;
CREATE POLICY platform_reads ON knowledge.bases FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON knowledge.documents FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON knowledge.chosen_documents FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON knowledge.versions FOR SELECT TO control_platform USING (true);

GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.keep_knowledge_base() OWNER TO function_owner;
ALTER FUNCTION control.team_has(uuid, uuid) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.keep_knowledge_base(), control.team_has(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.team_has(uuid, uuid) TO agent_runtime;
INSERT INTO audit.allowed_actions (service, kind) VALUES ('control_app', 'knowledge');
RESET ROLE;
