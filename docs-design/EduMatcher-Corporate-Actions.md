Version: 0.1.0

Date: 2026-12-23

Status: Design decided 2026-12-23 (Johan: Q0 to Q13 as recommended); Q0, Q11 to Q13 in 1.0.0 (WP-REL34, WP-REL35), the rest in 1.1.0

# EduMatcher: exchange-side corporate actions

L020 in the For-Later list: a split or a dividend exists only in pm-index.
The engine, the market makers and pm-market-sim keep trading the symbol at
the old price, so the next trade undoes the adjustment and moves the index by
the split factor. This document designs an exchange-wide corporate action.

Release workplan §18, R-D31 (b): the design and the command surface are
decided before 1.0.0; the implementation lands in 1.1.0. Q0 and Q11 to Q13
(§6) change 1.0.0. Q1 to Q10 shape 1.1.0 and are decided now, so that 1.0.0
promises nothing 1.1.0 has to break.

## 1. What exists in 1.0

| Piece | What it does | Contract |
|---|---|---|
| `pm-index-admin-cli split --index I --sym S --ratio N:M` | Sends `index.corp_action` (`SPLIT`) to pm-index; `IndexCalculator.apply_split` (`index/calculator.py:156`) multiplies the constituent's shares by N/M, divides its last price by N/M; the cap and the divisor stay | CLI subcommand and its flags, exit codes 0/1/2 |
| `pm-index-admin-cli dividend --index I --sym S --amount X` | `CASH_DIVIDEND`: lowers the last price by X and rescales the divisor so the level is unchanged (`calculator.py:200`) | CLI subcommand and its flags |
| `pm-index-admin-cli shares` and `rebalance` (REST `POST` rebalance) | `SHARES_ISSUANCE`: a new share count, no price change | Not a market event; unaffected by this design |
| `index.corp_action` (`spec/messages/index.yaml:240`) | The operator's command to pm-index, `action` one of `SPLIT`, `CASH_DIVIDEND`, `SHARES_ISSUANCE` | Bus message, in the message reference |
| pm-index's structural history, `CORP_ACTION` records | Read by `GET /history/index-events` (REST) and `pm-index-cli` | REST response shape |
| Known limitation and interim contract (WP-FL20) | "Apply it only when the symbol will trade at the adjusted price from then on, ideally during `PRE_OPEN`" | Docs |

The interim contract cannot be met: nothing in 1.0 makes a symbol trade at
an adjusted price. The training guide's Exercise 5
(`training-guide/250-index.md:262`) uses the split to teach the divisor and
then warns that the market has not split.

## 2. What an ex-date touches

Every piece of state that holds a price or a quantity of the symbol *(by
inspection)*:

| Process | State | Where |
|---|---|---|
| pm-engine | Resting orders (limit price, stop price, trailing offset, iceberg display quantity), quotes, OCO pairs, combos | `models/order.py:131`; persisted in `gtc_orders.json`, `gtc_combos.json` |
| pm-engine | Last trade, last buy and sell, `prev_close` | `OrderBook`; persisted in `book_stats.json` (`engine/persistence.py:433`) |
| pm-engine | Static collar reference, close print, dynamic band reference | `CollarConfig.reference_price` (`engine/collar.py:71`); `book_stats.json` `collar` |
| pm-engine | Circuit-breaker reference and trade window | `book_stats.json` `cb_window` |
| pm-clearing | Positions (quantity, average cost), daily summary, close snapshot | `gateway_symbol_positions` (`clearing/store.py:110`), `gateway_daily_summary`, `position_close_snapshot` |
| pm-stats | Trades, daily OHLC, snapshots, order events | `stats/main.py:516-655`; raw history |
| pm-index | Constituent shares and last price, divisor, one entry per index | `index/calculator.py`; `index/main.py:839` |
| pm-market-sim | The value model's value per symbol | `market_sim/model.py:50`; persisted in `market_sim_state.json` (`market_sim/main.py:102`) |
| pm-mm-bot | Pricer mid, `anchor_sim`, inventory and its cost | `mm_bot/bot.py:228`, `:1180` |
| AI traders | EMAs of log price, last price, reference | `ai_trader/market_state.py:103`, `:352` |
| pm-eod | Marks positions to the close | reads clearing and stats |
| Audit and forensics | Every state change answers an audited command (E1); replay re-feeds the commands (E2); positions are an average-cost replay of trades (B3, B5); the archived closing book is the next day's start (G3) | `sim_forensics/checks/` |

## 3. Decisions

### Q0 (before 1.0.0): what happens to `pm-index-admin-cli split` and `dividend`

