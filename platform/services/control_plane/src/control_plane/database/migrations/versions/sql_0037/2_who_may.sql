-- Who may see and change which rows (as in sql_0001/4_row_rules.sql).
GRANT USAGE ON SCHEMA demo TO control_app, agent_runtime;

ALTER TABLE demo.customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE demo.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE demo.order_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE demo.refunds ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.refund_rules ENABLE ROW LEVEL SECURITY;

-- A team sees the refunds of its agents, and of the orders only those.
GRANT SELECT, UPDATE (status, decided_by, decided_at, note) ON demo.refunds TO control_app;
CREATE POLICY app_sees_its_own ON demo.refunds FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_decides ON demo.refunds FOR UPDATE TO control_app
  USING (team_id = (SELECT control.current_team()) AND status = 'waiting')
  WITH CHECK (status IN ('paid', 'refused') AND decided_by = (SELECT control.current_person()));
GRANT SELECT ON demo.orders, demo.order_items TO control_app;
GRANT SELECT (id, name) ON demo.customers TO control_app;
CREATE POLICY app_sees_refunded ON demo.orders FOR SELECT TO control_app
  USING (id IN (SELECT order_id FROM demo.refunds));
CREATE POLICY app_sees_refunded ON demo.order_items FOR SELECT TO control_app
  USING (order_id IN (SELECT order_id FROM demo.refunds));
CREATE POLICY app_sees_refunded ON demo.customers FOR SELECT TO control_app
  USING (id IN (SELECT customer_id FROM demo.refunds));

GRANT SELECT ON control.refund_rules TO control_app, agent_runtime;
CREATE POLICY app_sees_its_own ON control.refund_rules FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY runtime_reads ON control.refund_rules FOR SELECT TO agent_runtime USING (true);
GRANT SELECT, INSERT, DELETE, UPDATE ON control.refund_rules TO control_platform;
CREATE POLICY platform_all ON control.refund_rules TO control_platform USING (true);

GRANT INSERT (serves_customers) ON control.agent_versions TO control_app;

-- The agent runtime makes refunds, and never decides about one that waits.
GRANT SELECT, INSERT, DELETE ON demo.customers, demo.orders, demo.order_items TO agent_runtime;
GRANT UPDATE (refund_id) ON demo.order_items TO agent_runtime;
GRANT SELECT, INSERT ON demo.refunds TO agent_runtime;
CREATE POLICY runtime_all ON demo.customers TO agent_runtime USING (true);
CREATE POLICY runtime_all ON demo.orders TO agent_runtime USING (true);
CREATE POLICY runtime_all ON demo.order_items TO agent_runtime USING (true);
CREATE POLICY runtime_all ON demo.refunds TO agent_runtime USING (true);

-- The function that says who comes with a key now asks for which use, because customers come with a key made for them.
SET LOCAL ROLE function_owner;
DROP FUNCTION control.find_caller_of_agents(text);
RESET ROLE;
CREATE FUNCTION control.find_caller(p_key_hash text, p_use text)
RETURNS TABLE (team_id uuid, role_id uuid, person_id uuid, application_id uuid, application text, networks text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT keys.team_id, coalesce(keys.role_id, members.role_id), keys.owner_user_id, keys.application_id, keys.application,
    coalesce(applications.networks::text[], '{}')
  FROM control.api_keys AS keys
  JOIN control.teams ON teams.id = keys.team_id AND teams.status = 'active'
  LEFT JOIN control.users AS owners ON owners.id = keys.owner_user_id
  LEFT JOIN control.team_members AS members ON members.team_id = keys.team_id AND members.user_id = keys.owner_user_id
  LEFT JOIN control.applications ON applications.id = keys.application_id
  WHERE keys.key_hash = p_key_hash AND p_use = ANY (keys.uses) AND keys.revoked_at IS NULL
    AND (keys.expires_at IS NULL OR keys.expires_at > now())
    AND applications.disabled_at IS NULL AND owners.disabled_at IS NULL
    AND coalesce(keys.role_id, members.role_id) IS NOT NULL
$$;
GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.find_caller(text, text) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
REVOKE ALL ON FUNCTION demo.check_refund() FROM PUBLIC;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.find_caller(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.find_caller(text, text) TO agent_runtime;
INSERT INTO audit.allowed_actions (service, kind) VALUES ('control_app', 'refund');
RESET ROLE;
