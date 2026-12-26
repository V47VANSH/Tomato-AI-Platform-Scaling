-- Replaces what was reserved by what was really used, and hands the usage record on to the ledger. Both happen in one step,
-- so the budget and the ledger cannot disagree. It also notices when somebody comes near a limit.
--
-- KEYS  1: open reservations of the team   2: this reservation   3: a sign that this request is settled
--       4: the line of usage records   5: the sign that the counters are right   6: the line of alerts
--       7 and more: the counters
-- ARGV  1: micro-rupees   2: tokens   3: requests   4: how many seconds the sign lasts
--       5: the usage record, or "" if nothing was used   then for each counter: its limit in micro-rupees, in tokens and in
--       requests, each "" if there is none   the seconds until Redis may forget it, or 0   whose it is, for an alert, or ""
-- Returns 1, or 0 if this request was settled before, or -1 if Redis is empty.

local FIRST_COUNTER, FIRST_LIMIT, VALUES_PER_COUNTER = 7, 6, 5
local ALERTS_KEPT = 10000 -- if nobody takes them out, the oldest ones go

-- Tells about 75, 90, 95 and 100 percent, about each once. After a change of the limit it begins again.
local function tell(counter, what, used, limit, about)
  local allowed = tonumber(limit)
  if about == '' or not allowed or allowed == 0 then return end -- nobody needs an alert about a limit of nothing
  local reached = 0
  for _, percent in ipairs({75, 90, 95, 100}) do
    if used * 100 >= allowed * percent then reached = percent end
  end
  if reached == 0 then return end
  local field = 'told_' .. what
  local told, of = string.match(redis.call('HGET', counter, field) or '', '^(%d+) of (%d+)$')
  if of == limit and tonumber(told) >= reached then return end
  redis.call('HSET', counter, field, reached .. ' of ' .. limit)
  redis.call('XADD', KEYS[6], 'MAXLEN', '~', ALERTS_KEPT, '*',
    'about', about, 'what', what, 'percent', reached, 'used', string.format('%.0f', used), 'limit', limit)
end

-- Takes back what was reserved. Nothing was reserved: there is nothing to do, and Redis does not take "-0" for a number.
local function give_back(counter, field, reserved)
  if reserved and tonumber(reserved) > 0 then redis.call('HINCRBY', counter, field, '-' .. reserved) end
end

-- Counting begins again when the ingester has filled the counters. Until then the gateway keeps this record.
if redis.call('EXISTS', KEYS[5]) == 0 then return -1 end

-- A gateway that got no answer sends the same again. It must not be paid twice.
if not redis.call('SET', KEYS[3], '1', 'NX', 'EX', ARGV[4]) then return 0 end

local reservation = redis.call('HMGET', KEYS[2], 'micro_rupees', 'tokens', 'requests')
for position = FIRST_COUNTER, #KEYS do
  local counter, first = KEYS[position], FIRST_LIMIT + (position - FIRST_COUNTER) * VALUES_PER_COUNTER
  if reservation[1] then -- otherwise it took so long that admit.lua has given it back
    give_back(counter, 'reserved', reservation[1])
    give_back(counter, 'reserved_tokens', reservation[2])
    give_back(counter, 'reserved_requests', reservation[3])
  end
  local about = ARGV[first + 4]
  tell(counter, 'money', redis.call('HINCRBY', counter, 'spent', ARGV[1]), ARGV[first], about)
  tell(counter, 'tokens', redis.call('HINCRBY', counter, 'spent_tokens', ARGV[2]), ARGV[first + 1], about)
  tell(counter, 'requests', redis.call('HINCRBY', counter, 'requests', ARGV[3]), ARGV[first + 2], about)
  local forget_after = tonumber(ARGV[first + 3])
  if forget_after > 0 then redis.call('EXPIRE', counter, forget_after) end
end
redis.call('DEL', KEYS[2])
redis.call('ZREM', KEYS[1], KEYS[2])
if ARGV[5] ~= '' then redis.call('XADD', KEYS[4], '*', 'record', ARGV[5]) end
return 1
