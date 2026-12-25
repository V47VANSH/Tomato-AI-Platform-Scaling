-- Questions whose good answers are known, and comparisons that ask them (docs/decisions/0066).

CREATE TABLE control.datasets (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  name text NOT NULL CHECK (name <> ''), -- for people: "Refunds, checked by support"
  description text NOT NULL DEFAULT '',
  created_by uuid NOT NULL REFERENCES control.users (id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, name)
);

-- Never changed, only added and removed. An answer that was scored must still fit to its question.
CREATE TABLE control.dataset_items (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  dataset_id uuid NOT NULL REFERENCES control.datasets (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id), -- again, so that the row rules need no other table
  variables jsonb NOT NULL DEFAULT '{}', -- {"customer": "Asha"}, for the prompt
  message text NOT NULL DEFAULT '', -- what the user says after the prompt
  expected text NOT NULL CHECK (expected <> ''),
  scorer text NOT NULL CHECK (scorer IN ('exact', 'json_fields', 'judge')),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX dataset_items_by_dataset ON control.dataset_items (dataset_id, id);

-- One comparison. Also the queue of the eval runner.
CREATE TABLE control.eval_runs (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  dataset_id uuid NOT NULL REFERENCES control.datasets (id) ON DELETE CASCADE,
  judge_model text, -- a model or a route. NULL: no item needs a judge
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed', 'stopped')),
  problem text NOT NULL DEFAULT '', -- why it failed, for people
  requested_by uuid NOT NULL REFERENCES control.users (id), -- every request counts as theirs
  alive_at timestamptz, -- a run that says nothing for a minute has lost its process, and another one goes on
  created_at timestamptz NOT NULL DEFAULT now(), -- items that were added later are not in it
  finished_at timestamptz
);
CREATE INDEX eval_runs_by_team ON control.eval_runs (team_id, created_at DESC);
CREATE INDEX eval_runs_by_dataset ON control.eval_runs (dataset_id);
CREATE INDEX eval_runs_to_do ON control.eval_runs (created_at) WHERE status IN ('queued', 'running');

-- One version of a prompt with one model: a column of the comparison.
CREATE TABLE control.eval_variants (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  run_id uuid NOT NULL REFERENCES control.eval_runs (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  prompt_version_id uuid NOT NULL REFERENCES control.prompt_versions (id) ON DELETE CASCADE,
  model text NOT NULL, -- the name of a model or a route, as in any request
  UNIQUE (run_id, prompt_version_id, model)
);
CREATE INDEX eval_variants_by_version ON control.eval_variants (prompt_version_id);

CREATE TABLE control.eval_results (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  variant_id uuid NOT NULL REFERENCES control.eval_variants (id) ON DELETE CASCADE,
  item_id uuid NOT NULL REFERENCES control.dataset_items (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  answer text NOT NULL DEFAULT '', -- without personal data
  score numeric(5, 4) CHECK (score BETWEEN 0 AND 1), -- 1 is right. NULL: there is no answer, or the judge did not say
  reason text NOT NULL DEFAULT '', -- why this score, in the words of the judge or of our comparison
  error text NOT NULL DEFAULT '', -- why there is no answer or no score
  latency_ms integer, -- until the whole answer was there
  cost_micro_inr bigint NOT NULL DEFAULT 0,
  judge_cost_micro_inr bigint NOT NULL DEFAULT 0, -- apart, because it says nothing about the prompt
  request_id uuid, -- of its trace
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (variant_id, item_id) -- a run that goes on after a crash does not ask again
);
CREATE INDEX eval_results_by_item ON control.eval_results (item_id);
