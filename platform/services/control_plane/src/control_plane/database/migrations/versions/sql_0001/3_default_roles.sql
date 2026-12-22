-- The Platform team and the four default roles, as decided in docs/decisions/0015.

INSERT INTO control.teams (id, slug, name, is_platform) VALUES (control.platform_team(), 'platform', 'Platform', true);

-- Four roles shared by every team. The Platform team has its own four with the same names, because only they may hold
-- platform permissions. In any other team such a permission does not exist, so no code can forget to ignore it.
INSERT INTO control.roles (team_id, name, is_default)
SELECT owner.team_id, role_name, true
FROM (VALUES (NULL::uuid), (control.platform_team())) AS owner (team_id)
CROSS JOIN unnest(ARRAY['Viewer', 'Developer', 'Manager', 'Admin']) AS role_name;

INSERT INTO control.role_permissions (role_id, team_id, permission)
SELECT roles.id, roles.team_id, allowed.permission
FROM (VALUES
  ('usage.read',               ARRAY['Viewer', 'Developer', 'Manager', 'Admin']), -- usage, cost, traces without text
  ('tools.use',                ARRAY['Viewer', 'Developer', 'Manager', 'Admin']), -- only those given to the role
  ('knowledge.use',            ARRAY['Viewer', 'Developer', 'Manager', 'Admin']), -- only that given to the role
  ('report_keys.create',       ARRAY['Viewer', 'Developer', 'Manager', 'Admin']),
  ('development_keys.create',  ARRAY['Developer', 'Manager', 'Admin']),
  ('messages.read',            ARRAY['Developer', 'Manager', 'Admin']), -- the redacted text of a trace
  ('prompts.edit',             ARRAY['Developer', 'Manager', 'Admin']),
  ('agents.edit',              ARRAY['Developer', 'Manager', 'Admin']),
  ('knowledge.edit',           ARRAY['Developer', 'Manager', 'Admin']),
  ('evals.run',                ARRAY['Developer', 'Manager', 'Admin']),
  ('releases.publish',         ARRAY['Manager', 'Admin']),
  ('releases.approve',         ARRAY['Manager', 'Admin']),
  ('tool_calls.approve',       ARRAY['Manager', 'Admin']),
  ('refunds.approve',          ARRAY['Manager', 'Admin']),
  ('guardrails.edit',          ARRAY['Manager', 'Admin']),
  ('cache.edit',               ARRAY['Manager', 'Admin']),
  ('routes.edit',              ARRAY['Manager', 'Admin']),
  ('budgets.edit',             ARRAY['Manager', 'Admin']), -- up to the cap
  ('members.manage',           ARRAY['Admin']),
  ('application_keys.manage',  ARRAY['Admin']),
  ('roles.manage',             ARRAY['Admin']),
  ('role_access.manage',       ARRAY['Admin']) -- which tools and knowledge each role gets
) AS allowed (permission, role_names)
JOIN control.roles ON roles.name = ANY (allowed.role_names);

INSERT INTO control.role_permissions (role_id, team_id, permission)
SELECT roles.id, roles.team_id, allowed.permission
FROM (VALUES
  ('platform.settings.read',       ARRAY['Viewer', 'Developer', 'Manager', 'Admin']),
  ('platform.usage.read',          ARRAY['Viewer', 'Developer', 'Manager', 'Admin']), -- never message text
  ('platform.routes.prepare',      ARRAY['Developer', 'Manager', 'Admin']),
  ('platform.models.prepare',      ARRAY['Developer', 'Manager', 'Admin']),
  ('platform.mcp_servers.prepare', ARRAY['Developer', 'Manager', 'Admin']),
  ('platform.budget_caps.approve', ARRAY['Manager', 'Admin']),
  ('platform.tools.approve',       ARRAY['Manager', 'Admin']),
  ('platform.endpoints.approve',   ARRAY['Manager', 'Admin']),
  ('platform.providers.manage',    ARRAY['Admin']),
  ('platform.prices.manage',       ARRAY['Admin']),
  ('platform.teams.manage',        ARRAY['Admin']),
  ('platform.budget_caps.manage',  ARRAY['Admin']),
  ('platform.people.manage',       ARRAY['Admin']),
  ('platform.team_admins.assign',  ARRAY['Admin'])
) AS allowed (permission, role_names)
JOIN control.roles ON roles.name = ANY (allowed.role_names) AND roles.team_id = control.platform_team();
