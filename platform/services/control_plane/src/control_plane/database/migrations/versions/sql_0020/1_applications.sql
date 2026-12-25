-- The requests of an application are at least so sensitive (docs/decisions/0047-data-levels-v1.md). NULL: nobody has chosen.
ALTER TABLE control.applications
  ADD COLUMN data_level text CHECK (data_level IN ('public', 'internal', 'confidential', 'restricted'));

GRANT UPDATE (data_level) ON control.applications TO control_app;
