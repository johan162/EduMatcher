# EduMatcher ZeroMQ socket-factory workplan (2026-12-16)

Status: planned. Scope: the socket list in
[ZeroMQ Lessons Learned, §25](reviews/EduMatcher-ZeroMQ-Lessons-Learned-2026-12.md).
This is a test-first plan, not a request to change every socket to an engine-bus
factory. Implement one package at a time; keep each new socket closed on normal
exit and on setup failure. Do not alter wire frames, subscription scope,
timeouts, queue bounds, or CLI error behavior without a failing behavior test
and an explicit decision.

## Work package status

Legend: ☐ Not started · ◐ In progress · ☑ Complete

| WP | Scope | Status | Completed on |
|---|---|---|---|
| WP-ZMQ01 | Migrate engine and simulation subscribers | ☐ Not started | — |
| WP-ZMQ02 | Migrate CLI and injectable subscribers | ☐ Not started | — |
| WP-ZMQ03 | Bound simulation command sends and prevent late delivery | ☐ Not started | — |
| WP-ZMQ04 | Verify contracts for sockets that stay raw | ☐ Not started | — |

## What the factories actually guarantee

[`make_subscriber`](../src/edumatcher/messaging/bus.py) sets `SNDHWM=0`
**before connecting**, accepts explicit topic prefixes and an optional
`RCVHWM`; without topics it subscribes to *everything*. It uses the shared
context and returns a raw socket. Eleven listed sockets are SUBs and miss
`SNDHWM=0`; none holds X85's roughly 913 subscriptions today, so this is
consistency and future-restart protection, not an observed loss at these
sites. Retain each site's existing receive HWM and filters.

[`make_pusher`](../src/edumatcher/messaging/bus.py) is not just a socket
constructor: it connects with `IMMEDIATE=1`, `SNDTIMEO=0`, `SNDHWM=1000`
and appends a causal-envelope frame. A first send can now raise `zmq.Again`.
[`make_publisher`](../src/edumatcher/messaging/bus.py) adds per-topic and
socket-wide sequence numbers and an envelope, with a minimum `SNDHWM=20000`.
Neither is a drop-in replacement for a separately specified two-frame or
bounded-queue protocol. [`make_puller`](../src/edumatcher/messaging/bus.py)
binds immediately, so callers cannot apply per-socket options before bind.
There is no REQ factory.

## Site decisions and evidence

