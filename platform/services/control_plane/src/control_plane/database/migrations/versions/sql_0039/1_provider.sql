-- "provider": each provider account has the whole limit for itself, with all of its models (docs/decisions/0073).
ALTER TABLE control.limits DROP CONSTRAINT limits_for_each_check,
  ADD CONSTRAINT limits_for_each_check CHECK (for_each IN ('together', 'team', 'person', 'application', 'model', 'provider'));
