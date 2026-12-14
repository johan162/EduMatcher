# AI simulation (pm-ai-swarm, pm-ai-trader, pm-market-sim, pm-news) Review — 2026-12 (pre-1.0.0)

**Scope:** the processes the `ai-sim` profile adds to an exchange, at
`bc95687f4` (v0.90.2):

- `src/edumatcher/ai_trader/` (5 041 lines): `agent.py` (746, one agent:
  decisions, housekeeping, protection, events), `worker.py` (633, the event
  loop hosting many agents, the rate budget, the day summaries), `swarm.py`
  (623, the `pm-ai-swarm` supervisor), `market_state.py` (463, what a worker
  knows about the market), `transport.py` (442, one ALF session per agent),
  `execution.py` (389), `strategies.py` (369), `orders.py` (337, the order
  lifecycle manager), `preset.py` (280), `swarm_config.py` (253), `main.py`
  (224, `pm-ai-trader`), `actions.py`, `risk.py`, `session_policy.py`,
  `clock.py`, and the 13 built-in presets.
- `src/edumatcher/market_sim/` (2 813 lines): `main.py` (845,
  `pm-market-sim`), `news.py` (675, the news desk), `news_cli.py` (464,
  `pm-news`), `news_history.py` (330, `market_sim_news.db`), `config.py`
  (251, `market_sim.yaml`), `model.py` (141, the value model), `sectors.py`
  (106).
- The `ai-sim` profile (`emo/cli.py` `AI_SIM_PROCESSES`) and the
  `s300-sim` example files (`swarm*.yaml`, `market_sim.yaml`).

The ALF client (`alf_client/`), the ALF gateway's refusal path
(`alf_gwy/gateway.py` `_error_tag_for`) and the engine's collar and amend
code were read where they decide this component's behaviour. pm-mm-bot had
its own review (2026-11) and is out of scope, as are pm-sim-forensics and
pm-sim-scenarios.

**Focus:** correctness, edge-case handling, performance, and whether the
comments, help texts (`pm-help` registry), the AI Traders book, the
participant guide's automated-trading part and the operator guide's market
model chapter say what the code does.

**Previous work:** `EduMatcher-AI-Traders-v3-Plan.md` (the agent
architecture, phases A–D), `EduMatcher-AI-Sim-Book-Plan.md` and its
acceptance notes in `reviews/ai-sim/` (B1, B7, C2, C4),
`EduMatcher-AI-Halt-Participation-Workplan.md` (WP-HP01–03: a breaker halt
is a call phase), `EduMatcher-Sim-Time-Scale-Workplan.md` (WP-TS04: the
halt clock), the book-depth work (`offset_max`, `patient-liquidity`,
preset-by-preset symbol dealing), the news catalogue and the news retention
plan (WP-NR01–03), and `EduMatcher-Midnight-Workplan.md` WP-MN03 (summary
files by session date). Their fixes are in place and are not repeated here.
One open item from the soak campaign is closed: a plain cancel the gateway
refuses with a code other than `ORDER_NOT_FOUND` now returns the order to
LIVE (`orders.py:132-149`). The same refusal of an *OCO* cancel is not
handled (C1).

