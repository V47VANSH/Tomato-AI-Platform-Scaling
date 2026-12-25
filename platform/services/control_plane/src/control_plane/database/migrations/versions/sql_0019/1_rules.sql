-- What a route says about itself and about each of its models (docs/decisions/0046-rules-of-routes-v1.md).
ALTER TABLE control.routes
  DROP CONSTRAINT routes_strategy_check,
  ADD CONSTRAINT routes_strategy_check CHECK (strategy IN ('cheapest', 'fastest', 'best_quality', 'weighted', 'in_order')),
  ADD COLUMN keeps_model_s integer NOT NULL DEFAULT 0 CHECK (keeps_model_s >= 0), -- a conversation stays so long with its model
  ADD COLUMN slow_after_ms integer NOT NULL DEFAULT 0 CHECK (slow_after_ms >= 0); -- a slower model goes to the end. 0: none does

-- Most models have no rules. domain/route_rules.py says what can be in them.
ALTER TABLE control.route_targets ADD COLUMN rules jsonb CHECK (jsonb_typeof(rules) = 'object');

GRANT UPDATE (keeps_model_s, slow_after_ms) ON control.routes TO control_app, control_platform;
GRANT UPDATE (rules) ON control.route_targets TO control_app, control_platform;
