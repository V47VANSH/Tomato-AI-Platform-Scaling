-- Takes back what the other file did. A route with a fixed order becomes one by weight, which asks the first model first too.
ALTER TABLE control.route_targets DROP COLUMN rules;
ALTER TABLE control.routes DROP COLUMN keeps_model_s, DROP COLUMN slow_after_ms;
UPDATE control.route_targets AS targets SET weight = CASE WHEN targets.position = 1 THEN 1 ELSE 0 END
FROM control.routes WHERE routes.id = targets.route_id AND routes.strategy = 'in_order';
UPDATE control.routes SET strategy = 'weighted' WHERE strategy = 'in_order';
ALTER TABLE control.routes
  DROP CONSTRAINT routes_strategy_check,
  ADD CONSTRAINT routes_strategy_check CHECK (strategy IN ('cheapest', 'fastest', 'best_quality', 'weighted'));
