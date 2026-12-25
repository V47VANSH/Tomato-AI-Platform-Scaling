-- Takes back everything the other files did, in the opposite order. The version before this one gives every account to
-- all teams, so those that belong to one team are switched off, and so is everything that nobody has approved.

UPDATE control.role_permissions SET permission = 'platform.models.prepare'
WHERE permission = 'accounts.prepare' AND team_id = control.platform_team();
DELETE FROM control.role_permissions WHERE permission IN ('accounts.prepare', 'accounts.manage');

SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE service = 'control_app' AND kind IN ('provider', 'model');
DROP FUNCTION control.is_account_name_taken(text);
RESET ROLE;

-- What was asked or decided about accounts goes with them. The audit log still tells of it.
DELETE FROM control.change_requests WHERE kind = 'endpoint';
GRANT INSERT (team_id, kind, subject, proposal, note, requested_by, decided_in_team_id)
  ON control.change_requests TO control_platform;
CREATE POLICY platform_asks ON control.change_requests FOR INSERT TO control_platform
  WITH CHECK (
    kind = 'endpoint' AND team_id = control.platform_team() AND requested_by = (SELECT control.current_person())
  );
CREATE POLICY platform_withdraws ON control.change_requests FOR UPDATE TO control_platform
  USING (status = 'waiting')
  WITH CHECK (kind = 'endpoint' AND requested_by = (SELECT control.current_person()) AND status = 'withdrawn');
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind IN ('budget_cap', 'access') AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);

DROP POLICY app_sets_the_first_price ON control.model_prices;
DROP POLICY app_changes_its_own ON control.models;
DROP POLICY app_adds_to_its_own ON control.models;
DROP POLICY app_sees_its_own ON control.models;
DROP POLICY app_changes_its_own ON control.providers;
DROP POLICY app_adds_its_own ON control.providers;
DROP POLICY app_sees_its_own ON control.providers;
REVOKE INSERT (
  model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok, usd_inr_rate, source_url, effective_from
) ON control.model_prices FROM control_app;
REVOKE INSERT (provider_id, alias, kind, upstream_name, supports_tools, supports_json_schema, context_window, prepared_by),
  UPDATE (
    kind, upstream_name, supports_tools, supports_json_schema, context_window, prepared_by, quality_score, enabled
  ) ON control.models FROM control_app;
REVOKE SELECT (team_id, vendor, base_url, data_level, header_names, has_credential, credential_env, prepared_by),
  INSERT (
    team_id, name, vendor, kind, base_url, data_level, header_names, headers_ciphertext, credential_ciphertext,
    is_custom, prepared_by
  ),
  UPDATE (
    kind, base_url, data_level, header_names, headers_ciphertext, credential_ciphertext, credential_env, prepared_by,
    enabled
  ) ON control.providers FROM control_app;

DROP TRIGGER stays_as_approved ON control.models;
DROP TRIGGER stays_as_approved ON control.providers;
DROP FUNCTION control.keep_what_was_approved();

GRANT CREATE ON SCHEMA control TO function_owner;
SET LOCAL ROLE function_owner;
CREATE OR REPLACE FUNCTION control.keep_provider() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved, is_test)
  VALUES (NEW.id, 'provider', NEW.name, NEW.name, control.platform_team(), NEW.enabled, NEW.is_approved, NEW.is_test)
  ON CONFLICT (id) DO UPDATE SET name = excluded.name, name_for_others = excluded.name, is_on = excluded.is_on,
    is_approved = excluded.is_approved;

  UPDATE control.things
  SET is_on = models.enabled AND NEW.enabled, is_approved = NEW.is_approved
  FROM control.models
  WHERE models.id = things.id AND models.provider_id = NEW.id;

  -- What the Platform team approves is for all teams. Whoever wants it for a few takes this line back.
  IF NEW.is_approved AND (TG_OP = 'INSERT' OR NOT OLD.is_approved) THEN
    INSERT INTO control.grants (thing_id, given_in_team_id, to_kind)
    VALUES (NEW.id, control.platform_team(), 'everyone') ON CONFLICT DO NOTHING;
  END IF;
  RETURN NULL;
