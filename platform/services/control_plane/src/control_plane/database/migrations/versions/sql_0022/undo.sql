-- Takes back what the other files did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE;
DELETE FROM control.role_permissions WHERE permission = 'platform.guardrails.manage';
DROP TABLE control.policies, control.guardrail_groups;
SET LOCAL ROLE function_owner;
DROP FUNCTION control.company_policies(uuid);
DROP FUNCTION control.keep_guardrail_group();
REVOKE EXECUTE ON FUNCTION control.forget_thing() FROM migrator;
RESET ROLE;
DELETE FROM control.things WHERE kind = 'guardrail';
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check CHECK (kind IN ('provider', 'model', 'route'));
