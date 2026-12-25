-- Answers that are kept for a while, for the next one in the same team who asks the same (docs/decisions/0009 and 0064).

-- A team without a row has the cache switched off.
CREATE TABLE control.cache_policies (
  team_id uuid PRIMARY KEY REFERENCES control.teams (id),
  enabled boolean NOT NULL DEFAULT false,
  similarity_threshold numeric(3, 2) NOT NULL DEFAULT 0.90 CHECK (similarity_threshold BETWEEN 0.80 AND 1.00),
  ttl_seconds integer NOT NULL DEFAULT 3600 CHECK (ttl_seconds BETWEEN 60 AND 604800) -- a week at most
);

CREATE TABLE cache.entries (
  team_id uuid NOT NULL REFERENCES control.teams (id),
  place bytea NOT NULL, -- a hash of everything in the request that must be the same, down to the numbers in the question
  question text NOT NULL, -- without personal data: a request that had some is not kept at all
  words text NOT NULL, -- those of the question that carry its meaning. With the same words, no model has to decide
  meaning vector(384) NOT NULL, -- of the question, from our own embedding model
  answer text NOT NULL,
  model text NOT NULL, -- that gave the answer. Whoever may not use it does not get it from here either
  input_tokens integer NOT NULL,
  output_tokens integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (team_id, place, question)
);

CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.cache_policies
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
