-- Takes back what the other file did. It fails while there are web services: their costs name them, so nobody may lose them.
ALTER TABLE control.model_prices DROP COLUMN call_micro_inr;
ALTER TABLE control.models
  DROP CONSTRAINT a_service_is_one_call,
  DROP CONSTRAINT models_kind_check,
  ADD CONSTRAINT models_kind_check CHECK (kind IN ('chat', 'embedding', 'rerank', 'moderation'));
ALTER TABLE control.providers
  DROP CONSTRAINT providers_kind_check,
  ADD CONSTRAINT providers_kind_check CHECK (kind IN ('openai_format', 'anthropic'));
