-- Takes back everything the other file did, in the opposite order. The whole ledger is lost.

SET LOCAL ROLE function_owner;
DROP FUNCTION billing.spent(timestamptz, timestamptz), billing.add_usage(jsonb), billing.prepare_months(),
  billing.add_month(timestamptz);
DROP TABLE billing.usage_hour, billing.usage_ledger; -- with all its parts
RESET ROLE;
REVOKE USAGE ON SCHEMA billing FROM ingester, control_app, control_platform;