END
$$;
CREATE OR REPLACE FUNCTION control.keep_model() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, box_id, is_on, is_approved, is_test)
  SELECT NEW.id, 'model', NEW.alias, NEW.alias, box.team_id, box.id, NEW.enabled AND box.is_on, box.is_approved,
    box.is_test
  FROM control.things AS box WHERE box.id = NEW.provider_id
  ON CONFLICT (id) DO UPDATE SET name = excluded.name, name_for_others = excluded.name, is_on = excluded.is_on;
  RETURN NULL;
END
$$;
CREATE OR REPLACE FUNCTION control.opened_things(
  p_team uuid, p_role uuid DEFAULT NULL, p_person uuid DEFAULT NULL, p_application uuid DEFAULT NULL,
  p_agent uuid DEFAULT NULL
) RETURNS TABLE (thing_id uuid, ends_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  -- A second lock: a page of one team cannot ask about another one, not even by mistake.
  IF session_user = 'control_app' AND p_team IS DISTINCT FROM control.current_team() THEN
    RAISE EXCEPTION 'a team can only ask about itself' USING ERRCODE = 'insufficient_privilege';
  END IF;

  RETURN QUERY
  WITH found AS (
    SELECT things.id, things.is_on, things.is_test, 'infinity'::timestamptz AS until
    FROM control.things WHERE things.team_id = p_team
    UNION ALL
    SELECT things.id, things.is_on, things.is_test, coalesce(grants.ends_at, 'infinity')
    FROM control.grants
    JOIN control.things ON (things.id = grants.thing_id OR things.box_id = grants.thing_id)
      AND things.team_id = grants.given_in_team_id
    WHERE things.is_approved AND grants.may = 'use' AND (grants.ends_at IS NULL OR grants.ends_at > now())
      AND (grants.to_kind = 'everyone' OR (grants.to_team_id = p_team AND (
        grants.to_kind = 'team' OR grants.to_id = CASE grants.to_kind
          WHEN 'role' THEN p_role WHEN 'person' THEN p_person
          WHEN 'application' THEN p_application WHEN 'agent' THEN p_agent
        END
      )))
  )
  SELECT found.id, nullif(max(found.until), 'infinity')
  FROM found
  WHERE found.is_on
    AND (NOT found.is_test OR EXISTS (SELECT FROM control.teams WHERE teams.id = p_team AND teams.is_eval))
  GROUP BY found.id;
END
$$;
RESET ROLE;
REVOKE CREATE ON SCHEMA control FROM function_owner;

UPDATE control.providers SET enabled = false
WHERE team_id <> control.platform_team() OR kind <> 'openai_format' OR headers_ciphertext IS NOT NULL;
UPDATE control.providers SET kind = 'openai_format' WHERE kind <> 'openai_format';
UPDATE control.models SET enabled = false WHERE NOT is_approved OR kind <> 'chat';
UPDATE control.things SET team_id = control.platform_team() WHERE kind IN ('provider', 'model');
SET CONSTRAINTS ALL IMMEDIATE;

REVOKE SELECT (is_approved) ON control.models FROM function_owner;
ALTER TABLE control.models DROP COLUMN is_approved, DROP COLUMN approved_by, DROP COLUMN prepared_by, DROP COLUMN kind;
ALTER TABLE control.providers
  DROP CONSTRAINT teams_add_in_the_console, DROP CONSTRAINT names_go_with_values, DROP CONSTRAINT providers_kind_check,
  ADD CONSTRAINT providers_kind_check CHECK (kind = 'openai_format'),
  DROP COLUMN has_credential, DROP COLUMN headers_ciphertext, DROP COLUMN header_names, DROP COLUMN data_level,
  DROP COLUMN vendor, DROP COLUMN team_id;
