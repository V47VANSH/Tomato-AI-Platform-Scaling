-- One full delivery of the ingester: 100 new traces with 4 KB of text each. The time contains inventing them here.
SELECT telemetry.add_traces((
  SELECT jsonb_agg(jsonb_build_object(
    'request_id', gen_random_uuid(), 'team_id', '00000000-0000-7000-8000-' || lpad((1001 + number % 400)::text, 12, '0'),
    'actor_kind', 'application', 'actor_id', '00000000-0000-7000-8000-000000000001', 'application', 'support-chat',
    'environment', 'production', 'kind', 'live', 'route', 'default', 'strategy', 'cheapest', 'requested_model', 'auto',
    'served_provider', 'groq', 'served_model', 'groq/small', 'status_code', 200, 'is_stream', true,
    'cache_result', 'bypass', 'fallback_count', 0, 'guardrail_actions', '[]'::jsonb,
    'attempts', '[{"attempt_no": 1, "provider": "groq", "model": "groq/small", "outcome": "success", "status_code": 200, "breaker_state": "closed", "is_chaos": false, "latency_ms": 700}]'::jsonb,
    'input_tokens', 500, 'output_tokens', 200, 'cost_micro_inr', 9000, 'overhead_ms', 2, 'total_ms', random() * 3000,
    'request_redacted', jsonb_build_object('messages', repeat(md5(random()::text), 96)),
    'response_redacted', jsonb_build_object('content', repeat(md5(random()::text), 32)), 'started_at', now()
  )) FROM generate_series(1, 100) AS number
));
