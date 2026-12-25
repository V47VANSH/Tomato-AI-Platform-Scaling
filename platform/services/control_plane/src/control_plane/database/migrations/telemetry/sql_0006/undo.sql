SET LOCAL ROLE function_owner;
DROP TRIGGER count_use ON telemetry.traces;
DROP FUNCTION telemetry.count_use();
DROP TABLE telemetry.use_hour;
RESET ROLE;
