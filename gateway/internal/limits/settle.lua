-- Replaces what was reserved by what was really used, and hands the usage record on to the ledger. Both happen in one step,
-- so the budget and the ledger cannot disagree.
--
-- KEYS  1: open reservations of the team   2: this reservation   3: a sign that this request is settled
--       4: the line of usage records   5: the sign that the counters are right   6 and more: the counters
-- ARGV  1: micro-rupees   2: tokens   3: how many seconds the sign lasts   4: the usage record, or "" if nothing was used
--       then for each counter: the seconds until Redis may forget it, or 0
-- Returns 1, or 0 if this request was settled before, or -1 if Redis is empty.

-- Counting begins again when the ingester has filled the counters. Until then the gateway keeps this record.
if redis.call('EXISTS', KEYS[5]) == 0 then return -1 end

-- A gateway that got no answer sends the same again. It must not be paid twice.
if not redis.call('SET', KEYS[3], '1', 'NX', 'EX', ARGV[3]) then return 0 end

local reservation = redis.call('HMGET', KEYS[2], 'micro_rupees', 'tokens')
for position = 6, #KEYS do
  if reservation[1] then -- otherwise it took so long that admit.lua has given it back
    redis.call('HINCRBY', KEYS[position], 'reserved', '-' .. reservation[1])
    redis.call('HINCRBY', KEYS[position], 'reserved_tokens', '-' .. reservation[2])
  end
  redis.call('HINCRBY', KEYS[position], 'spent', ARGV[1])
  redis.call('HINCRBY', KEYS[position], 'spent_tokens', ARGV[2])
  local forget_after = tonumber(ARGV[position - 1])
  if forget_after > 0 then redis.call('EXPIRE', KEYS[position], forget_after) end
end
redis.call('DEL', KEYS[2])
redis.call('ZREM', KEYS[1], KEYS[2])
if ARGV[4] ~= '' then redis.call('XADD', KEYS[4], '*', 'record', ARGV[4]) end
return 1