**Method:** every line of the files above was read. Findings marked
*(repro)* were reproduced with a scratch script against the tree at
`bc95687f4`, driving the real `Agent`, `AlfTransport._to_event` (fed the
gateway's real `ERR` lines), `MarketSim` and the CLIs. *(measured)* means
taken from the wp19 soak (2026-12-12/13, 300 traders, `EM_SPEED=24`, 7
simulated days, 2.36 M agent orders): its audit trail, `log.db`,
`ai_swarm/*.jsonl` and `market_sim_news.db`, or timed on this host by
replaying that soak's messages. The other findings are by inspection, with
line numbers given.

Status: **Done, uncommitted** (WP-AIS08; WP-AIS01–AIS07 committed).
Decisions Q1–Q4 taken as recommended (Johan, 2026-12-13). Last full suite
17 596 passed, 2 skipped. Beyond the plan: D6 (the AI Traders book's P&L
script double-counted realized P&L), found while re-walking chapter 130; a
troubleshooting row for the WP-AIS06 warning; the wp19 P&L observation in §9.

---

## Delivery rule: test first

Every WP follows true TDD:

1. Add one or more tests that express the externally observable behaviour
   the WP must deliver (the actions an agent sends, its tracked orders and
   counters, the values pm-market-sim publishes, files a CLI creates, exit
   codes).
2. Run the focused test command and record the expected failure. The test
   must fail because the behaviour is absent, not because of an import,
   fixture or assertion mistake.
3. Implement the smallest production change that makes those tests pass.
4. Add the boundary and regression cases discovered on the way.
5. Run the WP's focused tests, then `tests/test_ai_trader_*.py`,
   `tests/test_market_sim*.py` and
   `tests/test_sim_forensics*.py` with `-n logical`, then
   black/flake8/mypy/pyright. Do not start the next WP with a known failing
   test.

Tests are not backfilled after an implementation. A defect found while
working a WP becomes a failing regression test before its fix is written.
One WP at a time; stop after each for review and commit.

Agent tests drive `Agent` with a hand-built `MarketState` and a
`ManualClock`, and feed gateway refusals through
`AlfTransport._to_event(..., alf.parse_response(line))` so the real wire
mapping is under test (`tests/test_ai_trader_*.py` already do both).
pm-market-sim tests drive `MarketSim` without sockets.

## Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit) · ⚠ blocked

| # | WP | Content | Findings | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|---|
| 1 | WP-AIS01 | Every gateway refusal reaches the order it refused | C1, C2 | — | 0.5 d | ☑ | 2026-12-13 |
| 2 | WP-AIS05 | pm-market-sim keeps the day's pace after a restart | C7, D4 | — | 0.5 d | ☑ | 2026-12-13 |
| 3 | WP-AIS02 | Agents price inside the engine's collar | C3, C5 | Q1 | 1 d | ☑ | 2026-12-13 |
| 4 | WP-AIS03 | Protection waits for the day's first trade | C4 | Q2 | 0.5 d | ☑ | 2026-12-13 |
| 5 | WP-AIS04 | The reject breaker counts only the agent's own faults | C6 | Q4 | 0.5 d | ☑ | 2026-12-13 |
| 6 | WP-AIS06 | Every participant keeps trying to log on; untracked live orders are warned about | C10, C11 | Q3 | 0.5 d | ☑ | 2026-12-13 |
| 7 | WP-AIS07 | Bad input is refused with a message; read commands create nothing | C8, C9 | — | 0.5 d | ☑ | 2026-12-13 |
| 8 | WP-AIS08 | Texts say what the code does | D1–D6 | all | 0.5 d | ☑ | 2026-12-13 |

Suggested order: **WP-AIS01 → AIS05 → AIS02 → AIS03 → AIS04 → AIS06 →
AIS07 → AIS08.** AIS01 first: it is the one that leaves a position
unprotected or doubly protected, and needs no decision. AIS05 needs none
either and is the one that changes the market's behaviour after any
restart. AIS02–AIS04 wait for their decisions; AIS04 last of the three
because the rejects it reclassifies shrink once AIS02 and AIS03 stop
causing them. The text-only WP comes last so the texts describe the final
code.

Estimated sequential effort: about 4.5 days, excluding review time and
findings discovered on the way.

---

## 1. Overall assessment

The design holds up well under the 300-trader soaks. Agents are pure
(events in, actions out) and seeded; the order lifecycle manager moves
positions only on fills, so a cancel/fill race cannot double count; the
worker's selector loop, token-bucket pacing and damped rate budget keep the
swarm at its budget without flooding the ALF gateway (no `RATE_LIMITED` in
wp19). pm-market-sim's model is correct and cheap, its news desk is
deterministic per seed and epoch, and the news history is small (187
headlines in the 7-day soak). Market-data handling costs about 10 µs a
message (§4), far below any load the exchange produces.

The defects are in five places:

- **Gateway refusals of composite commands (C1, C2).** A refused NEW OCO
  leaves two phantom legs that block protection for the rest of the day; a
  refused CANCEL OCO is dropped, the agent forgets the live legs after
  15 s and places a second bracket (250 shares of protection against a
  150-share position). A refused amend counts as an order reject.
- **The collar the agents think they price in (C3, C4, C5).** 2 506 of the
  agents' 3 562 refusals in wp19 were `COLLAR_BREACH`. Three causes: the
  agents' static reference never follows the engine's daily re-centring
  (595 refusals on one symbol in one session); protective stops placed in
  the first second of continuous trading are priced off the previous
  session's last trade (1 017 refusals in the first minute of the sessions);
  amends to the touch are not clamped at all.
- **Reject accounting (C6).** Phase-boundary races and benign OCO answers
  count toward the reject breaker and the daily `rejected` figure.
- **pm-market-sim after a restart (C7).** A restart of pm-market-sim or of
  the engine during continuous trading drops the day length to the 6.5-hour
  default: at `EM_SPEED=24` the values then move with 1/24 of their
  variance, and news and rumours run 24 times slower, until the next phase.
- **Sessions and input (C8–C11).** A participant refused at logon never
  trades until its worker restarts; GTC orders are forgotten on reconnect
  when the participant does not cancel on disconnect; `pm-news past`
  creates the news database; a few loaders let a decode error or a NaN
  escape as a traceback.

Severity key: **High**: money or data lost or misattributed without a
warning. **Med**: a wrong, lost or misleading figure; an agent whose risk
controls or pricing do not do what its preset says; a simulated market that
stops behaving as documented. **Low**: hardening, clarity, hygiene.

---

## 2. Summary of findings

| ID | Sev | Area | Finding | WP |
|----|-----|------|---------|----|
| C1 | Med | Transport | A gateway refusal of NEW OCO matches no tracked order (phantom PENDING legs, no protection for the day); a refusal of CANCEL OCO carries no tag and is dropped (legs forgotten while live, a second bracket follows) *(repro)* | AIS01 |
| C2 | Low | Transport | A gateway refusal of an amend is counted as an order reject (and in the breaker) and leaves the order AMEND_PENDING for 15 s *(repro)* | AIS01 |
| C3 | Med | Pricing | The agents' static collar reference is the startup `prev_close` for ever; the engine re-centres at every close: 595 refusals on MU in one session *(measured)* | AIS02 |
| C4 | Med | Protection | Protective stops are placed in the first second of continuous trading, priced off the previous session's last trade: 1 017 of 1 429 STOP_LIMIT refusals in the first minute *(measured)* | AIS03 |
| C5 | Low | Pricing | Amends to the touch and `combo_fraction` pair legs skip the collar clamp (and the pair's second leg the position limit) *(measured)* | AIS02 |
| C6 | Low | Rejects | Phase-boundary refusals (302 `SESSION_NOT_PERMITTED`) and `OCO not found` answers (70) count as the agent's rejects *(measured)* | AIS04 |
| C7 | Med | Market model | After a restart in continuous trading, pm-market-sim assumes a 6.5-hour day: one session's move sd 0.0029 instead of 0.0164 at `EM_SPEED=24` *(repro)* | AIS05 |
| C8 | Low | pm-news | `pm-news past` creates `market_sim_news.db` (schema, legacy import) in the data dir *(repro)* | AIS07 |
| C9 | Low | Input | Non-UTF-8 preset/swarm/sim/scenario files escape as `UnicodeDecodeError`; `--presets a:nan` crashes; a malformed `NEWS_INJECT` kills pm-market-sim *(repro)* | AIS07 |
| C10 | Low | Sessions | On reconnect the agent forgets its GTC orders; with a disconnect behaviour other than `CANCEL_ALL` they stay live, untracked and outside the position limit | AIS06 |
| C11 | Low | Sessions | A participant refused at the worker's first logon is dropped until the worker restarts; the worker runs on without it | AIS06 |
| D1–D5 | — | Texts | See §5 | AIS08, AIS05 |

---

## 3. Correctness findings

### C1. A refused OCO command is lost, and the agent's protection with it *(repro)* — Med

`transport.py:411-425` (`_to_event`, `ERR`), `alf_client/protocol.py:103-131`
(`new_oco`, `TAG=oco_id`) and `183-184` (`cancel_oco`, no tag),
`agent.py:491-519` (bracket legs tracked as `<tag>-1`, `<tag>-2`),
`agent.py:592-610` (`on_ack`), `agent.py:366-372` (unanswered cancels).

The gateway answers a command it refuses itself (`RATE_LIMITED`,
`INVALID_VALUE`, `AUTH_REQUIRED`, …) with `ERR`, carrying the command's
`TAG`, or its `RTAG` for AMEND and CANCEL (`alf_gwy/gateway.py`
`_error_tag_for`). The transport turns a tagged `ERR` into an `AckEvent`
for an order with that tag. Two composite commands do not fit:

- **NEW OCO** sends `TAG=<oco id>`. The agent tracks the legs as
  `<oco id>-1` and `<oco id>-2`, so the refusal resolves to nothing: the
  legs stay `PENDING` for good (only LIVE orders are swept, only
  CANCEL/AMEND_PENDING ones time out). `_protect` sees protection in place
  and never sends another for that symbol until the day's summary drops the
  DAY legs.
- **CANCEL OCO** sends only `OCO_ID`. The refusal has no tag; the transport
  logs `ALF error: …` and returns nothing. The legs stay `CANCEL_PENDING`,
  are forgotten after `CANCEL_TIMEOUT` (15 s) while still live at the
  engine, and `_protect` places a fresh bracket.

Repro (real `Agent`, `contrarian` preset with `bracket` protection, real
`AlfTransport._to_event` on the gateway's `ERR` lines):

```text
A: bracket sent: NewOco AI001-MXLQJUQQ-1
A: transport event: AckEvent(order_id=None, tag='AI001-MXLQJUQQ-1', accepted=False, code='RATE_LIMITED', …)
A: tracked legs after the refusal: [('AI001-MXLQJUQQ-1-1', 'PENDING'), ('AI001-MXLQJUQQ-1-2', 'PENDING')] | breaker count: 1
A: protective orders sent in the next hour: 0 | position: 100
B: on a position change the agent sends: ['CancelOco']
B: transport event for the refused CANCEL OCO: None
B: new brackets while the first one is still live at the engine: [(150, 'SELL')]
B: engine would hold SELL protection for 250 shares against a position of 150
```

Consequence: a long position with no stop for the rest of the day, or two
live brackets whose sells add up to more than the position, so a stop-out
flips the agent short. The refused NEW OCO also counts once toward the
reject breaker.

How often: no gateway refusal in wp19, because the worker paces each agent
at 50 actions/s. The gateway refused 513 commands at a day-2 open in wp13,
before that pacing; `INVALID_VALUE` or `AUTH_REQUIRED` refusals reach the
same path.

**Fix.** Make every refusal name what it refused: on a tagged `ERR`
whose tag is an OCO the agent sent, refuse both legs (`on_oco_ack(tag,
False, …)`); send `CANCEL OCO` with an `RTAG` (`CXL-<oco id>`; the gateway
already echoes `RTAG` on CANCEL) and, on its refusal, return the legs to
LIVE as for a plain cancel.

### C2. A refused amend counts as an order reject *(repro)* — Low

`transport.py:417-425`, `agent.py:592-617`.

An `ERR` for an AMEND carries `TAG=AMD-<tag>` (the `RTAG`). The transport
treats only `CXL-` tags as request tags, so the amend's refusal arrives as a
refused *order* with tag `AMD-…`: `on_reject` finds nothing,
`stats.rejected["RATE_LIMITED"]` goes up, the breaker counts it, and the
order stays `AMEND_PENDING` until the 15 s timeout returns it to LIVE.

```text
C: transport event: AckEvent(order_id=None, tag='AMD-AI003-T-1', accepted=False, code='RATE_LIMITED', …)
C: order state: AMEND_PENDING | counted as order rejects: {'RATE_LIMITED': 1} | breaker count: 1
```

**Fix.** Treat `AMD-` like `CXL-` in `_to_event` (a request tag), so
`on_ack` takes its amend branch.

### C3. The agents' static collar reference never moves *(measured)* — Med

`market_state.py:72-74`, `200-201`, `301-304`, `130-149`; engine
`_centre_collars_on_close` (X58).

`SymbolState.static_ref` is set from the `prev_close` of the symbols reply
(at startup and after an engine restart) or the first price seen. Since X58
(2026-12-08) the engine moves every static band's reference to the day's
last trade at each close and publishes it on `risk.band.<SYM>`. The swarm
does not subscribe to that topic, so after a few closes its estimate of the
band is wherever the market stood when the worker started.

wp19: 600 `STATIC_COLLAR_BREACH` refusals of AI orders, all in one session
(00 UTC on 12-13); 595 of them on MU against the engine's reference 220.94
(band 176.75–265.12), with sells at 266.6 that the agents' own band, shrunk
by 10 % (`collar_band(margin=0.9)`), let through only if their reference was
at least about 226. MU had run to the top of the engine's band; the agents
kept offering above it.

Consequence: a symbol pinned at its band keeps attracting refused orders
(each counted toward the agents' reject breaker), and the agents' liquidity
at the band edge is missing exactly when it matters.

**Fix.** Take the static band from `risk.band.<SYM>` (reference and
low/high, exact) and fall back to `prev_close` until the first one arrives;
see Q1.

### C4. Protection at the open is priced off yesterday's last trade *(measured)* — Med

`agent.py:423-459` (`_protect`), `461-574` (`_place_protection`).

Protection runs only in continuous trading, so every DAY stop expired at the
close is placed again in the first housekeeping second after the open, for
every agent with protection and every symbol it holds. Its prices come from
`st.last_trade`, which until the symbol's first print of the day is the
previous session's: a STOP_LIMIT's limit is clamped into the agent's dynamic
band around that price, while the engine checks it against its own last
trade, the auction print or the first continuous print.

wp19, the AI agents' 2 787 `DYNAMIC_COLLAR_BREACH` refusals by order type and
by time from the start of continuous trading:

| Order type | Refusals | Refused on entry | First minute of continuous |
|---|---|---|---|
| STOP_LIMIT | 1 429 | all (median 0 ms after `order.new`) | 1 017 |
| LIMIT / ICEBERG | 1 309 | none: median 1.1 s later (amends, C5) | — |
| IOC | 49 | all | — |

Example, 00:51:39.825Z, 0.29 s after CONTINUOUS: TSM BUY STOP_LIMIT limit
107.08, refused against the first continuous print 103.68 (band
100.56–106.79). The median refusal lies 0.84 % outside the band, the worst
13 %: these are not latency races. Each burst counts toward the agents'
reject breaker (11 trips in wp19).

**Fix.** Place protection for a symbol only once it has traded in the
current continuous phase (or after a short delay); see Q2.

### C5. Amends and pair legs skip the collar clamp *(measured)* — Low

`agent.py:375-404` (`_amend`), `256-283` (`_combo`).

`_amend` re-prices a stale order to its own side's touch without
`collar_band()`; the touch of a thin book can lie outside the dynamic band
around the last trade. In wp19 the agents' amends drew about 1 300
`DYNAMIC_COLLAR_BREACH` refusals (the LIMIT/ICEBERG rows of C4's table:
refused a median 1.1 s after the order was placed). An amend refusal does not
trip the breaker (C2's branch aside), but the order stays where it was.

`_combo` builds its pair at the two touches with neither the collar clamp
nor `clamp_qty`, and the second leg, on another symbol, skips `_risk_qty`:
the pair can take that symbol's position past `max_position`. `combo_for`
(the basket path) does clamp price and quantity.

**Fix.** Clamp amend prices like new orders; build `_combo`'s legs through
the same clamp and risk check as `combo_for`.

### C6. Benign refusals count as the agent's rejects *(measured)* — Low

`risk.py:69` (`BENIGN_REJECT_CODES`), `agent.py:610-624`, `661-666`.

wp19, the agents' 3 562 rejects by code (from the workers' stop summaries):
`COLLAR_BREACH` 2 506 (C3–C5), `SESSION_NOT_PERMITTED` 302, `MARKET_CLOSED`
104, `OCO: OCO not found` 70, `CIRCUIT_BREAKER_ACTIVE` 29. The
`SESSION_NOT_PERMITTED` ones are phase-boundary races: 281 "ATO orders only
accepted during opening auction" (in flight when a 12.5 s auction ended),
21 IOC, 5 MARKET and 1 FOK sent in continuous trading that arrived in the
closing auction. `OCO not found` is the answer to a cancel of an OCO that
had already ended, the OCO analogue of `ORDER_NOT_FOUND`. Only
`ORDER_NOT_FOUND` and `MARKET_CLOSED` are benign; the others count toward the
reject breaker and the daily `rejected` figure the book's tuning chapter
uses.

**Fix.** Treat a refusal that crossed a phase change (sent before the
agent saw the change) as benign, and an `OCO not found` answer to a
`CancelOco` as the end of the OCO; see Q4.

### C7. pm-market-sim slows to a 6.5-hour day after a restart *(repro)* — Med

`market_sim/main.py:207-225` (`on_session`), `239-248` (`_day`), `530-531`
(the session-status reply).

The model's step is `dt / span` of a day, `span` the continuous phase from
its start (`phase_since`) to the close (`next_at`). Both come only from a
`session.state` broadcast at a phase change. A pm-market-sim that starts, or
re-reads the session after `system.startup_recovery`, during continuous
trading learns the phase from the session-status reply, passed in with
`next_at=None`, and `phase_since` stays None: `_day` falls back to
`DEFAULT_DAY_SEC` (6.5 h) until the next phase change. The reply carries
both `state_since` and `next`; neither is read.

Repro (200 symbols, `vol` 0.30, `EM_SPEED=24`: continuous = 978 s):

| pm-market-sim saw | Day span used | sd of one session's log move |
|---|---|---|
| the phase start (`session.state` with `next.at`) | 978 s | 0.0164 |
| only the status reply (after a restart) | 23 400 s | 0.0029 |

(Expected 0.30/√252 = 0.0189; the first row's sampling and the intraday
weighting account for the difference.) News and rumour resolution are
scaled by the same `dt / span`, so they slow down 24-fold too.

Consequence: under acceleration, a restart of pm-market-sim (`EM_RESTART_DEAD`
restarts it within a minute of a crash) or of the engine freezes the true
values for the rest of that session, while the book and the operator
chapter promise "a compressed day moves as much as a real one".

**Fix.** Take `phase_since` from the status reply's `state_since` and
`next_at` from its `next`.

### C8. `pm-news past` creates the news database *(repro)* — Low

`news_cli.py:409-424`, `news_history.py:89-101`, `154-197`.

`read_news_events` opens the history with `_connect`, the writer's opener:
it creates the directory and the file, sets WAL, creates the schema and, for
a new file, imports a legacy `market_sim_news.jsonl`. In an empty data dir:

```text
$ EDUMATCHER_DATA_DIR=$(mktemp -d) pm-news past
No news events found.
$ ls -la $EDUMATCHER_DATA_DIR
-rw-r--r--. 1 ljp ljp 36864 … market_sim_news.db
```

Run from an operator's shell as another user, the file then belongs to that
user, and pm-market-sim may not be able to write it. `open_news_readonly`
(read-only, percent-encoded, `busy_timeout`) exists in the same module.

**Fix.** Read through `open_news_readonly`; a missing file means no news.

### C9. Bad input escapes as a traceback *(repro)* — Low

- `preset.py:253-260` (`load_preset_file`), `swarm_config.py:179-185`,
  `market_sim/config.py:136-141` and `208-214` (`load_sectors`),
  `news_cli.py:218-221`: each catches `OSError` and `yaml.YAMLError` but not
  `UnicodeDecodeError` from `read_text`. A preset file with one non-UTF-8 byte
  escapes `load_preset_file` as `UnicodeDecodeError` *(repro)*. In
  `load_sectors` this runs in every worker's `__init__`, so a bad
  `market_sim.yaml` byte puts the swarm's workers into a restart loop until
  the supervisor gives up.
- `swarm_config.py:83-92` and `139-150`: `--presets noise-retail:nan` is
  accepted (NaN passes `value < 0`) and crashes later in
  `composition_counts` with `ValueError: cannot convert float NaN to
  integer` *(repro)*, outside the `SwarmConfigError` handler.
- `market_sim/main.py:369-389`: `NEWS_INJECT` reads `req["kind"]`,
  `float(req["sentiment"])` and `float(req["impact"])` without a check; a
  malformed command on the PULL socket raises inside `Runner.run` and ends
  pm-market-sim. pm-news builds its commands through the validating
  generated builder, so only a hand-made message on the (loopback by
  default) socket gets there.

**Fix.** Catch `UnicodeDecodeError` with the read errors; refuse non-finite
weights; answer a malformed `NEWS_INJECT` with a refused ack.

### C10. GTC orders are forgotten on reconnect — Low

`agent.py:671-680` (`on_reconnected`), `orders.py:210-213`.

After a lost ALF session the agent drops every tracked order, GTC included,
on the assumption that the participant's `disconnect_behaviour` cancelled
them. That holds for `CANCEL_ALL`, which `s300-sim` gives every AI
participant; the engine's default is `CANCEL_QUOTES_ONLY`. With that (or
`LEAVE_ALL`), the agent's orders stay live and untracked: their fills still
move the position (`on_fill` applies untracked fills), but they are never
swept as stale, never cancelled, and do not count in `open_qty`, so new
orders can take the position past `max_position`. pm-ai-swarm checks that
its participants exist (`swarm.py:127-134`), not how they disconnect.

**Fix.** See Q3.

### C11. A participant refused at the first logon never trades — Low

`worker.py:214-221`, `transport.py:178-208`.

`Worker.start` builds agents only for the participants `connect` accepted
within the timeout; the transport keeps sessions only for those. A
participant refused at that moment (its previous session not yet dropped by
the engine after a crash, a gateway at its connection limit, a slow logon)
is logged at ERROR once and never retried, while its worker trades on with
the rest and reports itself alive. Only a restart of that worker brings the
participant back. A session lost *later* is retried for ever with back-off
(`maintain`).

**Fix.** Keep a refused participant in the transport as a lost session, so
`maintain` retries it, and build its agent when it first logs on.

---

## 4. Performance findings

Nothing in this component needs a performance change at today's sizes, and
none of its costs grow with history.

- **Market data** *(measured)*: the 112 936 market-data messages the engine
  published in the first minute of one wp19 open (books, depth, trades,
  indicatives; up to 3 383 a second) replayed through the real
  `Worker.handle_market` with JSON decoding: 1.16 s, about 97 000 messages a
  second (10 µs each). The open costs a worker about 3 % of a core for that
  part.
- **Workers in wp19** *(measured)*: the swarm's worker threads (`python`)
  used 3.9 % of a core on average, p99 28 %.
- **News history** *(measured)*: 187 headlines, 118 value jumps and 35
  engine observations for the whole 7-day soak. `_connect` re-running the
  schema on every append is irrelevant at that rate. `value_jumps` and
  `engine_observations` are never pruned (§9); at this size that does not
  matter.

---

## 5. Comments and docstrings

| ID | Where | Problem |
|----|-------|---------|
| D1 | `participant-guide/part-4-automated-trading/020-how-the-bots-decide.md` ("Prices are kept inside the symbol's price collar … an AI trader does not send what the engine would refuse") | Not true today: 2 506 `COLLAR_BREACH` refusals in wp19 (C3–C5). Say what the agent clamps against (its estimate of the band, from `risk.band` after WP-AIS02) and that a fast market can still move the band under an order in flight |
| D2 | `pm_help/registry.py` `pm-ai-trader` description | Lists the strategies "noise, trend, reversion, value" and the styles without `news`, `basket` and `combo` |
| D3 | `news_cli.py:13` module docstring | Example `pm-news … play docs/examples/ref_data/s150-nominal-setup/news-earnings.yaml`: no such file (the scenarios are in `docs/examples/news/`, e.g. `earnings-surprise.yaml`) |
| D6 | `ai-traders/part-4-watch-and-teach/130-watching-the-market.md` (found in WP-AIS08) | `pnl_mtm` described as the open position's P&L, and the totalling script adds `pnl_realized + pnl_mtm`; `pnl_mtm` is realized plus unrealized, so realized P&L was counted twice |
| D4 | `operator-market/part-2-measure-and-close/090-market-model.md` ("Without a countdown … a 6.5-hour day is assumed"); `ai-traders/part-3-run-it/120-accelerated-time.md` ("a compressed day moves as much as a real one") | True only when pm-market-sim saw the phase start; after a restart in continuous trading it is not (C7). Fixed by WP-AIS05 without a text change, except to drop the restart case from "without a countdown" |
| D5 | `ai-traders/part-4-watch-and-teach/130-watching-the-market.md` ("the profit and loss … since the trader last started") | The ledger is also reset when the agent re-reads its positions after a lost session or an engine restart (`agent.py:668-669`, `686-693`, whose docstring says so) |

---

## 6. Verified as correct

- **Positions and P&L.** `Position.apply` (`orders.py:55-74`) averages on the
  same side, realizes on reduction, re-bases at the fill price on a flip;
  positions move only on fills, tracked or not.
- **Amend quantity.** The agent's `filled + remaining // 2`
  (`agent.py:397-399`) is a total quantity, which is what the engine's amend
  `qty` means (`_handle_amend`, G12).
- **Plain cancel refusals.** `ORDER_NOT_FOUND` drops the order; any other
  code returns it to LIVE (`orders.py:132-149`) — the soak campaign's open
  item is fixed for plain cancels (not for OCO cancels, C1).
- **OCO leg ids.** `on_oco_ack` pairs legs by tag order (`-1`, `-2`) with
  `LEG1_ID`, `LEG2_ID` (`orders.py:188-201`).
- **Session policy.** `order_allowed` matches the engine's per-phase
  acceptance, a breaker halt is a call phase, an operator halt is left alone
  (WP-HP01–03).
- **Disconnect behaviour of `s300-sim`.** Every `AI` participant is
  `CANCEL_ALL`, which `on_reconnected` assumes (C10 is about other
  configurations).
- **Value model.** The step's drift and variance, the intraday variance's
  mean of 1 (`(0.6 + 1.6·u) / (17/15)`), the independent per-stream seeding,
  the jump count by Poisson inversion and the sector and market news moves
  by beta (`model.py`, `news.py:508-518`).
- **News generator.** One-way events keep their direction and a matching
  sentiment; rumours resolve after `rumour_delay_*` trading days; the
  resolution query ties a rumour to its resolution by `event_seq`, so repeated
  ids across a state reset do not confuse it.
- **Swarm composition and symbols.** Largest-remainder counts sum to the
  agent count; smooth weighted round robin spreads presets evenly over the
  worker blocks; symbols are dealt preset by preset so every symbol is
  traded.
- **Day summaries.** Filed by the session-timezone date of the close
  (WP-MN03); DAY orders whose expiry never arrived are dropped at the close.

---

## 7. Decisions

All four answered 2026-12-13 by Johan: (a) as recommended.

| # | Question | Recommendation |
|---|---|---|
| Q1 (taken: a) | Where the agents get the static collar reference (C3): (a) subscribe to `risk.band.<SYM>` and use its reference (and low/high), falling back to `prev_close` until the first band; (b) copy the engine's rule: set `static_ref` to the last trade when the session closes. | **(a)**: exact, and it also follows an operator's band change or a restart's restored reference; (b) re-implements the engine's rule and drifts the next time that rule changes. |
| Q2 (taken: a) | When protection may be placed after the open (C4): (a) once the symbol has traded in the current continuous phase; (b) a fixed delay after CONTINUOUS (e.g. 5 s); (c) as now. | **(a)**: the band follows the first print, so that is when a protective price can be right; (b) guesses, and a symbol without a print in 5 s has the same problem. A position on a symbol that never trades all day stays unprotected, as it cannot be stopped out either. |
| Q3 (taken: a) | Participants whose `disconnect_behaviour` is not `CANCEL_ALL` (C10): (a) warn at pm-ai-swarm and pm-ai-trader start, naming them; (b) after a reconnect, read the participant's live orders back from the engine and track them; (c) refuse to start. | **(a)**: one log line, no new protocol; the docs already say to register AI participants with `CANCEL_ALL`. (b) is the complete fix but needs an order-list query on the ALF path; (c) blocks legitimate experiments. |
| Q4 (taken: a) | Which refusals are benign (C6): (a) `SESSION_NOT_PERMITTED` and `CIRCUIT_BREAKER_ACTIVE` for an order sent before the agent saw the phase or halt change that the refusal names, and `OCO not found` for a `CancelOco`; (b) those codes always; (c) as now. | **(a)**: keeps the breaker for a preset that really sends the wrong order type in a phase; (b) would hide that misconfiguration. |

---

## 8. Work packages

### WP-AIS01 — Every gateway refusal reaches the order it refused (C1, C2)

**Tests first** (`tests/test_ai_trader_alf_transport.py`,
`tests/test_ai_trader_agent.py`):

1. An `ERR` with `TAG=<oco id>` for a bracket the agent sent drops both legs:
   no tracked order is left, and the next protection pass places a new
   bracket. (Fails today.)
2. A `CANCEL OCO` line carries `RTAG=CXL-<oco id>`; an `ERR` with that RTAG
   returns both legs to LIVE, and no second bracket is sent within 60 s.
   (Fails today.)
3. An `ERR` with `TAG=AMD-<tag>` returns the order to LIVE at once and is
   not counted in `stats.rejected` or the breaker. (Fails today.)
4. A refused plain cancel (`RTAG=CXL-…`, `RATE_LIMITED`) returns the order
   to LIVE, unchanged.
5. A refused new order (`TAG=<tag>`) drops it and counts one reject,
   unchanged.

**Change.** `alf_client.protocol.cancel_oco(oco_id, rtag)`; `_to_event`
treats `AMD-` and `CXL-` tags as request tags; `Agent.on_ack` recognises an
OCO tag (a refused NEW OCO → `orders.on_oco_ack(tag, False, …)`; a refused
CANCEL OCO → the legs back to LIVE).

**Exit criteria.** Tests 1–5 pass; `tests/test_ai_trader_*.py` green.

**Outcome (2026-12-13).** Done as planned for the NEW OCO and the amend; the
CANCEL OCO part changed. pm-alf-gwy refuses an `RTAG` on `CANCEL|OCO_ID`
("RTAG is only supported for CANCEL|ID", `alf_gwy/gateway.py`
`_handle_cancel`), so tagging the cancel would have meant changing the ALF
protocol and the gateway, outside this component (§9). Instead an OCO cancel
that has no answer after `CANCEL_TIMEOUT` is sent again, legs kept, rather
than forgotten: the engine answers a cancel of an OCO that has ended with
`OCO not found`, which drops the legs, so a re-send always resolves and also
covers a lost message, the reason the agent used to forget. Plain cancels
are still forgotten after the timeout, as before.

- `transport.py` `_to_event`: an `ERR` whose tag starts with `AMD-` or
  `CXL-` is a request tag, so a refused amend takes `on_ack`'s amend branch
  (back to LIVE, no reject).
- `agent.py` `on_ack`: a refusal whose tag is a tracked OCO's drops both legs
  (`on_oco_ack(tag, False, …)`) and counts as an order refusal; `_housekeeping`
  re-sends an unanswered CANCEL OCO (WARNING
  `cancel of OCO %s never answered; sending it again`, new log-ledger entry in
  `log_ledger/entries/ai_trader.yaml`).

Tests (`tests/test_ai_trader_agent.py::TestGatewayRefusals`, refusals fed
through the real `AlfTransport._to_event`): 1 (refused OCO), 2 (re-sent
OCO cancel, no second bracket, `OCO not found` ends it, then a 150-share
bracket) and 3 (refused amend) failed first on their assertions; 4 and 5
passed before and after. The first full run failed only
`test_log_ledger::test_every_call_site_has_an_entry` (the new WARNING);
with its entry: 17 559 passed, 2 skipped; `make _check` clean. The C1
repro script now shows no phantom legs, one new bracket, and no second
bracket while the first is live.

### WP-AIS05 — pm-market-sim keeps the day's pace after a restart (C7, D4)

**Tests first** (`tests/test_market_sim_main.py`):

1. A `MarketSim` whose first session information is a status reply in
   CONTINUOUS with `state_since` 300 s ago and `next.at` 678 s ahead uses a
   978 s day: one step of 1 s advances `dt/span` = 1/978 of a day. (Fails
   today.)
2. The same after `system.startup_recovery` (the session re-read). (Fails
   today.)
3. A status reply without `state_since` or `next` still falls back to the
   6.5-hour day, unchanged.
4. A phase change seen live (`session.state`) behaves as today, unchanged.

**Change.** `Runner._on_engine` passes the reply's `state_since` and
`next.at`; `MarketSim.on_session` takes an optional phase start for a phase
first seen mid-way. Docs: the operator chapter's "without a countdown"
sentence (D4).

**Exit criteria.** Tests 1–4 pass; the repro script's second row gives the
first row's sd (within sampling); market_sim suites green.

**Outcome (2026-12-13).** `MarketSim.on_session_status(payload, now)` reads
the reply's `state`, `state_since` and `next.at`; `on_session` takes an
optional `since`, used for a phase first seen mid-way (at startup, or after
`system.startup_recovery` reset the session), and fills a missing
`phase_since` when the same phase is reported again. `Runner._on_engine`
hands the status reply to it instead of passing `next_at=None`. A phase seen
start to finish (`session.state`) is unchanged.

Tests (`tests/test_market_sim_main.py`): all four failed first on the missing
`on_session_status`; tests 3 and 4 pin unchanged behaviour but go through the
new entry point, so they could only pass with it. The repro script's
restarted sim now uses a 978 s day and moves with sd 0.0164, the same as the
one that saw the phase start (was 23 400 s and 0.0029). Docs: the operator
chapter's countdown paragraph (D4); the AI Traders book's "a compressed day
moves as much as a real one" is now true after a restart too, unchanged.
Full suite 17 563 passed, 2 skipped; `make _check` clean.

### WP-AIS02 — Agents price inside the engine's collar (C3, C5; after Q1)

**Tests first** (`tests/test_ai_trader_market_state.py`,
`tests/test_ai_trader_agent.py`):

1. A `risk.band.<SYM>` message sets the symbol's static reference (and
   band), and `collar_band()` follows it. (Fails today.)
2. A worker subscribed at start receives `risk.band.*`. (Fails today.)
3. Without a band yet, the reference is `prev_close`, unchanged.
4. A stale order amended to a touch outside the dynamic band is amended to
   the band's edge (or not amended). (Fails today.)
5. A `combo_fraction` pair whose second leg would pass `max_position` is
   cut to the room left (or not sent), and its prices are clamped. (Fails
   today.)

**Change.** Subscribe to `PREFIX_BAND`; `MarketState.on_band`; `_amend` and
`_combo` through `collar_band()`, `clamp_qty` and `_risk_qty`.

**Exit criteria.** Tests 1–5 pass; ai_trader and sim_forensics suites green.
On the next soak, `STATIC_COLLAR_BREACH` from AI participants near zero and
the amend refusals gone (a soak observation, not a gate).

**Outcome (2026-12-13).** As planned (Q1 (a)).

- `worker.py` subscribes to `risk.band.` and hands each band to
  `MarketState.on_band`, which sets the symbol's `static_ref` (and its tick
  scale, the dynamic band width, and the static width if the reference reply
  gave none). `SymbolState.static_from_band` keeps a later symbols reply
  (re-read after an engine restart) from putting the previous close back: a
  mid-day restart keeps the day's reference, not the previous close. Without
  a band yet the previous close is still the reference.
- `Agent._amend` takes the market (keyword, so the existing direct calls keep
  working) and clamps the touch into `collar_band()`; a clamp that lands on
  the order's own price falls through to the trim, as before.
- `Agent._combo` prices both legs inside the band and sizes each through
  `_risk_qty` and `clamp_qty`; a leg with no room drops the pair, as the
  basket path does.

A worker that starts after the engine has missed the startup band; it uses
the previous close until the next close publishes one. At a fresh start the
two agree; after a mid-day engine restart the bands are re-published at the
engine's start, so only a worker restarted mid-day runs on the previous close
until that day's close.

Tests: `test_ai_trader_market_state.py::TestRiskBand` (2 failed first on the
missing `on_band`; the no-band case passed before and after),
`test_ai_trader_worker.py::test_a_risk_band_reaches_the_market_state`
(failed: the band never reached the state), and
`test_ai_trader_agent.py::TestCollarAndLimits` (failed on the missing
`market` keyword and on a 25-share pair leg where 5 was the room left). The
amend test also needed `amend_fraction=1.0` (a test-setup slip found on the
first green run). Full suite 17 569 passed, 2 skipped; `make _check` clean.

### WP-AIS03 — Protection waits for the day's first trade (C4; after Q2)

**Tests first** (`tests/test_ai_trader_agent.py`):

1. An agent with a position and `stop_limit` protection sends no protective
   order in CONTINUOUS until the symbol has a trade in this phase. (Fails
   today.)
2. After the first print, protection is placed and priced around that print.
   (Fails today.)
3. Protection on a symbol that already traded this phase is placed at once,
   unchanged.

**Change.** `SymbolState` records the phase of its last trade (or the time of
its first print after a phase change); `_protect` skips symbols without one.

**Exit criteria.** Tests 1–3 pass; suites green. On the next soak the
STOP_LIMIT refusals in the first minute of continuous trading drop from
about 1 000 a run to a handful (observation).

**Outcome (2026-12-13).** As planned (Q2 (a)). `MarketState.phase_seq`
counts session phase changes; `on_trade` stamps the symbol's
`traded_in_phase`; `_protect` places a *new* protective order only on a
symbol whose last print is in the current phase (cancelling or resizing
existing protection is not held back). An opening-auction print belongs to
the auction phase, so protection waits for the first continuous print.

Tests (`tests/test_ai_trader_agent.py::TestProtectionAtTheOpen`): 1 (nothing
before the first print) and 2 (priced off a 6 % lower first print: stop 939,
not 950) failed first, both because the old code placed the stop at the
open; 3 (already traded) passed before and after. The first expectation in
test 2 was wrong (a 3 % gap leaves the 5 % stop of the cost in charge);
changed to a 6 % gap before the implementation. The protection fixtures
(`TestProtection._filled`, the short-position test) now feed a trade print,
as a symbol trading in the phase is their premise. Docs: the participant
guide's decision loop and protection paragraph. Full suite 17 572 passed, 2
skipped; `make _check` clean.

### WP-AIS04 — The reject breaker counts only the agent's own faults (C6; after Q4)

**Tests first** (`tests/test_ai_trader_agent.py`):

1. A `SESSION_NOT_PERMITTED` refusal of an order sent before the phase
   change the agent has since seen is not counted in the breaker. (Fails
   today.)
2. The same code for an order sent in a phase that refuses its type is
   counted, unchanged.
3. An `OCO not found` answer to a `CancelOco` ends the OCO without a reject.
   (Fails today.)

**Change.** The agent keeps the phase it sent each order in; `on_ack`
compares; `on_oco_ack` tells a cancel's answer from a new OCO's.

**Exit criteria.** Tests 1–3 pass; suites green.

**Outcome (2026-12-13).** As planned (Q4 (a)). Each tracked order records
the market's `phase_seq` (WP-AIS03) and whether its symbol was halted when it
was sent (`LiveOrder.phase_seq`, `halted_at_send`, stamped through
`Agent._sent_context` at all three tracking sites). The agent keeps the
worker's `MarketState` from its last step, which the worker updates before it
dispatches events, so a refusal is judged against the market *now*:
`SESSION_NOT_PERMITTED` is a race when the phase changed since sending,
`CIRCUIT_BREAKER_ACTIVE` when the symbol was not halted at sending. A race
counts in a new `AgentStats.raced` (shown in the stop summary), not in
`rejected` or the breaker. A refused answer to an OCO the agent is cancelling
(any leg `CANCEL_PENDING`) ends it without a reject; keyed on the pending
cancel, not on the reason text. A refused NEW OCO still counts.

Tests (`tests/test_ai_trader_agent.py::TestRaces`): the phase race, the halt
race and the ended-OCO answer failed first (counted as rejects); the three
unchanged cases (same phase, already halted, refused new OCO) passed before
and after. Docs: the participant guide's two reject-breaker sentences and the
`reject breaker tripped` log-ledger explanation. Full suite 17 578 passed, 2
skipped; `make _check` clean.

### WP-AIS06 — Every participant keeps trying to log on; untracked live orders are warned about (C10, C11; after Q3)

**Tests first** (`tests/test_ai_trader_worker.py`,
`tests/test_ai_trader_alf_transport.py`, `tests/test_ai_trader_swarm.py`):

1. A participant refused at the first logon is retried by `maintain`, and
   its agent starts trading once it logs on. (Fails today.)
2. pm-ai-swarm started on a configuration where an AI participant is not
   `CANCEL_ALL` logs one WARNING naming it. (Fails today.)
3. A configuration of only `CANCEL_ALL` participants logs nothing,
   unchanged.

**Change.** `AlfTransport.connect` keeps refused participants as lost
sessions; `Worker` builds an agent on a participant's first `SessionEvent`;
the start-up check in `swarm.py`/`main.py`.

**Exit criteria.** Tests 1–3 pass; suites green.

**Outcome (2026-12-13).** As planned (Q3 (a)), with one simplification: the
worker builds every agent at start rather than on a participant's first
`SessionEvent`. An agent whose session is not up is already skipped by the
loop (`transport.is_up`), and its first `SessionEvent(up)` already re-reads
its position, so nothing new was needed there.

- `AlfTransport.connect` keeps every participant not logged on at the
  deadline (unreachable, refused, too slow) as a lost `_Session`, retried by
  `maintain` with the usual back-off; it still returns only those that are up.
- `Worker.start` fails only when no participant is up; it asks positions only
  for those that are, and takes the reference-data id from them.
- `swarm.not_cancel_all(ids, config)`; pm-ai-swarm logs one WARNING naming
  the participants whose `disconnect_behaviour` is not `CANCEL_ALL`, and
  pm-ai-trader one for its own id. Two log-ledger entries.

Tests: `test_ai_trader_alf_transport.py::test_a_participant_refused_at_logon_is_retried`
(failed: no session kept, no reconnect), the worker test that encoded the old
behaviour rewritten as
`test_a_participant_refused_at_logon_waits_for_its_session` (failed: the
agent was dropped), `test_ai_trader_swarm.py` (the check itself and the
warning, failed on the missing function; no warning for CANCEL_ALL
participants, unchanged) and `test_ai_trader_main.py` (warning or not,
failed on the missing function). Two slips on the way: a test that imported
the check after the autouse fixture had replaced it, and a fake worker
without the `stop` that main registers for SIGTERM. Docs: the participant
guide's paragraph on disconnects. Full suite 17 584 passed, 2 skipped;
`make _check` clean.

### WP-AIS07 — Bad input is refused with a message; read commands create nothing (C8, C9)

**Tests first** (`tests/test_market_sim_news_cli.py`, `tests/test_ai_trader_preset.py`,
`tests/test_ai_trader_swarm_config.py`, `tests/test_market_sim_config.py`,
`tests/test_market_sim_main.py`):

1. `pm-news past` in an empty data dir prints "No news events found." and
   creates no file. (Fails today.)
2. A non-UTF-8 preset, swarm, `market_sim.yaml` or scenario file raises the
   loader's own error naming the file; `load_sectors` returns `{}`. (Fails
   today.)
