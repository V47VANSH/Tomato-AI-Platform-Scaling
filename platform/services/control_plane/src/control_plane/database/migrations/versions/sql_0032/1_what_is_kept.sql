-- A team can keep the text of questions and answers for fewer days than the usual seven, or not at all. An application can
-- keep none, and can say that fewer people read them (docs/decisions/0060).
ALTER TABLE control.teams ADD COLUMN text_days smallint NOT NULL DEFAULT 7 CHECK (text_days BETWEEN 0 AND 7);
GRANT UPDATE (text_days) ON control.teams TO control_app;

ALTER TABLE control.applications
  ADD COLUMN keeps_texts boolean NOT NULL DEFAULT true,
  -- role: whoever may read messages in this team. owner: of these, only the one who answers for the application
  ADD COLUMN text_readers text NOT NULL DEFAULT 'role' CHECK (text_readers IN ('role', 'owner', 'nobody'));
GRANT UPDATE (keeps_texts, text_readers) ON control.applications TO control_app;

-- What somebody thought of an answer. No free text: it could have personal data, and nobody would have taken it out.
CREATE TABLE control.opinions (
  team_id uuid NOT NULL REFERENCES control.teams (id),
  request_id uuid NOT NULL, -- in the other database, where it is deleted after 90 days. This stays
  person_id uuid NOT NULL REFERENCES control.users (id),
  is_good boolean NOT NULL,
  reason text CHECK (reason IN ('wrong', 'incomplete', 'not_followed', 'harmful', 'other')),
  application text NOT NULL, -- these three from the trace, so that opinions can still be compared when it is gone
  route text NOT NULL,
  model text, -- null: nobody answered
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (team_id, request_id, person_id),
  CHECK (NOT is_good OR reason IS NULL)
);
ALTER TABLE control.opinions ENABLE ROW LEVEL SECURITY;
GRANT SELECT, INSERT, DELETE, UPDATE (is_good, reason, created_at) ON control.opinions TO control_app;
GRANT SELECT ON control.opinions TO control_platform;
CREATE POLICY app_own_team ON control.opinions TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_reads ON control.opinions FOR SELECT TO control_platform USING (true);
