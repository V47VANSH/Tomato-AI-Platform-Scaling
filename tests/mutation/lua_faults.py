"""Mistakes that somebody could make in the two Redis scripts that count requests and money.

The tool for Go does not read them, so these are written by hand, like those for SQL. When you add a rule to a script,
add here what it would look like broken.
"""

from sql_faults import Fault

ADMIT = "admit.lua"
SETTLE = "settle.lua"

FAULTS = [
    # A Redis that has lost everything
    Fault("an empty Redis admits everybody", ADMIT, "if redis.call('EXISTS', KEYS[4]) == 0 then", "if false then"),
    Fault(
        "an empty Redis begins to count at zero", SETTLE, "if redis.call('EXISTS', KEYS[5]) == 0 then", "if false then"
    ),
    # Requests per minute
    Fault("one request too many in a minute", ADMIT, "accepted >= per_minute", "accepted > per_minute"),
    Fault(
        "a refused request counts",
        ADMIT,
        "  if accepted >= per_minute then",
        "  redis.call('ZADD', KEYS[1], now, request)\n  if accepted >= per_minute then",
    ),
    Fault(
        "requests never leave the minute",
        ADMIT,
        "  redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - MINUTE)\n",
        "",
    ),
    Fault(
        "Retry-After follows the newest request",
        ADMIT,
        "'ZRANGE', KEYS[1], accepted - per_minute, accepted - per_minute",
        "'ZRANGE', KEYS[1], -1, -1",
    ),
    Fault(
        "Retry-After ignores a lowered limit",
        ADMIT,
        "'ZRANGE', KEYS[1], accepted - per_minute, accepted - per_minute",
        "'ZRANGE', KEYS[1], 0, 0",
    ),
    Fault("places left are counted before this request", ADMIT, "per_minute - accepted - 1", "per_minute - accepted"),
    Fault("the minute stays in Redis for ever", ADMIT, "  redis.call('PEXPIRE', KEYS[1], 61000)\n", ""),
    # Budgets
    Fault(
        "reservations do not count against the budget",
        ADMIT,
        "local together = tonumber(used[number * 2 - 1] or 0) + tonumber(used[number * 2] or 0)",
        "local together = tonumber(used[number * 2 - 1] or 0)",
    ),
    Fault(
        "reserved tokens do not count",
        ADMIT,
        "'reserved_tokens', 'requests', 'reserved_requests')",
        "'none', 'requests', 'reserved_requests')",
    ),
    Fault("spent money does not count", ADMIT, "'HMGET', KEYS[position], 'spent',", "'HMGET', KEYS[position], 'none',"),
    Fault(
        "spent tokens do not count",
        ADMIT,
        "'reserved', 'spent_tokens', 'reserved_tokens', 'requests'",
        "'reserved', 'none', 'reserved_tokens', 'requests'",
    ),
    Fault("one more request after the budget is used up", ADMIT, "together >= limit", "together > limit"),
    Fault(
        "only the first counter is checked",
        ADMIT,
        "for position = FIRST_COUNTER, #KEYS do\n  local first",
        "for position = FIRST_COUNTER, FIRST_COUNTER do\n  local first",
    ),
    Fault(
        "only the first counter reserves",
        ADMIT,
        "for position = FIRST_COUNTER, #KEYS do\n  redis.call",
        "for position = FIRST_COUNTER, FIRST_COUNTER do\n  redis.call",
    ),
    Fault(
        "money is reserved and tokens are not",
        ADMIT,
        "  redis.call('HINCRBY', KEYS[position], 'reserved_tokens', tokens)\n",
        "",
    ),
    # Reservations
    Fault("a crashed gateway blocks the budget for ever", ADMIT, "'-inf', now, 'LIMIT'", "'-inf', 0, 'LIMIT'"),
    Fault(
        "a reservation is given back while the request runs", ADMIT, "'-inf', now, 'LIMIT'", "'-inf', '+inf', 'LIMIT'"
    ),
    Fault(
        "only money is given back after a crash",
        ADMIT,
        "        give_back(counter, 'reserved_tokens', reservation[2])\n",
        "",
    ),
    Fault("a late request gives its reservation back twice", ADMIT, "    redis.call('DEL', old)\n", ""),
    Fault(
        "a repeated question reserves twice",
        ADMIT,
        "if answered then return {'admitted', tonumber(answered)} end\n",
        "",
    ),
    # Settling
    Fault(
        "a repeated message is paid twice",
        SETTLE,
        "if not redis.call('SET', KEYS[3], '1', 'NX', 'EX', ARGV[4]) then return 0 end",
        "redis.call('SET', KEYS[3], '1', 'EX', ARGV[4])",
    ),
    Fault(
        "the reservation stays after the real cost is known",
        SETTLE,
        "    give_back(counter, 'reserved', reservation[1])\n",
        "",
    ),
    Fault(
        "reserved tokens stay",
        SETTLE,
        "    give_back(counter, 'reserved_tokens', reservation[2])\n",
        "",
    ),
    Fault(
        "only the first counter gets the cost",
        SETTLE,
        "for position = FIRST_COUNTER, #KEYS do",
        "for position = FIRST_COUNTER, FIRST_COUNTER do",
    ),
    Fault(
        "a request that reserved nothing is never counted",
        SETTLE,
        "if reserved and tonumber(reserved) > 0",
        "if reserved",
    ),
    Fault(
        "a crashed request that reserved nothing stops all",
        ADMIT,
        "if reserved and tonumber(reserved) > 0",
        "if reserved",
    ),
    Fault("tokens are not counted", SETTLE, "redis.call('HINCRBY', counter, 'spent_tokens', ARGV[2])", "0"),
    Fault("the ledger gets no record", SETTLE, "if ARGV[5] ~= '' then", "if ARGV[5] == nil then"),
    Fault("the ledger gets empty records", SETTLE, "if ARGV[5] ~= '' then", "if ARGV[5] then"),
    Fault("settled reservations stay in Redis", SETTLE, "redis.call('DEL', KEYS[2])\n", ""),
    Fault("the list of open reservations grows for ever", SETTLE, "redis.call('ZREM', KEYS[1], KEYS[2])\n", ""),
    # Limits by requests, and alerts
    Fault(
        "requests are not reserved",
        ADMIT,
        "  redis.call('HINCRBY', KEYS[position], 'reserved_requests', requests)\n",
        "",
    ),
    Fault("requests do not count", SETTLE, "redis.call('HINCRBY', counter, 'requests', ARGV[3])", "0"),
    Fault(
        "reserved requests stay",
        SETTLE,
        "    give_back(counter, 'reserved_requests', reservation[3])\n",
        "",
    ),
    Fault(
        "the counter of a past day stays for ever",
        SETTLE,
        "if forget_after > 0 then redis.call('EXPIRE', counter, forget_after) end",
        "",
    ),
    Fault(
        "an alert comes with each request", SETTLE, "if of == limit and tonumber(told) >= reached then return end", ""
    ),
    Fault("no alert after a new limit", SETTLE, "if of == limit and tonumber(told)", "if told and tonumber(told)"),
    Fault("nobody hears that 100 percent are reached", SETTLE, "{75, 90, 95, 100}", "{75, 90, 95}"),
    Fault(
        "an alert comes one request too late",
        SETTLE,
        "used * 100 >= allowed * percent",
        "used * 100 > allowed * percent",
    ),
    Fault(
        "after a crash, the requests stay reserved",
        ADMIT,
        "        give_back(counter, 'reserved_requests', reservation[3])\n",
        "",
    ),
    Fault(
        "after a crash, the counter of a past day comes back",
        ADMIT,
        "if redis.call('EXISTS', counter) == 1 then",
        "if true then",
    ),
    Fault(
        "nobody hears about tokens",
        SETTLE,
        "tell(counter, 'tokens', redis.call('HINCRBY', counter, 'spent_tokens', ARGV[2]), ARGV[first + 1], about)",
        "redis.call('HINCRBY', counter, 'spent_tokens', ARGV[2])",
    ),
    Fault(
        "nobody hears about requests",
        SETTLE,
        "tell(counter, 'requests', redis.call('HINCRBY', counter, 'requests', ARGV[3]), ARGV[first + 2], about)",
        "redis.call('HINCRBY', counter, 'requests', ARGV[3])",
    ),
]
