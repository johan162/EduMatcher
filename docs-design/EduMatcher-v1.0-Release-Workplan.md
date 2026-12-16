# EduMatcher v1.0.0 — release workplan (2026-12-16)

Status: planned 2026-12-16 from 0.91.1 (`031401b84` + docs). Decisions
R-D1–R-D8 taken by Johan on 2026-12-16. No WP started.

## 1. Where 1.0.0 starts from

- **Runtime reviewed**: the November 2026 review series covers the engine,
  messaging, audit, stats, EOD, clearing, index, scheduler, monitor, log
  server, MM bot, config tools, all gateways and the ALF console. Since
  then models (CR02), admin/opctl (CR03), new-symbol (CR04), audit
  replay (CR01) and the AI sim (CR13) have also been reviewed
  (`EduMatcher-Remaining-Component-Reviews-Workplan.md`).
- **Soak-verified**: wp24 (Midnight workplan §23) ran 53/53 across
  midnight, an engine restart held down 65 s and a pm-market-sim restart.
  Every fix from X62 to X85 is confirmed live.
- **Release process**: `scripts/mkrelease.sh` still squashes develop into
  main and merges main back (`:345`, `:397`). The clean-history plan
  (`EduMatcher-v1.0-Clean-History-Plan.md`, D1–D4) is dry-run verified
  but has not been carried out.
- **Checked against the code and already fixed** (dropped from this
  plan): ai_trader keeps a cancel refused with RATE_LIMITED pending
  (`ai_trader/orders.py:143`), and the engine's weekly schedule no longer
  uses the host's `datetime.now()`.

## 2. Decisions (Johan, 2026-12-16)

| # | Question | Decision |
|---|---|---|
| R-D1 | Clean-history reset for 1.0.0? | **Yes, as planned** (Clean-History plan D1–D4). Fix `mkrelease.sh` first and re-run the dry run |
| R-D2 | Component reviews before 1.0.0 | **CR05 (config loading), CR06 (dash-gui), CR07 (config-gui).** CR08–CR12 and CR14–CR18 go to 1.x |
| R-D3 | L039: engine position and orders queries carry no requester | **Document for 1.0**: the operator guide states that the engine's ports are internal and must not be exposed. Fix in 1.x |
| R-D4 | Release gate | **v1.0.0rc1 image soak**: 7 h, engine kill, 53/53 plus criteria; full docs/PDF build; Quick Start on the rc package |
| R-D5 | Review decisions recorded "as recommended, to confirm" | **Confirm all as done** (models Q1–Q4, opctl Q1–Q5, admin Q2–Q3, new-symbol Q1–Q2, audit replay Q1–Q4, API gateway Q4) |
| R-D6 | L043: inbound coercion rounds or truncates instead of refusing | **Fix before 1.0**: a wire-contract change costs least before 1.0 |
| R-D7 | Documentation before 1.0 | Fix the stale quiz `book_refs`; re-run training chapters 01–05 and 08–15; draft 1.0 release notes. The exchange-intro PDF build is **not** required |
| R-D8 | Midnight D16: close the soak series | **Closed.** The next soak is the rc1 soak |

Stays in 1.x: L020/WP-FL21 (corporate actions), L041 (collar without
a reference price), L039's fix, CR08–CR12, CR14–CR18, and MU's L3 loop
(Midnight D14, AI-sim tuning).

## 3. Work packages, in order

| # | WP | What | Exit | Status |
|---|---|---|---|---|
| 1 | WP-REL01 | Confirm the R-D5 decisions in each review document and in memory. Text only | Every "(confirm)" is replaced by "confirmed 2026-12-16" | ☐ |
| 2 | WP-REL02 | L043, test-first: the price-level orders filter refuses an off-grid price; an amend's qty must be an integer; the generated `from_dict` refuses non-integral ticks (msgen template plus regeneration) | Tests that fail today pass; full suite; `make _check`; reference manual reject codes updated | ☐ |
| 3 | WP-REL03 | CR05 review: `config.py`, `config_include.py`, `config_artifact.py`, `config_coerce.py`, `config_deploy.py` (component-review skill), then its WPs | Review document plus all WPs done | ☐ |
| 4 | WP-REL04 | CR06 review: dash-gui, then its WPs | as above | ☐ |
| 5 | WP-REL05 | CR07 review: config-gui (writes pm-config-deploy's input), then its WPs | as above | ☐ |
| 6 | WP-REL06 | L039 for 1.0: a security passage in the operator guide (which ports are internal, that gateways enforce authentication, the engine trusts its PUSH socket); For-Later L039 row → "Documented for 1.0; fix 1.x" | Guide text checked against `engine/main.py`'s request handlers | ☐ |
| 7 | WP-REL07 | Quiz: re-map every question's `book_refs` to the split operator-guide paths; quizgen validation for refs that resolve to nothing | 0 unresolved refs; a test that fails on a dangling ref | ☐ |
| 8 | WP-REL08 | Re-run training guide chapters 01–05 and 08–15 against the current code (container run, as the 2026-11-19 pass did) | Every command runs as printed; doc fixes recorded in the training review | ☐ |
| 9 | WP-REL09 | `mkrelease.sh`: D3 (`--no-ff` merge to main, `--ff-only` back to develop) and the plan's §2.4 (tag message from the CHANGELOG section, one coverage threshold equal to CI's 85, help/WORKFLOW text); re-run the Clean-History plan's §6 dry run in a throwaway clone | Two simulated release cycles leave main == develop, `0 0` | ☐ |
| 10 | WP-REL10 | 1.0.0 release notes draft (what 1.0 contains, supported deployment, known 1.x items incl. L039). CHANGELOG stays Johan's | Draft ready for Johan to edit | ☐ |
| 11 | WP-REL11 | rc gate: version 1.0.0rc1 (Johan commits and tags), image `tools/soak/build-image.sh rc1`, 7 h soak with an engine kill (criteria as §22 of the Midnight workplan, without the market-sim items), full docs/PDF build, Quick Start on the rc package | 53/53 + 6 INFO, criteria met, docs build clean | ☐ |
| 12 | WP-REL12 | 1.0.0: version bump, then the Clean-History plan §4 reset, run by Johan (force-push, tag/release deletion), then `mkrelease.sh` | Clean-History §5 checks all pass | ☐ |

WP-REL01, 02, 06, 07 and 10 are small and independent. WP-REL03–05 are
the long pole (a review plus its WPs each). WP-REL08 needs the host
free. WP-REL11 needs every earlier WP committed. WP-REL12 changes GitHub
and is run by Johan.
