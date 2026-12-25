-- An account can also be at a web service that is no model, such as a search. What a second person approves there are single calls:
-- each one is a row of control.models, with a name, a price and an access list like a model.
ALTER TABLE control.providers
  DROP CONSTRAINT providers_kind_check,
  ADD CONSTRAINT providers_kind_check CHECK (kind IN ('openai_format', 'anthropic', 'web_service'));

ALTER TABLE control.models
  DROP CONSTRAINT models_kind_check,
  ADD CONSTRAINT models_kind_check CHECK (kind IN ('chat', 'embedding', 'rerank', 'moderation', 'service')),
  -- "POST /search", or "GET /places/" for everything below that path. A gateway sends nothing else.
  ADD CONSTRAINT a_service_is_one_call CHECK (
    kind <> 'service' OR upstream_name ~ '^(GET|POST|PUT|PATCH|DELETE) /[^ ?#]*$'
  );

ALTER TABLE control.model_prices
  ADD COLUMN call_micro_inr bigint NOT NULL DEFAULT 0 CHECK (call_micro_inr >= 0); -- for one call. 0 for a model
GRANT INSERT (call_micro_inr) ON control.model_prices TO control_app;
