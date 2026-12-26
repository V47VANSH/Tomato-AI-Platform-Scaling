-- A route for the test team that run.py has just made. Another model gets a copy of every request that goes through it.
WITH team AS (
  SELECT id FROM control.teams WHERE is_eval ORDER BY created_at DESC LIMIT 1
), route AS (
  INSERT INTO control.routes (team_id, name, strategy, shadow_model_id, shadow_percent)
  SELECT team.id, 'with-copies', 'cheapest', models.id, 100
  FROM team, control.models WHERE alias = 'mock-b-ok'
  RETURNING id, team_id
)
INSERT INTO control.route_targets (route_id, team_id, model_id, position)
SELECT route.id, route.team_id, models.id, 1 FROM route, control.models WHERE alias = 'mock-a-ok';
