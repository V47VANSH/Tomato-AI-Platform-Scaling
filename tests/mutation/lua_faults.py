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
    Fault("reservations do not count against the budget", ADMIT, "used[1] + used[2] >= limit", "used[1] >= limit"),
    Fault("reserved tokens do not count", ADMIT, "used[3] + used[4] >= token_limit", "used[3] >= token_limit"),
    Fault("spent money does not count", ADMIT, "used[1] + used[2] >= limit", "used[2] >= limit"),
    Fault("spent tokens do not count", ADMIT, "used[3] + used[4] >= token_limit", "used[4] >= token_limit"),
    Fault(
        "one more request after the budget is used up", ADMIT, "used[1] + used[2] >= limit", "used[1] + used[2] > limit"
    ),
    Fault(
        "one more after the tokens are used up",
        ADMIT,
        "used[3] + used[4] >= token_limit",
        "used[3] + used[4] > token_limit",
    ),
    Fault(
        "only the first counter is checked",
        ADMIT,
        "for position = 5, #KEYS do\n  local settings",
        "for position = 5, 5 do\n  local settings",
    ),
    Fault(
        "only the first counter reserves",
        ADMIT,
        "for position = 5, #KEYS do\n  redis.call('HINCRBY', KEYS[position], 'reserved', micro",
        "for position = 5, 5 do\n  redis.call('HINCRBY', KEYS[position], 'reserved', micro",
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
        "      redis.call('HINCRBY', counter, 'reserved_tokens', '-' .. reservation[2])\n",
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
        "if not redis.call('SET', KEYS[3], '1', 'NX', 'EX', ARGV[3]) then return 0 end",
        "redis.call('SET', KEYS[3], '1', 'EX', ARGV[3])",
    ),
    Fault(
        "the reservation stays after the real cost is known",
        SETTLE,
        "    redis.call('HINCRBY', KEYS[position], 'reserved', '-' .. reservation[1])\n",
        "",
    ),
    Fault(
        "reserved tokens stay",
        SETTLE,
        "    redis.call('HINCRBY', KEYS[position], 'reserved_tokens', '-' .. reservation[2])\n",
        "",
    ),
    Fault("only the first counter gets the cost", SETTLE, "for position = 6, #KEYS do", "for position = 6, 6 do"),
    Fault("tokens are not counted", SETTLE, "  redis.call('HINCRBY', KEYS[position], 'spent_tokens', ARGV[2])\n", ""),
    Fault("the ledger gets no record", SETTLE, "if ARGV[4] ~= '' then", "if ARGV[4] == nil then"),
    Fault("the ledger gets empty records", SETTLE, "if ARGV[4] ~= '' then", "if ARGV[4] then"),
    Fault("settled reservations stay in Redis", SETTLE, "redis.call('DEL', KEYS[2])\n", ""),
    Fault("the list of open reservations grows for ever", SETTLE, "redis.call('ZREM', KEYS[1], KEYS[2])\n", ""),
]