3. `--presets noise-retail:nan` (and `inf`) is a `SwarmConfigError`. (Fails
   today.)
4. A `NEWS_INJECT` without `kind`, or with a non-numeric `sentiment`, is
   answered with a refused ack and pm-market-sim keeps running. (Fails
   today.)

**Change.** `read_news_events` through `open_news_readonly`; add
`UnicodeDecodeError` to the caught read errors; `math.isfinite` on weights;
validate `NEWS_INJECT` before use.

**Exit criteria.** Tests 1–4 pass; suites green.

**Outcome (2026-12-13).** As planned.

- `news_history.read_news_events`: a missing file is no news; an existing
  one is opened with `open_news_readonly`. Only the writers (pm-market-sim)
  create the database, and with it the one-time legacy `.jsonl` import, as
  the architecture book's file-formats chapter already says.
- `UnicodeDecodeError` is caught with the read errors in `load_preset_file`,
  `load_swarm_config`, `load_sim_config` and `load_scenario` (each raising its
  own error naming the file), and `load_sectors` returns `{}` for it.
- `swarm_config._num` refuses non-finite numbers: `--presets a:nan`/`inf` and
  a `.nan` in a swarm file (`budget`, `duration`, `failover_timeout`, a
  weight) are `SwarmConfigError`s.
