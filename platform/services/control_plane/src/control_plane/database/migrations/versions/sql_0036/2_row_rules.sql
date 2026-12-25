-- Who may see and change which rows (as in sql_0001/4_row_rules.sql).
ALTER TABLE control.datasets ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.dataset_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.eval_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.eval_variants ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.eval_results ENABLE ROW LEVEL SECURITY;

GRANT SELECT, DELETE, INSERT (team_id, name, description, created_by), UPDATE (name, description)
  ON control.datasets TO control_app;
CREATE POLICY app_sees_its_own ON control.datasets FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_adds_its_own ON control.datasets FOR INSERT TO control_app
  WITH CHECK (team_id = (SELECT control.current_team()) AND created_by = (SELECT control.current_person()));
CREATE POLICY app_changes_its_own ON control.datasets FOR UPDATE TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_removes_its_own ON control.datasets FOR DELETE TO control_app
  USING (team_id = (SELECT control.current_team()));

GRANT SELECT, DELETE, INSERT (dataset_id, team_id, variables, message, expected, scorer) ON control.dataset_items TO control_app;
CREATE POLICY app_own_team ON control.dataset_items TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (
    team_id = (SELECT control.current_team())
    AND dataset_id IN (SELECT id FROM control.datasets WHERE team_id = (SELECT control.current_team()))
  );

GRANT SELECT, INSERT (team_id, dataset_id, judge_model, requested_by), UPDATE (status, finished_at)
  ON control.eval_runs TO control_app;
CREATE POLICY app_sees_its_own ON control.eval_runs FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_starts ON control.eval_runs FOR INSERT TO control_app WITH CHECK (
  team_id = (SELECT control.current_team()) AND requested_by = (SELECT control.current_person())
  AND dataset_id IN (SELECT id FROM control.datasets WHERE team_id = (SELECT control.current_team()))
);
-- From here one can only stop it.
CREATE POLICY app_stops ON control.eval_runs FOR UPDATE TO control_app
  USING (team_id = (SELECT control.current_team()) AND status IN ('queued', 'running'))
  WITH CHECK (status = 'stopped');

GRANT SELECT, INSERT (run_id, team_id, prompt_version_id, model) ON control.eval_variants TO control_app;
CREATE POLICY app_sees_its_own ON control.eval_variants FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_starts ON control.eval_variants FOR INSERT TO control_app WITH CHECK (
  team_id = (SELECT control.current_team())
  AND run_id IN (SELECT id FROM control.eval_runs WHERE team_id = (SELECT control.current_team()))
  AND prompt_version_id IN (SELECT id FROM control.prompt_versions WHERE team_id = (SELECT control.current_team()))
);

GRANT SELECT ON control.eval_results TO control_app;
CREATE POLICY app_sees_its_own ON control.eval_results FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));

-- The eval runner takes runs and writes results. It cannot start a run, nor change a prompt or a data set.
GRANT USAGE ON SCHEMA control TO eval_runner;
GRANT EXECUTE ON FUNCTION control.new_id() TO eval_runner;
GRANT SELECT (id, name) ON control.prompts TO eval_runner;
GRANT SELECT (id, prompt_id, number) ON control.prompt_versions TO eval_runner;
GRANT SELECT ON control.dataset_items, control.eval_runs, control.eval_variants TO eval_runner;
GRANT UPDATE (status, problem, alive_at, finished_at), DELETE ON control.eval_runs TO eval_runner;
GRANT SELECT, INSERT ON control.eval_results TO eval_runner;
CREATE POLICY runner_reads ON control.prompts FOR SELECT TO eval_runner USING (true);
CREATE POLICY runner_reads ON control.prompt_versions FOR SELECT TO eval_runner USING (true);
CREATE POLICY runner_reads ON control.dataset_items FOR SELECT TO eval_runner USING (true);
CREATE POLICY runner_works ON control.eval_runs TO eval_runner USING (true);
CREATE POLICY runner_reads ON control.eval_variants FOR SELECT TO eval_runner USING (true);
CREATE POLICY runner_works ON control.eval_results TO eval_runner USING (true);

-- The Platform team sees how much is compared, and no question or answer. The control plane also reads here for whom the eval
-- runner may have a pass.
GRANT SELECT (id, team_id, dataset_id, status, requested_by, created_at, finished_at) ON control.eval_runs TO control_platform;
CREATE POLICY platform_reads ON control.eval_runs FOR SELECT TO control_platform USING (true);

SET LOCAL ROLE function_owner;
INSERT INTO audit.allowed_actions (service, kind) VALUES ('control_app', 'dataset'), ('control_app', 'evaluation');
RESET ROLE;