| Listed site | Current contract and risk | Decision |
|---|---|---|
| [`ai_trader/worker.py:159`](../src/edumatcher/ai_trader/worker.py) | One SUB on both engine and simulation PUB; `RCVHWM=200000`; fixed and later gateway-specific topics | **WP-ZMQ01**: factory for first endpoint, connect second endpoint on same socket; preserve HWM and subscriptions |
| [`commands/client.py:269/272`](../src/edumatcher/commands/client.py) | Separate engine/index SUBs; only own reply topics at startup, temporary target-keyed subscriptions around `_ask` | **WP-ZMQ01**: factory with exact initial topics; preserve temporary subscribe/unsubscribe and injected-socket path |
| [`market_sim/main.py:610/665/669`](../src/edumatcher/market_sim/main.py) | Runner's engine SUB; status's sim ACK/value and engine book SUBs | **WP-ZMQ01**: factory with existing prefixes; no catch-all |
| [`dc_spy/client.py:99`](../src/edumatcher/dc_spy/client.py) | Live and optional replay filters, receive timeout, injectable context and `DcSpyConnectionError` | **WP-ZMQ02**: factory for default context; injected context keeps raw creation but explicitly sets `SNDHWM=0` before connect; preserve timeout and error translation |
| [`market_sim/news_cli.py:67/163/299`](../src/edumatcher/market_sim/news_cli.py) | Desk ACK, watch news, play session/status SUBs; CLI closes each | **WP-ZMQ02**: factory, keeping exact filters, settle/retry behavior and close paths |
| [`monitor/cli.py:235`](../src/edumatcher/monitor/cli.py) | Live health/event SUB, `LINGER=0` | **WP-ZMQ02**: factory and retain `LINGER=0` |
| [`market_sim/main.py:672`](../src/edumatcher/market_sim/main.py), [`market_sim/news_cli.py:64`](../src/edumatcher/market_sim/news_cli.py) | Raw PUSH to simulation PULL; default `IMMEDIATE=0` may deliver a queued command after the CLI has timed out; `make_pusher` would also append an engine-bus envelope; Desk sets `LINGER=1000` | **WP-ZMQ03**: keep the two-frame simulation contract; set an explicit fail-fast send policy with bounded first-send retry |
| [`monitor/collector.py:243/244`](../src/edumatcher/monitor/collector.py) | Local PULL/PUB bind with `LINGER=0`; PUB emits generated health frames with its own snapshot/event sequencing | **Keep raw**: factory binds before caller options or adds trailer/20k HWM; retain existing bind-failure cleanup |
| [`health/reporter.py:222`](../src/edumatcher/health/reporter.py) | Sampler-thread PUSH; `SNDHWM=10`, nonblocking send, final `LINGER=500` | **Keep raw**: 1000-queue/envelope factory policy contradicts bounded beacon delivery; create and close on the sampler thread |
| [`log_srv/pubsub.py:516/527`](../src/edumatcher/log_srv/pubsub.py) | PUB uses a `max_pending_rows`-derived HWM and per-subscription `msg_no`; PULL has `RCVHWM=1000`, both `LINGER=0` | **Keep raw**: engine PUB would change message shape and defeat the measured queue bound; engine PULL cannot set the receive limit before bind |
| [`engine/drop_copy.py:113`](../src/edumatcher/engine/drop_copy.py) | `BusSocket` optimized send; two-frame gateway-scoped `seq` and replay buffer | **Keep raw**: engine PUB would add another sequence/trailer; do not choose a larger HWM without measuring drop-copy bursts |
| [`healthcheck.py:73`](../src/edumatcher/healthcheck.py) | REQ ping with explicit send/receive timeouts and `LINGER=0` | **Keep raw**: no corresponding factory and no bus message contract |

[`monitor/collector.py:257`](../src/edumatcher/monitor/collector.py) already
uses `make_subscriber` for the engine feed; it is not part of the migration.
The simulation Runner already uses the publisher, puller and engine pusher
factories ([`market_sim/main.py:515`](../src/edumatcher/market_sim/main.py)).

## Work packages

### WP-ZMQ01 — Long-lived engine and simulation subscribers

Files: `ai_trader/worker.py`, `commands/client.py`, `market_sim/main.py`;
extend [`test_ai_trader_worker.py`](../tests/test_ai_trader_worker.py),
[`test_commands_delivery.py`](../tests/test_commands_delivery.py),
[`test_commands_ack_subscriptions.py`](../tests/test_commands_ack_subscriptions.py)
and [`test_market_sim_main.py`](../tests/test_market_sim_main.py).

1. **Red:** prove the actual site sockets have `SNDHWM=0` (they have the
   pyzmq default today) and still receive from their intended endpoints.
   For the worker, assert `RCVHWM=200000`, engine **and** sim topics, and
   gateway-specific topics added after logon. For commands, exercise a real
   own reply and a temporary target-keyed reply on the correct engine/index
   sockets, without subscribing to unrelated market traffic. Exercise the
   market-sim status ACK and book response, not just socket construction.
2. **Green:** replace only these SUB creations with `make_subscriber`, passing
   explicit initial topic prefixes (never the zero-topic catch-all). Keep
   post-connect dynamic subscriptions, the worker's second `connect`, and
   the existing `RCVHWM`; do not modify pusher or publisher policy.
3. **Exit:** all new tests fail against the old sockets and pass after the
   change; the command connect/reply-path and flood/restart tests still pass.
   Close created sockets even if setup fails.

### WP-ZMQ02 — Short-lived and injectable subscribers

Files: `dc_spy/client.py`, `market_sim/news_cli.py`, `monitor/cli.py`;
extend [`test_dc_spy.py`](../tests/test_dc_spy.py),
[`test_market_sim_news_cli.py`](../tests/test_market_sim_news_cli.py),
[`test_monitor_cli.py`](../tests/test_monitor_cli.py).
Depends on WP-ZMQ01 only for the established test pattern, not for code.

