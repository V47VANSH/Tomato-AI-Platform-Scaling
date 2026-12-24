-- A team can take its own budget away again. One with a cap from the Platform team stays: without its row, there would be
-- no cap either. RESTRICTIVE: must be true in addition to the other rules.
GRANT DELETE ON control.budgets TO control_app;
CREATE POLICY a_cap_stays ON control.budgets AS RESTRICTIVE FOR DELETE TO control_app USING (ceiling_micro_inr IS NULL);
