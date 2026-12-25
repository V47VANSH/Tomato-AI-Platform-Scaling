-- Who may see and change which rows (as in sql_0001/4_row_rules.sql).

ALTER TABLE control.tool_servers ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.tools ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.virtual_tools ENABLE ROW LEVEL SECURITY;

GRANT DELETE,
  SELECT (
    id, team_id, name, description, kind, url, has_credential, header_names, data_level, enabled, prepared_by, approved_by,
    is_approved, looked_at, problem, created_at
  ),
  INSERT (
    team_id, name, description, kind, url, credential_ciphertext, header_names, headers_ciphertext, data_level, prepared_by
  ),
  UPDATE (
    description, url, credential_ciphertext, header_names, headers_ciphertext, data_level, enabled, prepared_by,
    looked_at, problem
  )
  ON control.tool_servers TO control_app;
CREATE POLICY app_sees_its_own ON control.tool_servers FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
-- Also the server of a single tool that was given to this team.
CREATE POLICY app_reads_shared ON control.tool_servers FOR SELECT TO control_app USING (
  id IN (SELECT control.known_things((SELECT control.current_team())))
  OR id IN (
    SELECT box_id FROM control.things WHERE id IN (SELECT control.known_things((SELECT control.current_team())))
  )
);
CREATE POLICY app_adds_its_own ON control.tool_servers FOR INSERT TO control_app WITH CHECK (
  team_id = (SELECT control.current_team()) AND prepared_by = (SELECT control.current_person())
);
CREATE POLICY app_changes_its_own ON control.tool_servers FOR UPDATE TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_removes_its_own ON control.tool_servers FOR DELETE TO control_app
  USING (team_id = (SELECT control.current_team()));

-- A team can end an approval by changing something. It can never write one: only "approved_by = NULL" passes the rule.
GRANT SELECT,
  INSERT (server_id, name, description, input_schema, says_effect, effect, needs_approval, prepared_by),
  UPDATE (
    description, own_description, input_schema, says_effect, effect, needs_approval, enabled, is_gone, prepared_by, approved_by
  )
  ON control.tools TO control_app;
CREATE FUNCTION control.forbid_own_approval() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF session_user = 'control_app' AND NEW.approved_by IS NOT NULL AND NEW.approved_by IS DISTINCT FROM OLD.approved_by THEN
    RAISE EXCEPTION 'only the Platform team approves tools' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER no_own_approval BEFORE UPDATE ON control.tools
  FOR EACH ROW EXECUTE FUNCTION control.forbid_own_approval();
CREATE POLICY app_sees_its_own ON control.tools FOR SELECT TO control_app
  USING (server_id IN (SELECT id FROM control.tool_servers WHERE team_id = (SELECT control.current_team())));
CREATE POLICY app_reads_shared ON control.tools FOR SELECT TO control_app
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));
CREATE POLICY app_adds_to_its_own ON control.tools FOR INSERT TO control_app
  WITH CHECK (server_id IN (SELECT id FROM control.tool_servers WHERE team_id = (SELECT control.current_team())));
CREATE POLICY app_changes_its_own ON control.tools FOR UPDATE TO control_app
  USING (server_id IN (SELECT id FROM control.tool_servers WHERE team_id = (SELECT control.current_team())));

-- Only tools that the team has got itself.
GRANT SELECT, INSERT, DELETE ON control.virtual_tools TO control_app;
CREATE POLICY app_reads ON control.virtual_tools FOR SELECT TO control_app
  USING (server_id IN (SELECT id FROM control.tool_servers));
CREATE POLICY app_adds ON control.virtual_tools FOR INSERT TO control_app WITH CHECK (
  server_id IN (SELECT id FROM control.tool_servers WHERE team_id = (SELECT control.current_team()) AND kind = 'virtual')
  AND tool_id IN (SELECT thing_id FROM control.opened_things((SELECT control.current_team())))
);
CREATE POLICY app_removes ON control.virtual_tools FOR DELETE TO control_app
  USING (server_id IN (SELECT id FROM control.tool_servers WHERE team_id = (SELECT control.current_team())));

-- To look at a server, we need its keys. They stay sealed: only a gateway can open them.
CREATE FUNCTION control.read_server_keys(p_server uuid) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT jsonb_build_object('credential', credential_ciphertext, 'headers', headers_ciphertext)
  FROM control.tool_servers WHERE id = p_server AND team_id = control.current_team()
$$;

GRANT SELECT, UPDATE (approved_by, data_level, enabled) ON control.tool_servers TO control_platform;
GRANT SELECT, UPDATE (approved_by, enabled) ON control.tools TO control_platform;
GRANT SELECT ON control.virtual_tools TO control_platform;
CREATE POLICY platform_all ON control.tool_servers TO control_platform USING (true);
CREATE POLICY platform_all ON control.tools TO control_platform USING (true);
CREATE POLICY platform_reads ON control.virtual_tools FOR SELECT TO control_platform USING (true);

GRANT SELECT ON control.tool_servers, control.tools, control.virtual_tools TO control_snapshot, function_owner;
CREATE POLICY snapshot_reads ON control.tool_servers FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.tools FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.virtual_tools FOR SELECT TO control_snapshot USING (true);
CREATE POLICY owner_reads ON control.tool_servers FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.tools FOR SELECT TO function_owner USING (true);

GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.keep_tool_server() OWNER TO function_owner;
ALTER FUNCTION control.keep_tool() OWNER TO function_owner;
ALTER FUNCTION control.is_server_name_taken(text) OWNER TO function_owner;
ALTER FUNCTION control.read_server_keys(uuid) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.keep_tool_server(), control.keep_tool(), control.is_server_name_taken(text),
  control.read_server_keys(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.is_server_name_taken(text), control.read_server_keys(uuid) TO control_app;
RESET ROLE;
REVOKE ALL ON FUNCTION control.keep_approved_tool(), control.keep_approved_tool_server(), control.forbid_own_approval()
  FROM PUBLIC;
