# Audit GUI behavioural detectors: precision and recall (R2)

Design §4.4 requires every detector version to be run against the labelled
scenario corpus, with precision and recall reported per scenario and
look-alike at the shipped profile, and the episode-time error. This is that
record. AG28 covers detectors A; AG29 and AG30 add theirs here.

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

## The corpus

`pm-sim-scenarios`, every scenario (17 patterns and 4 benign look-alikes)
at seeds 0-3 with a 10-minute continuous phase: 84 sessions, each about
17,500 records, each with two labelled episodes of its pattern (one for
`close_window` and `breaker_gaming`). Each session was pinned, prepared by
the Audit GUI worker and scanned with the profile.

## Results: detectors A (AG28)

| Detector | Labels | Found | Recall | Groups | Precision | Escalated (precision) | False positives: look-alikes / other patterns / own background | Time error (median) |
|---|---|---|---|---|---|---|---|---|
| `layering` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.9 s |
| `churn` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.9 s |
| `paired_round_trips` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.2 s |
| `circular_ring` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 8.2 s |
| `self_trade_smp` | 8 | 8 | 1.00 | 8 | 1.00 | 8 (1.00) | 0 / 0 / 0 | 5.3 s |

Comparisons made over the 84 sessions: layering 33,216; churn 16,136;
paired round trips 99,009; circular ring 5,204; self-trade/SMP 33,216.

The time error is where the candidate group starts (its window's start)
against the labelled episode's start: it is bounded by the 30-second window,
not by the detection.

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
group here is a false positive in the sense that matters, or a benign
shape-match. The scan takes 43 s.

| Detector | Comparisons | Groups | Escalated | What they are |
|---|---|---|---|---|
| `layering` | 17,897 | 1 | 0 | AI022 on FICO: four levels, 2,361 shares, 84 % cancelled within 5 s, four opposite-side fills. The rule's shape, from an ordinary strategy |
| `churn` | 4,136 | 0 | 0 | |
| `paired_round_trips` | 56,275 | 1 | 0 | Four alternating trades of about 40 shares between two AI traders on CNC in 16 s |
| `circular_ring` | 1,976 | 6 | 0 | Every one is a three-gateway ring through MM01: design §4.2's chance rings with a dominant market maker, held back by the recurrence rule. One member set (AI025, AI060, MM01) rings on two symbols (RCL, SAP); recurrence is counted per symbol, so it does not escalate. Whether it should count across symbols is for the threshold workbench (AG32) |
| `self_trade_smp` | 17,897 | 6 | 0 | AI traders whose own orders meet: self-match prevention working (design §4.2: a prevented match is not an execution) |

With the first threshold for `self_trade_smp` (3 within 30 s) the same trail
gave 80 groups, 4 of them escalated: AI traders hit their own resting orders
routinely. The scenario's cluster is four within about 0.1 s, so the span was
tightened to 2 s and the count to 4 (sweep on this trail: 30 s/3: 80; 10 s/3:
56; 5 s/3: 35; 5 s/4: 19; 2 s/4: 6). That is calibration on real benign data
as well as on the corpus, recorded here so it is not mistaken for a
corpus-only result.

Nothing escalates on the real trail: a reviewer would see 14 unescalated
candidates in 9.5 hours of a 96-gateway market, each with its declared
counter-explanations.
