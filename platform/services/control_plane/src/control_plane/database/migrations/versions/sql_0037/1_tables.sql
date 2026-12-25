-- Refunds for Tomato's customers, asked for in the support chat (docs/decisions/0067).
-- The schema demo stands for what Tomato's own app would have: customers and orders. All of them are invented.

-- Whoever signs in to the chat gets a customer of their own, with fresh orders. So two visitors never meet in one conversation.
CREATE TABLE demo.customers (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  name text NOT NULL CHECK (name <> ''),
  visitor text NOT NULL, -- from where the visitor came, as a fingerprint. Only to count
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX customers_by_visitor ON demo.customers (visitor, created_at);

CREATE TABLE demo.orders (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  customer_id uuid NOT NULL REFERENCES demo.customers (id) ON DELETE CASCADE,
  number text NOT NULL UNIQUE, -- "TOM-48213", as the customer sees it
  restaurant text NOT NULL,
  status text NOT NULL CHECK (status IN ('on_the_way', 'delivered', 'cancelled')),
  ordered_at timestamptz NOT NULL,
  delivered_at timestamptz,
  CONSTRAINT delivered_at_some_time CHECK ((status = 'delivered') = (delivered_at IS NOT NULL))
);
CREATE INDEX orders_by_customer ON demo.orders (customer_id, ordered_at DESC);

-- What a team's agents may refund. Only the Platform team writes it: with a row here, a team can give away the company's money.
CREATE TABLE control.refund_rules (
  team_id uuid PRIMARY KEY REFERENCES control.teams (id),
  -- Up to these sums the rules decide alone. Above any of them, a person of the team decides.
  most_for_an_order_micro_inr bigint NOT NULL CHECK (most_for_an_order_micro_inr >= 0),
  most_for_a_customer_micro_inr bigint NOT NULL CHECK (most_for_a_customer_micro_inr >= 0), -- in 24 hours
  most_for_an_agent_micro_inr bigint NOT NULL CHECK (most_for_an_agent_micro_inr >= 0), -- in 24 hours
  ceiling_micro_inr bigint NOT NULL, -- for one order. Nobody can approve more
  days integer NOT NULL CHECK (days BETWEEN 1 AND 60), -- after the delivery
  changed_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ceiling_is_higher CHECK (ceiling_micro_inr >= most_for_an_order_micro_inr)
);

CREATE TABLE demo.refunds (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- whose agent it was, and who decides
  agent_id uuid NOT NULL REFERENCES control.agents (id) ON DELETE CASCADE,
  session_id uuid REFERENCES agents.sessions (id) ON DELETE SET NULL, -- the conversation in which it was asked for
  customer_id uuid NOT NULL REFERENCES demo.customers (id) ON DELETE CASCADE,
  order_id uuid NOT NULL REFERENCES demo.orders (id) ON DELETE CASCADE,
  amount_micro_inr bigint NOT NULL CHECK (amount_micro_inr > 0),
  problem text NOT NULL CHECK (problem IN ('missing', 'wrong', 'cold', 'damaged')),
  words text NOT NULL, -- what the customer said, without personal data
  status text NOT NULL CHECK (status IN ('paid', 'waiting', 'refused')),
  why text NOT NULL, -- the rule that has decided, or why a person has to
  decided_by uuid REFERENCES control.users (id), -- NULL: the rules
  decided_at timestamptz,
  note text NOT NULL DEFAULT '', -- of whoever decided. The customer reads it
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT decided_or_waiting CHECK ((status = 'waiting') = (decided_at IS NULL)),
  CONSTRAINT rules_never_refuse CHECK (status <> 'refused' OR decided_by IS NOT NULL)
);
CREATE INDEX refunds_by_team ON demo.refunds (team_id, created_at DESC);
CREATE INDEX refunds_by_order ON demo.refunds (order_id);
CREATE INDEX refunds_by_customer ON demo.refunds (customer_id, created_at);
CREATE INDEX refunds_by_agent ON demo.refunds (agent_id, created_at);

-- An item has one refund in its life. So an agent that repeats itself cannot pay twice, however it asks.
CREATE TABLE demo.order_items (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  order_id uuid NOT NULL REFERENCES demo.orders (id) ON DELETE CASCADE,
  name text NOT NULL,
  quantity integer NOT NULL DEFAULT 1 CHECK (quantity > 0),
  price_micro_inr bigint NOT NULL CHECK (price_micro_inr > 0), -- for all of them together
  refund_id uuid REFERENCES demo.refunds (id) ON DELETE SET NULL,
  UNIQUE (order_id, name)
);

-- The second lock, for a mistake in our own code: without a person, no refund above the limit is ever paid.
CREATE FUNCTION demo.check_refund() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  rules control.refund_rules;
BEGIN
  SELECT * INTO rules FROM control.refund_rules WHERE team_id = NEW.team_id;
  IF rules.team_id IS NULL OR NEW.amount_micro_inr > rules.ceiling_micro_inr THEN
    RAISE EXCEPTION 'this team may not refund so much' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.status = 'paid' AND NEW.decided_by IS NULL AND NEW.amount_micro_inr > rules.most_for_an_order_micro_inr THEN
    RAISE EXCEPTION 'a person has to decide about this refund' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER check_refund BEFORE INSERT OR UPDATE OF status, amount_micro_inr ON demo.refunds
  FOR EACH ROW EXECUTE FUNCTION demo.check_refund();

-- An agent serves customers only if somebody has ticked it for this version.
ALTER TABLE control.agent_versions ADD COLUMN serves_customers boolean NOT NULL DEFAULT false;

-- For whom the agent works, if it is a customer. The id is the app's, so nothing here refers to it.
ALTER TABLE agents.sessions
  ADD COLUMN customer_id uuid,
  ADD CONSTRAINT person_or_customer CHECK (person_id IS NULL OR customer_id IS NULL);
CREATE INDEX sessions_by_customer ON agents.sessions (customer_id, last_at DESC) WHERE customer_id IS NOT NULL;
ALTER TABLE agents.runs
  DROP CONSTRAINT runs_began_check,
  ADD CONSTRAINT runs_began_check CHECK (began IN ('chat', 'trial', 'api', 'timetable', 'helper', 'customer'));
