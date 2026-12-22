-- Providers, their models and prices, and the routes that choose between models.

CREATE TABLE control.providers (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  name text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$'), -- groq. The chaos header accepts this name
  kind text NOT NULL CHECK (kind IN ('openai_format')), -- which adapter speaks to it
  base_url text NOT NULL,
  credential_env text, -- the name of the environment variable that holds the key, never the key
  credential_ciphertext text, -- encrypted. Begins with the id of the key that encrypted it
  is_custom boolean NOT NULL DEFAULT false,
  is_test boolean NOT NULL DEFAULT false, -- the mock provider. Never in a real team's route
  enabled boolean NOT NULL DEFAULT true,
  CONSTRAINT one_source_of_the_credential CHECK (credential_env IS NULL OR credential_ciphertext IS NULL)
);

CREATE TABLE control.models (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  provider_id uuid NOT NULL REFERENCES control.providers (id),
  alias text NOT NULL UNIQUE, -- what callers send
  upstream_name text NOT NULL, -- what the provider calls it
  supports_tools boolean NOT NULL DEFAULT false,
  supports_json_schema boolean NOT NULL DEFAULT false,
  context_window integer NOT NULL CHECK (context_window > 0),
  quality_score numeric(4, 3) CHECK (quality_score BETWEEN 0 AND 1), -- unknown until an evaluation or an admin sets it
  enabled boolean NOT NULL DEFAULT true
);
CREATE INDEX models_by_provider ON control.models (provider_id);

-- Never changed. A new price is a new row, so old costs can still be explained.
CREATE TABLE control.model_prices (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  model_id uuid NOT NULL REFERENCES control.models (id),
  input_micro_inr_per_mtok bigint NOT NULL CHECK (input_micro_inr_per_mtok >= 0), -- for one million tokens
  output_micro_inr_per_mtok bigint NOT NULL CHECK (output_micro_inr_per_mtok >= 0),
  usd_inr_rate numeric(10, 4) CHECK (usd_inr_rate > 0), -- the rate used, when the price was published in dollars
  source_url text NOT NULL,
  effective_from timestamptz NOT NULL,
  UNIQUE (model_id, effective_from)
);

-- A route without a team is shared by all teams.
CREATE TABLE control.routes (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid REFERENCES control.teams (id),
  name text NOT NULL,
  strategy text NOT NULL CHECK (strategy IN ('cheapest', 'fastest', 'best_quality', 'weighted')),
  is_personal boolean NOT NULL DEFAULT false, -- answers about one person are never cached
  shadow_model_id uuid REFERENCES control.models (id),
  shadow_percent smallint NOT NULL DEFAULT 0 CHECK (shadow_percent BETWEEN 0 AND 100),
  UNIQUE NULLS NOT DISTINCT (team_id, name),
  UNIQUE (id, team_id),
  CONSTRAINT shadow_needs_a_model CHECK (shadow_percent = 0 OR shadow_model_id IS NOT NULL)
);

CREATE TABLE control.route_targets (
  route_id uuid NOT NULL REFERENCES control.routes (id) ON DELETE CASCADE,
  team_id uuid, -- the same as the route's, checked by the next line
  FOREIGN KEY (route_id, team_id) REFERENCES control.routes (id, team_id) ON DELETE CASCADE,
  model_id uuid NOT NULL REFERENCES control.models (id),
  position smallint NOT NULL CHECK (position > 0), -- the order for fallback, and the tie-breaker
  weight smallint NOT NULL DEFAULT 1 CHECK (weight >= 0),
  PRIMARY KEY (route_id, model_id),
  UNIQUE (route_id, position)
);
CREATE INDEX route_targets_by_model ON control.route_targets (model_id);

ALTER TABLE control.teams ADD FOREIGN KEY (default_route_id) REFERENCES control.routes (id);
