-- May this request go on? If so, reserve what it will probably use.
--
-- Redis runs a script as one step: nobody else can change anything between its lines. So two requests can never both take
-- the last place.
--
-- KEYS  1: accepted requests of this API key in the last minute   2: open reservations of the team   3: this reservation
--       4: the sign that the counters are right   5 and more: the counters
-- ARGV  1: request   2: requests per minute, or ""   3: micro-rupees to reserve   4: tokens to reserve
--       5: requests to reserve   6: how many milliseconds a reservation lasts   then for each counter: its limit in
--       micro-rupees, in tokens and in requests, each "" if there is none   the seconds until Redis may forget it, or 0
-- Returns  {"admitted", places left}   {"rate", milliseconds until a place is free}
--          {"budget", number of the counter, "money", "tokens" or "requests"}   {"empty", 0}

local request, per_minute, lasts = ARGV[1], tonumber(ARGV[2]), tonumber(ARGV[6])
local micro_rupees, tokens, requests = ARGV[3], ARGV[4], ARGV[5]
local MINUTE = 60 * 1000 * 1000
local FIRST_COUNTER, FIRST_LIMIT, VALUES_PER_COUNTER = 5, 7, 4

-- Takes back what was reserved. Nothing was reserved: there is nothing to do, and Redis does not take "-0" for a number.
local function give_back(counter, field, reserved)
  if reserved and tonumber(reserved) > 0 then redis.call('HINCRBY', counter, field, '-' .. reserved) end
end

-- Redis has lost everything, or is new. Nobody knows what the teams have spent (docs/decisions/0039).
if redis.call('EXISTS', KEYS[4]) == 0 then return {'empty', 0} end

-- After a broken connection the Redis client asks the same again by itself. It gets the same answer, and nothing is
-- reserved a second time.
local answered = redis.call('HGET', KEYS[3], 'places_left')
if answered then return {'admitted', tonumber(answered)} end

-- The time of Redis, in microseconds. The clocks of two gateways are never exactly the same.
local clock = redis.call('TIME')
local now = tonumber(clock[1]) * 1000000 + tonumber(clock[2])

-- A gateway that crashed never settles. What it reserved is given back after a while. A few at a time, so that nobody
-- waits long for it.
for _, old in ipairs(redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', now, 'LIMIT', 0, 100)) do
  local reservation = redis.call('HMGET', old, 'micro_rupees', 'tokens', 'requests', 'counters')
  if reservation[1] then
    for counter in string.gmatch(reservation[4], '%S+') do
      -- Not one whose period is long over: it would come back, and stay for ever.
      if redis.call('EXISTS', counter) == 1 then
        give_back(counter, 'reserved', reservation[1])
        give_back(counter, 'reserved_tokens', reservation[2])
        give_back(counter, 'reserved_requests', reservation[3])
      end
    end
    redis.call('DEL', old)
  end
  redis.call('ZREM', KEYS[2], old)
end

-- The budgets come before the requests per minute. "Come back in three seconds" would be wrong if the budget is empty.
local counters = {}
for position = FIRST_COUNTER, #KEYS do
  local first = FIRST_LIMIT + (position - FIRST_COUNTER) * VALUES_PER_COUNTER
  local used = redis.call('HMGET', KEYS[position], 'spent', 'reserved', 'spent_tokens', 'reserved_tokens', 'requests', 'reserved_requests')
  for number, what in ipairs({'money', 'tokens', 'requests'}) do
    local limit = tonumber(ARGV[first + number - 1])
    local together = tonumber(used[number * 2 - 1] or 0) + tonumber(used[number * 2] or 0)
    -- The request itself is not counted. Otherwise a small budget would refuse its very first request.
    if limit and together >= limit then return {'budget', position - FIRST_COUNTER + 1, what} end
  end
  counters[#counters + 1] = KEYS[position]
end

-- Exactly the last 60 seconds, and not the minute of the clock: there, twice as many could come around its end.
local places_left = -1
if per_minute then
  redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - MINUTE)
  local accepted = redis.call('ZCARD', KEYS[1])
  if accepted >= per_minute then
    -- Usually the oldest one has to leave. More, if the limit was lowered a moment ago.
    local leaves = redis.call('ZRANGE', KEYS[1], accepted - per_minute, accepted - per_minute, 'WITHSCORES')
    return {'rate', math.ceil((tonumber(leaves[2]) + MINUTE - now) / 1000)}
  end
  redis.call('ZADD', KEYS[1], now, request)
  redis.call('PEXPIRE', KEYS[1], 61000)
  places_left = per_minute - accepted - 1
end

for position = FIRST_COUNTER, #KEYS do
  redis.call('HINCRBY', KEYS[position], 'reserved', micro_rupees)
  redis.call('HINCRBY', KEYS[position], 'reserved_tokens', tokens)
  redis.call('HINCRBY', KEYS[position], 'reserved_requests', requests)
  local forget_after = tonumber(ARGV[FIRST_LIMIT + (position - FIRST_COUNTER) * VALUES_PER_COUNTER + 3])
  if forget_after > 0 then redis.call('EXPIRE', KEYS[position], forget_after) end
end
redis.call('HSET', KEYS[3], 'micro_rupees', micro_rupees, 'tokens', tokens, 'requests', requests,
  'counters', table.concat(counters, ' '), 'places_left', places_left)
redis.call('ZADD', KEYS[2], string.format('%.0f', now + lasts * 1000), KEYS[3])
return {'admitted', places_left}
