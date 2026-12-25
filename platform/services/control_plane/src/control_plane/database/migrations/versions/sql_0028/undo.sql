-- Takes back what the other file did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE;
SET LOCAL ROLE function_owner;
DROP FUNCTION control.company_tool_rules(uuid);
RESET ROLE;
DROP TABLE control.tool_calls, control.tool_rules;
