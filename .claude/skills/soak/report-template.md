# Writing up and presenting a soak analysis

The analysis goes into the workplan that planned the soak, as a numbered
section. The chat gets a short hand-over. Models to match: Midnight workplan
§13 (wp20) and §15 (wp21).

## The workplan section

```markdown
## N. The wpNN soak — analysed YYYY-MM-DD

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:<version>-wpNN`, commit `<sha>` (which WPs are in it, which not) |
| Run | start → stop (local time), as planned in §M; forensics until HH:MM |
| Restarts | what was killed when, and when it was back (from H6) |
| Health | processes at the end, feed gaps, loss counters (B7, A5) |
| Forensics | **P PASS, F FAIL** (list); with the oracle fixes of §N.2: P'/53 judged *(repro)* |

### N.1 The pass criteria of §M

| Criterion | Result |
|---|---|
| (each criterion as planned) | **the number**, against the previous run, and met / **not met** with one line why |

### N.2 Xnn — <one-line statement of the defect>

What is wrong and why, with evidence:
- a sample followed through the stores (a small table of times or values);
- `file.py:line` for the code at fault;
- the consequence in numbers.

Say whether the engine or the oracle (forensics) is at fault. Mark each
claim *(repro)*, *(measured)* or by inspection.

### N.3 … (one subsection per finding; oracle bugs and product bugs apart)

### N.x Observations

Things that are not defects but worth knowing, each with its number against
the previous run: load, lags, expected noise, a changed mix.

### N.y Decisions (open)

| # | Question | Recommendation |
|---|---|---|

### N.z Work packages (proposed)

| WP | Fixes | Kind | Tests (fail today) |
|---|---|---|---|
```

Also:
- update the workplan's Status line;
- add one line to the soak's project memory (what the run showed, what is
  open), and keep its MEMORY.md index line current.

## Rules for the write-up

- **Numbers, not adjectives.** "650 (wp20: 1 342)", not "fewer". Every number
  comes from a query or a script you ran; keep the scripts in the
  scratchpad until the analysis is accepted.
- **Always against the previous run**, with the reason for a change, or
  "not attributed" when it is unknown (for example a daytime run on a
  shared host).
- **A criterion that is not met says so in bold**, with its mechanism.
  Propose a better criterion when the old one was wrong, as D5 did for wp21.
- **Engine bug or oracle bug, stated for every FAIL.** Before a FAIL becomes
  a product finding, reproduce it, and show the oracle is right on that
  sample.
- **Distinguish measured from inferred.** If you estimate something (for
  example the AI's view lag from collar refusals), say how, and propose the
  metric that would measure it.
- **Correct earlier sections openly.** When later work shows an earlier
  number was wrong, fix it in place with a note ("corrected during WP-…:
  first given as …").

## The chat hand-over

Keep it short; the findings live in the workplan. In order:

1. **The verdict in one sentence**: e.g. "The restart fixes held; forensics
   52/53, and the one FAIL is an oracle bug (53/53 with its fix)."
2. **The criteria table** (criterion, result, met or not).
3. **Findings**, one or two lines each, with their headline number and
   whether it is the engine or the oracle.
4. **Decisions needed**, each with a recommendation.
5. **Proposed WPs**, as a short list.
6. Where it is written (`docs-design/...md §N`), and a proposed commit
   message ending with the attribution lines from the system reminder.
   Never commit.