| Option | 1.0.0 | 1.1.0 and later |
|---|---|---|
| (a) Keep | Unchanged, documented as index-only | The new exchange command drives pm-index itself; the index-only subcommands stay until 2.0, still able to desynchronise index and market |
| (b) Deprecate | Unchanged, but `--help`, the docs and a stderr line on each use say "deprecated: index only; the exchange-wide corporate action replaces it in 1.1; removed in 2.0" | As (a); removed in 2.0 |
| (c) Remove | `split` and `dividend` leave pm-index-admin-cli. `shares`, `rebalance`, `delist`, `add`, `history` stay. The `index.corp_action` message keeps `SPLIT` and `CASH_DIVIDEND`, which the engine sends from 1.1. 1.0.0 has no split or dividend at all | The exchange command is the only one, and pm-index applies it to every index holding the symbol |

**Recommendation: (c).** Removing a command is free only before 1.0.0. The
two subcommands are correct in no real use: the next trade undoes them. Their
one good use is teaching the divisor, and the 1.1 command teaches it too, with
the market adjusted. Cost in 1.0.0, about half a day: the two subcommands,
their handlers and tests; Exercise 5 rewritten around `shares` (a share
issuance moves the divisor the same way); the operator chapters
`070-market-index.md` and `080-index-administration.md`, the admin-console
chapter, the known limitation and the CHANGELOG draft ("no corporate actions
in 1.0.0; planned for 1.1.0").

### Q1: online command or offline tool

(a) An engine command, accepted only while the session is `CLOSED`, recorded
in the audit and published to every process; (b) an offline tool like
`pm-new-symbol`, run with the exchange stopped, that edits the persisted
files and the databases.

**Recommendation: (a).** Every state change must answer an audited command
(E1), and the replay re-feeds commands (E2). An offline edit of
`gtc_orders.json` and `clearing.db` is invisible to both, and G3 would see a
closing book that is not the next start. A scheduled exchange also runs for
days without a stop. The cost is a subscriber change in each process of §2,
which (b) avoids only by editing their files behind their backs.

### Q2: the command surface

`pm-admin-cli corporate-action split --sym S --ratio N:M` and
`pm-admin-cli corporate-action dividend --sym S --amount X`, from an ADMIN
session, as the other engine admin commands (`_handle_symbol_halt`,
`engine/main.py:5643`). On the bus: `system.corporate_action` (command, with
`command_id`), answered by `system.corporate_action_ack` (accepted, reason),
and on acceptance the event `corporate_action.applied` with the symbol, the
action, the factor or amount, the ticks before and after of the reference,
and the number of orders cancelled. The REST API gets no write endpoint in
1.1 (the other admin commands have none either).

**Recommendation:** as written. Refusal reasons: `NOT_ADMIN`,
`WRONG_SESSION_STATE` (not `CLOSED`), `UNKNOWN_SYMBOL`, `BAD_RATIO`,
`BAD_AMOUNT` (a dividend at or above the reference price), `PRICE_OFF_GRID`
(an adjusted reference below one tick).

### Q3: when it applies

(a) Immediately, while `CLOSED`, effective from the next `PRE_OPEN`; (b) a
scheduled ex-date the engine holds until that day's `PRE_OPEN`.

**Recommendation: (a).** The operator runs it between two sessions, as a
venue applies an ex-date overnight. A schedule adds persisted pending state
and a second path for the same change. A scheduled ex-date can come later on
top of (a).

### Q4: resting orders

(a) Cancel every resting order and quote of the symbol, with a new cancel
reason `CORPORATE_ACTION`; (b) adjust prices and quantities.

**Recommendation: (a).** At `CLOSED` only GTC orders, GTC combos and OCO legs
rest. Adjusting means rounding rules for each order type: limit and stop
prices to the tick, a trailing offset, an iceberg's display quantity, a
fractional quantity after a reverse split, a combo's leg ratio. Each rule is
a place for a bug and a forensics check. Many venues cancel open orders on an
ex-date for the same reason. A combo with a leg in the symbol is cancelled
whole, as a leg ending unfilled ends it today (C5).

### Q5: prices

A split N:M multiplies every price of the symbol by M/N; a dividend X
subtracts X. Applied to the reference, last trade, last buy and sell,
`prev_close`, the collar reference and close print, and the circuit-breaker
reference; the breaker's trade window is cleared. Each result is rounded to
the nearest tick. `book_stats.json` is written by a checkpoint at once.

**Recommendation:** as written. The static band is recomputed from the new
reference, so the first order of the next day is judged against the adjusted
price.

### Q6: positions (pm-clearing)

A split N:M multiplies each position's quantity by N/M and divides its
average cost by N/M. A reverse split that leaves a fraction rounds the
quantity toward zero and pays the fraction as cash at the adjusted reference
("cash in lieu"), booked as realised P&L. A dividend X credits each long
position X per share and debits each short, booked as realised P&L of that
day. Each adjustment is a new ledger row kind, `CORP_ACTION`, next to the
trades, so the average-cost replay (B3) and the P&L check (B5) include it.

**Recommendation:** as written. pm-eod then marks the adjusted position at
the adjusted close, and no one's equity jumps.

### Q7: history (pm-stats)

(a) Keep the raw prices, and record each action in a new table
`corporate_actions` (symbol, date, kind, factor or amount); readers that
draw a chart across the date adjust on read. (b) Rewrite the stored history.

**Recommendation: (a).** The stores must keep agreeing with the audit (A1,
A3, F1). An adjusted series is a query. The 1.1 scope adjusts the REST
history endpoints and the trader-gui chart; other readers show raw prices,
documented.

### Q8: pm-index

pm-index applies `corporate_action.applied` to every index that holds the
symbol, with today's `apply_split` and `apply_cash_dividend`, and writes the
same `CORP_ACTION` record as now, so the REST history shape stays.

**Recommendation:** as written.

### Q9: the simulation

pm-market-sim scales its value (split: × M/N; dividend: − X) and persists it.
pm-mm-bot resets its pricer from the new reference and scales its inventory
cost. The AI traders shift their log-price EMAs by log(M/N) for a split, so
their signals do not see a jump, and take the new reference; for a dividend
they take the new reference and restart their warm-up. All three act on
`corporate_action.applied`.

**Recommendation:** as written.

### Q10: forensics and replay

The audit records the command and the event. Replay (E2, E4, E5, E6) re-feeds
the command. Checks that compare across the boundary accept it:
- G3: the next start is the archived closing book less the cancelled orders,
  with the adjusted prices;
- B3, B5: the `CORP_ACTION` ledger rows;
- F1, F4: the reference and `book_stats.json` after the action;
- C2, C6: the new cancel reason.

A new check, CA1, recomputes each event's adjustments from the stores before
and after.

**Recommendation:** as written.

## 4. The acceptance test

Written first, in 1.1.0's first WP, on a wired engine, pm-index and
pm-clearing:
1. Two-name index (X and Y), level L. X has a resting GTC buy and a long
   position of 100 at average cost 100.00.
2. After the close: `corporate-action split --sym X --ratio 2:1`.
3. Then: the GTC order is cancelled with `CORPORATE_ACTION`; X's reference is
   50.00; the position is 200 at 50.00; the index level is still L.
4. The next session's first trade in X at 50.10 moves the index by the price
   change only (about 0.1 % of X's weight), not by a factor of two.

## 5. Work packages (1.1.0)

| # | WP | What | Depends on |
|---|---|---|---|
| CA1 | Engine | Spec (`system.corporate_action`, ack, `corporate_action.applied`, cancel reason), the handler (Q2–Q5), the checkpoint, `pm-admin-cli corporate-action`; the acceptance test's engine part | Q0–Q5 |
| CA2 | Clearing | `CORP_ACTION` ledger rows, positions, cash in lieu, dividends (Q6); pm-eod reads them | CA1 |
| CA3 | Index | pm-index driven by the event, every index holding the symbol (Q8); the acceptance test complete | CA1 |
| CA4 | Stats and readers | `corporate_actions` table (schema bump), the REST history and trader-gui chart adjusted on read (Q7) | CA1 |
| CA5 | Simulation | pm-market-sim, pm-mm-bot, AI traders (Q9) | CA1 |
| CA6 | Forensics and replay | Q10, check CA1 | CA1–CA3 |
| CA7 | Docs | Operator chapter "Corporate actions", training exercise, message reference, known limitation removed | CA1–CA6 |
| CA8 | Soak | One soak with a split and a dividend applied by a timer between two days | all |

The estimate is 6 to 9 days, with CA1, CA2 and CA6 the largest.

## 6. The API surface, and what 1.0.0 must already promise

2026-12-23: "If we can anticipate any API changes we need to do them
before 1.0.0, even if it means a new soak." What 1.1.0 adds to each public
interface, and whether a 1.0 client would break on it *(by inspection of the
protocol books)*:

| Interface | 1.1.0 adds | A 1.0 client breaks? | What 1.0.0 needs |
|---|---|---|---|
| `pm-index-admin-cli` | Nothing, or loses `split`/`dividend` | Yes, if they go after 1.0 | Q0 |
| `pm-admin-cli` | `corporate-action split|dividend` | No: a new subcommand | Nothing |
| Bus messages (`spec/messages`) | `system.corporate_action`, its ack, `corporate_action.applied` | No: new topics | Nothing |
| `cancel_reason` (bus, REST, WebSocket) | `CORPORATE_ACTION` | No. `order.yaml` already says "New members may be added … A client must ignore a value it does not recognise"; REST and WebSocket say the same (`060-rest-and-websocket.md:357`, `070-websocket.md:122`) | Nothing |
| BALF `CANCEL_ACK.cancel_reason` | A new code | No: "A client must treat an unknown code as 'the exchange cancelled it'" (`020-balf.md`) | Nothing |
| ALF cancel and order lines | A cancel reason value; a corporate-action notice line | **Unknown.** The ALF spec says the gateway ignores unknown fields a client sends (`010-alf.md:183`). It says nothing about what a client does with an unknown message type, field or value from the gateway | Q11 |
| CALF market data | A notice that the symbol's reference changed | **Partly.** CALF tells clients to ignore unknown trailing components and unknown `REASON` values (`030-calf.md:485`, `:876`), but not unknown message types | Q11 |
| RALF | As CALF | **Partly.** "A parser MUST ignore unknown fields" (`040-ralf.md:61`); nothing on unknown message types | Q11 |
| Drop copy | Position changes that are not fills | **Partly.** The record shape follows RALF's rule; nothing on unknown record kinds | Q11 |
| BALF, any new server message type | Nothing for corporate actions | **Yes.** BALF frames have no length prefix, so an unknown `msg_type` cannot be skipped (`020-balf.md`, "Frame structure"). Any server message added in 1.x breaks every 1.0 BALF client | Q12 |
| REST history endpoints | Adjusted prices across a split | Yes, if the default changes | Q7 is "raw by default, adjusted on request", an added query parameter: nothing |
| Positions (REST, ALF `POS`, clearing GUI) | A position that changes without a fill | **Semantics.** A client that rebuilds positions from its fills drifts | Say it in 1.0.0: positions can change by an exchange event other than a fill |

### Q11 (before 1.0.0): a forward-compatibility rule in every text protocol

ALF, CALF, RALF and drop copy each state, in "Scope & conformance": a client
MUST ignore a message type, a field, an enum value or a code it does not
recognise; new ones may be added within the protocol's major version;
existing ones are never removed or renamed. Our own clients are tested
against it: `alf_client`, `calf_client`, the ALF console, pm-mm-bot, the AI
traders, and the web apps' parsers each get a test that an unknown message
type and an unknown value are ignored. A client that fails the test is fixed.

**Recommendation:** yes. It costs text and tests now. Without it, every 1.x
addition to these protocols is arguably breaking, not just this one.

### Q12 (before 1.0.0): BALF and new message types

(a) State in 1.0.0 that the gateway sends a client only the message types of
the `version` it logged on with, and that a later BALF version is negotiated
at `LOGON`; 1.0.0 knows only version 1, so no code changes. (b) Add a length
field to the header now (a wire change, so every BALF client and the gateway
change before 1.0.0).

**Recommendation: (a).** The header already carries `version`. The rule makes
any later addition opt-in for the client, which is all a binary protocol
without a length prefix can offer, and 1.0.0 does not change on the wire.

### Q13 (before 1.0.0): positions that change without a fill

One paragraph in the participant guide, the ALF `POS` section, the REST
positions endpoint and the drop-copy chapter: a position is the exchange's
record. A corporate action (from 1.1) can change it without a fill, and a
client should take the reported position as authoritative.

**Recommendation:** yes, text only.

## 7. Relation to the 2026-06-14 design

`EduMatcher-Engine-Corp-Actions.md` designed the engine side first. This
document supersedes it and keeps its engine plan:
- the purge extracted from `_handle_cancel_symbol` into one function both
  call, and a book proved empty by enumeration (its Phase 2, risk R3);
- cancel, not adjust (its §2.1, the reasons of Q4 here);
- raw history with adjustment factors kept for ever (its §2.2), with its
  open question 4 answered: `corporate_actions` rows are exempt from
  pm-stats retention (CA4);
- its capstone test, merged into §4's acceptance test for CA1 to CA4;
- its user-guide outline, for CA7.

It differs where 1.0's interfaces have since settled:

| Point | 2026-06-14 | Here | Why |
|---|---|---|---|
| CLI | A new `pm-exchange-admin-cli` | `pm-admin-cli corporate-action` | The engine's admin commands live in `pm-admin-cli` |
| Topics | `risk.corp_action`, `corp.action.{SYMBOL}` | `system.corporate_action`, `corporate_action.applied` | Named in CA1 against `spec/messages`; only the cancel reason is a 1.0 contract, and the bus spec already lets it grow |
| Session | `PRE_OPEN` or `CLOSED`, `--force` halts mid-session | `CLOSED` only, no `--force` (Q3) | One path; an operator who wants a teaching demo closes the session first |
| Index CLI | Deprecated, kept one release | `split` and `dividend` removed in 1.0.0 (Q0) | Removal is free only before 1.0.0 |
| Not covered there | | Clearing positions and cash (Q6), the simulation (Q9), forensics and replay (Q10), the protocol rules (Q11–Q13) | |
