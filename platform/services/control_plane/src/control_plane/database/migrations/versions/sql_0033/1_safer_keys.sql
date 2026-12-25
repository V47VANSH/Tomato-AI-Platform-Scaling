-- An application can say from which networks its keys work. A stolen key is of no use anywhere else
-- (docs/decisions/0061). Empty: from everywhere.
ALTER TABLE control.applications
  ADD COLUMN networks cidr[] NOT NULL DEFAULT '{}' CHECK (cardinality(networks) <= 20 AND array_position(networks, NULL) IS NULL);
GRANT UPDATE (networks) ON control.applications TO control_app;

-- When a key is renewed, the old one gets an end. It can only come nearer: nobody makes a key live longer than it was
-- allowed to when it was made.
ALTER TABLE control.api_keys ADD COLUMN replaced_by uuid REFERENCES control.api_keys (id);
GRANT UPDATE (expires_at, replaced_by) ON control.api_keys TO control_app;
CREATE FUNCTION control.end_only_earlier() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF NEW.expires_at IS NULL OR NEW.expires_at > OLD.expires_at THEN
    RAISE EXCEPTION 'the end of a key can only come nearer' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION control.end_only_earlier() FROM PUBLIC;
CREATE TRIGGER end_only_earlier BEFORE UPDATE OF expires_at ON control.api_keys
  FOR EACH ROW WHEN (NEW.expires_at IS DISTINCT FROM OLD.expires_at) EXECUTE FUNCTION control.end_only_earlier();

-- What the company asks of new keys, in all teams. One row, always.
CREATE TABLE control.key_rules (
  is_only_row boolean PRIMARY KEY DEFAULT true CHECK (is_only_row),
  application_days integer CHECK (application_days BETWEEN 1 AND 3650), -- the longest life. null: keys need no end
  own_days integer NOT NULL DEFAULT 90 CHECK (own_days BETWEEN 1 AND 90),
  needs_owner boolean NOT NULL DEFAULT false -- somebody has to answer for the application before it gets a key
);
INSERT INTO control.key_rules DEFAULT VALUES;
ALTER TABLE control.key_rules ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON control.key_rules TO control_app;
GRANT SELECT, UPDATE (application_days, own_days, needs_owner) ON control.key_rules TO control_platform;
CREATE POLICY everybody_reads ON control.key_rules FOR SELECT TO control_app USING (true);
CREATE POLICY platform_all ON control.key_rules TO control_platform USING (true);
