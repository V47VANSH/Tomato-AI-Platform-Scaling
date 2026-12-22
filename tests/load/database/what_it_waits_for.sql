-- What are the busy connections waiting for at this moment? "working" means for nothing.
SELECT coalesce(wait_event_type || ' ' || wait_event, 'working')
FROM pg_stat_activity
WHERE state <> 'idle' AND backend_type = 'client backend' AND pid <> pg_backend_pid() AND application_name = 'pgbench'
  AND wait_event IS DISTINCT FROM 'ClientRead';
