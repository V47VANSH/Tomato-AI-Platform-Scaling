-- What a tool says goes to a model, and not every model may read everything (docs/decisions/0058). Whose server it is says it,
-- because they know what is behind it. It is another thing than data_level: a tool can get an order number and say an address.
ALTER TABLE control.tool_servers ADD COLUMN result_level text
  CHECK (result_level IN ('public', 'internal', 'confidential', 'restricted')); -- NULL: nobody has said it
COMMENT ON COLUMN control.tool_servers.result_level IS 'How sensitive its answers are. A question to a model with such an answer in it counts at least as this';

GRANT SELECT (result_level), UPDATE (result_level) ON control.tool_servers TO control_app;
