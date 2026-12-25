-- As before, and with the networks: the agent runtime checks them too.
SET LOCAL ROLE function_owner;
DROP FUNCTION control.find_caller_of_agents(text);
RESET ROLE;
CREATE FUNCTION control.find_caller_of_agents(p_key_hash text)
RETURNS TABLE (team_id uuid, role_id uuid, person_id uuid, application_id uuid, application text, networks text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT keys.team_id, coalesce(keys.role_id, members.role_id), keys.owner_user_id, keys.application_id, keys.application,
    coalesce(applications.networks::text[], '{}')
  FROM control.api_keys AS keys
  JOIN control.teams ON teams.id = keys.team_id AND teams.status = 'active'
  LEFT JOIN control.users AS owners ON owners.id = keys.owner_user_id
  LEFT JOIN control.team_members AS members ON members.team_id = keys.team_id AND members.user_id = keys.owner_user_id
  LEFT JOIN control.applications ON applications.id = keys.application_id
  WHERE keys.key_hash = p_key_hash AND 'agents' = ANY (keys.uses) AND keys.revoked_at IS NULL
    AND (keys.expires_at IS NULL OR keys.expires_at > now())
    AND applications.disabled_at IS NULL AND owners.disabled_at IS NULL
    AND coalesce(keys.role_id, members.role_id) IS NOT NULL
$$;
GRANT CREATE ON SCHEMA control TO function_owner; -- to be given a function, for this moment only
ALTER FUNCTION control.find_caller_of_agents(text) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.find_caller_of_agents(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.find_caller_of_agents(text) TO agent_runtime;
RESET ROLE;
