-- One full delivery of the ingester: 500 new usage records of up to 400 teams. The time contains inventing them here.
SELECT billing.add_usage((
  SELECT jsonb_agg(jsonb_build_object(
    'request_id', gen_random_uuid(), 'team_id', '00000000-0000-7000-8000-' || lpad((1001 + number % 400)::text, 12, '0'),
    'api_key_id', NULL, 'model_id', '00000000-0000-7000-8000-000000000001', 'price_id', '00000000-0000-7000-8000-000000000002',
    'input_tokens', 500, 'output_tokens', 200, 'cost_micro_inr', 9000, 'is_estimated', false, 'occurred_at', now()
  )) FROM generate_series(1, 500) AS number
));
