-- Teams, people, and what each person may do in a team.

-- Ids that are unique without coordination and sort by time (UUID version 7): the first 48 bits are the time in
-- milliseconds, the rest is random. We take a random version 4 id, write the time over its start, and set two bits
-- that change its version from 4 to 7.
CREATE FUNCTION control.new_id() RETURNS uuid
LANGUAGE sql VOLATILE AS $$
  SELECT encode(
    set_bit(
      set_bit(
        overlay(
          uuid_send(gen_random_uuid())
          PLACING substring(int8send((extract(epoch FROM clock_timestamp()) * 1000)::bigint) FROM 3)
          FROM 1 FOR 6
        ),
        52, 1),
      53, 1),
    'hex')::uuid
$$;

-- The one team that runs the platform. Its id is fixed, so that the rules below can name it.
CREATE FUNCTION control.platform_team() RETURNS uuid
LANGUAGE sql IMMUTABLE AS $$ SELECT '00000000-0000-7000-8000-000000000001'::uuid $$;

CREATE TABLE control.users (
  id uuid PRIMARY KEY, -- the id that Supabase gave this person
  email text NOT NULL UNIQUE CHECK (email = lower(email)), -- otherwise Asha@ and asha@ would be two people
  display_name text NOT NULL,
  disabled_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE control.teams (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'), -- customer-support
  name text NOT NULL,
  default_route_id uuid, -- points to control.routes, connected in 2_models.sql
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
  is_platform boolean NOT NULL DEFAULT false CHECK (is_platform = (id = control.platform_team())),
  is_eval boolean NOT NULL DEFAULT false, -- made by the evaluators' test hook, left out of reports
  release_needs_approval boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- A role without a team is shared by all teams.
CREATE TABLE control.roles (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid REFERENCES control.teams (id),
  name text NOT NULL,
  is_default boolean NOT NULL DEFAULT false,
  created_by uuid REFERENCES control.users (id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (team_id, name), -- also only one shared role of each name
  UNIQUE (id, team_id) -- lets child tables prove that they belong to the same team
);

CREATE TABLE control.role_permissions (
  role_id uuid NOT NULL REFERENCES control.roles (id) ON DELETE CASCADE,
  team_id uuid, -- the same as the role's, checked by the next line
  FOREIGN KEY (role_id, team_id) REFERENCES control.roles (id, team_id) ON DELETE CASCADE,
  permission text NOT NULL CHECK (permission ~ '^[a-z_]+(\.[a-z_]+)+$'), -- usage.read, platform.teams.manage
  PRIMARY KEY (role_id, permission),

  -- No role outside the Platform team can ever hold a platform permission. "IS NOT NULL" matters: a CHECK also accepts
  -- "unknown", which is what comparing with nothing gives.
  CONSTRAINT platform_permissions_stay_in_the_platform_team CHECK (
    permission NOT LIKE 'platform.%'
    OR (team_id IS NOT NULL AND team_id = control.platform_team())
  )
);

-- One person has one role in a team. No row means no access.
CREATE TABLE control.team_members (
  team_id uuid NOT NULL REFERENCES control.teams (id),
  user_id uuid NOT NULL REFERENCES control.users (id),
  role_id uuid NOT NULL REFERENCES control.roles (id),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (team_id, user_id)
);
CREATE INDEX team_members_by_user ON control.team_members (user_id);
CREATE INDEX team_members_by_role ON control.team_members (role_id);

CREATE TABLE control.api_keys (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  role_id uuid REFERENCES control.roles (id),
  owner_kind text NOT NULL CHECK (owner_kind IN ('application', 'person', 'agent', 'service')),
  owner_user_id uuid REFERENCES control.users (id),
  name text NOT NULL,
  prefix text NOT NULL CHECK (prefix ~ '^tmt_[A-Za-z0-9_-]{4,8}$'), -- tmt_Zk3v, enough to recognise a key
  key_hash text NOT NULL UNIQUE CHECK (key_hash ~ '^[0-9a-f]{64}$'), -- SHA-256. The form refuses a key stored by mistake
  uses text[] NOT NULL,
  rpm_limit integer CHECK (rpm_limit > 0), -- requests per minute
  application text NOT NULL, -- together with the environment, every rupee has a known owner
  environment text NOT NULL CHECK (environment IN ('development', 'staging', 'production')),
  expires_at timestamptz,
  revoked_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT known_uses CHECK (
    cardinality(uses) > 0
    AND uses <@ ARRAY['models', 'tools', 'agents', 'customer_passes', 'reports'] -- <@ means "is contained in"
  ),
  -- A person's key follows that person's current role, and always ends.
  CONSTRAINT role_or_person CHECK (
    CASE
      WHEN owner_kind = 'person' THEN role_id IS NULL AND owner_user_id IS NOT NULL AND expires_at IS NOT NULL
      ELSE role_id IS NOT NULL
    END
  ),
  -- A report key only reads spend, belongs to a person and lasts 30 days at most.
  CONSTRAINT report_keys CHECK (
    NOT 'reports' = ANY (uses)
    OR (cardinality(uses) = 1 AND owner_kind = 'person' AND expires_at <= created_at + interval '30 days')
  )
);
CREATE INDEX api_keys_by_team ON control.api_keys (team_id);
CREATE INDEX api_keys_by_role ON control.api_keys (role_id);
