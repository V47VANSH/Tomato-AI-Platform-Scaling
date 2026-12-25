-- We check login tokens ourselves, and a token lives for an hour (docs/decisions/0014). So we have to remember which
-- sessions are over: otherwise a stolen copy of one would work on after its owner has signed out.

CREATE TABLE control.ended_sessions (
  session_id uuid PRIMARY KEY, -- given by the login service. Every token of the session names it
  user_id uuid NOT NULL REFERENCES control.users (id),
  ends_at timestamptz NOT NULL -- of its last token. After that this row has nothing left to do
);

ALTER TABLE control.ended_sessions ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON control.ended_sessions TO control_app;
CREATE POLICY app_reads_its_own ON control.ended_sessions FOR SELECT TO control_app
  USING (user_id = (SELECT control.current_person()));
GRANT SELECT, INSERT, DELETE ON control.ended_sessions TO control_platform;
CREATE POLICY platform_all ON control.ended_sessions TO control_platform USING (true);

-- A new password ends every session, except the one in which it was chosen.
ALTER TABLE control.users
  ADD COLUMN sessions_end_before timestamptz, -- tokens made before this moment are worthless
  ADD COLUMN kept_session uuid;
