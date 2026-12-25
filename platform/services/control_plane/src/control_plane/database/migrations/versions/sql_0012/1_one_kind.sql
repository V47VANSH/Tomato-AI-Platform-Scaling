-- What a request is about stands in two places: in its column "kind", which the row rules look at, and in the proposal,
-- which our code carries out. If they could differ, a team could ask for a budget cap and mean an endpoint.
-- "IS NOT DISTINCT FROM": a proposal that says nothing is refused as well.
ALTER TABLE control.change_requests
  ADD CONSTRAINT the_proposal_is_of_this_kind CHECK ((proposal ->> 'kind') IS NOT DISTINCT FROM kind);
