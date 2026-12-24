-- A gateway refuses settings that it cannot read, and it refuses them whole. Without this check, one team that stores the
-- topic 7 instead of "7" would keep every other team from getting new settings.
-- "strict" matters: without it, the list ["politics"] inside the list would count as the text "politics".

ALTER TABLE control.guardrail_policies ADD CONSTRAINT topics_are_texts
  CHECK (NOT jsonb_path_exists(blocked_topics, 'strict $[*] ? (@.type() != "string")'));
