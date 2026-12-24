# 0039. After Redis lost something, the ledger fills the counters and the journal fills the ledger

- **Version:** 1
- **Status:** Accepted

## Context

Redis can lose data in two ways. It can lose **everything**: a new server, or a disk that is gone. Then every budget would begin at zero, and teams that had spent all of it could spend it again. Or it can lose the
**last moment**: records that a gateway had handed in and the ingester had not stored yet. Each gateway has them in its [journal](0022-usage-journal-v1.md), but the journal is on the gateway's disk, and the ledger can only
be reached by the ingester.

## Decision

**Lost counters**

- An entry in Redis, `tomato:limits:ready`, says that the counters are right. If it is missing, Redis is empty.
- Both scripts look for it first. Without it they count nothing, and a gateway goes on as if Redis were [away](0019-redis-outage-v1.md): alone, within small limits, for 15 minutes at most. What it uses waits in its memory.
- The ingester looks every second. When no usage record waits in Redis any more, it fills the counters from the ledger and then writes the entry, in one step. The gateways notice within a second and hand in what waited.

**Lost records**

- When a journal file has rested for five minutes, the gateway sends its records to the ingester over HTTP, up to 500 at a time. The ledger takes the ones it does not know, and ignores the others.
- A request that was reserved and never settled, also not in a later file, belongs to a crash. The ledger gets the estimate.
- The gateway deletes the file when the ingester has answered that the ledger has everything.
- If one of them was new, Redis has lost something, and the gateway says so in its log.
- The address is only reachable for our own services, and asks for a token that only gateways and the ingester have.

## Alternatives considered

- **The ingester reads the gateways' disks.** They would have to share a disk, and so run on the same computer.
- **The gateway sends its files through Redis.** No new address. But Redis is what we do not trust here, and the gateway would never learn when it can delete a file.
- **The gateway writes to the ledger itself.** It would need the password of the main database, which it must not have.
- **The gateway fills the counters.** The same problem. And two gateways would do it at the same moment.
- **Look for missing records first and send only those.** Less traffic, but one more question to the database for each. The ledger refuses doubles by itself.

## Consequences

- The ledger does its work twice: once for the record from Redis, and five minutes later for the one from the journal, which changes nothing.
- A new installation admits requests within small limits until the ingester has run for the first time. That takes a second or two.
- If the ingester or the database is away at the moment when Redis loses everything, gateways refuse after 15 minutes.
- Records of the last moment before a loss reach the ledger, but not the counters. A team can overspend by the usage of that moment, usually a second.
- The shared allowance of all test teams begins at zero again after a loss, because the ledger does not know which teams are for tests.
