-- Takes back what the other files did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE; -- Postgres refuses to change a table that still has something to check
SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE kind IN ('dataset', 'evaluation');
RESET ROLE;
DROP TABLE control.eval_results, control.eval_variants, control.eval_runs, control.dataset_items, control.datasets;
DROP POLICY runner_reads ON control.prompts;
DROP POLICY runner_reads ON control.prompt_versions;
REVOKE SELECT (id, name) ON control.prompts FROM eval_runner;
REVOKE SELECT (id, prompt_id, number) ON control.prompt_versions FROM eval_runner;
REVOKE EXECUTE ON FUNCTION control.new_id() FROM eval_runner;
REVOKE USAGE ON SCHEMA control FROM eval_runner;
