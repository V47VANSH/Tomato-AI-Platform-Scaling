-- The test hook works without a login, so its uses are counted before every one (docs/decisions/0028). A partial index
-- holds only the entries of this one action, however long the log becomes.
SET LOCAL ROLE function_owner; -- the owner of the log
CREATE INDEX audit_log_test_teams ON audit.audit_log (created_at) WHERE action = 'team.created_by_hook';
RESET ROLE;
