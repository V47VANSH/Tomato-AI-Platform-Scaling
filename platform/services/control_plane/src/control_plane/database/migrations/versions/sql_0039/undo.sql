DELETE FROM control.limits WHERE for_each = 'provider' OR only_for @> '[{"about": "provider"}]' OR exceptions @> '[{"about": "provider"}]';
ALTER TABLE control.limits DROP CONSTRAINT limits_for_each_check,
  ADD CONSTRAINT limits_for_each_check CHECK (for_each IN ('together', 'team', 'person', 'application', 'model'));
