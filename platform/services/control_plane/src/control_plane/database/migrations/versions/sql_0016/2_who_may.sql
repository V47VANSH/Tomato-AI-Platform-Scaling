-- A team adds and changes its own accounts. It has no right to the column "approved_by", so it cannot approve anything.

GRANT SELECT (team_id, vendor, base_url, data_level, header_names, has_credential, credential_env, prepared_by),
  INSERT (
    team_id, name, vendor, kind, base_url, data_level, header_names, headers_ciphertext, credential_ciphertext,
    is_custom, prepared_by
  ),
  UPDATE (
    kind, base_url, data_level, header_names, headers_ciphertext, credential_ciphertext, credential_env, prepared_by,
    enabled
  ) ON control.providers TO control_app;
-- At the moment when a row is added, it is not one of the known things yet.
CREATE POLICY app_sees_its_own ON control.providers FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_adds_its_own ON control.providers FOR INSERT TO control_app WITH CHECK (
  team_id = (SELECT control.current_team()) AND is_custom AND prepared_by = (SELECT control.current_person())
);
CREATE POLICY app_changes_its_own ON control.providers FOR UPDATE TO control_app
  USING (team_id = (SELECT control.current_team()));

GRANT INSERT (
    provider_id, alias, kind, upstream_name, supports_tools, supports_json_schema, context_window, prepared_by
  ),
  UPDATE (
    kind, upstream_name, supports_tools, supports_json_schema, context_window, prepared_by, quality_score, enabled
  ) ON control.models TO control_app;
CREATE POLICY app_sees_its_own ON control.models FOR SELECT TO control_app
  USING (provider_id IN (SELECT id FROM control.providers WHERE team_id = (SELECT control.current_team())));
CREATE POLICY app_adds_to_its_own ON control.models FOR INSERT TO control_app WITH CHECK (
  provider_id IN (SELECT id FROM control.providers WHERE team_id = (SELECT control.current_team()))
  AND prepared_by = (SELECT control.current_person())
);
CREATE POLICY app_changes_its_own ON control.models FOR UPDATE TO control_app
  USING (provider_id IN (SELECT id FROM control.providers WHERE team_id = (SELECT control.current_team())));

-- Only while the model waits. Otherwise a team could make its model free, and its budget would never be used up.
GRANT INSERT (
  model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok, usd_inr_rate, source_url, effective_from
) ON control.model_prices TO control_app;
CREATE POLICY app_sets_the_first_price ON control.model_prices FOR INSERT TO control_app WITH CHECK (
  model_id IN (
    SELECT models.id FROM control.models JOIN control.providers ON providers.id = provider_id
    WHERE team_id = (SELECT control.current_team()) AND NOT models.is_approved
  )
);

-- Every team asks in the same way now, the Platform team too. Its people decide, and never about their own request.
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind IN ('budget_cap', 'access', 'endpoint') AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);
DROP POLICY platform_asks ON control.change_requests;
DROP POLICY platform_withdraws ON control.change_requests;
REVOKE INSERT (team_id, kind, subject, proposal, note, requested_by, decided_in_team_id)
  ON control.change_requests FROM control_platform;

-- The requests that exist, in their new form: an account with a list of models, and not one model.
UPDATE control.change_requests SET proposal = jsonb_build_object(
  'kind', 'endpoint', 'account_id', proposal -> 'provider_id', 'name', proposal -> 'name', 'vendor', null,
  'format', 'openai_format', 'base_url', proposal -> 'base_url', 'data_level', 'internal', 'header_names', '[]'::jsonb,
  'models', jsonb_build_array((proposal - 'kind' - 'provider_id' - 'base_url') || '{"kind": "chat"}')
) WHERE kind = 'endpoint';

GRANT CREATE ON SCHEMA control TO function_owner; -- giving a function away needs this right, for this moment only
ALTER FUNCTION control.is_account_name_taken(text) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.is_account_name_taken(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.is_account_name_taken(text) TO control_app, control_platform;
INSERT INTO audit.allowed_actions (service, kind) VALUES ('control_app', 'provider'), ('control_app', 'model')
ON CONFLICT DO NOTHING;
RESET ROLE;

-- Who could prepare models for all teams can now do the same for one team, and it has another name: "accounts.prepare".
-- To switch an approved account off, or to replace its key, is a right of its own.
ALTER TABLE control.role_permissions DISABLE TRIGGER USER;
UPDATE control.role_permissions SET permission = 'accounts.prepare' WHERE permission = 'platform.models.prepare';
INSERT INTO control.role_permissions (role_id, team_id, permission)
SELECT roles.id, roles.team_id, permission
FROM control.roles
CROSS JOIN (VALUES ('Manager', 'accounts.prepare'), ('Admin', 'accounts.prepare'), ('Admin', 'accounts.manage'))
  AS new_ones (role, permission)
WHERE roles.is_default AND roles.name = new_ones.role
ON CONFLICT DO NOTHING;
ALTER TABLE control.role_permissions ENABLE TRIGGER USER;
