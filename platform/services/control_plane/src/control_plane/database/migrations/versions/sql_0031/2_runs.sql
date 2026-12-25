-- What agents have done. The agent runtime writes it, and the console reads it.

-- One conversation. Its messages are sealed, because a conversation can hold anything, and the model of the next turn needs them
-- as they were. What people read is in the runs and steps, without personal data.
CREATE TABLE agents.sessions (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  agent_id uuid NOT NULL REFERENCES control.agents (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id), -- whose agent it is
  asked_by_team uuid NOT NULL REFERENCES control.teams (id),
  person_id uuid REFERENCES control.users (id), -- for whom it works. NULL: for a program, or by its timetable
  application text NOT NULL, -- who asked: "console", "timetable", or the name of a program
  title text NOT NULL, -- the beginning of the first question, without personal data
  messages bytea, -- sealed. NULL: nothing was said yet
  created_at timestamptz NOT NULL DEFAULT now(),
  last_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sessions_by_agent ON agents.sessions (agent_id, last_at DESC);
CREATE INDEX sessions_by_person ON agents.sessions (person_id, last_at DESC);

-- One question to an agent, with all that it did for the answer. Also the queue of the agent runtime.
CREATE TABLE agents.runs (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  session_id uuid NOT NULL REFERENCES agents.sessions (id) ON DELETE CASCADE,
  agent_id uuid NOT NULL REFERENCES control.agents (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  version_id uuid NOT NULL REFERENCES control.agent_versions (id),
  began text NOT NULL CHECK (began IN ('chat', 'trial', 'api', 'timetable', 'helper')), -- how it began
  parent_run_id uuid REFERENCES agents.runs (id) ON DELETE CASCADE, -- of the agent that asked this one for help
  question bytea NOT NULL, -- sealed
  question_shown text NOT NULL, -- without personal data
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'waiting', 'done', 'failed', 'stopped')),
  waits_for_call uuid, -- that a person must allow (control.tool_calls)
  waits_for_run uuid REFERENCES agents.runs (id) ON DELETE SET NULL, -- of a helper
  answer bytea, -- sealed
  answer_shown text NOT NULL DEFAULT '',
  problem text NOT NULL DEFAULT '', -- why it failed, for people
  steps integer NOT NULL DEFAULT 0, -- questions to the model
  tokens integer NOT NULL DEFAULT 0,
  worked_ms integer NOT NULL DEFAULT 0,
  alive_at timestamptz, -- a run that nobody has touched for minutes has lost its process
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
CREATE INDEX runs_by_agent ON agents.runs (agent_id, created_at DESC);
CREATE INDEX runs_by_session ON agents.runs (session_id, created_at);
CREATE INDEX runs_to_do ON agents.runs (created_at) WHERE status IN ('queued', 'running', 'waiting');
-- One question after the other: two answers at once would mix up a conversation.
CREATE UNIQUE INDEX one_open_run ON agents.runs (session_id) WHERE status IN ('queued', 'running', 'waiting');

CREATE TABLE agents.steps (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  run_id uuid NOT NULL REFERENCES agents.runs (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  kind text NOT NULL CHECK (kind IN ('model', 'tool', 'helper', 'skill', 'memory')),
  name text NOT NULL, -- the model that answered, or the tool
  arguments text NOT NULL DEFAULT '', -- without personal data, as the next one
  result text NOT NULL DEFAULT '',
  is_error boolean NOT NULL DEFAULT false,
  request_id uuid, -- of its trace
  took_ms integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX steps_by_run ON agents.steps (run_id, created_at, id);

-- What an agent has noted about the people it works for. They can see and remove it.
CREATE TABLE agents.memories (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  agent_id uuid NOT NULL REFERENCES control.agents (id) ON DELETE CASCADE,
  person_id uuid REFERENCES control.users (id), -- NULL: from its timetable, about its work
  text text NOT NULL CHECK (text <> ''), -- without personal data
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memories_by_person ON agents.memories (agent_id, person_id);

-- Who comes with this key, if it was made for agents and still works. The key itself never reaches the database.
CREATE FUNCTION control.find_caller_of_agents(p_key_hash text)
RETURNS TABLE (team_id uuid, role_id uuid, person_id uuid, application_id uuid, application text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT keys.team_id, coalesce(keys.role_id, members.role_id), keys.owner_user_id, keys.application_id, keys.application
  FROM control.api_keys AS keys
  JOIN control.teams ON teams.id = keys.team_id AND teams.status = 'active'
  LEFT JOIN control.users AS owners ON owners.id = keys.owner_user_id
  LEFT JOIN control.team_members AS members ON members.team_id = keys.team_id AND members.user_id = keys.owner_user_id
  LEFT JOIN control.applications ON applications.id = keys.application_id
  WHERE keys.key_hash = p_key_hash AND 'agents' = ANY (keys.uses) AND keys.revoked_at IS NULL
    AND (keys.expires_at IS NULL OR keys.expires_at > now())
    AND applications.disabled_at IS NULL AND owners.disabled_at IS NULL
    AND coalesce(keys.role_id, members.role_id) IS NOT NULL
$$;