1. **Red:** show each created SUB currently retains the default send HWM.
   With real sockets, test dc-spy's live gateway filter and optional replay
   filter, news Desk's addressed ACK, watch/play's respective news/session
   topics, and monitor's snapshot/event topic and close behavior. Keep the
   injected dc-spy context in the test matrix: a default factory context must
   not silently replace it.
2. **Green:** use `make_subscriber(addr, *explicit_topics)` for ordinary
   paths; set dc-spy's timeout and monitor's linger as before. On dc-spy's
   injected-context path, set `SNDHWM=0` before `connect()` without creating
   a new factory API for one caller. Preserve the existing exception type and
   release any socket if setup fails.
3. **Exit:** old-code option tests fail, new tests and existing integration
   tests pass; no catch-all or lost replay/ACK subscriptions.

### WP-ZMQ03 — Simulation command PUSH, without a late side effect

Files: `market_sim/main.py` (`status`) and `market_sim/news_cli.py` (`Desk`);
extend [`test_market_sim_main.py`](../tests/test_market_sim_main.py) and
[`test_market_sim_news_cli.py`](../tests/test_market_sim_news_cli.py).
Independent of WP-ZMQ01/02.

1. **Red:** with a real, initially unbound simulation PULL endpoint, a
   mutating Desk command times out; bind PULL *after* that timeout while Desk
   is still open and prove it receives no stale command. The raw socket's
   default `IMMEDIATE=0` currently queues it for later delivery. Also test a
   late bind **within** the CLI deadline: one command arrives, has exactly
   two frames, and its addressed ACK returns. Cover `status` with a late
   simulation start and the existing no-answer exit path.
2. **Green:** leave both PUSH sockets raw because `make_pusher` appends an
   engine-bus envelope that this separate control protocol does not need.
   Explicitly set `IMMEDIATE=1`, `SNDTIMEO=0` and a bounded send HWM before
   `connect()`; preserve Desk's `LINGER=1000`. Begin the current CLI deadline
   **before** the first send. Retry only `zmq.Again` until that deadline;
   preserve `NewsError` / `status` no-answer behavior and never resend a
   command merely because its ACK is late.
3. **Exit:** no timed-out command executes after a late connection; a
   connection established within the deadline accepts exactly one command;
   absent peers return on time and wire messages remain two frames. Do not
   touch the Runner's already-factory engine PUSH.

### WP-ZMQ04 — Guard distinct protocols; do not force factory parity

No factory migration for monitor's own PUB/PULL, reporter PUSH, log-server
PUB/PULL, drop-copy PUB or healthcheck REQ. Confirm their contracts with the
existing tests in [`test_monitor_main.py`](../tests/test_monitor_main.py),
[`test_health_reporter.py`](../tests/test_health_reporter.py),
[`test_log_srv_pubsub.py`](../tests/test_log_srv_pubsub.py),
[`test_drop_copy.py`](../tests/test_drop_copy.py) and
[`test_healthcheck.py`](../tests/test_healthcheck.py). In particular,
drop-copy must retain two frames and replay order; log-server slow-subscriber
loss stays accounted for by `msg_no`; a missing monitor must not block a
reporter; health pings must time out. Add a focused test *only* for any of
these contracts not already asserted. If a later requirement changes their
wire format or queue policy, make that a separate, test-first migration
with measured backlog and consumer compatibility.

## Verification and release boundary

For each code WP, record the failing old-code test, make it pass, and
run the targeted tests named above plus
[`test_messaging_bus.py`](../tests/test_messaging_bus.py) (the real publisher
restart and factory `SNDHWM=0` tests). Use real sockets for delivery and
restart behavior; use XPUB subscription observation where a handshake matters
rather than lengthening sleeps. Finish each code WP with the repository's
black, flake8, mypy, **then** pyright checks and full pytest suite before
merging. Do not claim X85 is fixed again: its factory regression test already
passes; the new exit criterion is that these callers inherit the same socket
policy without changing their business or wire contracts.