- `MarketSim.command` checks a `NEWS_INJECT` before publishing
  (`_news_problem`: `kind` one of `KINDS`, `sentiment` and `impact` finite
  numbers, `credibility` a number if given) and answers a refused ack.

Tests: the 12 new tests (pm-news past creates nothing, non-UTF-8 preset,
swarm, sim and scenario files, `load_sectors`, NaN/inf weights, a NaN budget,
three malformed `NEWS_INJECT`s) all failed first for the right reasons
(`UnicodeDecodeError`, no error, `KeyError`/`ValueError`, the data dir
created). `test_news_history_imports_existing_jsonl_once`, which read the
history to trigger the import, now triggers it with a writer
(`prune_news_events`), as pm-market-sim does. Full suite 17 596 passed, 2
skipped; `make _check` clean. `pm-news past` in an empty data dir now leaves
it empty.

### WP-AIS08 — Texts say what the code does (D1–D3, D5)

**Tests first.** None (text only). D4 is in WP-AIS05.

**Change.** The participant guide's collar sentence (D1), the `pm-help`
entry (D2), `news_cli.py`'s docstring (D3), the AI Traders book's P&L
sentence (D5). Re-walk the troubleshooting table of chapter 160 against the
final code (lessons-learned B1).

**Exit criteria.** `make _check`, the docs build and `test_pm_help` green.

