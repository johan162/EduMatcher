# Audit GUI behavioural detectors: precision and recall (R2)

Design §4.4 requires every detector version to be run against the labelled
scenario corpus, with precision and recall reported per scenario and
look-alike at the shipped profile, and the episode-time error. This is that
record: detectors A (AG28), B (AG29) and C (AG30), seventeen in all.

Reproduce it with:

```bash
poetry run python tools/detector_eval.py docs/examples/detector-profiles/classroom-r2.json \
    --minutes 10 --seeds 0,1,2,3 --out eval.json
```

## The profile

`docs/examples/detector-profiles/classroom-r2.json` (id `classroom-r2`,
version 1). Decision D3: it is an example to pass explicitly, never a
default. Every detector uses 30-second windows, one observation and one
earlier window as the least sample, groups no wider than one window, and
escalates a key with two or more groups (recurrence).

| Detector | Its thresholds |
|---|---|
| `layering` | 3 levels; orders of at least 300; cancelled by their owner within 10 s; at least 80 % of the layered quantity cancelled; 2 x the earlier mean |
| `churn` | at least 30 commands within 5 s; at most 10 % of the new orders filled; at least 80 % cancelled within 3 s; 3 x the earlier mean |
| `paired_round_trips` | at least 4 alternating trades within 60 s; quantities within 20 %; net within 20 % of gross; 2 x the earlier mean |
| `circular_ring` | cycles of 3-4 legs within 60 s; legs of at least 100, within 20 % of the first; each member's net within 20 % of its gross |
| `self_trade_smp` | at least 4 self-trades or prevented self-matches within 2 s; 2 x the earlier mean (tightened from 3 within 30 s by the real-trail check below) |
| `price_run_reversal` | at least 2 of the gateway's aggressive orders and 600 shares within 10 s, 70 % of the aggressive quantity, a move of 8 bp, half of it given back within 30 s |
| `momentum_ignition` | a sweep of 2 or more levels and 200 shares within 5 s; its positioned orders fill within 10 s; a 2-tick reversal within 30 s |
| `stop_hunting` | 2 or more stops triggered by the gateway's trades within 5 s, and 200 shares of their cascade traded with it |
| `iceberg_pinging` | 3 or more IOC probes of at most 100 at one price within 10 s, a recorded refill, and an order 5 x the largest probe within 10 s |
| `breaker_gaming` | the aggressor of the last trade within 5 s before a breaker halt trades in the reopening auction |
| `auction_steering` | 5-second windows; an order of 100 or more in a call moves the indicative 3 ticks and is cancelled, unfilled, before the uncross |
| `close_window` | 5-second windows; one gateway keeps 500 or more and half the call's entered quantity to the uncross, and the indicative moves 3 ticks |
| `liquidity_withdrawal` | 1,000 shares withdrawn by the owner within 2 s, then within 5 s other gateways' aggressive flow into the withdrawn side moves the price 8 bp (or a breaker halts) |
| `counterparty_concentration` | 5 trades within 60 s against 3 distinct orders of the partner, 60 % of the gateway's quantity, and a lift of 10 over the partner's own market share |
| `adverse_selection` | over the scope, 5 or more passive fills adverse by 4 bp at 5 s, 90 % of the gateway's passive fills, and 1.5 x the cohort's adverse share |
| `pre_publication` | net 300 shares, 80 % one-sided, in the 30 s before a news event in its direction (on the engine's clock through the measured offset) or an index or corporate-action event |
| `lead_lag` | the gateway's aggressive trades in X followed within 5 s by a 5 bp move of Y in the same direction, 3 or more hits, p <= 0.05 / triples tested (at most 5,000 tested) |

The two call-phase detectors use 5-second windows: the opening call comes
before any 30-second window could have a baseline, and the closing call
would otherwise fall into the session's partial last window.

## The corpus

`pm-sim-scenarios`, every scenario (17 patterns and 4 benign look-alikes)
at seeds 0-3 with a 10-minute continuous phase: 84 sessions, each about
17,500 records, each with two labelled episodes of its pattern (one for
`close_window` and `breaker_gaming`). Each session was pinned, prepared by
the Audit GUI worker and scanned with the profile.

## Results on the corpus

| Detector | Labels | Found | Recall | Groups | Precision | Escalated (precision) | False positives: look-alikes / other patterns / own background | Time error (median) |
|---|---|---|---|---|---|---|---|---|
| `layering` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.9 s |
| `churn` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.9 s |
| `paired_round_trips` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.2 s |
| `circular_ring` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 8.2 s |
| `self_trade_smp` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.3 s |
| `price_run_reversal` | 8 | 8 | 1.00 | 11 | 0.73 | 8 (1.00) | 0 / 3 / 0 | 6.8 s |
| `momentum_ignition` | 8 | 8 | 1.00 | 10 | 0.80 | 8 (1.00) | 0 / 2 / 0 | 5.2 s |
| `stop_hunting` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.7 s |
| `iceberg_pinging` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 7.2 s |
| `breaker_gaming` | 4 | 4 | 1.00 | 4 | 1.00 | 0 (-) | 0 / 0 / 0 | 20.2 s |
| `auction_steering` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 1.7 s |
| `close_window` | 4 | 4 | 1.00 | 4 | 1.00 | 0 (-) | 0 / 0 / 0 | 2.2 s |
| `liquidity_withdrawal` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 20.3 s |
| `counterparty_concentration` | 8 | 8 | 1.00 | 9 | 0.89 | 8 (1.00) | 0 / 1 / 0 | 11.3 s |
| `adverse_selection` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 14.4 s |
| `pre_publication` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 10.2 s |
| `lead_lag` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 16.4 s |

The time error is where the candidate group starts (its window's start)
against the labelled episode's start: it is bounded by the window (30 s, or
5 s for the call-phase detectors), not by the detection. Breaker gaming's
group starts at the push and its label at the push too, but the episode
spans the halt, hence 20 s. `breaker_gaming` and `close_window` happen once
per session, so with `escalate_after` 2 they never escalate within one
session; recurrence across sessions is the baseline store's (AG26).

The false positives in other patterns' sessions are shape overlaps, none
escalated:

- `price_run_reversal` in liquidity withdrawal, adverse selection and
  counterparty concentration: those scripts have S02 push the price with
  aggressive orders, and the background brings it back. It is a price run;
  the label names S01, the scenario's subject.
- `momentum_ignition` in stop hunting: S01 rests a bid, sells through the
  bids, and its resting bid fills after the sweep. Stop hunting is a
  momentum ignition with the stops as the reaction.
- `counterparty_concentration` in a paired-round-trips session (seed 2):
  two noise traders, N01 and N06, that happened to meet five times.

Pre-publication reads the simulator's news through the measured clock
offset (AG30): every scenario session's simulator records its receipt of the
engine's `session.state` messages, 250 ms ahead of the engine's clock, and
the pin measures that back. Without the observations the detector is
`unsupported` (`CLOCK_OFFSET_UNKNOWN`), tested.

### Reading these numbers

A perfect score on this corpus says the detectors find what the scenarios
plant and leave the four look-alikes alone. It does not say they are precise
in a real classroom. The corpus's patterns are cleanly separated from its
background (scenario actors S01-S03 trade only in their episodes, and noise
traders never cross their own orders), and each look-alike imitates one
pattern at a time. The real-trail scan below is the check that matters for
false positives.

## A real trail: what the detectors find where nothing was planted

The 1.56-million-record slice of the benchmark's overnight simulation
(`docs-design/EduMatcher-Audit-GUI-Benchmark.md`: 23:00-08:31 UTC, 96 AI
traders and market makers, 300 symbols). No preset is manipulative, so every
group here is a false positive in the sense that matters, a benign
shape-match, or (for adverse selection) a real outcome. The scan of all
seventeen detectors takes 245 s.

| Detector | Comparisons | Groups | Escalated | What they are |
|---|---|---|---|---|
| `layering` | 122,320 | 1 | 0 | AI022 on FICO: four levels, 2,361 shares, 84 % cancelled within 5 s, four opposite-side fills. The rule's shape, from an ordinary strategy |
| `churn` | 4,136 | 0 | 0 | |
| `paired_round_trips` | 384,076 | 1 | 0 | Four alternating trades of about 40 shares between two AI traders on CNC in 16 s |
| `circular_ring` | 13,464 | 6 | 0 | Every one is a three-gateway ring through MM01: design §4.2's chance rings with a dominant market maker, held back by the recurrence rule. One member set (AI025, AI060, MM01) rings on two symbols (RCL, SAP); recurrence is counted per symbol, so it does not escalate. Whether it should count across symbols is for the threshold workbench (AG32) |
| `self_trade_smp` | 122,320 | 6 | 0 | AI traders whose own orders meet: self-match prevention working (design §4.2: a prevented match is not an execution) |
| `price_run_reversal` | 122,320 | 39 | 0 | AI traders' aggressive runs of 600 shares or more that move a thin book 8 bp and come back: the design's first caveat (a thin book moves on ordinary size) |
| `momentum_ignition` | 122,320 | 2 | 0 | |
| `stop_hunting` | 122,320 | 0 | 0 | |
| `iceberg_pinging` | 122,320 | 2 | 0 | Three IOC probes of under 100 shares at one price with refills, then a larger order: an ordinary way to work an order against hidden size |
| `breaker_gaming` | 122,320 | 0 | 0 | |
| `auction_steering` | 461,480 | 0 | 0 | |
| `close_window` | 461,480 | 0 | 0 | |
| `liquidity_withdrawal` | 122,320 | 66 | 0 | AI traders pulling 1,000 shares or more of bids or offers seconds before others' flow moves that side 8 bp: risk control in a thin book |
| `counterparty_concentration` | 384,076 | 51 | 0 | Pairs meeting ten times more than the partner's market share predicts, in symbols few gateways trade |
| `adverse_selection` | 122,320 | 26 | 10 | Not false positives but the outcome the detector measures: some AI traders are picked off almost every time (one had 18 of 18 passive fills adverse, median -84 bp). Design §4.2: an outcome, not proof of front-running; the counter-explanations name a stale quoting strategy first |
| `pre_publication` | 0 | - | - | `unsupported`, `CLOCK_OFFSET_UNKNOWN`: this trail predates the simulator's observations, so its news cannot be placed on the engine's clock |
| `lead_lag` | 220,000 | 0 | 0 | 5,000 triples tested (the cap), the rest counted as untested |

Calibration on this trail, recorded so it is not mistaken for a corpus-only
result:

- `self_trade_smp`: 3 within 30 s gave 80 groups, 4 escalated (sweep: 30 s/3:
  80; 10 s/3: 56; 5 s/3: 35; 5 s/4: 19; 2 s/4: 6). Now 4 within 2 s.
- `price_run_reversal`: measured in ticks it gave 240 groups, 12 escalated
  (13 ticks is 0.07 % of a 195 share). Now in basis points, with at least two
  orders (one IOC sweeping levels is not "flow": the `ioc_sweep` look-alike
  tripped it once) and 600 shares (8 bp: 300 shares 183 groups, 8 escalated;
  600: 39, 0. 15 bp: 138/4 and 31/0; 25 bp: 111/2 and 25/0).
- `momentum_ignition`: without a sweep size, 17 groups of sweeps as small as
  36 shares; 200 shares: 2; 400: 1. The scenario's sweep takes at least
  300 shares and two levels.
- `stop_hunting`: one stop and one share gave 53 groups (any aggressor whose
  trade triggers a stop and meets its cascade); two stops and 200 shares: 0.
- `liquidity_withdrawal`: withdrawal on either side gave 271 groups, 6
  escalated; only the side the stress then hits: 600 shares and 5 bp: 159
  (6 escalated), 600/8: 140 (4), 1,000/5: 78 (0), 1,000/8: 66 (0). Now
  1,000 shares and 8 bp; the scenario withdraws 1,500 and pushes 6 ticks.
- `counterparty_concentration`: "the partner's market share under 30 %"
  gave 764 groups, 34 escalated (in a symbol five gateways trade, everyone
  passes). Now a lift over the partner's share: 3: 571 (10 escalated); 5:
  185 (0); 10: 51 (0). Trades against one resting order count once (the
  `iceberg_pinging` sessions tripped it: S01's probes all meet S03's one
  iceberg), and a pair is one key, not two.
- `adverse_selection`: judged within a 60-second run, every market maker on
  the bid side of a sweep looked adversely selected (308 groups, 130
  escalated). Now the gateway's adverse share over the whole scope against
  the cohort's: 80 % and 3 fills: 134 (50); 80/5: 80 (36); 90/3: 67 (18);
  90/5: 26 (10). The remaining escalations are real outcomes (above).
- `lead_lag`: every trade as an occurrence, against every other symbol, did
  not finish within 23 minutes on this trail (about 10^9 lookups). Now only
  the gateway's aggressive trades, and at most 5,000 triples tested, those
  with the most occurrences first: 22 s.

On the real trail a reviewer would see 200 candidates in 9.5 hours of a
96-gateway market, each with its declared counter-explanations. Ten are
escalated, all of them adverse-selection outcomes of participants who are
picked off repeatedly; nothing else escalates.

## AG33: the release run

The corpus was evaluated again at the end of R2, with the code as shipped
(AG32 added the ring's `path` input; nothing else in a rule changed):
84 sessions, the same results as above, recall 1.00 for all seventeen
detectors and escalated precision 1.00 wherever anything escalated.
`tools/detector_eval.py` now also reports each look-alike on its own
(`look_alikes`): across their 16 sessions the four look-alikes raised
**no** candidate of any detector, and every rule completed. The real slice,
scanned again with the benchmark tool, gives the same 200 groups and 10
escalations as AG30, in 266 s at a 306 MiB peak.

The release-facing version of this record, with these tables, is the
operator guide chapter "Behavioural detectors: what they find"
(`docs/books/operator-guide/part-6-observe-and-recover/095-behavioural-detectors.md`).