**Outcome (2026-12-13).** D1: the participant guide says agents price inside
the band the engine last published on `risk.band` (around the previous close
until one is seen), and that a band moving under an order in flight can still
refuse it. D2: the `pm-help` entry lists all six strategies and execution
styles. D3: `news_cli.py`'s example plays `docs/examples/news/earnings-surprise.yaml`.
D5: chapter 130 says the P&L runs from the last start or position re-read.

**D6 (new, found re-walking chapter 130).** The chapter called `pnl_mtm` the
P&L "on the open position", and its totalling script summed
`pnl_realized + pnl_mtm`. `end_of_day` writes `pnl_mtm` as realized *plus*
unrealized (`agent.py`), so the script counted realized P&L twice. The text
now says `pnl_mtm` is all of it, and the script totals `pnl_mtm` alone; run
against the wp19 summaries it gives the table in §9. The operator-setup
chapter (`030-ai-trader-swarm.md`) described the fields correctly already.

Also: a troubleshooting row (chapter 160) for WP-AIS06's start-up warning,
and the `never answered` row names WP-AIS01's OCO re-send message. The
other rows were checked against the final code and hold. `make _check`
clean; `mkdocs build` clean; full suite 17 596 passed, 2 skipped.

---

## 9. Out of scope, noted

- **Who wins in wp19.** Chapter 130 says the informed traders "usually come
  out ahead". The corrected script on wp19's summaries (7 compressed days,
  300 traders) says otherwise: contrarian +3.57 M (30 traders), institutional
  +0.42 M, and the rest negative, value-investor −4.01 M (66), news-trader
  −3.50 M (15), scalper −5.72 M (24). A market-tuning question (the market
  maker's and the presets' parameters), not a text or code defect of this
  review; left for Johan.

- **`spec/messages/risk.yaml` `band`** says the band is "published once per
  collared symbol at startup"; since X58 the engine also publishes it at
  every close (`_centre_collars_on_close`). Engine spec text, not changed
  here.

- **ALF `CANCEL|OCO_ID` and `CANCEL|COMBO_ID` take no `RTAG`**
  (`alf_gwy/gateway.py` `_handle_cancel`), so a gateway refusal of either
  names nothing. WP-AIS01 works around it in the agent (re-send); a client
  that cannot re-send has no way to tell which cancel was refused. A protocol
  decision for the ALF gateway, not a defect of this component.

- **`news_history._import_legacy`** (`news_history.py:104-116`) imports a
  pre-SQLite `market_sim_news.jsonl` into a new database: backwards
  compatibility code the project rules no longer want. Left alone; remove it
  if you agree.
- **`value_jumps` and `engine_observations`** are never pruned
  (`retention_days` prunes only `news_events`). 153 rows in a 7-day soak;
  not worth a WP.
- **Duplicated `_configure_logging`** in `ai_trader/main.py`, `swarm.py` and
  `market_sim/main.py`: three copies of the same code, tidy-up only.
- **The swarm's health beacon** reports worker counts only; agent-level
  figures (rejects, breaker trips, lost sessions) are in the log and the day
  summaries. A metric for them would have shown C3–C6 on the dashboard; a
  feature, not a defect.

## 10. Follow-up after the wp20 soak (2026-12-14)

WP-AIS03 did not reach its target: STOP_LIMIT refusals in the first minute of
continuous trading 1 017 → 917 (whole run 1 429 → 1 342). Its premise, that
they came before the symbol's first print, was wrong; they come about 2 s
after it, because the protective stop lies outside the ±3 % dynamic band and
the clamped limit sits at the agent's lagging band edge. **WP-AIS09** (done
2026-12-14, uncommitted; see the Midnight workplan §13.7) sends such
protection as a plain STOP. WP-AIS02 (static collar 600 → 15), WP-AIS04
(`raced` 317) and WP-AIS05 (restarted session's moves sd 0.015, wp19 0.003)
are confirmed live.
