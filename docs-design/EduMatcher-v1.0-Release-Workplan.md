# EduMatcher v1.0.0 — release workplan (2026-12-16)

Status: planned 2026-12-16 from 0.91.1 (`031401b84` + docs). Decisions
R-D1–R-D8 decision on 2026-12-16. WP-REL01–WP-REL08 done
2026-12-16 (WP-REL08 uncommitted, §4).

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
  (`EduMatcher-v1.0-Clean-History-Plan.md`, D1–D8) was reviewed and
  re-rehearsed on 2026-12-16 (its §7, 14 findings fixed) but has not
  been carried out.
- **Checked against the code and already fixed** (dropped from this
  plan): ai_trader keeps a cancel refused with RATE_LIMITED pending
  (`ai_trader/orders.py:143`), and the engine's weekly schedule no longer
  uses the host's `datetime.now()`.

## 2. Decisions (2026-12-16)

| # | Question | Decision |
|---|---|---|
| R-D1 | Clean-history reset for 1.0.0? | **Yes, as planned** (Clean-History plan D1–D4). Fix `mkrelease.sh` first and re-run the dry run |
| R-D2 | Component reviews before 1.0.0 | **CR05 (config loading), CR06 (dash-gui), CR07 (config-gui).** CR08–CR12 and CR14–CR18 go to 1.x |
| R-D3 | L039: engine position and orders queries carry no requester | **Document for 1.0**: the operator guide states that the engine's ports are internal and must not be exposed. Fix in 1.x |
| R-D4 | Release gate | **v1.0.0rc1 image soak** (rc2 since R-D9): 7 h, engine kill, 53/53 plus criteria; full docs/PDF build; Quick Start on the rc package |
| R-D5 | Review decisions recorded "as recommended, to confirm" | **Confirm all as done** (models Q1–Q4, opctl Q1–Q5, admin Q2–Q3, new-symbol Q1–Q2, audit replay Q1–Q4, API gateway Q4) |
| R-D6 | L043: inbound coercion rounds or truncates instead of refusing | **Fix before 1.0**: a wire-contract change costs least before 1.0 |
| R-D7 | Documentation before 1.0 | Fix the stale quiz `book_refs`; re-run training chapters 01–05 and 08–15; draft 1.0 release notes. The exchange-intro PDF build is **not** required |
| R-D8 | Midnight D16: close the soak series | **Closed.** The next soak is the rc1 soak |
| R-D9 | (2026-12-19) Try the release process before the reset? | **Yes.** Release 1.0.0rc1 on the current history with the WP-REL09 scripts (CI, TestPyPI, GHCR without `latest`, GitHub pre-release). The reset then starts from 1.0.0rc1, and **1.0.0rc2** is the first release of the new history, since TestPyPI never accepts 1.0.0rc1 again. The rc gate soak runs on rc2 |

Stays in 1.x: L020/WP-FL21 (corporate actions), L041 (collar without
a reference price), L039's fix, CR08–CR12, CR14–CR18, and MU's L3 loop
(Midnight D14, AI-sim tuning).

The clean-history review on 2026-12-16 added the Clean-History plan's
D5–D8: coverage 85 everywhere, miquiz 0.4.2 after the reset, the 0.x
CHANGELOG entries kept, and the reset before rc1. That reorders WP-REL11
and WP-REL12.

## 3. Work packages, in order

| # | WP | What | Exit | Status |
|---|---|---|---|---|
| 1 | WP-REL01 | Confirm the R-D5 decisions in each review document and in memory. Text only | Every "(confirm)" is replaced by "confirmed 2026-12-16" | ☑ 2026-12-16 |
| 2 | WP-REL02 | L043, test-first: the price-level orders filter refuses an off-grid price; an amend's qty must be an integer; the generated `from_dict` refuses non-integral ticks (msgen template plus regeneration) | Tests that fail today pass; full suite; `make _check`; reference manual reject codes updated | ☑ 2026-12-16 |
| 3 | WP-REL03 | CR05 review: `config.py`, `config_include.py`, `config_artifact.py`, `config_coerce.py`, `config_deploy.py` (component-review skill), then its WPs | Review document plus all WPs done | ☑ 2026-12-16 |
| 4 | WP-REL04 | CR06 review: dash-gui, then its WPs | as above | ☑ 2026-12-16 |
| 5 | WP-REL05 | CR07 review: config-gui (writes pm-config-deploy's input), then its WPs | as above | ☑ 2026-12-16 |
| 6 | WP-REL06 | L039 for 1.0: a security passage in the operator guide (which ports are internal, that gateways enforce authentication, the engine trusts its PUSH socket); For-Later L039 row → "Documented for 1.0; fix 1.x" | Guide text checked against `engine/main.py`'s request handlers | ☑ 2026-12-16 |
| 7 | WP-REL07 | Quiz: re-map every question's `book_refs` to the split operator-guide paths; quizgen validation for refs that resolve to nothing | 0 unresolved refs; a test that fails on a dangling ref | ☑ 2026-12-16 |
| 8 | WP-REL08 | Re-run training guide chapters 01–05 and 08–15 against the current code (container run, as the 2026-11-19 pass did) | Every command runs as printed; doc fixes recorded in the training review | ☑ 2026-12-16 |
| 9 | WP-REL09 | Clean-History plan §3 R1–R10, test-first: `mkrelease.sh` D3 (`--no-ff` merge to main, R2 "nothing to release" guard after the fetch, `--ff-only` back); tag message from the CHANGELOG section with `--cleanup=verbatim`; exact tag-exists check; coverage 85 in `ci.yml`, `Makefile`, `mkbld.sh`, `mkrelease.sh` (D5); help, WORKFLOW and Phase 5 text; `mkghrelease.sh` `describe --match 'v[0-9]*'`; `test_mkrelease.py`; the release-process chapter | R9's tests fail first, then pass. The modified `mkrelease.sh` itself, run twice against a throwaway bare remote (`gh` stubbed on PATH, `.venv` symlinked, `dist/` present), leaves main == develop, `0 0`, with `###` headings in the tag. Full suite, `make _check` | ☑ |
| 10 | WP-REL10 | 1.0.0 release notes draft (what 1.0 contains, supported deployment, known 1.x items incl. L039). CHANGELOG stays | Draft ready to edit | ☑ 2026-12-19 |
| 10b | WP-REL10b | R-D9: 1.0.0rc1 on the current history by the normal routine: bump and `## [v1.0.0rc1]` entry (prepared), `mkbld.sh --intro`, commit, push `develop`, `mkrelease.sh major --dry-run`, `mkrelease.sh major`, `mkghrelease.sh` (suggested `--no-web-upload`, so the public site keeps 0.93.0). Run, `main == develop`, `0 0`; tag message with `###` headings; GitHub pre-release; TestPyPI 1.0.0rc1; GHCR `1.0.0rc1` on all images and `latest` still 0.93.0; `install.sh --version 1.0.0rc1` starts | ☑ 2026-12-20 |
| 11 | WP-REL11 | Clean-History plan §4 steps 0–13, run manually; reset to one root commit (the version on `develop` then: 1.0.0rc1 after WP-REL10b), bump and release **1.0.0rc2** as the first release of the new history (R-D9) (TestPyPI, images without `latest`), flatten gh-pages, rulesets, local cleanup, then miquiz 0.4.2 (D6, D8) | Clean-History §5 "after rc2" checks all pass; the miquiz installer finds `miquiz-v0.4.2` | ☑ 2026-12-20 |
| 12 | WP-REL12 | rc gate on 1.0.0rc2: image `tools/soak/build-image.sh rc2` from the rc2 commit, 7 h soak with an engine kill (criteria as §22 of the Midnight workplan, without the market-sim items, plus the audit part compression criteria of §28 as corrected in §29.1: each closed part compressed within 30 s except the part closed at midnight, which the day archive reads plain; at most one plain part per sample; `audit.parts_compressed` equal to the parts closed less one per day archived; `audit.archive_errors` 0; one day archive per midnight with its manifest entry; `pm-audit-cli verify` passes after the stop; disk use within the compressed parts, `audit.log` and two plain parts, and during the midnight merge within the free-space rule of the operator book's "Day parts and archives"), full docs/PDF build, Quick Start on the TestPyPI package (rc2). Then 1.0.0 by the normal routine (bump, CHANGELOG, `mkbld.sh`, commit, `mkrelease.sh major`, `mkghrelease.sh`) | 53/53 + 6 INFO, criteria met, docs build clean; Clean-History §5 "after 1.0.0" checks pass | ☐ |
| 13 | WP-REL13 | Company database for every setup (added 2026-12-20). `pm-setup` builds `<DATA_DIR>/companies.db` whenever it is missing, for every configuration and with `--no-config` (decided 2026-12-21: predictable, and every bundled example's symbols have a profile); never replaced, `--force` included. The entrypoint's own s300-only build step goes, because the container runs `pm-setup` on every start; docs: *AI Traders* "A Complete Set-up by Hand" (step text and data-directory table), the Quick Start's "A Market That Trades Itself" (Step 4), the reference manual's `pm-setup` and `pm-compdb-cli` sections, the `pm-help` entry. Test-first: `tests/test_setup_cmd_company_db.py` | The new tests fail before the `setup_cmd.py` change and pass after; the entrypoint tests pass; full suite and `make _check` after the soak; `mkdocs build --strict`; an image built after the commit builds `companies.db` at a first start (`podman run` on an empty data volume). Before the 1.0.0 bump in WP-REL12 | ☑ 2026-12-21 |
| 14 | WP-REL14 | X86 (rc2 soak §6.2), test-first: the forensics replay ends an OCO pair whose leg the uncross cancels by SMP before the stops run; the three mypy 2.5.0 findings of the dependency bump (`bc303ba`) | The test fails first, then passes; the replay's checks (C7, D1–D11) pass on `~/soaks/rc2-runs/300`; full suite; `make _check`. Then the re-soak (R-D11) | ☑ 2026-12-21 |
| 15 | WP-REL15 | Docs: copy-on-write off for the data directory on btrfs (§9.4) | `mkdocs build --strict` | ☑ 2026-12-21 |
| 16 | WP-REL16 | `tools/soak/run.sh` turns btrfs copy-on-write off for the run root (§9.4) | `lsattr -d` shows `C` on a fresh root | ☑ 2026-12-21 |
| 17 | WP-REL17 | Disk syncs off the recorders' receive threads: `WalCheckpointer` for pm-stats and pm-clearing, a sync thread for pm-audit (§9.4) | Test-first; full suite; `make _check`; then the re-soak | ☑ 2026-12-21 |
| 18 | WP-REL18 | X88 (§11.3): the AI trader's collar clamp falls back to the engine's band when its shrunk bands do not overlap | Test-first; full suite; `make _check` | ☑ 2026-12-22 |
| 19 | WP-REL19 | R-D15 (b): investigate the stats WAL peak and the slower opens (§11.5) | Causes measured, §12 written | ☑ 2026-12-22 |
| 22 | WP-REL22 | §12.1: `WalCheckpointer`'s idle interval 1 s → 0.2 s, so an opening burst is caught before frames pile up | Test-first; full suite; `make _check`; before WP-REL21 | ☑ 2026-12-22 |
| 20 | WP-REL20 | X87 (§11.3, case study), scope per R-D18, test-first with a scenario test of the HMC sequence | Test-first; full suite; `make _check`; docs | ☑ 2026-12-22 |
| 21 | WP-REL21 | Re-soak after WP-REL18–20 | As §10 | ☑ 2026-12-22 (§14: 53+6, all met but the stats WAL, X89) |
| 23 | WP-REL23 | X89 (§14.3): pm-mm-bot takes its band from the symbols reply at start, per R-D21 | Test-first; full suite; `make _check`; docs | ☑ 2026-12-22 |
| 24 | WP-REL24 | L050's second case; Known limitations text (§15.3, §15.4) | Text only | ☑ 2026-12-22 |
| 25 | WP-REL25 | R-D20: WAL frame gauge + `journal_size_limit` (§15.3) | Test-first; full suite; `make _check`; docs | ☑ 2026-12-22 |
| 26 | WP-REL26 | R-D22: closing prints do not trigger stops (§15.3) | Test-first; oracle; full suite; docs | ☑ 2026-12-22 |
| 27 | WP-REL27 | R-D25: one-shot start-up messages check (§15.3) | Finding table; fix WP if needed | ☑ 2026-12-22 |
| 28 | WP-REL28 | R6: `engine.queue_ms_p99` threshold (§15.3) | Test-first; full suite; docs | ☑ 2026-12-22 |
| 29 | WP-REL29 | Recurring soak checks into `verdict.py` (§15.3) | Reproduces §14 on rel21 | ☑ 2026-12-22 |
| 30 | WP-REL30 | Final soak across midnight on the tag commit (§15.3; planned §16, analysed §17: 53 + 6 INFO, every §16 criterion met; R-D28–R-D30 open) | As §13/§14 | ☑ 2026-12-23 |
| 31 | WP-REL31 | R-D28/R-D29: For-Later rows L052, L053, text only (§17.4) | Rows and sections written | ☑ 2026-12-23 |
| 32 | WP-REL32 | L049: an explicit `EDUMATCHER_DATA_DIR` is never replaced by `./data` (§18) | Test-first; full suite; `make _check`; docs | ☑ 2026-12-23 |
| 33 | WP-REL33 | L020: exchange-side corporate actions, design first, the command surface fixed before 1.0.0; implementation in 1.1.0 (§18, R-D31 (b)) | Design doc decided; then the WPs it names | ☑ 2026-12-23 part 1 (design decided: Q0–Q13 as recommended); part 2 in 1.1.0 |
| 34 | WP-REL34 | After Q0 (c): `pm-index-admin-cli split` and `dividend` removed (§18.1) | Test-first; full suite; `make _check`; docs | ☑ 2026-12-23 |
| 35 | WP-REL35 | After Q11–Q13: forward-compatibility rules in ALF, CALF, RALF, drop copy and BALF; our clients tested against them; positions that change without a fill (§18.1) | Tests; full suite; docs | ☑ 2026-12-23 |
| 36 | WP-REL36 | A final soak on the new tag commit, as §16 (§18.1; planned §19, analysed §20: 53 + 6, every criterion met) | As §16 | ☑ 2026-12-23 |
| 37 | WP-REL37 | A regression soak on `1bbb3f0`, after the For-Later fixes L047, L048 and L051 changed pm-mm-bot (planned §21, analysed §22: 53 + 6, every criterion met) | As §16 | ☑ 2026-12-24 |

WP-REL01, 02, 06, 07 and 10 are small and independent. WP-REL03–05 are
the long pole (a review plus its WPs each). WP-REL08 needs the host
free. WP-REL11 needs every earlier WP committed (the root commit is the
tree of `develop` at that moment), changes GitHub and is run manually
WP-REL12 needs the host free for the soak.

WP-REL13 was added on 2026-12-20, while the rc2 soak ran: a pipx setup of
the simulation, and any setup but the container's s300-sim, had no company database (the Company tab and
`GET /companies/{symbol}` answered 503 `COMPANY_DB_UNAVAILABLE`), because only
the container's entrypoint built it. It changes code after rc2, so 1.0.0
differs from rc2 there; the change is `pm-setup` and the entrypoint only, and
its verification runs after the soak's forensics end.

## 4. Outcomes

**WP-REL01 (2026-12-16).** Each R-D5 decision now reads "confirmed 
2026-12-16 (v1.0 release plan R-D5)": the Models review (status, §7), the
Opctl review (status, §7, and WP-OPC's entrypoint change, which tolerates a
`pm-opctl-cli start` exit 1), the Admin Commands review (status, §7), the
New-Symbol review (status, §7), the Audit Replay review (status) and the API
Gateway review (status, §7 Q4 and the WP-AGW05 outcome: an unanswered role
lookup is `503 ENGINE_UNAVAILABLE`). The CR01–CR04 rows of the Remaining
Component Reviews workplan say the same; CR01's row still said "WP-RPL01–10
open, Q1–Q4 pending" and now records them done. Project memory follows.
Left as they were, because R-D5 does not name them: the Log Server review's
two WP-LOG05 choices "to confirm" and the Audit GUI workplan's AGF136–141,
AGF164–167, AGF170/171/173 and AGF178/181.

**WP-REL02 (2026-12-16).** L043 fixed, test-first. 14 new tests; 10 failed
first, each for the reason L043 gives (an amend of `qty` 10.7 was
acknowledged as 10, `qty` inf raised `OverflowError` out of the handler, an
off-grid filter answered with a neighbouring level, a non-numeric filter
raised `ValueError` out of the handler, `from_dict` truncated 15000.5 and
raised a bare `OverflowError`/`ValueError` on inf/nan).

- `Engine._handle_amend` refuses a float `qty` with a fractional part, inf
  and nan with `INVALID_VALUE` "Amend quantity must be an integer". A whole
  float (`80.0`) and an integer string still amend.
- `Engine._handle_price_level_orders_request` converts the filter with
  `to_ticks_exact`: an off-grid price is answered `rejected=true` with the
  `TickViolation` text, a non-number with "Price filter is not a number".
- `models/generated/_runtime.py` gains `as_ticks`, which raises
  `MessageValidationError` for a fractional or non-finite tick count;
  msgen's `_COERCE["ticks"]` is `_as_ticks`, so every generated `from_dict`
  and `make_*_unchecked` uses it. Its `_dict_entry` learnt black's
  three-line conditional, which the longer call needed in `order.py`.
  Cost: +18 ns per tick field (`as_ticks` 50 ns against `int` 32 ns;
  `OrderNew.from_dict` 3.8 µs).
- Docs: the spec's price filter and reply text (message reference
  regenerated), the reference manual's `INVALID_VALUE` row, the generator
  design §5.1.1 and the message-generation chapter (`from_dict` refuses only
  fractional ticks). For-Later L043 → Fixed.
- Not changed: `int` fields other than `ticks` (quantities, `ts_ns`) still
  coerce with `int()` in `from_dict`; L043 and this WP name tick counts
  only. Extending it to every `int` field is a separate decision.

`make _check` clean; full suite 17 710 passed, 2 skipped.

**WP-REL03 (2026-12-16).** CR05 reviewed:
`reviews/EduMatcher-Config-Loading-Review-2026-12.md`. One High: the
compiled artifact copied every API key in plaintext and was written `0644`
even when `api_keys.yaml` was `0600`. 
- the artifact and the installed YAML now follow the most private source
  file;
- unreadable and non-UTF-8 sources and artifacts give one-line errors, and
  a Latin-1 byte in the authored YAML no longer stops nine processes from
  starting;
- an artifact without a digest is refused, and port variables are checked;
- seven more processes report their configuration;
- pm-engine's start-up artifact reads drop from 1.34 s to 51 ms, and
  `compile_config` from 2.68 s to 0.35 s at s300.

New For-Later L046 (store key digests, 1.x). Full suite 17 744 passed,
2 skipped.

**WP-REL04 (2026-12-16).** CR06 reviewed:
`reviews/EduMatcher-Dash-GUI-Review-2026-12.md`. 
WP-DSH01–04 are done:
- The Participants row's lanes now come from a new `/api/connections`:
  every connection event in the range plus each participant's state at its
  start. Before, they came from the newest 1 000 events, and on a week of
  soak-like data all 301 lanes were wrong.
- Rate charts say "per hour" when their bars are hourly.
- Tabs share the bridge's history answers for 10 s. Three tabs' 7-day load
  takes 2.7 s, against 7.6 s before.

New For-Later L047 (the shared LALF client). `npm test` 523 passed.

**WP-REL05 (2026-12-16).** CR07 reviewed:
`reviews/EduMatcher-Config-GUI-Review-2026-12.md`.
- **Round trip.** Importing and re-exporting all 32 example configurations
  changes no compiled value.
- **WP-CGU01.** Import now reads quoted numbers as the engine does. Before,
  opening a file and saving it unchanged replaced 7 / 250 / 2 with 0.5 / 20 /
  1. It also notes every value it cannot read.
- **WP-CGU02.** A port collision and an API key for an unknown participant
  now block Download. pm-cverifier treats both as errors (M018, M022), so
  `pm-config-deploy` refused the downloaded file.
- **WP-CGU03.** Verify lists pm-cverifier's errors and warnings, and says
  whether deploy will accept the file.

No decisions were needed. `npm test` 228 passed.

**WP-REL06 (2026-12-16).** A new section, "Network exposure and trust", in
`operator-setup/part-3-run/010-running-the-exchange.md`.

- **Internal ports.** It lists the ports that must stay internal (engine
  5555–5557, index, sim, health sockets, pm-monitor), with the variable that
  binds each one, all defaulting to loopback.
- **Why.** The engine trusts its command socket:
  - `_handle_gateway_connect` checks only that the id is configured, with
    no secret, so a sender can act as the ADMIN participant;
  - `_handle_session_transition` checks no sender at all;
  - `_handle_orders_request` and `_handle_position_request` answer for any
    participant (L039).
- **Client-facing ports.** It says what each listener checks, from each
  gateway's logon code:
  - ALF and BALF: a configured id, no password;
  - CALF: nothing;
  - RALF: a role the client names itself;
  - the drop-copy gateway: an unchecked id;
  - the log server: nothing;
  - pm-api-gwy: an API key, the only secret.

R-D3's wording "gateways enforce authentication" holds only for
pm-api-gwy, and the passage says so. The architecture overview's matching
claim ("authenticate remote clients against the `participants` allowlist
and its keys") now says the same. For-Later L039 → "Documented for 1.0; fix
1.x". `mkdocs build` clean, and the ALF row's table pipe was checked in the
rendered HTML.

**WP-REL07 (2026-12-16).** There was nothing to re-map. The question bank
(`docs-exchange-intro/knowledge-check/question-bank/questions.json`, 514
questions) refers only to chapters of the exchange-intro book, not to the
operator guide that was split. Its 48 distinct refs all resolve under
`docs-exchange-intro/src/`; the memory note that suggested otherwise was a
"check" that is now done.

The validation half is done, test-first:
- `quizgen.Bank.dangling_refs(book_root)`, and `main()` refuses such a bank
  with exit 2 and one line per question and ref, as it does for an undefined
  conventions box. The fixture's `book_refs` now name a real chapter.
- `tests/test_quiz_book_refs.py` in the main suite checks the real bank on
  every run. The bank's own tests run in miquiz's CI only when the bank
  changes, and a renamed chapter would not trigger them.
- The quizgen README says so.

Tests: the CLI and `dangling_refs` tests and the main-suite test failed
first (no check); question-bank tests 22 passed, 7 skipped (they need the
decrypted answers); full suite 17 745 passed; `make _check` clean.


**WP-REL08 (2026-12-16).** Chapters 01–05 and 08–15 re-run in a container,
every command typed as printed; results in the training review §7. Three
passages fixed:
- ch. 11 Ex. 8: the AAPL sells at 152/153 were refused by the collars that
  Ex. 4 leaves; now 163/164;
- ch. 11: `clear --state` refuses while processes run (the text said it only
  warns);
- ch. 10 Ex. 13B: the expiry names `Leg 0 (AAPL)`.

Product nits noticed and recorded, not changed: raw floats in the
clearing/stats CLIs, `-0.00`, and the `pm-market-sim --status` broken pipe.

**WP-REL09 (2026-12-19).** Clean-History plan §3 R1–R10 done, test-first.
`tests/test_mkrelease.py` gains three tests that run the whole
`mkrelease.sh` against a bare remote with `poetry` and `gh` stubs: two
release cycles end with one SHA for `main`, `develop` and both remotes and
`0 0`, with a `miquiz-v1.0.0` tag present before `v1.0.0`; the tag message
keeps the CHANGELOG `###` headings, backticks and `$`; "nothing to release"
stops with no push and no tag. Against the old script they failed for the
reasons R9 names (two SHAs after squash, boilerplate tag message), and the
existing sync tests failed on the moved marker.

- `mkrelease.sh`: `--no-ff` merge "release: X.Y.Z", R2 guard after the
  fetch, `--ff-only` back (the dead `$?` block is gone), tag message from
  the CHANGELOG section via `awk` and `git tag --cleanup=verbatim -F`, exact
  `rev-parse` tag check, help QUALITY GATES and WORKFLOW, Phase 5 text,
  dry-run hint `$0 $RELEASE_TYPE`, pointer to the release-process chapter.
- Coverage 85 in `ci.yml`, `Makefile`, `mkbld.sh`, `mkrelease.sh`.
- `mkghrelease.sh` 3.1 `describe --match 'v[0-9]*'`.
- Release-process chapter: the merge/fast-forward steps, the 85 %
  threshold, the "never commit to main" rule.

Exit check: the modified script ran in the Clean-History rehearsal of the
same day (plan §8): rc1 and 1.0.0 both leave one SHA and `0 0`, tag message
with `###` headings. That rehearsal found that step 5 no longer matches
GitHub and that a local branch could keep the old history after step 11;
plan §4 is corrected, and §4.1 adds the rollback.

Full suite 17 822 passed, 2 skipped (coverage 92.66 %); `make _check` clean.

**WP-REL10 (2026-12-19).** Draft in
`EduMatcher-v1.0-Release-Notes-Draft.md`, written as the `## [v1.0.0]`
CHANGELOG section (so `mkghrelease.sh` extracts it unchanged) plus a short
`## [v1.0.0rc1]` section for Clean-History §4 step 2. It describes the
system rather than a diff, since every feature shipped in 0.90–0.93;
supported deployment follows the installation chapter's modes; known
limitations follow the Reference Manual chapter; "Planned for 1.x" lists
L039, L020, L041, L046, L031, L048, the open reviews CR08–CR12 and
CR14–CR18, and AI-trader tuning. Open, listed at the top of the
draft: whether to state a 1.x compatibility promise, the date and rc1 soak
result. Found while writing: about ten book chapters say "seven" web GUIs,
but the curl install ships eight (audit-gui); not changed here.

**WP-REL10b (2026-12-20).** Released. `mkrelease.sh major` made
the merge commit `8d92e5521 release: 1.0.0rc1`; `main`, `develop` and both
`origin/*` refs are that commit (`0 0`). The annotated tag message carries
the CHANGELOG section with its `###` headings. CI, Documentation and the
Pages deploy on `main` passed. `mkghrelease.sh --no-web-upload` published
a pre-release (0.93.0 stays "Latest") with the wheel, sdist and book
bundles; the publish runs passed: TestPyPI has 1.0.0rc1, PyPI's latest is
still 0.93.0, all ten GHCR images have `1.0.0rc1` and `latest` stays on
0.93.0. The docs site on GitHub Pages shows rc1, since `docs.yml` deploys
on every push to `main`. Not run: `install.sh --version 1.0.0rc1`. Noted,
not fixed: the rc1 CHANGELOG summary has a wording slip and the date
2026-12-19, while the tag says 2026-12-20.

**WP-REL11 (2026-12-20).** Run. Clean-History §4 steps 0–13,
each step checked before the next.

- Step 0: bundle 404 MiB, `verify` okay, and its `develop`, `main` and
  `gh-pages` match the refs file; 205 tags, the six stale `origin/*`
  branches and the stash are in it; 176 releases listed. Bundle and both
  lists are in `~/` and `/data1/Backup/` (byte-identical). The restore
  test's `grep` with a literal tab failed when pasted; §4 step 0 now
  compares with `awk`.
- Steps 1–2: root `a1eebe3d9` has exactly the tree of the old `develop`
  (`c7f8e09fe`); bump `f54cc6792` to 1.0.0rc2.
- Steps 3–6: 0 releases and 0 tags left on GitHub, no run started by the
  deletions; 882 workflow runs deleted.
- Step 7: force-with-lease push; CI on the root passed.
- Step 8: `release: 1.0.0rc2` (`18c2d582`); CI, Documentation and both
  publish runs passed; pre-release on GitHub; TestPyPI 1.0.0rc2; images
  `1.0.0rc2`, `latest` still 0.93.0.
- Step 9: `gh-pages` is one commit (`4e7adaba6`); Pages build passed,
  site up.
- Step 10: rulesets `protect-main` (`main`: deletion, non-fast-forward)
  and `protect-release-tags` (`v*`: deletion, update), active, no bypass.
- Step 11: only `develop`, `main`, `origin/{HEAD,develop,main,gh-pages}`
  and the two tags remain; no worktree, stash or `refs/agents`; size-pack
  155.75 MiB. A fresh clone is 157 MB (was about 490 MB).
- Step 12: all §5 "after rc2" checks pass.
- Step 13: `miquiz-v0.4.2` on `753b9fe`; image `0.4.2`, `0.4`, `latest`
  and miquiz docs published; the installer's tag lookup returns
  `miquiz-v0.4.2`. `develop` is one commit ahead of `main` until 1.0.0,
  as planned.

**WP-REL13 (2026-12-21).** Committed as `1d0f9d2` before the
verification. Verified afterwards: with `setup_cmd.py` as before the commit,
5 of the 6 tests of `tests/test_setup_cmd_company_db.py` fail (the database
is not built; the sixth, every bundled example's symbols have a profile,
holds either way); with it, they and the entrypoint and first-run tests pass
(52). Full suite and `make _check` as WP-REL14. The image check (a first
start on an empty volume builds `companies.db`) is the re-soak's image
(R-D11): its run directory must hold `companies.db`.

**WP-REL14 (2026-12-21).** X86: `test_a_reopen_cascade_does_not_trigger_the_sibling_of_a_leg_smp_cancelled`
(`tests/test_sim_forensics_matching.py`) replays GW1's OCO bid K1 meeting
GW1's own ask in a reopen uncross, SMP cancelling K1, and a triggered stop
sweeping past K2's stop. It failed with `{'C7': 1}` and nothing else. The
fix in `_uncross` (`sim_forensics/checks/matching.py`): before the stop
checkpoint, every OCO leg the dispatch kills other than by the OCO rule
marks its pair as ended, so `_pulled` takes the sibling as for a fill (X15,
X61). On `~/soaks/rc2-runs/300`, C7 and D1–D11 all **PASS** (C7: 91 250
stops triggered). Also the three errors mypy 2.5.0 reports since the
dependency bump in `bc303ba` (mypy 2.4.1 → 2.5.0), none a behaviour change:
`logclient/handler.py` unpacks `record.exc_info` after a truth test (the
stubs allow `False`), `api_gateway/routers/audit.py` types the item it
returns, `alf_console/main.py` swaps an unused `type: ignore` for a
pyright-only ignore on the private re-export. `make _check` exit 0; full
suite 17 829 passed, 3 skipped.

## 5. WP-REL12: the rc2 soak — planned 2026-12-20 21:50

The 1.0.0 release gate (R-D4). Not a soak of one change: it checks that
the code released as 1.0.0rc2 behaves as wp27 (Midnight workplan §28,
§29) did. Since wp27's commit `7f8ee9d75` the only change under `src/` is
the PC6 snapshot fix (`audit/service/snapshot.py` pins the compressed part
when the archiver compressed a listed plain part; `audit/archive.py`
comment), committed in `47ee35996` and not on a soak path. So the run is
compared with wp27 line by line.

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc2-rc2` from tag `v1.0.0rc2` (commit `18c2d58`), built 2026-12-20 08:34 by `tools/soak/build-image.sh rc2 v1.0.0rc2` (image id `431462d61f84`) |
| Run | 2026-12-20 21:50 → 2026-12-21 04:50 CET (7 h, 300 traders, `EM_SPEED=24`); forensics until about 05:40. Run root `~/soaks/rc2-runs`, timer `edumatcher-rc2-soak` |
| Phases | Start minute :50, as wp25–wp27: continuous trading :51:39–:07:54 of each hour; 23:51:39–00:07:54 crosses midnight |
| Kill | `pm-engine` SIGTERM, `long`, requested 2026-12-21 00:02: down ~60 s inside the session that began before midnight (the X62 case), two minutes after pm-audit closes 2026-12-20 and archives it. The only kill: the gate asks for an engine kill, and the market-sim criteria of §22 are left out. wp27 killed `pm-alf-gwy`, wp25 and wp26 `pm-market-sim` |
| Audit watcher | `~/soaks/rc2-watch/auditwatch.py` (wp27's) samples `audit/` every second and the footprint every 30 s into `~/soaks/rc2-watch/rc2-audit-*.csv`, timer `edumatcher-rc2-watch` from 21:50:30 for 7 h 10 min |
| Host | Idle (load 0.3), 603 GB free. Before the start: full suite on this tree (code as rc2) 2026-12-20 09:00: 17 822 passed, 2 skipped, coverage 92.67 %; `mkdocs build --strict` clean; Quick Start on the TestPyPI package passed (below). Nothing on the host from 21:50 until the forensics end |

**Pass criteria.** As §28 of the Midnight workplan with the two
corrections of its §29.1, compared with wp27:

- Forensics **53 PASS + 6 INFO** with 2 engine starts; A5 reads the day
  archive of 2026-12-20 and the compressed parts of 2026-12-21.
- Engine restart: H6 `down_s` ≥ 55 s, `missing` empty; 0 `MAX_ERRORS`;
  every AI gateway holding orders KILLs within 2 s of its first logon
  (wp27 max 0.55 s); 300 SHUTDOWN checkpoints at the kill and 300 at the
  stop; pm-scheduler one "engine restarted; bringing it from CLOSED".
- STOP_LIMIT collar refusals ≤ 3 % of stop-limits sent (wp27 1.82 %).
- Audit parts:
  - at most one plain part in every footprint sample (two while one is
    being compressed);
  - each plain part gone within 30 s, except the part closed at midnight,
    which `archive_day` reads plain (`audit/archive.py`);
  - `audit.parts_compressed` = parts closed less one per day archived;
  - `audit.archive_errors` 0; `audit.archives` 1 (2026-12-20) with its
    `manifest.jsonl` entry; `pm-audit-cli --log-file … verify` passes after
    the stop;
  - disk use ≤ compressed parts + `audit.log` + two plain parts in every
    sample, except during the midnight merge, where it stays within the
    free-space rule of the operator book's "Day parts and archives".
- Latency no worse than wp27 beyond its run-to-run spread against wp26:
  `engine.handle_us_p99`, `engine.queue_ms_p99`, the recorder lags
  (`audit`, `stats`, `clearing`, `swarm.feed_lag_ms`) and
  `gwy.order_ack_ms_p99`.
- No new WARNING template against wp27 that the analysis does not explain.

The other gate items of WP-REL12:

- **Docs and PDFs.** `mkghrelease.sh` built and uploaded every book bundle
  for rc2 without error (19 assets on the GitHub release). Before the soak,
  `poetry run mkdocs build --strict` on the rc2 tree.
- **Quick Start on the TestPyPI package**: passed 2026-12-20 08:40–08:43.
  The `edumatcher-1.0.0rc2` wheel was downloaded from TestPyPI alone
  (`--no-deps`, so no dependency could come from TestPyPI) and installed with
  `pipx install --python 3.14` into a scratch `PIPX_HOME`, dependencies from
  PyPI; 54 commands, `pm-engine --version` 1.0.0rc2. Its files are identical
  to the GitHub release wheel's; only `WHEEL` and `METADATA` differ (CI
  builds with poetry-core 2.5.0, which adds a Python 3.15 classifier; the
  local build used 2.3.0). Chapter 020's Python route: `pm-setup` (s10-basic,
  10 symbols, output as in the book), `pm-opctl-cli start` (15 processes
  running). Chapter 030 steps 1–11 with two `pm-alf-console` sessions on a
  pty: every ACK, FILL, CANCELLED and AMENDED line, the `SYMBOLS`, `POS` and
  `ORDERS` tables and `pm-clearing-cli pnl` as in the book (TRADER01
  +200.00 realized, then long 100 at 151.00). Removal as in the book.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/rc2-runs
--previous ~/soaks/wp27-runs`, then the soak skill's steps and the audit
criteria from the watcher's CSVs and `metrics.db`.

**For the 1.0.0 bump.** The rc2 bump left 7 version strings as
`1.0.0rc2rc1`/`1.0.0rc2rc2` (`git grep 'rc[0-9]rc[0-9]'`); set them to
`1.0.0` with the other version strings (EduMatcher-VM-Deployment-Workplan.md
VM01).

## 6. The rc2 soak — analysed 2026-12-21

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc2-rc2`, commit `18c2d58` (tag `v1.0.0rc2`), as planned in §5 |
| Run | 2026-12-20 21:50:41 → 2026-12-21 04:50:52 CET, 7 h; forensics until 05:40:37 (exit 1, one FAIL) |
| Restart | `pm-engine` SIGTERM 00:03:07 (`long`), down **63.0 s**, 7 039 orders restored in 0.23 s, back in phase 0.86 s, all sessions back 1.14 s, first trade 0.84 s (H6) |
| Health | 0 feed gaps (B7), 0 `AUTH_FAILED`, 829 `AUTH_REQUIRED` from 172 gateways, all at 00:04 CET |
| Audit | 14.9 GB written, 21.4 M records; 55 parts closed, 54 compressed, the 55th merged plain into the day archive; 1.30 GB on disk at the end |
| Forensics | **52 PASS, 1 FAIL (C7), 6 INFO** |

Verdict: the one FAIL is an oracle defect (X86, 6.2), not the engine. With
it fixed, C7 passes on this run's data (6.2). Every other criterion of §5
is met, the same two *as designed* exceptions as wp27 included. Two
recorder lags are a little above the range of the last five soaks (6.3);
decision R-D10.

### 6.1 The pass criteria of §5

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **52 + 1 FAIL + 6**; 2 engine starts, A5 read 21.4 M lines in 37 files, 0 missing. The FAIL is X86 (oracle): met once X86 is fixed |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.0 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | none in log.db or the container log: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300** KILLs; logon → KILL p50 **0.37 s**, p99 0.59 s, max **0.60 s** (wp27 max 0.55 s): met |
| 300 SHUTDOWN checkpoints at the kill and at the stop; scheduler restart line | **300** at 23:03Z and **300** at 03:50Z; one "engine restarted; bringing it from CLOSED to the schedule": met |
| STOP_LIMIT collar refusals ≤ 3 % | **2.09 %** (501 of 23 942; wp27 1.82 %): met |
| At most one plain part per sample (two while one compresses) | max **1** in 860 footprint samples: met |
| Each plain part gone within 30 s, except the part closed at midnight | 54 of 55 gone in 3–8 s (median 6 s). `audit-2026-12-20.20.log` (189 MB, closed at midnight) lived **101 s**, read plain by `archive_day`, as designed: met |
| `audit.parts_compressed` = parts closed less one per day archived | **54** = 55 − 1: met |
| `archive_errors` 0; `archives` 1 with manifest entry | **0**; **1**, `audit-2026-12-20.log.zst` 411 MB at 23:01:41Z, manifest line with 7 870 424 lines, 5.29 GB plain; `missed_messages`, `write_errors`, `sequence_discontinuities` 0: met |
| `pm-audit-cli verify` after the stop | "OK: 1 day(s) in the manifest, 0 problem(s)" in 19 s: met |
| Disk use ≤ compressed parts + archives + `audit.log` + two plain parts, except during the midnight merge | 859 of 860 samples. The one above: 23:01:19Z, during the merge, 1 020 MB against 977 MB, as wp27 (1 101 MB at the same point): met |
| Latency no worse than wp27 beyond its spread against wp26 | `verdict.py`, wp27 in brackets: `engine.handle_us_p99` p99 2 986 µs (2 811), `engine.queue_ms_p99` 340 ms (315), `audit.feed_lag_ms` 254 (233), `stats` 810 (738), `clearing` 428 (347), swarm 44–45 (46–54), `gwy.order_ack_ms_p99` 274 (216). By the letter, five of these are above wp27 by more than wp27 differed from wp26. Against the last five soaks (6.3) only the audit and clearing lags are outside the earlier range: **R-D10** |
| No unexplained new WARNING template | none new against wp27 (`verdict.py` §7): met |

Method: `verdict.py`, `analyze.py`, `halts.py`; the watcher's
`~/soaks/rc2-watch/rc2-audit-{events,footprint}.csv`; metrics.db
`counter_last` and `v_samples_1m`; `audit/manifest.jsonl`; `pm-audit-cli
--log-file ~/soaks/rc2-runs/300/audit.log verify`; the audit's
`system.gateway_auth`, `risk.kill_switch` and `system.book_checkpoint`
lines; log.db. The wp27 scripts, rerun with this run's dates, are in the
session scratchpad *(measured)*.

### 6.2 X86: C7 misses an OCO pair ended by SMP in an uncross (oracle)

The sample: `the replay's triggered stops are not the engine's
order.triggered`, BABA, chain `01MAATFWF7VYX326G2YVJ62R79` (22:52:21Z),
the replay naming one stop more than the engine, `143368247caeca33…`.

That chain is the reopen auction after a BABA circuit-breaker halt
(`circuit_breaker.resume.BABA`). AI037 had an OCO pair
`AI037-MXWBLZHP-7B9`: a BUY limit `621bf41e…` and a BUY STOP
`143368…` at 174.59. In the uncross the limit would have bought from
AI037's own SELL `f105c82c…`; the engine's SMP (CANCEL_AGGRESSOR)
cancelled it (`engine.trace SMP_DECISION`, `order.cancelled`
`SELF_MATCH_PREVENTED`), and the OCO rule then cancelled the stop
(`oco.cancelled`, "OCO sibling 621bf41e reached CANCELLED"). The stops the
print released (two trailing stops and AI136's stop) then bought up to
174.60. The replay still held `143368…` armed and triggered it at
174.60; the engine, which had cancelled it, did not.

The engine is right. In an uncross, `_resolve_self_match` cancels the
aggressor with `_smp_cancel_resting` (`engine/auction.py:515`), which
reports the leg through `_oco_leg_ended` (`engine/order_book.py:1870`);
the engine's callback takes the sibling off the book at once, inside the
uncross and before `run_stops`, and only queues its `oco.cancelled`
(`engine/main.py`, `defer`). The replay pulls an OCO leg mid-dispatch only
when its sibling *fills* (X15 `_pulled`, X61 `_leg_filled` in `_uncross`,
`sim_forensics/checks/matching.py`); a sibling ended by an SMP cancel in
the uncross leaves the leg armed for the stop checkpoint that follows.

*(repro)* With the leg's pair marked as ended in `_uncross` before the
checkpoint (any OCO leg the dispatch kills, except one killed by the OCO
rule itself), `pm-sim-forensics --check C7` on this run: **PASS**, 91 250 stops
triggered (one fewer: `143368…`), 343 s.

First seen in this run: 1 of 91 251 triggered stops. It needs an OCO leg
cancelled by SMP inside a reopen auction while its sibling stop is within
the cascade's reach.

### 6.3 Observations

- **Recorder lags.** The p99 of the per-minute maximum, the same measure
  for every run:

  | Series | wp24 | wp25 | wp26 | wp27 | rc2 |
  |---|---|---|---|---|---|
  | `engine.handle_us_p99` | 4 073 | 4 536 | 3 401 | 3 329 | 3 278 |
  | `engine.queue_ms_p99` | 471 | 499 | 486 | 436 | 449 |
  | `audit.feed_lag_ms` | 544 | 592 | 541 | 437 | **616** |
  | `stats.feed_lag_ms` | 993 | 946 | 1 079 | 996 | 1 062 |
  | `clearing.feed_lag_ms` | 676 | 684 | 630 | 637 | **779** |
  | `gwy.order_ack_ms_p99` (ALF) | 455 | 471 | 522 | 454 | 438 |
  | `engine.msgs_in` | 6.59 M | 6.24 M | 6.39 M | 6.42 M | 6.52 M |

  The audit and clearing peaks are the opening auctions (:52 UTC) and the
  closes (:07–:08), the same minutes as wp27's, all below 0.85 s; minutes
  at or above 500 ms: clearing 29 (wp27 13), audit 9 (wp27 0). Nothing was
  lost: `audit.missed_messages` 0, no stats feed gaps, clearing ingest
  complete (A-checks pass). Nothing under `src/` changed on these paths
  since wp27 (§5). The host was idle but for a few file edits from 23:41
  CET (22:41Z), no tests or builds; the highest minutes (00:53Z, 02:52Z)
  are hours later.
- **`AUTH_REQUIRED`** 829 from 172 gateways, all at 00:04 CET (wp27 292
  from 84, wp25 632 from 129): orders that reached the restarted engine
  before their logon, as before.
- **`INTERNAL_ERROR`** in the AI stop summaries 11 084 (wp27 10 632):
  `ENGINE_UNAVAILABLE` during the 63 s outage, as since wp20.
- **pm-eod exit 3** at 23:09Z (00:09 CET): the date closed twice, as in
  every run that starts at :50 (wp25, wp27).
- **Halts.** 3 135 (L1 3 040, L2 95); reopen no-cross 28 of 3 126
  (**0.9 %**, wp27 1.4 %).
- Forensics INFO against wp27: H2 237 unexplained lasting jumps (241), H3
  136 spikes (136), H4 80 measured with median 104 % after 60 s, H5
  3 067 390 orders in 58 combinations. Engine messages 6.52 M (6.42 M).

### 6.4 Work packages and decisions

| WP | What | Exit |
|---|---|---|
| WP-REL14 (☑ 2026-12-21, §4) | X86, test-first: a C7 test that replays an OCO pair whose leg the uncross cancels by SMP while its sibling stop is reachable by the stop cascade (fails today: the replay triggers the sibling); then `_uncross` marks the pair as ended before its stop checkpoint | The test fails first, then passes; `pm-sim-forensics --check C7` on `~/soaks/rc2-runs/300` passes, and so do the other checks of the same replay (`matching.py`: the C and D checks), so the fix moves nothing else; full suite; `make _check`. Before the 1.0.0 bump |

Decided 2026-12-21: **R-D10 not accepted**: the lags are
re-analysed after the re-soak, against this run and wp24–wp27. **R-D11 (b)**:
a re-soak of the 1.0.0 candidate (WP-REL13 and WP-REL14 in the image),
started as soon as possible (§7).

| # | Decision | Recommendation |
|---|---|---|
| R-D10 | The audit and clearing lags are above the last five soaks' range (616 and 779 ms against at most 592 and 684). (a) Accept: the gate passes with X86 fixed; (b) investigate before 1.0.0; (c) re-soak | **(a)**. Sub-second, at the same burst minutes, no loss, no code change on these paths since wp27, and the run-to-run spread of `stats.feed_lag_ms` across the same five runs is as large (946–1 079). Watch it in the first post-1.0 soak |
| R-D11 | Does X86 need a re-soak? (a) No: the fix is in the oracle only, and C7 re-run on this run's data proves it; (b) yes | **(a)**. The engine and every other process are unchanged |

## 7. The 1.0.0-candidate re-soak — planned 2026-12-21

R-D11 (b): a re-soak of the code that will be released as 1.0.0, so that
WP-REL13 (`pm-setup` builds `companies.db`, the entrypoint no longer does)
and WP-REL14 (the X86 oracle fix, the mypy 2.5.0 fixes) are in the image.
Started as soon as the image is built (2026-12-21), so it does not
cross midnight: the X62 midnight-restart case and the day archive are not
exercised again. rc2 passed them (§6.1), and nothing on those paths has
changed since.

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc2-rel14` (id `7fd52c5cb495`), built 2026-12-21 06:43 by `tools/soak/build-image.sh rel14` from `e51780e` (WP-REL13 in `1d0f9d2`, WP-REL14 and the mypy fixes in `e51780e`) |
| Run | 2026-12-21 06:50 → 13:50 CET (7 h), 300 traders, `EM_SPEED=24`; forensics about 50 min after the stop. Run root `~/soaks/rel14-runs`, timer `edumatcher-rel14-soak` |
| Phases | Start minute :50: continuous trading :51:39–:07:54 of each hour |
| Kill | `pm-engine` SIGTERM, `long`, at 08:03, 1 h 13 min after the start (13 min into the second continuous phase, as rc2's 00:03 was) |
| Audit watcher | `auditwatch.py` (rc2's), timer `edumatcher-rel14-watch` from 06:50:30 for 7 h 10 min, into `~/soaks/rel14-watch/` |
| Host | Before the start: full suite 17 829 passed, 3 skipped; `make _check` clean (§4, WP-REL14). Nothing on the host from the start until the forensics end: the lags are the open question (R-D10) |

**Pass criteria.** As §5, without the midnight items:

- Forensics **53 PASS + 6 INFO** with 2 engine starts.
- Engine restart: H6 `down_s` ≥ 55 s, `missing` empty; 0 `MAX_ERRORS`;
  every AI gateway holding orders KILLs within 2 s of its first logon; 300
  SHUTDOWN checkpoints at the kill and 300 at the stop; pm-scheduler one
  "engine restarted; bringing it from CLOSED".
- STOP_LIMIT collar refusals ≤ 3 % of stop-limits sent.
- Audit parts: at most one plain part per footprint sample (two while one
  is compressed); every plain part gone within 30 s (no midnight part
  this time); `audit.parts_compressed` = parts closed; `archive_errors` 0,
  `archives` 0; disk use ≤ compressed parts + `audit.log` + two plain parts
  in every sample; `pm-audit-cli verify` passes after the stop.
- WP-REL13: the run's data directory holds `companies.db`, built by
  `pm-setup` at the first start (the container log's pm-setup line).
- No new WARNING template against rc2 that the analysis does not explain.
- R-D10, re-analysed: the recorder lags (`audit`, `clearing`, `stats`,
  `swarm.feed_lag_ms`), `engine.handle_us_p99`, `engine.queue_ms_p99` and
  `gwy.order_ack_ms_p99`, as the p99 of the per-minute maximum, against rc2
  and wp24–wp27 (§6.3), with their peak minutes. A daytime run is compared
  with night runs: the host's own load in the run is checked
  (`300-resources.csv`, `host.cpu_pct`).

Analysis: `verdict.py ~/soaks/rel14-runs --previous ~/soaks/rc2-runs`, then
the soak skill's steps.

## 8. The 1.0.0-candidate re-soak — analysed 2026-12-21

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc2-rel14` (id `7fd52c5cb495`), commit `e51780e`, as planned in §7 |
| Run | 2026-12-21 06:50:41 → 13:50:54 CET, 7 h; forensics until 14:40:45 (exit 0) |
| Restart | `pm-engine` SIGTERM 08:03:17 (`long`), down **63.1 s**, 7 228 orders restored in 0.27 s, back in phase 0.89 s, all sessions back 1.18 s, first trade 0.87 s (H6) |
| Health | 0 feed gaps (B7), 0 `AUTH_FAILED`, 841 `AUTH_REQUIRED` from 160 gateways, all at 08:04 CET |
| Audit | 54 parts closed and compressed, 1.15 GB on disk at the end, no day archive (no midnight in the run) |
| Forensics | **53 PASS, 6 INFO**, 0 FAIL |

Verdict: **the gate passes.** Every criterion of §7 is met, and C7 passes
with the X86 fix. The recorder lags are in the same range as rc2's. The
audit lag is again above wp24–wp27 and the clearing lag is close to rc2's.
Nothing was lost, the host load matched the night runs, and the lags grow
with the sim day in every run (8.2). No new finding.

### 8.1 The pass criteria of §7

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**; 2 engine starts (`system.startup` 2); C7 PASS: met |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.1 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | none in the container log: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300** KILLs; logon → KILL p50 **0.37 s**, p99 0.57 s, max **0.58 s** (rc2 max 0.60 s): met |
| 300 SHUTDOWN checkpoints at the kill and at the stop; scheduler restart line | **300** at 07Z and **300** at 12Z; one "engine restarted; bringing it from CLOSED to the schedule" (pm-scheduler, 07:04:21Z): met |
| STOP_LIMIT collar refusals ≤ 3 % | **1.84 %** (470 of 25 592; rc2 2.09 %): met |
| At most one plain part per sample (two while one compresses) | max **1** in 860 footprint samples: met |
| Each plain part gone within 30 s | 54 of 54 gone in 4–8 s (median 6 s): met |
| `audit.parts_compressed` = parts closed | **54** = 54: met |
| `archive_errors` 0, `archives` 0 | **0**, **0**; `missed_messages`, `write_errors`, `sequence_discontinuities` 0: met |
| Disk use ≤ compressed parts + `audit.log` + two plain parts | 860 of 860 samples (largest plain part 269 MB): met |
| `pm-audit-cli verify` after the stop | "OK: 0 day(s) in the manifest, 0 problem(s)": met (no day was archived) |
| WP-REL13: `companies.db` built by `pm-setup` at the first start | `~/soaks/rel14-runs/300/companies.db`, 364 kB, 06:50; container log line 5: "✓ Company database built: /data/companies.db". The entrypoint's own step is gone, so `pm-setup` built it: met |
| No unexplained new WARNING template against rc2 | none (`verdict.py` §7): met |
| R-D10: the lags re-analysed, with the host load | 8.2 |

Method: as §6.1, with the scripts rerun on this run's dates: `verdict.py
--previous ~/soaks/rc2-runs`, `halts.py`, the watcher's
`~/soaks/rel14-watch/rel14-audit-{events,footprint}.csv`, metrics.db
`counter_last` and `v_samples_1m`, log.db, the audit's
`system.gateway_auth`, `risk.kill_switch` and `system.book_checkpoint`
lines *(measured)*.

### 8.2 R-D10: the lags, re-analysed

The p99 of the per-minute maximum, as in §6.3:

| Series | wp24 | wp25 | wp26 | wp27 | rc2 | rel14 |
|---|---|---|---|---|---|---|
| `engine.handle_us_p99` | 4 073 | 4 536 | 3 401 | 3 329 | 3 278 | 3 338 |
| `engine.queue_ms_p99` | 471 | 499 | 486 | 436 | 449 | 488 |
| `audit.feed_lag_ms` | 544 | 592 | 541 | 437 | 616 | **656** |
| `stats.feed_lag_ms` | 993 | 946 | 1 079 | 996 | 1 062 | 1 076 |
| `clearing.feed_lag_ms` | 676 | 684 | 630 | 637 | 779 | **753** |
| `gwy.order_ack_ms_p99` (ALF) | 455 | 471 | 522 | 454 | 438 | 473 |
| `engine.msgs_in` | 6.59 M | 6.24 M | 6.39 M | 6.42 M | 6.52 M | 6.29 M |

`verdict.py`'s own measure is the p99 of all samples. On that measure every
lag of this run is at or below rc2's: audit 224 ms (254), clearing 314
(428), stats 739 (810), queue 319 (340), ALF ack 214 (274).

- **Where.** The peak minutes are the opening auctions (:52 UTC) and the
  closes (:07–:08), as in rc2 and wp27. The largest minute was 11:52Z (the
  seventh open): audit 771 ms, clearing 983 ms, stats 1 631 ms. Minutes at
  or above 500 ms: audit 13 (rc2 9, wp27 0), clearing 34 (rc2 29, wp27 13).
- **Growth with the sim day, in every run.** The highest minute of each
  hour of the run:

  | Run | Series | h1 | h2 | h3 | h4 | h5 | h6 | h7 |
  |---|---|---|---|---|---|---|---|---|
  | wp26 | clearing | 211 | 402 | 558 | 587 | 599 | 685 | 852 |
  | wp27 | clearing | 236 | 534 | 425 | 611 | 619 | 679 | 751 |
  | rc2 | clearing | 196 | 757 | 607 | 779 | 840 | 788 | 792 |
  | rel14 | clearing | 471 | 441 | 586 | 681 | 765 | 761 | 983 |
  | wp27 | stats | 734 | 684 | 713 | 910 | 1 107 | 1 041 | 1 326 |
  | rel14 | stats | 678 | 791 | 1 062 | 1 040 | 1 181 | 1 321 | 1 631 |

  The load does not grow: `engine.msgs_in` per hour in this run was 915,
  819, 911, 971, 885, 880 and 898 thousand (wp27 similar). By hour 7,
  `clearing.db` was 544 MB and `stats.db` 2.5 GB. The recorders' cost per
  burst grows with what they hold, and that drives the p99 of a 7 h run.
  This was in wp26 and wp27 too, before any 1.0 change (by inspection of the
  table; the cause inside the recorders is not measured).
- **Host.** `host.cpu_pct` (per CPU, minute averages) averaged 4.6 % with
  a p50 of 1.5 % (wp24–wp27 4.3–4.4 % and 1.2–1.3 %, rc2 4.8 % and 1.7 %).
  The daytime run had no extra host load. The image's runtime is the same
  as wp27's (Python 3.14.11, pyzmq 27.3.0, orjson 3.13.0).
- **Nothing lost.** `audit.missed_messages` 0, B7 0 feed gaps, and the A
  and B checks pass, so clearing and stats are complete.

Conclusion: across two runs of the 1.0 code, the audit lag sits about
10 % above wp24–wp26 (656 and 616 against 541–592), and wp27's 437 is the
low outlier. The clearing lag is 0.75–0.78 s, against 0.63–0.68 s before.
Both stay below a second, at the same burst minutes, with no loss, no
extra host load, no change to these paths since wp27 (§6.3), and fewer
engine messages than rc2. The growth over the run is the larger effect,
and it is older than 1.0.

### 8.3 Observations

- **`AUTH_REQUIRED`** 841 from 160 gateways, all at 08:04 CET (rc2 829
  from 172): orders that reached the restarted engine before their logon.
- **`INTERNAL_ERROR`** in the AI stop summaries 11 665 (rc2 11 084):
  `ENGINE_UNAVAILABLE` during the 63 s outage.
- **Halts.** 3 351 (L1 3 257, L2 92, L3 2); reopen no-cross 37 of 3 338
  (**1.1 %**, rc2 0.9 %, wp27 1.4 %).
- Forensics INFO against rc2: H2 247 unexplained lasting jumps (237), H3
  134 spikes (136), H4 93 measured with median 101 % after 60 s (80,
  104 %), H5 3 078 246 orders in 51 combinations (58). In both runs the
  rarest combinations H5 lists have 1–5 orders each. The seven
  combinations fewer are of that kind (by inspection of H5's samples); no
  feature message is missing that rc2 had.

### 8.4 Work packages and decisions

No finding, so no WP before 1.0.0. WP-REL12 goes on with its remaining
steps: the docs/PDF build, the Quick Start on the TestPyPI package, then
1.0.0 by the normal routine (with VM01 in the bump).

| # | Decision | Recommendation |
|---|---|---|
| R-D12 | R-D10 re-analysed (8.2). (a) Accept the lags for 1.0.0 and add a For-Later item for the recorder lag that grows with the sim day; (b) investigate before 1.0.0 | **(a)**. The gate is about correctness and loss, and both are clean. The lags are sub-second at bursts, with no loss and an unchanged host. The growth over the run predates 1.0. Measuring the recorders' per-burst cost against database size is post-1.0 work, not a release blocker |

Decided 2026-12-21: **R-D12 (b)**: a lag that grows the same way in
every run is investigated before 1.0.0 (§9).

## 9. The recorder lag that grows over a run — investigated 2026-12-21

**Result.** The lag comes from stalls in the recorders' own receive
threads, and the stalls are disk syncs. pm-stats and pm-clearing checkpoint
SQLite's WAL on the thread that receives the feed, and pm-audit `fsync`s its
file on its receive thread. A checkpoint takes longer as the tables grow,
and on the soak host's btrfs (copy-on-write) it takes about 2.7× as long
again and also stalls pm-audit's `fsync`. Nothing leaks, and the work per
message does not grow.

### 9.1 What was ruled out *(measured, rel14 data)*

| Suspect | Finding |
|---|---|
| More work per burst | Records and bytes at each open (:52) fall slightly over the run (544 k → 473 k records, 571–591 B/record); books and GTC orders are flat (`engine.book_*`) |
| More CPU per process | Hourly CPU of every process is flat (`300-threads.csv`; e.g. pm-stats' receive thread 9.6–10.6 %). At each open the recorder threads run near one core (75–85 %) in every hour |
| A memory leak in pm-stats | Its RSS grows 153 MB → 2.36 GB in every run (wp24, wp27, rc2 alike), but that is `stats.db` mapped with `mmap_size` = 4 GB (`stats/main.py:818`): the file's pages, not heap. pm-audit 70–180 MB, pm-clearing 82–128 MB |
| Host load, runtime | §8.2: host CPU as in the night runs; same Python and libraries as wp27 |
| The engine's publish path | `swarm.feed_lag_ms`, measured the same way (receive time against the message id's ULID), stays at 44–69 ms |

What does grow is `proc.loop_lag_ms`, the longest single main-loop
iteration (`health/reporter.py:164`; 300 ms is the poll timeout). The
highest per hour: pm-audit 303 → 768 ms, pm-clearing 301 → 765, pm-stats
388 → 1 113. The engine's (with its own GC policy and checkpoint thread)
and the swarm's stay flat. The same growth is in wp24, wp27 and rc2.
One iteration that blocks for half a second ages every message queued
behind it, so the feed lag follows these stalls.

### 9.2 The mechanism *(measured on this host; the 7.5 GB of copies in `~/soaks/fragtest` were removed afterwards)*

The run left `stats.db` (2.5 GB) in **329 686 extents** and `clearing.db`
(544 MB) in 108 309. The data directory is a bind mount of
`/home` (btrfs, copy-on-write). Every page SQLite rewrites in place
becomes a new extent there.

A benchmark (`fragbench.py` in the session scratchpad) inserts 300 000
`order_events` rows from the run into a copy of `stats.db`, in 500-row
commits, with pm-stats' pragmas, and checkpoints at pm-stats' 40 000-page
WAL limit:

| Copy | Extents before → after | Checkpoint p50 / max | Total |
|---|---|---|---|
| The run's file (COW, fragmented) | 329 686 → 342 616 | 780 / 870 ms | 26.2 s |
| Fresh copy (COW) | 19 135 → 169 543 | 689 / 826 ms | 22.9 s |
| Copy with `chattr +C` (no COW) | 5 → 24 | 297 / 338 ms | 14.6 s |
| 20 000-row table (COW) | — | 240 / 279 ms | 10.4 s |
| 20 000-row table (no COW) | — | 122 / 197 ms | 8.1 s |

- **Growth with the table, on any filesystem**: 122 → 282 ms without COW,
  240 → 775 ms with it. `order_events` has an index on `order_id`, whose
  values are random hex, so each insert dirties a different leaf page and
  a checkpoint writes more scattered pages as the index grows.
- **COW multiplies it**: 2.3–2.8× at either size, and a fresh contiguous
  copy is fragmented again within seconds.
- **Coupling into pm-audit**: a probe that appends 2 MB/s and `fsync`s once
  a second, as pm-audit's writer does (`audit/writer.py:175`), takes
  2.7 ms alone (max 3.3 ms). It takes up to **307 ms** while the
  benchmark checkpoints the COW copy, and at most 7.6 ms while it
  checkpoints the `+C` copy.

Where the stalls happen, by inspection: pm-stats writes on its receive
thread (`stats/main.py:2414`), where SQLite's auto-checkpoint runs inside
a commit. pm-clearing commits on its main loop (`clearing/store.py`, the
default 1 000-page auto-checkpoint). pm-audit's `_tick` calls
`sync_if_due` on its receive thread (`audit/main.py`).

### 9.3 What it means for 1.0.0

- **No correctness or loss issue.** Every soak since wp24 has 0 missed
  audit messages and 0 feed gaps, at lags below 1 s (stats below 1.7 s).
- **In a deployment the growth stops at the retention.** pm-stats keeps
  `--keep-days` and `--keep-order-events-days` (the `ai-sim` command
  passes 1 day for order events, CHANGELOG). A 7 h soak never prunes. An
  `ai-sim` run of 24 h or more holds about 3.4× the rows of this run's end
  before pruning starts, so its stalls will be longer than any soak
  measured. That is inferred from the table above, not measured.
- **btrfs is the default on Fedora and openSUSE.** Nothing in the docs,
  `pm-setup` or the soak tools mentions it (no `btrfs`, `chattr` or
  `nodatacow` in `docs/`, `deployment/`, `tools/` or `src/`).
- **The soaks have measured btrfs as well as the product.** Every soak
  root was on `/home` (btrfs).

### 9.4 Work packages and decisions

| WP | What | Exit |
|---|---|---|
| WP-REL15 | Docs: the operator guide's storage requirements (and the Quick Start's sim chapter, in one sentence) say that on btrfs the data directory should have copy-on-write off (`chattr +C` on the empty directory before the first start; files created later inherit it), or live on ext4/XFS; why (SQLite and `fsync` stalls, §9.2); how to check (`lsattr -d`). The reference manual's `pm-stats` retention text says that retention also bounds the recorders' write stalls | `mkdocs build --strict`; prose review |
| WP-REL16 | Soak tooling: `tools/soak/run.sh` creates the run root with `chattr +C` on btrfs (and says so in `status`); `README.md` | `run.sh` on a fresh root shows `C` in `lsattr -d`; the next soak's numbers are no longer comparable with wp24–rel14, which the plan says |
| WP-REL17 | Take disk syncs off the receive threads: pm-stats and pm-clearing checkpoint from a second connection on their own thread (`wal_autocheckpoint = 0`), and pm-audit `fsync`s from its writer side; then `loop_lag_ms` is the work, not the disk | Test-first per recorder; a soak whose `proc.loop_lag_ms` stays flat over the run |

| # | Decision | Recommendation |
|---|---|---|
| R-D13 | What before 1.0.0? (a) WP-REL15 + WP-REL16, then one re-soak on a `+C` root to confirm the growth shrinks (it should not vanish: 122 → 282 ms remains); WP-REL17 after 1.0.0; (b) also WP-REL17 before 1.0.0; (c) WP-REL15 only | **(a)**. The cause is measured and has a configuration answer. WP-REL17 changes three recorders' write paths, the riskiest place to touch just before a release, for a lag that loses nothing |
| R-D14 | Should `pm-setup` set `+C` itself when it creates a data directory on btrfs? (a) No, document it (WP-REL15); (b) yes | **(a)**. It changes a filesystem attribute the operator did not ask for, it only works on an empty directory, and container users create the directory themselves |

Decided 2026-12-21: **R-D13 (b)**: WP-REL15, WP-REL16 and WP-REL17
before 1.0.0, then a re-soak. **R-D14 (a)**, as recommended (not raised
separately): documented, `pm-setup` leaves the filesystem alone.

### 9.5 Outcomes (2026-12-21)

**WP-REL17.** Before the code, the design was measured with a benchmark that
inserts `order_events` rows from the rel14 run into a copy of its `stats.db`
(7.46 M rows) at 3 500 rows a second, the rate of the 11:52Z open
(195 k rows that minute):

| Checkpointing | No COW: commit p99 / max, WAL high-water | COW: commit p99 / max, WAL high-water |
|---|---|---|
| Auto-checkpoint in the writer (before) | 310 / 993 ms, 167 MB | 641 / 1 811 ms, 167 MB |
| PASSIVE once a second, second connection | 30 / 60 ms, **2.3 GB** | 59 / 163 ms, **2.3 GB** |
| PASSIVE plus RESTART at 40 000 frames | 86 / 846 ms, 212 MB | 243 / 1 543 ms, 215 MB |
| PASSIVE, next pass at once while ≥ 4 000 frames remain (shipped) | **19 / 36 ms, 72 MB** | **44 / 120 ms, 105 MB** |

The WAL starts over only when the writer begins a transaction while every
frame is copied. A writer that commits every 57 ms is nearly always inside
one when a once-a-second pass ends, so the WAL never reset. A RESTART waits
for the writer, which is the stall again. Back-to-back passes leave a small
tail that is copied between two commits. Also found: a checkpoint statement
read with `fetchone()` stays open and holds a read lock that stops the reset;
`run_once` uses `fetchall()`.

- `src/edumatcher/wal_checkpointer.py` (new): `WalCheckpointer.start(writer)`
  sets the writer's `wal_autocheckpoint` to 0 and starts
  `<name>-checkpoint`. Each pass is PASSIVE; the next follows at once while
  4 000 or more frames remain, otherwise after 1 s; at 200 000 frames a
  RESTART as a safety limit. A failure is logged once per outage (new ledger
  entry `wal_checkpointer.yaml`) and counted.
- pm-stats and pm-clearing start it in `run()` and stop it before their
  writer connection closes. Other writers (rebuilds, CLIs) keep SQLite's
  auto-checkpoint. New beacon counters `stats.checkpoint_failures` and
  `clearing.checkpoint_failures`.
- pm-audit: `AuditFile(sync_on_write=False)` never syncs in `write`.
  `sync_pending()` duplicates the descriptor under a small lock and syncs
  outside it, from the new `pm-audit-sync` thread every `--fsync-interval`,
  quiet tail included. A part rolled before its sync is kept as a duplicate
  descriptor and synced by the next pass or by `close`. The receive loop
  no longer syncs. A failed sync counts in `audit.write_errors`.
  `--fsync-interval 0` still syncs every write on the receive thread.
- Tests (fail first, then pass): `tests/test_wal_checkpointer.py` (8,
  including the bounded WAL under a steady writer and both recorders' wiring)
  and `TestBackgroundSync` plus two process tests in
  `tests/test_audit_writer.py` (7; the old quiet-tail loop test replaced).
  Found while writing them, and covered: a roll that skipped the sync
  would have left the part's last lines unsynced.
- Docs: the audit trail chapter's "What can be lost" row, the ledger entry
  for `cannot sync`, the pm-stats pragma comment.
- Full suite **17 843 passed, 3 skipped**; `make _check` clean; the
  timing-sensitive tests passed 6 times in a row.

**WP-REL16.** `run.sh` runs `chattr +C` on a btrfs run root before any file
exists and writes `storage fs=… attrs=…` to `status`. The root-setup lines run
on a fresh directory: `---------------C------`, inherited by a file two levels
down. `tools/soak/README.md` rule 8 and the soak skill say not to compare lags
across the change.

**WP-REL15.** The operator guide's installation chapter has a new section
"The filesystem under the data directory" (what to run, what it changes,
why, with the §9.2 numbers). The Quick Start's simulation Step 1 gets the
one-line command for `~/.edumatcher-sim/data`. The reference manual's
`pm-stats --keep-days` row says the retention also bounds checkpoint time.
`mkdocs build --strict` passes.

**Next: the re-soak** of a commit with WP-REL15 to WP-REL17, on a `+C` root,
compared with rel14 for correctness (53 + 6, the §7 criteria) and expected to
show `proc.loop_lag_ms` and the recorder lags flat over the run and below
rel14's. That comparison cannot separate the storage change from the code
change, because both arrive together.

## 10. The WP-REL15–17 re-soak — planned 2026-12-21

What it is to confirm: with the recorders' disk syncs off their receive
threads (WP-REL17) and copy-on-write off for the run root (WP-REL16), the
recorder lags no longer grow over the run, and nothing else changed:
correctness as rc2 and rel14. It starts at 17:50, so it crosses midnight
like rc2 and covers the X62 midnight restart and the day archive again.

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc2-rel17` (id `5d6ba3afbffb`), built 2026-12-21 17:37 by `tools/soak/build-image.sh rel17` from `266407f` (WP-REL15–17) |
| Run | 2026-12-21 17:50 → 2026-12-22 00:50 CET (7 h), 300 traders, `EM_SPEED=24`; forensics about 50 min after the stop (about 01:40). Run root `~/soaks/rel17-runs` (new, so `run.sh` sets `+C` before any file), timer `edumatcher-rel17-soak` |
| Phases | Start minute :50: continuous trading :51:39–:07:54 of each hour; 23:51:39–00:07:54 crosses midnight |
| Kill | `pm-engine` SIGTERM, `long`, at 2026-12-22 00:03 (13 min into the continuous phase that crosses midnight, as rc2's) |
| Audit watcher | `auditwatch.py`, timer `edumatcher-rel17-watch` from 17:50:30 for 7 h 10 min, into `~/soaks/rel17-watch/` |
| Host | Before the start: full suite 17 843 passed, 3 skipped; `make _check` clean; `mkdocs build --strict` (§9.5). Nothing on the host from the start until the forensics end |

**Pass criteria.** As §5 (rc2, same midnight shape), with rc2 as the
comparison, plus:

- `status` has `storage fs=btrfs attrs=…C…`, and `stats.db`,
  `clearing.db` and `audit.log` in the data directory show `C` in `lsattr`.
- `pm-stats-checkpoint` and `pm-clearing-checkpoint` threads in
  `300-threads.csv` for the whole run (with a new thread after the restart
  of either process); `pm-audit-sync` likewise.
- `stats.checkpoint_failures` and `clearing.checkpoint_failures` 0;
  `audit.write_errors` 0.
- WAL files bounded: `stats.db-wal` and `clearing.db-wal` at most 200 MB
  in every sample of `~/soaks/rel17-watch/rel17-wal.csv` (`walwatch.sh`,
  timer `edumatcher-rel17-wal`, every 30 s from 17:50:30; `300-disk.csv`
  has only the total).
- **The lags.** `proc.loop_lag_ms` of pm-audit, pm-clearing and pm-stats:
  the highest minute of each run hour no higher in hour 7 than in hour 2
  plus 100 ms (rel14: pm-audit 433 → 771, pm-clearing 440 → 765). The
  p99 of the per-minute maxima of `audit`, `clearing` and
  `stats.feed_lag_ms` below rel14's (656, 753, 1 076 ms). The table of
  §8.2 is extended with this run, marked as a different storage.
- Latency elsewhere (`engine.handle_us_p99`, `engine.queue_ms_p99`,
  `gwy.order_ack_ms_p99`, `swarm.feed_lag_ms`) within the wp24–rel14 range.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/rel17-runs
--previous ~/soaks/rc2-runs`, then the soak skill's steps.

## 11. The WP-REL15–17 re-soak: analysed 2026-12-22

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc2-rel17` (id `5d6ba3afbffb`), commit `266407f`, as planned in §10 |
| Run | 2026-12-21 17:50:41 → 2026-12-22 00:50:52 CET, 7 h; forensics until 01:40:44 (exit 0) |
| Storage | `status`: `storage fs=btrfs attrs=---------------C------`; `lsattr` shows `C` on the run root, `stats.db`, `clearing.db`, `metrics.db`, `log.db`, `audit.log`, `audit/` and every audit part |
| Restart | `pm-engine` SIGTERM 00:03:33 (`long`), down **63.2 s**, 8 373 orders restored in 0.32 s, back in phase 0.98 s, all sessions back 1.33 s, first trade 0.96 s (H6) |
| Health | 0 feed gaps (B7), 0 `AUTH_FAILED`, 912 `AUTH_REQUIRED` from 174 gateways, all at 00:04 CET; 0 ERROR or CRITICAL lines in log.db |
| Audit | 55 parts closed, 54 compressed, one day archive (2026-12-21, 1.05 GB, 20.2 M lines) |
| Forensics | **53 PASS, 6 INFO**, 0 FAIL |

Verdict: **WP-REL15–17 do what §9 said they would.** The recorders' loop
lag no longer grows. It stays at the 300 ms poll timeout in every hour.
The recorder lags fell to a fifth or less of rel14's: audit 237 ms
(656), clearing 142 ms (753), stats 397 ms (1 076). Correctness is as in
rc2 and rel14. One §10 criterion is missed: `stats.db-wal` reached
326 MB against the 200 MB written in §10 (11.1). The engine queue and the
ALF ack at the opens are slightly above the earlier range (11.2). The run
also found two old defects, X87 and X88, which a chance stop cascade in
a thin book set off (11.3). Neither comes from the rel17 changes.

### 11.1 The pass criteria of §10

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**: met |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.2 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | none in the container log or log.db: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300** KILLs; logon → KILL p50 **0.42 s**, p99 0.75 s, max **0.76 s** (rc2 0.60 s, rel14 0.58 s): met |
| 300 SHUTDOWN checkpoints at the kill and at the stop; scheduler restart line | **300** in `audit-2026-12-22.1.log.zst` (23:03Z) and **300** in `audit.log` (23:50:49Z); one "engine restarted; bringing it from CLOSED to the schedule" (pm-scheduler, 23:04:38Z): met |
| STOP_LIMIT collar refusals ≤ 3 % | **2.04 %** (561 of 27 473; rc2 2.09 %): met |
| At most one plain part per sample (two while one compresses) | max **1** in 860 footprint samples: met |
| Each plain part gone within 30 s, except the part closed at midnight | 54 of 55 gone in 3–8 s (median 6 s). `audit-2026-12-21.52.log` (240 MB, closed at midnight) lived **253 s**, read plain by `archive_day`, as designed: met |
| `audit.parts_compressed` = parts closed less one per day archived | **54** = 55 − 1: met |
| `archive_errors` 0; `archives` 1 with manifest entry | **0**; **1**, `audit-2026-12-21.log.zst` 1.05 GB at 23:04:13Z, manifest line with 20 177 945 lines, 13.9 GB plain; `missed_messages`, `write_errors`, `sequence_discontinuities`, `decode_errors` 0: met |
| `pm-audit-cli verify` after the stop | "OK: 1 day(s) in the manifest, 0 problem(s)" in 46 s: met |
| Disk use ≤ compressed parts + archives + `audit.log` + two plain parts, except during the midnight merge | 854 of 860 samples. The six above are 23:01:28–23:03:58Z, while the merge wrote `audit-2026-12-21.log.zst.part` (23:00:50–23:04:13Z), at most 2.55 GB against 1.74 GB; the host had over 500 GB free: met. The merge took 3 min 23 s against rc2's 81 s because the day held six sim days, not two |
| `storage` line with `C`; `C` on the data files | as in the table above: met |
| Checkpoint and sync threads for the whole run | `pm-stats-checkpoint`, `pm-clearing-checkpoint` and `pm-audit-sync` in all 2 510 samples of `300-threads.csv`, 16:51:41–23:50:45Z, one thread id each (no recorder restarted). CPU over the run: stats checkpointer 405 s, clearing checkpointer 91 s, audit syncer 11 s: met |
| `stats.checkpoint_failures`, `clearing.checkpoint_failures`, `audit.write_errors` 0 | **0**, **0**, **0**: met |
| WAL files at most 200 MB in every sample | `clearing.db-wal` max **50.6 MB**: met. `stats.db-wal` max **325.9 MB**: **missed** (below) |
| `proc.loop_lag_ms`: hour 7 ≤ hour 2 + 100 ms | pm-audit 302 / 302, pm-clearing 301 / 301, pm-stats 301 / 308 (highest minute of the hour): met. Every hour of all three is at 300 ms, the poll timeout, except pm-stats' 385 ms in hour 3 |
| Recorder lags below rel14's | `audit` **237** (656), `clearing` **142** (753), `stats` **397** (1 076) ms: met |
| Latency elsewhere within the wp24–rel14 range | `engine.handle_us_p99` 3 629 µs (3 278–4 536) and `swarm.feed_lag_ms` p99 53–62 ms: met. `engine.queue_ms_p99` **551 ms** (436–499) and `gwy.order_ack_ms_p99` **537 ms** (438–522): slightly above (11.2) |
| No unexplained new WARNING template against rc2 | none (`verdict.py` §7): met |

Method: `verdict.py --previous ~/soaks/rc2-runs`, `analyze.py`, `halts.py`;
the watcher's `~/soaks/rel17-watch/rel17-audit-{events,footprint}.csv` and
`rel17-wal.csv`; `300-threads.csv`; metrics.db `counter_last` and
`v_samples_1m` (the p99 of the per-minute maxima, as in §8.2); log.db; the
audit's `system.gateway_auth`, `risk.kill_switch`, `system.book_checkpoint`,
`risk.band`, `circuit_breaker.*` and `order.*` lines; `lsattr`. The
scripts are in the session scratchpad *(measured)*.

**The stats WAL.** `rel17-wal.csv` samples the file size, and neither
recorder sets `journal_size_limit` (`stats/main.py:816`,
`clearing/store.py:59`). The file never shrinks, so a sample shows the
largest size the WAL has reached so far, not the frames it holds now.
`stats.db-wal` grew at the first two opens: 136 MB at 16:52:41Z, then
325.9 MB at 17:52:42Z. It then stayed at that size through five more
opens, the midnight archive and the engine restart, while `stats.db` grew
to 2.5 GB. It is bounded, but above the 200 MB that §10 set from the
benchmark of §9.5 (72 MB at a steady 3 500 rows a second). An opening
burst is denser than that benchmark. Why the second open went higher than
the first is not measured, because the samples have no frame count. The
old auto-checkpoint let the WAL reach at least its 40 000 pages (164 MB)
before each checkpoint. R-D15.

### 11.2 The lags, against the earlier runs

The p99 of the per-minute maximum, as §8.2, with this run added (different
storage: `C` on the run root and WP-REL17):

| Series | wp24 | wp25 | wp26 | wp27 | rc2 | rel14 | rel17 |
|---|---|---|---|---|---|---|---|
| `engine.handle_us_p99` | 4 073 | 4 536 | 3 401 | 3 329 | 3 278 | 3 338 | 3 629 |
| `engine.queue_ms_p99` | 471 | 499 | 486 | 436 | 449 | 488 | **551** |
| `audit.feed_lag_ms` | 544 | 592 | 541 | 437 | 616 | 656 | **237** |
| `stats.feed_lag_ms` | 993 | 946 | 1 079 | 996 | 1 062 | 1 076 | **397** |
| `clearing.feed_lag_ms` | 676 | 684 | 630 | 637 | 779 | 753 | **142** |
| `gwy.order_ack_ms_p99` (ALF) | 455 | 471 | 522 | 454 | 438 | 473 | **537** |
| `engine.msgs_in` | 6.59 M | 6.24 M | 6.39 M | 6.42 M | 6.52 M | 6.29 M | 6.41 M |

The highest minute of each run hour:

| Run | Series | h1 | h2 | h3 | h4 | h5 | h6 | h7 |
|---|---|---|---|---|---|---|---|---|
| rel14 | `proc.loop_lag_ms` pm-clearing | 470 | 440 | 490 | 709 | 815 | 768 | 903 |
| rel17 | `proc.loop_lag_ms` pm-clearing | 301 | 301 | 301 | 301 | 301 | 301 | 301 |
| rel14 | `proc.loop_lag_ms` pm-stats | 678 | 872 | 950 | 992 | 1 044 | 1 009 | 1 113 |
| rel17 | `proc.loop_lag_ms` pm-stats | 302 | 308 | 385 | 301 | 301 | 302 | 301 |
| rel14 | `clearing.feed_lag_ms` | 471 | 441 | 586 | 681 | 765 | 761 | 983 |
| rel17 | `clearing.feed_lag_ms` | 110 | 126 | 126 | 163 | 145 | 151 | 162 |
| rel14 | `stats.feed_lag_ms` | 678 | 791 | 1 062 | 1 040 | 1 181 | 1 321 | 1 631 |
| rel17 | `stats.feed_lag_ms` | 370 | 424 | 397 | 455 | 372 | 380 | 425 |
| rel17 | `audit.feed_lag_ms` | 171 | 169 | 177 | 237 | 244 | 251 | 481 |

- **The growth is gone** in the clearing and stats lags. `clearing.db`
  reached 543 MB and `stats.db` 2.5 GB, as in rel14. The audit lag's
  481 ms in hour 7 is the hour with the midnight archive (23:00:50–23:04:13Z)
  and the engine restart. Its hours 1–6 stay at 169–251 ms.
- **Engine queue and ALF ack.** The peak minutes are the opening auctions,
  as before: queue p99 at the seven opens 307, 517, 350, 644, 551, 576 and
  542 ms (rel14 293–569, rc2 226–536). The load at the opens was the same:
  94–122 k engine messages in the opening minute (rel14 89–117 k, rc2
  89–121 k). The host was the same too: `host.cpu_pct` averaged 4.4 % with
  a p50 of 1.8 % (rel14 4.6 % and 1.9 %). The restart minute's 1 303 ms is
  the same as rc2's 1 389 ms. The cause of the higher opens is not measured.
  The checkpointer now runs at the opens alongside the engine, where the old
  auto-checkpoint stalled pm-stats instead. That is a candidate cause, by
  inspection only. The engine code is the same as rc2's. R-D15.
- **`engine.handle_us_p99` max 16 119 µs** (21:51Z, start of PRE_OPEN):
  one order, `Slow dispatch: order.new UNH in PRE_OPEN took 16.1 ms (on CPU
  0.7 ms, GC 0.0 ms)`, so it waited off the CPU. One minute; rc2 had a
  7 764 µs minute.

### 11.3 Findings

**X87 (engine and pm-mm-bot, Medium, old): a stop cascade in a thin book
cost HMC two of the seven sim days.** *(measured on the audit and stats.db;
by inspection of `engine/main.py` and `mm_bot/bot.py`)* The full sequence,
with the book, every order and every time stamp, is written up as a case
study: `docs-design/EduMatcher-Case-Study-HMC-2026-12-21.md`. In short:

1. **Day 5, 20:52:37.583Z.**
   - A 39-lot MARKET buy by AI141 filled at 294.93 against MM01's quote,
     and the quote's 200-lot bid at 294.73 was cancelled with it.
   - The trade triggered AI145's 516-lot trailing stop (stop 295.51). Its
     market sell took the whole bid side, 346 lots, from 294.74 down to
     AI277's two-day-old GTC bid of 21 at **241.88**.
   - That print triggered eight more sell stops (8 524 lots), which found
     no bids and were cancelled.
2. **20:52:37.585Z.** An L3 halt for the rest of the day: trigger 241.88,
   reference 294.17, corridor 264.75–323.58. The breaker acts after the
   aggressor's fills, so the trade it judged out of line had printed.
3. **The close, 21:08:40Z.** `_run_closing_backstop` (`engine/main.py:4230`)
   clamped the indicative price (about 241.9, where the dynamic collar had
   kept every order sent during the halt) up to 264.75 and published that
   as `print_price`. No bid was above 241.91, so nothing traded.
4. **Day 6's band.** `_centre_collars_on_close` (`engine/main.py:1761`)
   centred day 6's static band on the last trade, 241.88: 193.50–290.25.
5. **Day 6, 21:52:13Z.**
   - The opening auction printed 241.99.
   - pm-mm-bot quotes from the value model (`mm_bot/bot.py:1380`) and
     quoted bid 294.37 / ask 294.57. Quotes are not collared.
   - AI269's IOC sell with a limit of 241.98 filled at 294.37 (+21.6%),
     and a second L3 halt followed at 21:52:13.656Z, for the rest of
     day 6.
   - The 4 205 refused orders of X88 were sent during this halt.
6. **Day 7.** The band was centred on 294.37, and HMC traded 719 times.

Every rule involved is documented and does what its documentation says.
The defect is the combination:
- The price the breaker rejected becomes the next day's reference.
- The market maker's uncollared quote, priced from the value model, then
  trips the breaker in the other direction.

This is not a regression: the engine and pm-mm-bot code is unchanged since
rc2. Severity Medium rather than Low: a symbol lost two trading days to one
39-lot order.

**X88 (ai_trader, Low, old): when the static and dynamic bands do not
overlap after the trader's safety margin, the trader stops clamping.**
*(repro against the real `SymbolState`; by inspection of
`ai_trader/market_state.py:144`)*

`SymbolState.collar_band(margin=0.9)` shrinks both bands by 10 % and returns
their intersection, or `None` when it is empty. Every caller
(`execution.py:162`, `:321`; `agent.py:286`, `:451`, `:541`) reads `None`
as "no collar" and sends the price unclamped. On day 6 of X87 the trader's
static band was 19 835–28 541 and its dynamic band 28 643–30 231, so the
intersection was empty. The engine's own band was not: 28 553–29 025.

```
SymbolState(collar 20 % / 3 %, static_ref 24188, last_trade 29437).collar_band() -> None
same with last_trade 28800                                                         -> (28023, 28541)
```

On day 6, during the second halt of X87 (21:52:13.657–22:08:40Z), 22
traders sent 4 209 orders near the last trade, and the engine refused
4 205 of them with `STATIC_COLLAR_BREACH` against reference 24 188. Four noise-retail traders (AI042, AI120, AI199, AI273) sent 1 969
of them, at 29 435–29 440 on both sides, one every 1–2 s per trader, paced
by the reject breaker (29 "reject breaker tripped" lines from 21:52Z, against 12–15 in
rc2 and rel14, all of those at the restart). These refusals are the jump in
`verdict.py` §5: LIMIT collar refusals 4 674 (0.33 %) against 445
(0.03 %) in rc2. Without them the count is in rc2's range: 5 303 collar
refusals in stats.db, less those 4 205, leaves 1 098 (rc2 999, rel14 966).

### 11.4 Observations

- **Halts** 3 368 (L1 3 275, L2 91, L3 2); reopen no-cross 36 of 3 358
  (**1.1 %**, rel14 1.1 %, rc2 0.9 %).
- **`INTERNAL_ERROR`** in the AI stop summaries 11 469 (rc2 11 084):
  `ENGINE_UNAVAILABLE` during the 63 s outage, as before.
- **The WARNING templates** are rc2's. "Slow dispatch … in CLOSED" 317
  lines, as in earlier runs.
- **Forensics INFO** against rel14: H2 253 unexplained lasting jumps (247),
  H3 136 spikes (134), H5 3 070 491 orders in 52 combinations (51).

### 11.5 Work packages and decisions

| # | Decision | Recommendation |
|---|---|---|
| R-D15 | The stats WAL at 326 MB (above §10's 200 MB) and the engine queue and ALF ack at the opens slightly above the earlier range. (a) Accept for 1.0.0. Add a For-Later item: a WAL frame gauge from `WalCheckpointer.run_once` and a `journal_size_limit`, so the next soak measures the peak and not the file's largest size; (b) investigate before 1.0.0 | (a) |
| R-D16 | X88: (a) WP-REL18 before 1.0.0; (b) a For-Later item for 1.x | (a) |
| R-D17 | X87: (a) a For-Later item for 1.x; (b) decide and fix before 1.0.0 | (a) |

Decided 2026-12-22: **R-D15 (b)**, **R-D16 (a)**, **R-D17 (b)**.
X87 is written up in full as a case study
(`docs-design/EduMatcher-Case-Study-HMC-2026-12-21.md`).

| # | WP | What | Exit |
|---|---|---|---|
| 18 | WP-REL18 | X88, test-first: when the trader's shrunk bands do not overlap, `collar_band` falls back to the engine's unshrunk intersection, and returns `None` only when that is empty too (then the order is not sent). A test with static_ref 24 188, last trade 29 437 and collar 20 %/3 % fails first | The test fails first, then passes; the `ai_trader` tests; full suite; `make _check` |
| 19 | WP-REL19 | R-D15 (b): investigate the stats WAL peak (11.1) and the slower opens (11.2), writing the result up as §12. (1) From `300-threads.csv`, the CPU of the engine's threads and of `pm-stats-checkpoint` in the opening minutes, rel17 against rel14. (2) A bench in the scratchpad: an opening burst (rows a second as rel17's opening minutes in stats.db) on a copy of the 2.5 GB `stats.db`, with `WalCheckpointer`, recording the frames per pass, the resets and the WAL peak. (3) If a cause shows, a fix WP, test-first | The cause of each is measured, or it is shown which causes are ruled out and how; §12 written; any fix WP added |
| 20 | WP-REL20 | X87, scope per R-D18, test-first. First a scenario test that rebuilds the case study's book (seven bid levels, four ask levels, the trailing stop, the eight stops, MM01's quote) and sends the 39-lot market order, then the close and day 6's open. It must show today's sequence, then the fixed one. Docs: the operator book's risk-controls chapter, the participant guide's "Risk controls you meet", the pm-mm-bot pages | The scenario test fails first, then passes; the engine and `mm_bot` tests; full suite; `make _check`; `mkdocs build --strict` |
| 21 | WP-REL21 | Re-soak after WP-REL18–20, as §10 with the WP-REL19 outcome: the code under `engine/` and `mm_bot/` changes | Plan and analysis as §10 and §11 |

| # | Decision | Recommendation |
|---|---|---|
| R-D18 | X87's fix for 1.0.0. (a) Two changes. After a close at which a halted symbol's backstop printed nothing, the static reference is the backstop's published print (264.75 in the case), not the last trade. pm-mm-bot clamps its quotes into the band it reads from `risk.band`, as the AI traders do. (b) As (a), plus the breaker checks each fill of an aggressor and stops matching before a fill beyond its threshold, so the cascade's 241.88 never prints. (c) The reference rule alone | **(a)**. Each change breaks the chain on day 6. Centred on 264.75, the band (211.80–317.70) holds both the halted market near 242 and the value near 294. A clamped market maker cannot print 21.6% away from the market. The backstop print is also the better reference after a real crash: the breaker's own reference (294.17) would leave a market that fell more than 20% outside the next day's band. (b) changes how matching works and needs its own review, so it should be a For-Later item. (c) leaves day 6's market-maker halt in place |

Decided 2026-12-22: **R-D18 (a)**, as recommended; the per-fill
breaker check of (b) goes to the For-Later list with WP-REL20.

Order: WP-REL18, WP-REL19, WP-REL20, then WP-REL21. WP-REL12
then goes on as in §8.4: the docs/PDF build, the Quick Start on the TestPyPI
package, and 1.0.0 (with VM01 in the bump).

**WP-REL18 outcome (2026-12-22).**
- **`SymbolState.collar_band`** (`ai_trader/market_state.py`): when the
  10 %-shrunk static and dynamic bands do not overlap, it returns the
  engine's own intersection. For HMC on day 6 that is 285.54–290.25. It
  returns `None` only without a collar, or when even the engine's bands do
  not meet.
- **`collar_shut()`** is new and says when the collar accepts no price at
  all. The intersection itself moved to `_collar_intersection`.
- **The five callers**: the order paths (`Executor._finish`, the basket and
  the pair combos) and the amend-to-touch path send nothing when the collar
  is shut. The protection path falls back to a plain STOP, which has no
  price, instead of a bracket or stop-limit whose limit the engine would
  refuse.
- **Tests, written first:**
  - three in `test_ai_trader_market_state.py` (the HMC case, a shut collar,
    no collar);
  - two in `test_ai_trader_execution.py` (a marketable buy is clamped into
    285.54–290.25 where it used to go out at 295.07; a shut collar sends
    nothing);
  - one in `test_ai_trader_agent.py` (shut collar → plain STOP).
- **Failing first:** all six failed before the change. The execution one
  failed on the behaviour itself, the others on the missing method.
- **Checks:** full suite 17 849 passed, 3 skipped; `make _check` clean. No
  book describes the trader's clamp, so no doc change.

## 12. WP-REL19: the stats WAL peak and the slower opens, investigated 2026-12-22

### 12.1 The stats WAL peak *(measured: rel17 data and a bench on this host)*

**The bursts are bigger than the §9.5 bench assumed.** Rows by engine time
(the `msg_id` ULID) in `stats.db`:
- **`order_events`:** at the opens pm-stats stored 5 000–9 400 rows a second
  for more than 30 s. The second open (17:52Z) peaked at 9 423, against the
  steady 3 500 of §9.5. That is about 160 000–170 000 rows per open.
- **`trade_log`:** 36 000–41 000 rows per open, with four indexes, plus one
  `daily_stats` update per trade.
- **The commit pattern:** pm-stats commits once per wake, up to 1 000
  messages (`_DRAIN_PER_WAKE`, `stats/main.py:437`).

**No outside reader.** There was no REST traffic in the run
(`api.http_requests` has no samples), and `pm-api-gwy` opens `stats.db`
only per request (`stats/query.py:100`). So no reader held a snapshot that
could have stopped the WAL from starting over. The growth is pm-stats' own
writer against its checkpointer.

**The bench.** `rel19bench.py` (session scratchpad) works on a copy of the
rel17 `stats.db` (2.5 GB, 7.4 M rows) in a new `+C` directory on the same
btrfs disk as the soaks (deleted afterwards).
- **Writes:** pm-stats' pragmas, one transaction every 0.1 s, inserting
  `order_events` at 9 000 rows a second for 3 s, then 5 000 to 33 s, then
  4 000, plus 0.24 `trade_log` rows and one `daily_stats` update per order
  event.
- **Checkpointer:** the real `WalCheckpointer`.
- **Measured:** the WAL file size every 0.25 s, each commit and each pass.

| Variant | WAL peak | When | Commit p99 / max in the burst |
|---|---|---|---|
| Shipped (`interval_sec` 1.0) | **180 MB** (178 in a second run) | 3.0 s | 66 / 97 ms |
| Old auto-checkpoint (40 000 pages, in the writer) | 173 MB | 11.8 s | **344 / 391 ms** |
| Shipped + RESTART at 25 000 frames (`order_events` only) | 120 MB | 2.8 s | 65 / 72 ms |
| `interval_sec` 0.2 | **58 MB** | 1.8 s | 54 / 77 ms |
| `interval_sec` 0.05 | 56 MB | 0.8 s | 59 / 65 ms |

(Without the trades the shipped variant reached 130 MB, against 120 MB
with RESTART: RESTART changes little.)

**The mechanism.**
1. When idle, the checkpointer waits `interval_sec` (1 s) between passes.
2. The burst's first second therefore puts about 40 000 frames in the WAL
   before any pass runs (frames per pass up to 43 616).
3. Copying them takes up to 194 ms, while the writer adds more. The WAL can
   start over only when a pass ends during one of the writer's pauses, and
   by then the file has reached its largest size.
4. From then on the back-to-back catch-up passes keep up: in every variant,
   the WAL never grew again during the remaining 57–87 s.
5. So the peak is set at the start of each burst and does not add up over
   the day. The soak matches: one size from the second open on.

The soak's 326 MB is higher than the bench's 180 MB. The bench writes only
three of pm-stats' tables, and the soak's opens shared the disk and the
CPU with the rest of the exchange. The mechanism is the same, and the fix
below lowers the bench's peak by two thirds.

**The fix (WP-REL22).** Lower the idle interval to 0.2 s.
- **WAL:** about a third of the peak, with the same commit latency.
- **CPU:** an idle pass costs nothing measurable. The checkpointer thread
  used 0.05 % of a core over 20 idle seconds at 0.2 s, against 0.00 % at
  1 s.
- **Further:** 0.05 s gains nothing more.
- **Tests:** the current tests stay. A new one checks that a burst that
  starts after an idle spell is caught within the interval, with the frames
  the first pass finds kept small.

### 12.2 The slower opens *(measured: rel17 and earlier runs' data)*

`engine.queue_ms` runs from the moment the sender mints a message's id to
the engine's dispatch (`engine/main.py:8970`). So it covers the gateway,
transit and the engine's backlog. The queue p99 at each run's seven opens:

| Run | Start | Queue p99 at the opens (ms), mean | Range |
|---|---|---|---|
| wp24 | 21:50Z | 430 | 221–775 |
| wp25 | 20:50Z | 427 | 247–617 |
| wp27 | 20:50Z | 378 | 265–534 |
| rc2 | 20:50Z | 406 | 226–536 |
| rel14 | 05:50Z | 435 | 293–569 |
| rel17 | 16:50Z | **498** | 307–644 |

(wp26 started at :55, so its opens are at :57 and are not comparable.)

Ruled out:
- **CPU.** From `300-threads.csv` over the opening minute (:52–:53),
  rel17 against rel14:
  - the engine's main thread used 0.61 of a core (0.62), the container
    7.0–8.6 cores of the host's 36 (7.4–8.3);
  - every busy thread is within ±0.04 of rel14;
  - the stats checkpoint thread used 0.10 of a core at the opens.
- **The engine's capacity.** In 20 s windows across the burst, the engine's
  main thread peaks at 0.69–0.75 of a core in **every** run, wp24 to rel17,
  and never reaches 1.0. The backlog does not come from a saturated engine,
  and that profile is the same in all six runs.
- **Load.** 94–122 k engine messages in each opening minute (rel14 89–117 k,
  rc2 89–121 k); host CPU average 4.4 % (rel14 4.6 %).
- **Engine stalls.** "Slow dispatch" lines in the opening minutes are almost
  all waiting off the CPU (1–3 ms of CPU in 15–77 ms):
  - rel17 26 lines, 495 ms off the CPU;
  - wp24, on the old code and copy-on-write storage, 25 lines and 473 ms;
  - the others 4–19 lines and 61–335 ms.

  rel17 is inside the earlier range.

Not found: what makes rel17's mean about 60–120 ms higher. The per-open
spread within a run is ±100 ms or more, so the difference is about two
standard errors from one run of the new code. The data cannot tell a cause
from chance:
- the thread samples are 10 s apart;
- nothing records the time a thread waits on I/O or the GIL.

A candidate, by inspection only: the checkpointers now copy frames during
the burst, at the same time as the engine works, on the same disk.

**Next.** WP-REL21's re-soak gives a second run of the new code, with
WP-REL22's shorter interval. If its mean queue p99 at the opens is again
above 435 ms, the next step is a run with off-CPU sampling of the engine
and the gateways at the opens (for example `perf sched` or `py-spy --idle`)
to find what the main threads wait on. That would be a For-Later item, not
a 1.0.0 blocker: the opens stay sub-second, and nothing was lost.

### 12.3 Decision

| # | Decision | Recommendation |
|---|---|---|
| R-D19 | (a) WP-REL22 now, before WP-REL20, so that WP-REL21's re-soak covers it; (b) leave the 1 s interval | **(a)**. One constant, a third of the WAL peak in the bench, no measurable cost, and the re-soak checks it at no extra cost |

Decided 2026-12-22: **R-D19 (a)**.

**WP-REL22 outcome (2026-12-22).**
- **The change** (`wal_checkpointer.py`): the new `IDLE_INTERVAL_SEC = 0.2`
  is the default `interval_sec`. pm-stats and pm-clearing both use the
  default. The module docstring gives the bench figures of §12.1.
- **The test, written first:**
  `test_an_idle_checkpointer_looks_often_enough_to_catch_a_burst` checks
  that idle passes come at most 0.5 s apart.
  - Before the change it failed on gaps of 1.0 s.
  - After it, it passed in the full suite and in ten runs in a row.
- **Ledger** (`log_ledger/entries/wal_checkpointer.yaml`):
  - a failed checkpoint is retried five times a second, not every second;
  - a correction to WP-REL17's own text: the `-wal` file stops growing
    after a successful checkpoint but keeps its size until the recorder
    closes the database (no `journal_size_limit`), where the text said it
    shrinks.
- **Checks:** full suite 17 850 passed, 3 skipped; `make _check` and
  `pm-log-cli ledger check` clean. No book mentions the interval.

**WP-REL20 outcome (2026-12-22), X87 per R-D18 (a).**
- **The scenario test** (`tests/test_engine_x87_hmc_case.py`) rebuilds HMC's
  book of 20:52:37.583Z with the soak's settings: collar 20 %/3 %, breaker
  L1 4 %, L2 8 %, L3 15 % rest of day, a 12.5 s window, a ±10 % corridor.
  - It has the eight bids (one of them the GTC at 241.88), the eight sell
    stops, the 516-lot trailing stop 2.93 behind a 298.44 high, and MM01's
    200 × 200 quote. Then comes the 39-lot market buy.
  - `test_the_cascade_as_it_happened` pins the sequence, which is unchanged:
    the same ten prints in order, the quote's bid cancelled first, nine stops
    triggered, 170 and 8 524 lots cancelled for lack of bids, an L3 halt with
    no resume time.
  - The halted book is then built near 241.9 and the session closed. The
    backstop clamps to the corridor's low edge (263.39 in the test; 264.75 in
    the soak, where the window held different trades) and trades nothing.
- **Engine** (`engine/main.py`): `_run_closing_backstop` records, in the new
  `_close_prints`, a clamped or in-corridor print whose uncross traded
  nothing. `_centre_collars_on_close` centres the static band on it instead
  of the last trade. The record is cleared at the next `PRE_OPEN`.
- **Checkpoint** (`engine/persistence.py`): `book_stats.json` keeps the
  record as the collar's optional `close_print`, validated on load like the
  rest of the entry. It is restored at startup, so `_start_risk_afresh` (the
  first `PRE_OPEN` of a new day after a restart) centres there too.
- **pm-mm-bot** (`mm_bot/bot.py`): it subscribes to `risk.band.<SYM>` and
  keeps the band and the last trade in ticks.
  - `_send_quote` clamps both legs into the window `validate_collar` would
    apply, one tick apart when both land on the same edge, and sends nothing
    when the bands do not meet.
  - Before the first band it quotes as before.
- **Tests, written first:**
  - five engine scenario tests. The two X87 ones failed first, with
    reference 24188 against the backstop's 26339. The pinned cascade, the
    "used once" case and the backstop that trades passed before and after;
  - two corrupt `close_print` cases and one well-formed one in
    `test_engine_corrupt_startup_state.py`. The corrupt ones were accepted
    before;
  - six in `tests/test_mm_bot_collar.py`. Four failed first: the bot sent
    294.37/294.57 into a 234.73–249.24 window, quoted under a shut collar,
    and could not stay two-sided at an edge.
- **Forensics:** `matching.py` reads the published band, so it follows the
  new reference. The differential check's shifted collar converts the new
  reference as it does the last trade (by inspection).
- **Docs:**
  - the operator book's risk-controls chapter (the static reference, and
    the backstop that trades nothing);
  - the participant guide's "Risk controls you meet";
  - the reference manual's `pm-mm-bot`;
  - the operator book's market-model chapter (anchored quotes within the
    bands).
- **For-Later:** L050, the breaker check inside the matching walk
  (R-D18 (b)).
- **Checks:** full suite 17 864 passed, 3 skipped; `make _check` and
  `mkdocs build --strict` clean.

## 13. WP-REL21: the re-soak after WP-REL18, 20 and 22, planned 2026-12-22

What it is to confirm:
- WP-REL18: the AI traders clamp into the engine's band when their shrunk
  bands miss.
- WP-REL20: a halted close's backstop print becomes the next reference, and
  pm-mm-bot keeps its quotes inside the bands.
- WP-REL22: the checkpointer checks the WAL every 0.2 s when idle.
- Nothing else changed: correctness as rc2, rel14 and rel17, and the
  recorder lags as flat as in rel17.

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc2-rel21` (id `764c3468323a`), built 2026-12-22 04:11 by `tools/soak/build-image.sh rel21` from `14c7001` (WP-REL18, 20, 22 on top of rel17's `266407f`) |
| Run | 2026-12-22 04:50 → 11:50 CET (7 h), 300 traders, `EM_SPEED=24`; forensics about 50 min after the stop (about 12:40). Run root `~/soaks/rel21-runs` (new, so `run.sh` sets `+C`), timer `edumatcher-rel21-soak`, log `~/soaks/rel21-runs.log` |
| Phases | Start minute :50, as rel17: continuous trading :51:39–:07:54 of each hour. The run does not cross midnight: rel17 covered the midnight restart and the day archive, and these WPs do not touch date handling |
| Kill | `pm-engine` SIGTERM, `long` (down ~60 s), at 06:03, 11 minutes into sim day 2's continuous phase, as rel14's 08:03. pm-mm-bot restarts with the engine |
| Watchers | `auditwatch.py` (timer `edumatcher-rel21-watch`) and `walwatch.sh` (timer `edumatcher-rel21-wal`, WAL file sizes every 30 s), both from 04:50:30 for 7 h 10 min, into `~/soaks/rel21-watch/` |
| Host | Before the start: full suite 17 864 passed, 3 skipped on this tree, `make _check` and `mkdocs build --strict` clean (WP-REL20 outcome). Nothing on the host from the start until the forensics end |

**Pass criteria.** As §10, without the midnight items, compared with rel17:

- **Forensics and restart.**
  - Forensics 53 PASS + 6 INFO, 2 engine starts.
  - H6 `down_s` ≥ 55 s, `missing` empty; 0 `MAX_ERRORS`.
  - Every AI gateway holding orders KILLs within 2 s of its first logon.
  - 300 SHUTDOWN checkpoints at the kill and 300 at the stop; one
    pm-scheduler "engine restarted" line.
- **Audit.**
  - At most one plain part per footprint sample (two while one is being
    compressed), each gone within 30 s.
  - `audit.parts_compressed` equal to the parts closed; `audit.archives` 0;
    `archive_errors`, `write_errors`, `missed_messages` 0.
  - `pm-audit-cli verify` passes after the stop.
- **Storage and recorders.**
  - The `storage` line with `C`, and `C` on the data files.
  - `pm-stats-checkpoint`, `pm-clearing-checkpoint` and `pm-audit-sync` in
    `300-threads.csv` for the whole run; checkpoint failures 0.
- **The WAL (WP-REL22).** `stats.db-wal` and `clearing.db-wal` at most
  200 MB in every sample of `rel21-wal.csv` (rel17: 326 MB and 51 MB).
- **The recorder lags.**
  - `proc.loop_lag_ms` of pm-audit, pm-clearing and pm-stats: hour 7 ≤
    hour 2 + 100 ms.
  - The p99 of the per-minute maxima of the audit, clearing and stats feed
    lags below rel14's (656, 753, 1 076 ms). rel17 had 237, 142, 397.
- **The collar refusals (WP-REL18).**
  - LIMIT collar refusals ≤ 0.1 % of LIMIT orders sent (rc2 0.03 %, rel17
    0.33 % with HMC's day 6).
  - No gateway with more than 100 `STATIC_COLLAR_BREACH` refusals in one
    sim day.
  - STOP_LIMIT collar refusals ≤ 3 %.
- **The market maker's quotes (WP-REL20).**
  - No MM01 trade outside the static band of the day's `risk.band`, or more
    than the dynamic band from the previous trade, from MM01's first band on.
    The one exception, reported separately: between the engine restart and
    the next close the restarted bot may not have seen a band (the engine
    publishes one at its start, possibly before the bot subscribes).
- **The backstop reference (WP-REL20).** For every symbol that ends a day
  halted with a `CLOSING_BACKSTOP` resume whose print traded nothing, the
  next `risk.band` reference equals that print. Whether it happens depends
  on the market; if it does not, the criterion is "not exercised", and the
  scenario test of WP-REL20 stands for it.
- **The opens (§12.2).** The engine queue p99 at the seven opens: if their
  mean is again above 435 ms (rel17 498 ms), a For-Later item for a run with
  off-CPU sampling of the engine and gateways at the opens. Not a pass/fail
  item.
- **Latency elsewhere:** `engine.handle_us_p99`, `gwy.order_ack_ms_p99` and
  `swarm.feed_lag_ms` within the wp24–rel17 range.
- **Warnings:** no new WARNING template against rel17 that the analysis
  does not explain.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/rel21-runs
--previous ~/soaks/rel17-runs`, then the soak skill's steps and the scripts
of §11 and §12 (session scratchpad), rerun on this run's dates.


## 14. WP-REL21: the re-soak after WP-REL18, 20 and 22, analysed 2026-12-22

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc2-rel21` (id `764c3468323a`), commit `14c7001`, as planned in §13 |
| Run | 2026-12-22 04:50:41 → 11:50:52 CET, 7 h; forensics until 12:40:32 (exit 0) |
| Storage | `status`: `storage fs=btrfs attrs=---------------C------`; `lsattr` shows `C` on the run root, `stats.db`, `clearing.db`, `metrics.db`, `log.db`, `audit.log` and `audit/` |
| Restart | `pm-engine` SIGTERM 06:03:15 (`long`), down **63.4 s**, 7 054 orders restored in 0.22 s, back in phase 0.78 s, all sessions back 1.04 s, first trade 0.76 s (H6) |
| Health | 0 `AUTH_FAILED`; 586 `AUTH_REQUIRED`, all at the restart (rel17 912); 0 ERROR or CRITICAL lines in log.db |
| Audit | 54 parts closed, 54 compressed; no day archive (the run does not cross midnight) |
| Forensics | **53 PASS, 6 INFO**, 0 FAIL |

Verdict: **WP-REL18 and WP-REL20 do what they were meant to; WP-REL22
only partly.**
- **LIMIT collar refusals** are back in rc2's range: 0.03 % (rel17 0.33 %).
  The run has no static-band refusal at all.
- **No MM01 trade outside the static band.** The one symbol that ended a
  day halted with a backstop print that traded nothing (UNP, day 6) got
  that print, 163.24, as day 7's reference, and traded 829 times on day 7.
- **The stats WAL** reached 257 MB against §13's 200 MB (rel17 326 MB). The
  criterion is missed again (14.1).
- **The recorder lags** stay flat and well below rel14's, and the opens are
  back in the earlier range.
- **One new finding, X89 (pm-mm-bot, Low).** The market maker sees no band
  until the first close after it starts. On day 1 and in the minutes after
  the restart it quoted unclamped, as before WP-REL20 (14.3).

### 14.1 The pass criteria of §13

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**; `engine start (run 2)` at 05:04:19Z: met |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.4 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | none in the container log or log.db: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300** KILLs; logon → KILL p50 **0.34 s**, p99 0.62 s, max **0.62 s** (rel17 0.76 s): met |
| 300 SHUTDOWN checkpoints at the kill and at the stop; scheduler restart line | **300** at 05:03Z and **300** at 10:50Z; one "engine restarted; bringing it from CLOSED to the schedule" (pm-scheduler, 05:04:19.8Z): met |
| At most one plain part per footprint sample (two while one compresses), each gone within 30 s | max **1** in 860 samples; all 54 parts gone in 4–8 s (median 6 s): met |
| `audit.parts_compressed` equal to the parts closed; `archives` 0; `archive_errors`, `write_errors`, `missed_messages` 0 | **54** = 54; **0**; **0**, **0**, **0** (and `sequence_discontinuities`, `decode_errors` 0): met |
| `pm-audit-cli verify` after the stop | "OK: 0 day(s) in the manifest, 0 problem(s)": met. With no midnight there is no day archive, so it had nothing to check beyond the empty manifest |
| `storage` line with `C`; `C` on the data files | as in the table above: met |
| Checkpoint and sync threads for the whole run; failures 0 | `pm-stats-checkpoint`, `pm-clearing-checkpoint`, `pm-audit-sync` in all 2 510 samples of `300-threads.csv`, one thread id each. CPU over the run 506 s, 135 s and 11 s (rel17 405, 91, 11). `stats.checkpoint_failures`, `clearing.checkpoint_failures` 0: met |
| WAL files at most 200 MB in every sample | `clearing.db-wal` max **37.0 MB** (rel17 50.6): met. `stats.db-wal` max **256.6 MB** (rel17 325.9): **missed** (below) |
| `proc.loop_lag_ms`: hour 7 ≤ hour 2 + 100 ms | pm-audit 301 / 302, pm-clearing 301 / 301, pm-stats 308 / 301 (highest minute of the hour): met |
| Recorder lags below rel14's (656, 753, 1 076 ms) | `audit` **177** (rel17 237), `clearing` **169** (142), `stats` **426** (397) ms: met |
| LIMIT collar refusals ≤ 0.1 % | **0.03 %** (454 of 1 398 330; rel17 0.33 %, rc2 0.03 %): met |
| No gateway with more than 100 `STATIC_COLLAR_BREACH` refusals in a sim day | **0** static refusals in the whole run (rel17 4 205, of them 531 by AI042 on day 6). All 1 086 collar refusals are dynamic (rel17 1 098 without HMC's day 6, rc2 999): met |
| STOP_LIMIT collar refusals ≤ 3 % | **2.14 %** (574 of 26 776; rel17 2.04 %): met |
| No MM01 trade outside the bands from MM01's first band on | Static band: **0** of 591 258 MM01 trades: met. Dynamic band: see 14.3. Met for the bot's own quotes once it had a band; the bot had none on day 1 either (X89) |
| The backstop reference | **Exercised.** UNP ended day 6 halted (L3); the backstop clamped to 163.24 and traded nothing (`auction.result` eq_qty 0, imbalance 1 204 SELL); day 7's `risk.band` reference is **16 324**: met. UAL's backstop on day 5 traded (2 015 lots at 50.16), so its reference stayed the last trade |
| The opens | engine queue p99 at the seven opens 348, 292, 351, 463, 499, 418 and 552 ms, mean **418 ms** (rel17 498 ms): at or below 435 ms, so no For-Later item |
| Latency elsewhere within the wp24–rel17 range | `engine.handle_us_p99` 3 210 µs (3 278–4 536), `engine.queue_ms_p99` 463 ms (436–551), `gwy.order_ack_ms_p99` 445 ms (438–537), `swarm.feed_lag_ms` p99 48–57 ms: met |
| No unexplained new WARNING template against rel17 | one: "[AI0nn] cannot reach ALF gateway 127.0.0.1:5565: Connection refused", 43 lines, all at 10:50:48.73Z, when the container stopped: the gateway went down a moment before the swarm. Shutdown order, not a defect: met |

Method: `verdict.py --previous ~/soaks/rel17-runs`, `halts.py`; the
watcher's `~/soaks/rel21-watch/rel21-audit-{events,footprint}.csv` and
`rel21-wal.csv`; `300-threads.csv`; metrics.db `counter_last` and
`v_samples_1m` (the p99 of the per-minute maxima); log.db; the audit's
`system.gateway_auth`, `risk.kill_switch`, `system.book_checkpoint`,
`risk.band`, `circuit_breaker.*`, `auction.result`, `quote.*` and
`order.*` lines; clearing.db `trade_events`; `lsattr`. The scripts are in
the session scratchpad *(measured)*.

**The stats WAL.** `rel21-wal.csv` shows the same pattern as rel17's. The
file grew at the first two opens and never again: 127.9 MB at 03:52:41Z,
then 256.6 MB at 04:52:42Z (rel17: 136 MB, then 326 MB). It stayed at that
size for the five opens after, while `stats.db` grew. WP-REL22's 0.2 s
idle interval lowered the peak by a fifth. The bench of §12.1 promised
58 MB. So the bench does not model a real opening burst, and the run
cannot say why: the file size is a high-water mark, and nothing records
the frames the WAL held. The checkpointer was not short of CPU. Its busiest
10 s window used 0.21 of a core (rel17 0.17). The WAL stays bounded and the
recorder lags stay flat, so it costs disk space and nothing more. R-D20.

### 14.2 The lags, against the earlier runs

The p99 of the per-minute maximum, as §11.2:

| Series | rc2 | rel14 | rel17 | rel21 |
|---|---|---|---|---|
| `engine.handle_us_p99` | 3 278 | 3 338 | 3 629 | 3 210 |
| `engine.queue_ms_p99` | 449 | 488 | 551 | 463 |
| `audit.feed_lag_ms` | 616 | 656 | 237 | 177 |
| `stats.feed_lag_ms` | 1 062 | 1 076 | 397 | 426 |
| `clearing.feed_lag_ms` | 779 | 753 | 142 | 169 |
| `gwy.order_ack_ms_p99` (ALF) | 438 | 473 | 537 | 445 |
| `engine.msgs_in` | 6.52 M | 6.29 M | 6.41 M | 6.38 M |

The highest minute of each run hour:

| Series | h1 | h2 | h3 | h4 | h5 | h6 | h7 |
|---|---|---|---|---|---|---|---|
| `proc.loop_lag_ms` pm-clearing | 301 | 301 | 317 | 301 | 301 | 301 | 301 |
| `proc.loop_lag_ms` pm-stats | 302 | 301 | 372 | 301 | 301 | 301 | 308 |
| `audit.feed_lag_ms` | 172 | 460 | 158 | 234 | 173 | 174 | 283 |
| `clearing.feed_lag_ms` | 103 | 210 | 208 | 169 | 177 | 123 | 178 |
| `stats.feed_lag_ms` | 453 | 416 | 385 | 448 | 515 | 438 | 413 |

- **Flat**, as in rel17. The audit lag's 460 ms in hour 2 is the restart
  hour. In rel17 the restart and the midnight archive fell in hour 7.
- **The host** was as quiet as in rel17: `host.cpu_pct` averaged 4.4 %, with
  a p50 of 1.8 % (rel17 4.4 % and 1.8 %).
- **The opens** are back in the rc2–rel14 range. The engine and pm-mm-bot
  changes do not touch the opening path. So §12.2's question (why rel17's
  opens were slower) has no answer, and no longer needs one.
- **`engine.handle_us_p99` max 5 168 µs** at 08:07Z, the close of day 5:
  one minute.

### 14.3 Findings

**X89 (pm-mm-bot, Low, as old as WP-REL20): the market maker has no band
until the first close after it starts.** *(measured on the audit; by
inspection of `engine/main.py:1699` and `mm_bot/bot.py:1451`)*

`_collar_window` returns `None` until the bot has seen a `risk.band`, and
`_send_quote` then sends the value-anchored prices unclamped, as before
WP-REL20. The engine publishes the bands at its start and at every close.
At its start pm-mm-bot is not yet subscribed, so its first band comes at
the first close. §13 expected this after the restart. It also holds on day
1 of a fresh start:
- the engine published day 1's bands at 03:50:46.0Z;
- after the restart, it published them at 05:04:20.2Z;
- the bot's first bands came at the closes, 04:08:41Z and 05:08:40.9Z.

Each MM01 `quote.new` was checked against the band and the last trade at
that point in the audit (engine publish order):

| Bot had a band | Quotes | Outside the collar | Largest distance from the last trade |
|---|---|---|---|
| no (day 1 until 04:08:41Z; 05:04:20–05:08:41Z) | 65 346 | **856 (1.3 %)** | 12.9 % |
| yes | 262 285 | 71 (0.03 %) | 10.0 % |

- **Without a band.** The largest case set off an L2 halt.
  - At 03:59:25.84Z SNOW reopened at 54.98.
  - 120 ms later MM01 quoted bid 62.04 / ask 62.24, priced from the
    value model, and its bid swept the asks up to 56.34.
  - At 03:59:30.99Z it re-quoted bid 62.05, and AI014 sold into it.
    The trade was 12.9 % above the last trade, and SNOW halted (L2,
    reference 55.10).
- **With a band.** The 71 quotes outside are races. The bot clamps to the
  last trade it has received, and the engine judges against the last trade
  it has printed. The largest is LLY at 04:52:42.6Z, right after the open:
  the quote went out before the opening auction's print (97.72) reached
  the bot.
- **The trades.** Counted per trade, more MM01 trades lie outside the
  dynamic band than quotes do. Most are legs that were inside the band
  when quoted and were filled after the market moved, by orders the
  collar does not check. Of the aggressors' order types, 371 were
  triggered trailing stops (which become MARKET orders). That is the
  documented design: MARKET orders are not collared.

The fix belongs at start-up: the bot needs the band before it quotes. It
already asks the engine for its symbols (`topic_symbols`) at start. The
reply carries `prev_close` but not the collar reference, and the two differ
after a backstop close (WP-REL20) and after a fresh start. R-D21.

### 14.4 Observations

- **UNP's L3 on day 6 is X87 again, on the buy side.**
  - UNP fell from 184.74 to 147.67 in 96 s after the open (08:52:16 to
    08:53:52Z), through four reopening auctions.
  - At 08:54:03.117Z AI073 sold one lot into MM01's bid at 153.13. That
    bid sat at the top of the dynamic band, because its value was above
    the market.
  - That trade triggered AI069's and AI195's trailing buy stops. AI069's
    market buy took 17 lots at 153.55. The asks were empty from there up
    to AI288's GTC iceberg at 184.77, placed at 08:52:17Z when UNP traded
    there.
  - The print triggered five more buy stops, which filled at 184.77, and
    the breaker then halted UNP for the rest of the day: trigger 184.77,
    reference 148.40.
  - The breaker acts after the whole sweep: L050, already on the For-Later
    list. WP-REL20 did its part:
    - MM01's 153.13 was inside the band;
    - day 7's reference was the backstop's 163.24, not the 184.77 print;
    - UNP traded 829 times on day 7 (the median symbol 606).
- **Stops that a closing auction's print triggers trade after the close.**
  At UAL's backstop (08:08:40.648Z) the print at 50.16 triggered AI195's
  trailing buy stop. It became a MARKET order and bought 127 lots at 50.17
  from the book, after `session.transition` to CLOSED (08:08:40.586Z). In
  this run, closing prints triggered 53 stops and gave 59 CONTINUOUS
  trades. The other runs show the same: rel17 60, rel14 62 and rc2 55
  CONTINUOUS trades in the seconds after a close. So it is old. The
  participant guide says the stops an uncross triggers execute
  (`020-order-types.md:850`), but not that this holds after the close.
  R-D22.
- **Halts** 3 253 (L1 3 194, L2 58, L3 1); reopen no-cross 35 of 3 251
  (**1.1 %**, rel17 1.1 %).
- **Fewer reject-breaker lines.** 8 "reject breaker tripped" lines, all at
  the restart (rel17 29, 17 of them from HMC's day 6). 150 "Slow dispatch
  … in CLOSED" lines (rel17 178).
- **Forensics INFO** against rel17: H2 273 (253), H3 136 (136), H4 10,
  H5 11 combinations.

### 14.5 Work packages and decisions

| # | Decision | Recommendation |
|---|---|---|
| R-D20 | The stats WAL at 257 MB, above §13's 200 MB. (a) Accept for 1.0.0, with a For-Later item: a WAL frame gauge from `WalCheckpointer.run_once` and a `journal_size_limit`, so a soak measures the frames at the peak and not the file's high-water mark; (b) investigate further before 1.0.0 | **(a)**. It is bounded (reached at the second open in both runs, never again), it does not affect the lags, and 0.2 s did lower it. Without a frame count, another investigation would be guessing again |
| R-D21 | X89. (a) WP-REL23 before 1.0.0, without a re-soak. The engine's symbols reply carries each symbol's collar band (reference, static low and high, dynamic width), and pm-mm-bot takes its band from that reply at start, before its first quote; a wired test starts the bot after the engine and checks its first quote is clamped. (b) As (a), with a re-soak. (c) A For-Later item for 1.x | **(a)**. The change is small and confined to start-up. Unit and wired tests can show it, and a soak would only add the same numbers. The AI traders read the same reply (they fall back to `prev_close` today), so they gain the right reference too |
| R-D22 | Stops that a closing auction's print triggers trade after the close (old, about 8 trades a day). (a) A For-Later item for 1.x: decide whether such a stop waits for the next session or is cancelled, and document it; (b) decide and fix before 1.0.0 | **(a)**. It is old, small, and every check passes. Choosing the rule is a market-model decision, not a bug fix |

| # | WP | What | Exit |
|---|---|---|---|
| 23 | WP-REL23 | X89, per R-D21. Test-first: (1) a wired test that starts the engine with a collar, then pm-mm-bot, and checks that the bot's first quote lies inside the static band and the dynamic band (fails today: the bot has no band until the close); (2) a test of the symbols reply's new band fields. Then the reply fields, the bot's start-up path, the AI traders' `on_reference` taking the band reference when no `risk.band` has come, and the message reference | Both tests fail first, then pass; the `mm_bot`, `ai_trader` and engine tests; full suite; `make _check`; `mkdocs build --strict` |
| 24 | WP-REL24 | The For-Later list, text only: R-D20 (a) and R-D22 (a) as new rows L051 and L052 with their sections; UNP's day 6 of rel21 added to L050 as its second case | The rows and sections written; `mkdocs build --strict` if a book links them |

Then WP-REL12 goes on as in §8.4: the docs/PDF build, the Quick Start
on the TestPyPI package, and 1.0.0 (with VM01 in the bump).

Decided 2026-12-22: **R-D21 (a)** ("do rel23"). R-D20 and R-D22
were decided in §15.

**WP-REL23 outcome (2026-12-22), X89 per R-D21 (a).**
- **The symbols reply** (`system.symbols`, `SymbolInfo` in
  `spec/messages/system.yaml`) has five new optional fields:
  - `collar_reference_price_ticks`, `collar_static_low_ticks`,
    `collar_static_high_ticks` and `collar_dynamic_band_pct`, the band as
    `risk.band` gives it;
  - `last_trade_price_ticks`, the centre of the dynamic band.

  The engine fills them in `_handle_symbols_request` from `_collars` and
  the book. All are absent on a symbol without a collar or a trade. They
  are additive, so the REST contract (`spec/rest/openapi.json`) and the
  message reference were regenerated.
- **pm-mm-bot** reads them in `_request_symbols`, through the same
  `_handle_band` as `risk.band`, and takes the last trade. Its first quote
  is now clamped, on day 1 and after a restart.
- **The AI traders** take `collar_reference_price_ticks` as their static
  reference in `on_symbols`, unless a `risk.band` has already set it.
  After a halted close it is the backstop print, where `prev_close` would
  give the last trade.
- **Tests, written first:**
  - four in `test_mm_bot_engine_wired.py` (`TestBandAtStart`, the real
    engine with a 20 %/3 % collar around 100.00, the bot started after it):
    - the reply carries the band;
    - a symbol without a collar has none;
    - with a mid of 130.00, the first quote is one the engine's collar
      accepts;
    - with a last trade of 105.00, the first quote lies within
      101.85–108.15;
  - two in `test_ai_trader_market_state.py`: the collar reference wins over
    `prev_close`, and a band already seen is kept.
- **Failing first:** the reply test, both quote tests and the
  collar-reference test failed before the change (KeyError; a quote at
  129.95 refused with `STATIC_COLLAR_BREACH`; 130.05 above 108.15; 241.88
  kept). The no-collar and band-seen tests passed before and after.
- **Harness:** the wired harness builds its books after the engine loads
  its configuration, so a configured collar is never seeded there. The
  tests install the collar on the engine directly, as its start-up leaves
  it.
- **Docs:** the reference manual's pm-mm-bot paragraph now says where the
  bot gets its band. The message reference is generated.
- **Checks:** full suite 17 870 passed, 3 skipped; `make _check` clean
  (after `make openapi`); `mkdocs build --strict` clean.

## 15. Lessons from the release soaks, and the plan to 1.0.0: decided 2026-12-22

### 15.1 Lessons

The release series ran four 7-hour soaks with 300 traders: rc2, rel14,
rel17 and rel21. Each gave 53 PASS + 6 INFO, once the X86 oracle bug was
fixed. What they found:

- **Each soak after an engine or market-maker change found a new
  interaction defect.**
  - rel17 found X87 and X88;
  - the re-soak after WP-REL20 found X89;
  - the post-close stop trades (14.4) and UNP's cascade (L050) were found
    the same way.

  None of these is a single rule that is wrong. Each is a combination of
  documented rules that no test chose to combine (lessons-learned T7, R8;
  case study `EduMatcher-Case-Study-HMC-2026-12-21.md`). So the soaked
  commit must be the released commit.
- **Messages the engine sends once at its start miss late subscribers.**
  X81 (`system.startup`), X85 (resent subscriptions dropped) and X89
  (`risk.band`) are one class (lessons-learned T5). Each such message needs
  a request path, or a reply that carries the same state.
- **A criterion needs a gauge that measures it.** The WAL criterion was
  missed twice:
  - the soak sampled the file size, a high-water mark, so neither run
    could say why;
  - the bench behind the 200 MB limit predicted 58 MB, and the soak gave
    257 MB.

  A bench must be checked against soak data before it sets a limit.
- **Some anomalies go away.** rel17's slower opens (WP-REL19) were never
  explained and were back in range in rel21. When a re-soak is cheap, it
  can be the answer.
- **The analysis scripts drift.** They were rewritten for every run, and
  the first market-maker check of §14 compared fills within one sweep and
  mixed the audit's write clock with the engine's. The recurring checks
  belong in `tools/soak/verdict.py`.
- **Capacity.** With rc2, rel14, rel17 and rel21, the 300-trader soak has
  now run clean four more times, so lessons-learned R10 is met at 300.

### 15.2 Decisions (2026-12-22)

| # | Question | Decision |
|---|---|---|
| R-D20 | The stats WAL at 257 MB | **Accept for 1.0.0, and add the gauge before 1.0.0**: a WAL frame gauge from `WalCheckpointer.run_once` for pm-stats and pm-clearing, and a `journal_size_limit`, so the final soak measures the frames at the peak |
| R-D22 | Stops that a closing print triggers trade after the close | **Fix before 1.0.0.** The closing auction's and the closing backstop's prints do not evaluate stops. A DAY stop expires with the day as now; a GTC stop carries over untriggered, to be judged by the next session's trades. Default for the WP: the closing print does not ratchet a trailing stop either, but it still sets the last trade price |
| R-D23 | One more soak before the tag | **Yes**: a 7 h soak on the commit to be tagged, after every pre-1.0 WP |
| R-D24 | Its timing | **Across midnight**: start at about 20:50, kill `pm-engine` after midnight (as rel17), so the day archive and the X62 case run on the final code |
| R-D25 | Other messages sent only at start | **Check before 1.0.0**: the restart halts (`_publish_restart_halts`), book snapshots, trace and checkpoints of `_startup` (`engine/main.py:1681`). A fix WP, like WP-REL23, only for a real gap |
| R-D26 | Known limitations | **A "Known limitations" section** in the CHANGELOG and the GitHub release text: L050 and the other user-visible open items |
| R-D27 | Optional items | **All three before 1.0.0**: R6 (a dashboard threshold on `engine.queue_ms_p99`, gauge scopes in the operator metric table), the recurring soak checks moved into `verdict.py`, and this write-up |

### 15.3 Work packages

| # | WP | What | Exit |
|---|---|---|---|
| 24 | WP-REL24 | Text: UNP's day 6 of rel21 added to L050 as its second case; the "Known limitations" text drafted for the 1.0.0 CHANGELOG and GitHub release (L050 and any other user-visible open item at the time) | Written; `mkdocs build --strict` if a book links it |
| 25 | WP-REL25 | R-D20, test-first: the WAL frame gauge (`stats.wal_frames_max`, `clearing.wal_frames_max`, the largest pass of the sampling interval) and `journal_size_limit` on both recorders; operator metric table and log ledger as needed | A test that a burst shows in the gauge and that the `-wal` file shrinks after a reset; full suite; `make _check`; docs |
| 26 | WP-REL26 | R-D22, test-first: a closing-auction print and a closing-backstop print do not trigger or ratchet stops; a GTC stop is still resting, untriggered, the next session. The oracle (`sim_forensics`) in the same change (R7). Docs: the participant guide's order types (`020-order-types.md:850`), the operator risk-controls chapter, the message reference where it says what an uncross triggers | Tests with a DAY stop, a GTC stop and a trailing stop at a closing auction and at a backstop fail first; engine and forensics tests; full suite; `make _check`; `mkdocs build --strict` |
| 27 | WP-REL27 | R-D25: for each one-shot start-up message, who needs it and how a late subscriber learns that state; a finding table here. A fix WP only for a real gap | Table written; a fix WP added or "none needed" with the reason |
| 28 | WP-REL28 | R-D27 / R6: an `engine.queue_ms_p99` threshold in pm-monitor and dash-gui, set from the soak data (opens 292–552 ms; restart minute about 1.3 s); the scope and sample floor of the engine and recorder gauges in the operator metric table | Test of the threshold; full suite; `make _check`; docs |
| 29 | WP-REL29 | R-D27: move into `tools/soak/verdict.py` the checks redone for each run: the recorder lags (p99 of the per-minute maxima, hourly maxima), collar refusals by kind and per gateway-day, MM01 quotes against the band in audit order, the backstop reference, the WAL samples and gauge, and the opens' queue | Run on rel21's data, it gives §14's numbers |
| 30 | WP-REL30 | R-D23/R-D24: the final soak, across midnight, on the commit to be tagged. Criteria as §13 plus: every MM01 quote inside the band from its first quote, allowing for the races of 14.3 (X89); no CONTINUOUS trade after a close (R-D22); the WAL frame gauge reported (R-D20) | Plan and analysis as §13 and §14 |

Order: WP-REL24, 25, 26, 27 (plus any fix WP it adds), 28, 29, then
WP-REL30 on the result. Then WP-REL12 goes on: the docs/PDF build, the
Quick Start on the TestPyPI package, and 1.0.0 (with VM01 and the Known
limitations section in the bump).


**WP-REL24 outcome (2026-12-22), text only.**
- **L050** (`EduMatcher-For-Later-ToDo.md`): the row and the section have
  UNP's day 6 of rel21 as the second case, from §14.4. The section's line
  reference was stale and now reads `engine/main.py:3947-3958`.
- **The operator guide** (`operator-market/part-1-open-the-market/040-risk-controls.md`,
  "How it works: step by step") had no word on when the breaker checks. It
  now has a warning: the check runs after the matching step, so a sweep
  and the stops it triggers print before the halt, with UNP's numbers.
- **The reference manual's "Known Limitations & Bugs"**
  (`reference-manual/90-backmatter/020-known-limitations.md`) already lists
  the model's boundaries, including L020 (corporate actions), L041 (static
  collar without a reference price) and L039 (queries without a requester).
  Three rows added: circuit breaker timing (L050), the data directory
  fallback (L049) and REST API keys in the compiled configuration (L046).
- **Left out of the user-facing lists:** L031 (memory per refused gateway
  id, internal), L047 (a GUI's failover log, only when its directory
  cannot be created) and L048 (`jobs.db` locked once when three api-gwy
  started together). They stay on the For-Later list.
- **The draft below** goes into the 1.0.0 CHANGELOG entry at the bump.
  `scripts/mkghrelease.sh` takes the GitHub release text from that entry
  (`sed` on `## [vX]`), so one text serves both. Before the bump, check it
  against the For-Later list: WP-REL26 removes the stops after the close
  (R-D22), so it is not listed, and any item fixed or found by then changes
  the list. The draft names the reference manual chapter in words, not as
  a link: a relative path would break in the GitHub release text.
- `mkdocs build --strict` clean.

**WP-REL25 outcome (2026-12-22), R-D20.**
- **The gauge.** `WalCheckpointer.run_once` keeps the most frames a pass
  found, and `take_frames_max()` returns it and starts again at 0. pm-stats
  and pm-clearing report it in each beacon as `stats.wal_frames_max` and
  `clearing.wal_frames_max` (gauges, in frames of about 4 KB). pm-monitor
  stores any gauge, so it needed no change. `tools/soak/analyze.py` lists
  both with the other gauges.
- **The limit.** `start` sets `journal_size_limit` on the writer, the
  connection that starts the WAL over, to 64 MB (`JOURNAL_SIZE_LIMIT`,
  16 000 frames; a constructor argument, as the other limits are). The
  `-wal` file is cut back to that at each reset, instead of keeping its
  largest burst's size until the database closes.
- **Tests first** (`tests/test_wal_checkpointer.py`): the gauge holds a
  burst's pass and is 0 after being read (failed: no `take_frames_max`);
  the `-wal` file shrinks to the limit when the WAL starts over (failed on
  the size, 515 032 bytes against a 65 536 limit, with the argument in
  place and the pragma not yet); both recorders' samples carry the gauge
  (failed: `KeyError`).
- **Docs:** the persistence chapter's note on `-wal` files, the statistics
  chapter after `stats.feed_lag_ms`, and the log ledger's action for a
  failed checkpoint, which said the file keeps its size until the
  recorder closes the database.
- Focused 1 013 passed; full suite 17 872 passed, 3 skipped; `make _check`
  and `mkdocs build --strict` clean. For WP-REL30: report the gauge's
  maximum per recorder against the `-wal` file sizes of `walwatch.sh`.

**WP-REL26 outcome (2026-12-22), R-D22.**
- **The engine.** `_run_uncross` runs `book.run_stops` after a print only
  when the session is not closing (`self._closing`, set for the transition
  to `CLOSED`, which runs the closing auction's uncross and then the
  backstop). Trailing stops ratchet only inside `run_stops`
  (`_check_trailing_stops`), so the close neither triggers nor ratchets a
  stop. The print still sets `last_trade_price`. A DAY stop expires at
  `CLOSED` as before. A GTC stop rests and the next session's trades judge
  it. A halted symbol's reopen during `CLOSING_AUCTION` is not the close,
  and its stops still run.
- **Tests first** (`tests/test_engine_close_stops.py`, all on the real
  engine): DAY and GTC stops at a closing print, a GTC stop judged by the
  next day's 99.00 (no) and 101.00 (yes), a trailing stop not lifted from
  95.00 to 103.00 by a close at 105.00, the backstop's print, and the
  opening print still releasing stops (passes before and after). The five
  close tests failed first: a CONTINUOUS trade at 102.00 after the close,
  the trailing stop at 10300. In `test_engine_close_breaker.py` two tests
  relied on the closing cascade. The first now closes at 112.00, 12 % off,
  so the breaker exemption of the close's own print is still tested. The
  second checks that the backstop leaves the symbol open. In
  `test_matching_spec.py` the two uncross-cascade rules (a print releases
  stops, G2 breadth-first) now run at the opening auction, and a new spec
  case pins the close. Mutant M31's pattern was re-indented, and a new
  mutant M32 (the close releases stops again) is killed by 7 tests.
- **The oracle (R7), in the same change.**
  - The matching replay (`checks/matching.py`) skips the cascade after an
    uncross in a dispatch that moves to `CLOSED` (`self.closing`).
  - A4 (`checks/trades.py`) no longer accepts a continuous print after a
    `CLOSING_AUCTION` or `BACKSTOP` print. It still accepts one after an
    opening or reopen print, including a reopen during the closing
    auction.
  - Tests: the replay passes a close that releases nothing and finds a
    stop traded at the close (C7); A4 finds a print after the closing
    uncross and passes one after a reopen in the closing auction. All
    three failed first.
- **Checked on rel21's data** (the engine before this change):
  - A4 now fails with 121 at first: 59 are the close's own cascades
    (§14.4's count). The other 62 are stop cascades after reopen
    auctions during `CLOSING_AUCTION`, which the first version wrongly
    flagged. Keyed on the print's `match_type`, A4 finds exactly the 59.
  - C7 fails with 44, all errors of a stop traded at the close. On
    WP-REL30's data, both should pass.
- **Docs:** the participant guide's stop rules (a "Not at the close" rule
  with a GTC example) and the trailing-stop table; the risk-controls
  chapter (breaker step 3, the backstop); the engine deep dive; the
  `match_type` doc in `spec/messages/trade.yaml` and the message reference
  (msgen).
- Full suite 17 883 passed, 3 skipped; `make _check` and
  `mkdocs build --strict` clean.

**WP-REL27 outcome (2026-12-22), R-D25: the one-shot start-up messages.**
`Engine._startup` (`engine/main.py:1681`) publishes, in order:
`system.startup`, the restore's `system.startup_recovery` and
`system.recovery_item`, the restored halts (`_publish_restart_halts`), a
`book.<SYM>` for every book when orders came back, the restore's trace,
`risk.band.<SYM>` and `system.book_checkpoint.<SYM>` (`STARTUP`). The
engine waits `START_ANNOUNCE_GRACE_SEC` (0.3 s) after binding, so clients
that were subscribed before the restart get these (X81). A client that
starts with the engine or after it misses them. For each message: who
needs it, and how a late subscriber learns the same state (all by
inspection):

| Message | Who needs it | How a late subscriber learns it | Gap |
|---|---|---|---|
| `system.startup` | pm-audit (start of a run), pm-scheduler (an engine restart), the audit GUI | pm-audit is a recorder that runs before the engine. pm-scheduler also polls `system.session_status` while it waits, and a `CLOSED` reply after another state is a restart (`scheduler/main.py:1020-1030`, X81) | None |
| `system.startup_recovery`, `system.recovery_item` | pm-api-gwy, pm-balf-gwy (orders that did not come back) | Both already handle a missed recovery message (X81): pm-api-gwy reconciles the ids it holds (`api_gateway/engine_client.py:243`), pm-balf-gwy expires them (`balf_gwy/gateway.py:174`) | None |
| `circuit_breaker.halt` / `.resume` from `_publish_restart_halts` | Every client that shows or acts on halts | `system.halt_status` request: pm-md-gwy (`md_gateway/gateway.py:202`), the AI traders (`ai_trader/worker.py:220`), pm-api-gwy's bootstrap (`routers/bootstrap.py:166`). pm-mm-bot never asks (below). pm-alf-gwy's `HALT`/`RESUME` lines are a live feed to connected sessions; the state is pm-md-gwy's or the REST API's | Low (pm-mm-bot) |
| `book.<SYM>` after a restore | pm-md-gwy, pm-mm-bot, GUIs | The book request (`_handle_book_snapshot_request`, `engine/main.py:3296`) and the next change of the book (`_flush_snapshots`) | None |
| `order.triggered.<GW>` / `engine.trace.<SYM>` from the restore | The order's gateway; the audit | The order's own later messages and the orders query (`order.orders_request`); the trace is for the audit only | None |
| `risk.band.<SYM>` | pm-mm-bot, the AI traders | The `system.symbols` reply's collar fields since WP-REL23 (X89), and every close | None (fixed) |
| `system.book_checkpoint.<SYM>` (`STARTUP`) | pm-audit, pm-sim-forensics, the audit GUI | pm-audit records it; the replay starts a run's books from it | None |
| Session state | Every client | Not published at start: clients ask `system.session_status` (pm-mm-bot `bot.py:853`, pm-scheduler, the gateways) | None |

**The one gap, Low.** pm-mm-bot pauses a symbol only on
`circuit_breaker.halt` (`mm_bot/bot.py:1768`) and never asks
`system.halt_status`. A restart ends every breaker halt and restores only
operator halts, and it publishes those once. pm-mm-bot restarts with the
engine, so after an engine restart with an operator halt in force it
quotes the halted symbol. The engine refuses each quote
(`engine/main.py:4564`); the bot logs one WARNING per reason
(`bot.py:1547`) and retries with a backoff of up to `heartbeat_interval_sec`
(5 s, `bot.py:1561-1565`), until the operator's resume, which it does
receive. No order rests and no price is affected: a refused quote every
5 s and one WARNING line. Per R-D25, **no fix WP**: it is recorded as
L051 on the For-Later list (ask `system.halt_status` at start, as the AI
traders do).

**WP-REL28 outcome (2026-12-22), R-D27 / R6.**
- **The threshold already existed.** The Engine-Handle-P99 workplan §11.1
  (2026-12-12) added the rule `engine_queue_p99_ms` (warn 500 ms, crit
  2 000 ms, a warning after 90 s over, judged on 100 samples or more) to
  pm-monitor, every configuration mirror, and dash-gui's *Order wait p99*
  tile coloured by the breach. Lessons-learned R6 was written before that,
  and §15.3 did not notice. No code change.
- **The band against the soaks** (`metrics.db`, `engine.queue_ms_p99`, raw
  samples):

  | Run | Max | Samples > 500 ms | Longest run > 500 ms |
  |---|---|---|---|
  | rc2 | 1 380 ms | 7 | 42 s |
  | rel14 | 1 228 ms | 5 | 21 s |
  | rel17 | 1 302 ms | 8 | 32 s |
  | rel21 | 1 262 ms | 4 | 31 s |

  Each run's longest stretch is the minute after the engine restart. None
  reaches 90 s over 500 ms or 2 000 ms, and none of the four has a
  `THRESHOLD` event. The band stays as it is. A test pins it
  (`test_monitor_thresholds.py::test_the_soaks_worst_order_wait_is_not_a_breach`,
  42 s at 1 380 ms raises nothing). It passes on the existing code, as
  intended: it guards the calibration, not a change.
- **The metric table** (R6's other half). The health-monitor chapter now
  has a table of what each latency and lag gauge covers and what it stands
  on: the engine's order and other-message timings (1 in 16, last 60 s, at
  most 1 024, the 100-sample floor), `busy_pct` and `gc_time_pct` (since
  the previous beacon), the recorders' `feed_lag_ms` and `wal_frames_max`,
  `swarm.feed_lag_ms` and the gateways' `order_ack_ms_p99`/`_max`. All from
  `engine/metrics.py`, `health/samples.py` and the recorders'
  `metric_samples`. It also gives the soak calibration in one paragraph.
- Full suite 17 884 passed, 3 skipped; `make _check` and
  `mkdocs build --strict` clean.

**WP-REL29 outcome (2026-12-22), R-D27.** `tools/soak/verdict.py` has
five new sections, printed after section 7 so the earlier sections keep
their numbers. Each compares with `--previous` as the others do:
- **8.** The p99 of the per-minute maxima (engine handle and queue, the
  three feed lags, ALF's order ack), `engine.msgs_in`, and the highest
  minute of each run hour (`proc.loop_lag_ms` of pm-clearing and pm-stats,
  the feed lags). The last "hour" is the few minutes after the 7 h.
- **9.** The engine's queue p99 at each switch to CONTINUOUS: the highest
  minute from 60 s before to 60 s after. A switch within 120 s of an
  engine start (H6) is shown apart as the restart's.
- **10.** Collar refusals from stats.db by kind (the reason's first word,
  `STATIC_` or `DYNAMIC_COLLAR_BREACH`) and the worst gateway-day of each.
  A day starts at each `PRE_OPEN`; the refusal's time is its `msg_id`'s.
- **11.** One audit pass in publish order: MM01's quotes outside the
  static band or the dynamic band around the last trade, MM01's trades
  outside the static band, and each closing backstop print that traded
  nothing against the next `risk.band` reference.
- **12.** `stats.wal_frames_max` and `clearing.wal_frames_max` (WP-REL25),
  and with `--watch` the largest `-wal` file size in walwatch.sh's CSV
  and when it was first reached.

**Checked on rel21's data** (`--previous ~/soaks/rel17-runs --watch
~/soaks/rel21-watch`, 3 min):

| §14 figure | verdict.py |
|---|---|
| Lags, p99 of minute maxima: 3 210 / 463 / 177 / 426 / 169 / 445; msgs 6.38 M | the same |
| Hourly maxima h1-h7 (loop lag, feed lags) | the same, plus a partial h8 |
| Opens 348 292 351 463 499 418 552, mean 418; restart minute about 1.3 s | the same; restart 1 262 ms |
| 0 static, 1 086 dynamic collar refusals | the same (rel17: 4 205 static, AI042 day 6: 531) |
| MM01 quotes outside: 856 + 71 of 65 346 + 262 285 | 927 of 327 631 (the split by "had a band" was by hand-picked times and is not reproduced; WP-REL30 expects every quote inside, so the total is the check) |
| 0 of 591 258 MM01 trades outside the static band | the same |
| UNP's backstop 163.24, day 7 reference 16 324 | `UNP print 16324 reference 16324`; on rel17 it flags UBER and HMC, X87 before WP-REL20 |
| stats WAL 256.6 MB, clearing 37.0 MB, first at 04:52:42Z | the same |

One number differs from an earlier section: rel17's opens give a mean of
500 ms here, and §14.1 quoted 498 ms from §11's method. The README's tool
table and the soak skill's analysis step now point to these sections.
`black`, `flake8`, `mypy` and `pyright` are clean on the file. Nothing
under `src/` changed, so the suite was not re-run.

**Follow-up (2026-12-22).** That was a mistake: `tests/test_soak_tools.py`
runs `verdict.py`, and its three verdict tests failed with
`KeyError: 'stopped_at'`. Section 9 reads H6's `stopped_at`, which real H6
rows always carry (`sim_forensics/checks/restarts.py:117`) but the test's
H6 row, older than that field, did not. The fixture now has it. The
section test checks all twelve headings, and a new test runs sections 11
and 12 on a small audit: an MM01 quote and trade outside the bands, one
backstop reference that matches and one that does not, and `--watch`.
Full suite 17 885 passed, 3 skipped.

### 15.4 Draft: Known limitations for the 1.0.0 CHANGELOG and GitHub release

```markdown
### ⚠️ Known limitations

EduMatcher is a teaching exchange. The chapter "Known Limitations & Bugs"
at the end of the Reference Manual lists what the model leaves out on purpose (atomic combos, implied
orders, fees, failover and more). These are the open items an operator
or a student is most likely to meet in 1.0.0:

- **The circuit breaker halts after a matching step, not inside it.** An
  order that walks a thin book completes its sweep, and the stops it
  triggers run, before the halt. In soaks this printed a symbol 17.8 % and
  24.5 % away from its reference before an L3 halt. Such a print no
  longer becomes the next day's reference. A check before each fill is
  planned for 1.x.
- **No stock split or cash dividend.** `pm-index-admin-cli` applies share
  issuances, buy-backs and constituent changes only; its `split` and
  `dividend` subcommands are gone, because an index-only adjustment was
  undone by the symbol's next trade. An exchange-wide corporate action is
  planned for 1.1.0.
- **A symbol needs a reference price for its static collar.** A symbol
  configured without one, and with no previous run, has no static collar
  until the next engine start. Give every symbol a reference price.
- **The internal bus trusts its clients.** Any process that reaches the
  engine's sockets can act for any participant and read any participant's
  orders and positions. Keep the internal ports private, as "Network
  exposure and trust" in the operator guide describes.
- **REST API keys are in plaintext** in the compiled configuration. Keep
  the data directory private to the exchange's user.
```

(The data directory bullet, L049, was removed when WP-REL32 fixed it.)

## 16. WP-REL30: the final soak on 1.0.0rc3, planned 2026-12-22

What it is to confirm, on the commit to be tagged (R-D23, R-D24):
- WP-REL23: pm-mm-bot quotes inside the band from its first quote (X89).
- WP-REL25: the WAL frame gauge, and the `-wal` file cut back by
  `journal_size_limit`.
- WP-REL26: no stop trades after a close (R-D22), with the forensics
  oracle that now says so (A4, C7).
- Nothing else changed: correctness, the midnight restart (X62) and the
  day archive as rc2 and rel17, the lags as rel21.

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc3-rel30` (id `86d6a614f58d`), built 2026-12-22 22:06 by `tools/soak/build-image.sh rel30` from `d94ae76` (1.0.0rc3: WP-REL23-29, the clearing-gui schema fix, the bump) |
| Run | 2026-12-22 22:50 → 2026-12-23 05:50 CET (7 h), 300 traders, `EM_SPEED=24`; forensics about 50 min after the stop (about 06:40). Run root `~/soaks/rel30-runs` (new, so `run.sh` sets `+C`), timer `edumatcher-rel30-soak`, log `~/soaks/rel30-runs.log` |
| Phases | Start minute :50, as rel17: continuous trading :51:39–:07:54 of each hour; 23:51:39–00:07:54 crosses midnight |
| Kill | `pm-engine` SIGTERM, `long` (down ~60 s), at 2026-12-23 00:03, 13 min into the continuous phase that crosses midnight, as rel17 and rc2. pm-mm-bot restarts with the engine |
| Watchers | `auditwatch.py` (timer `edumatcher-rel30-watch`) and `walwatch.sh` (timer `edumatcher-rel30-wal`, WAL file sizes every 30 s), both from 22:50:30 for 7 h 10 min, into `~/soaks/rel30-watch/` |
| Host | Before the start: full suite 17 885 passed, 3 skipped (the WP-REL29 follow-up, the tree before the bump); all eight web apps' tests, typecheck and build pass. Nothing on the host from the start until the forensics end |

**Pass criteria.** As §13 (rel21), with the midnight items of §10 (rel17),
compared with rel21 and, for the midnight items, rel17:

- **Forensics and restart.**
  - Forensics 53 PASS + 6 INFO, 2 engine starts. With WP-REL26 the A4 and
    C7 checks fail on a stop that trades after a close, so they passing is
    the R-D22 criterion too.
  - H6 `down_s` ≥ 55 s, `missing` empty; 0 `MAX_ERRORS`.
  - Every AI gateway holding orders KILLs within 2 s of its first logon.
  - 300 SHUTDOWN checkpoints at the kill and 300 at the stop; one
    pm-scheduler "engine restarted" line.
- **Midnight (§10).** One day archive; `pm-audit-cli verify` after the
  stop finds it OK; the restart after midnight ends no session's DAY
  orders wrongly (the forensics expiry checks).
- **Audit.** At most one plain part per footprint sample (two while one
  compresses), each gone within 30 s; `audit.parts_compressed` equal to the
  parts closed; `archive_errors`, `write_errors`, `missed_messages` 0.
- **Storage and recorders.** The `storage` line with `C`, and `C` on the
  data files; the checkpoint and sync threads for the whole run; checkpoint
  failures 0.
- **The WAL (R-D20, WP-REL25).** `stats.wal_frames_max` and
  `clearing.wal_frames_max` reported, with their maxima (frames and MB).
  The `-wal` files: at most 200 MB in every sample, and back at or below
  64 MB after each peak. Not a fail if the peak itself is above 200 MB:
  the gauge then says what the WAL held, which R-D20 asked for.
- **The recorder lags.** `proc.loop_lag_ms` hour 7 ≤ hour 2 + 100 ms; the
  p99 of the per-minute maxima of the audit, clearing and stats feed lags
  in rel21's range (177, 169, 426 ms), and below rel14's (656, 753,
  1 076 ms).
- **The collar refusals.** LIMIT ≤ 0.1 %; no gateway with more than 100
  `STATIC_COLLAR_BREACH` refusals in a sim day; STOP_LIMIT ≤ 3 %.
- **The market maker (X89, WP-REL23).** Every MM01 quote inside the band
  in force from its first quote. Allowed: the races of 14.3, a quote sent
  just before a band or a trade moved the band, which the audit puts after
  it. The count of quotes outside should fall from rel21's 927 of
  327 631 to the races alone. No MM01 trade outside the static band.
- **No trade after a close (R-D22, WP-REL26).** No CONTINUOUS trade
  between a close and the next open (rel21: 59).
- **The backstop reference.** As §13: when exercised, the next reference
  equals the print.
- **The opens.** The engine queue p99 at the opens, mean at or below
  435 ms. Not a pass/fail item.
- **Latency elsewhere** within the wp24–rel21 range; no `THRESHOLD` event
  for `engine_queue_p99_ms` (WP-REL28).
- **Warnings:** no new WARNING template against rel21 that the analysis
  does not explain.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/rel30-runs
--previous ~/soaks/rel21-runs --watch ~/soaks/rel30-watch
--previous-watch ~/soaks/rel21-watch` (sections 8-12 hold the recurring
checks), then the soak skill's steps.

## 17. WP-REL30: the final soak on 1.0.0rc3, analysed 2026-12-23

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc3-rel30` (id `86d6a614f58d`), commit `d94ae76`, as planned in §16 |
| Run | 2026-12-22 22:50:41 → 2026-12-23 05:50:53 CET, 7 h; forensics until 06:41:12 (exit 0) |
| Storage | `status`: `storage fs=btrfs attrs=---------------C------`; `lsattr` shows `C` on the run root, `stats.db`, `clearing.db`, `metrics.db`, `log.db`, `audit.log` and `audit/` |
| Restart | `pm-engine` SIGTERM 00:03:15 (`long`), down **63.3 s**, 7 122 orders restored in 0.24 s, back in phase 0.92 s, all sessions back 1.26 s, first trade 0.89 s (H6) |
| Health | 0 `AUTH_FAILED`; 288 `AUTH_REQUIRED`, all at the restart (rel21 586); 0 ERROR or CRITICAL lines in log.db; 0 `MAX_ERRORS` in the container log |
| Audit | 56 parts closed, 55 compressed; one day archive (2026-12-22) |
| Forensics | **53 PASS, 6 INFO**, 0 FAIL |

Verdict: **the release candidate passes.** The three changes it was
built to confirm work in the soak:
- **No trade after a close (WP-REL26).** A4 and C7 pass. The audit has 0
  CONTINUOUS trades and 0 triggered stops while CLOSED (rel21: 59 trades).
  The 1 149 closing-auction prints and 10 backstop prints trade at the
  close and release nothing.
- **pm-mm-bot quotes inside the band from its first quote (WP-REL23).**
  48 of 327 956 quotes fall outside, against 927 in rel21. Each of the 48
  is inside against a trade price at most 102 ms older: a race, as §16
  allows.
- **The WAL (WP-REL25).** The gauge is reported. The `-wal` file sat at the
  64 MiB limit in 834 of 858 samples. It went above the limit in two
  samples, at two opens, and was back at 64 MiB 30 s later each time. The
  largest sample was 176.5 MB, below 200 MB.

Midnight, the restart, the audit and the lags are as in rc2, rel17 and
rel21. Two items are open, and neither blocks 1.0.0 (17.3):
- the mean queue p99 at the opens is 453 ms, above §12.2's 435 ms;
- at one open the WAL gauge read less than the file held.

### 17.1 The pass criteria of §16

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**; `engine start (run 2)` at 23:04:19.8Z: met |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.3 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | none in the container log or log.db: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300** KILLs; logon → KILL p50 **0.47 s**, p99 0.67 s, max **0.68 s** (rel21 0.62 s): met |
| 300 SHUTDOWN checkpoints at the kill and at the stop; scheduler restart line | **300** at 23:03Z and **300** at 04:50Z; one "engine restarted; bringing it from CLOSED to the schedule" (pm-scheduler): met |
| Midnight: one day archive | `audit-2026-12-22.log.zst`, 4 857 821 lines, manifest entry at 23:01:02Z: met |
| `pm-audit-cli verify` after the stop | "OK: 1 day(s) in the manifest, 0 problem(s)" in 12 s: met |
| The restart after midnight ends no session's DAY orders wrongly | C14 and C2 PASS; 6 976 DAY orders restored, 0 stale DAY discarded: met |
| At most one plain part per footprint sample (two while one compresses), each gone within 30 s | max **1** in 860 samples. 55 parts gone in 3–8 s (median 6 s). Part 13, closed at midnight, was gone in 62 s: the day archive reads it plain and removes it, as §29.1 of the rc2 criteria: met |
| `audit.parts_compressed` equal to the parts closed (less one per day archived, §29.1); `archive_errors`, `write_errors`, `missed_messages` 0 | **55** = 56 − 1; `archives` **1**; **0**, **0**, **0** (and `sequence_discontinuities`, `decode_errors` 0): met |
| `storage` line with `C`; `C` on the data files | as in the table above: met |
| Checkpoint and sync threads for the whole run; failures 0 | `pm-stats-checkpoint`, `pm-clearing-checkpoint`, `pm-audit-sync` in all 2 510 samples of `300-threads.csv`, one thread id each. CPU over the run 494 s, 137 s and 10 s (rel21 506, 135, 11). `stats.checkpoint_failures`, `clearing.checkpoint_failures` 0: met |
| The WAL gauges reported, with their maxima | `stats.wal_frames_max` **56 786** frames (234 MB) at 23:52:17Z, the open of day 3; `clearing.wal_frames_max` **12 110** (49.9 MB), same sample: met. The stats WAL held more than 200 MB at its peak, which §16 does not count as a fail. One reading is too low (17.3) |
| `-wal` files at most 200 MB in every sample, and back at or below 64 MB after each peak | `stats.db-wal`: 64 MiB in 834 samples, above it in two (71.9 MB at 23:52:14Z, **176.5 MB** at 00:52:15Z), back at 64 MiB in the next sample each time. `clearing.db-wal` max **49.9 MB**, never above the limit: met |
| `proc.loop_lag_ms`: hour 7 ≤ hour 2 + 100 ms | pm-clearing 301 / 301, pm-stats 330 / 301 (highest minute of the hour): met |
| Recorder lags in rel21's range, below rel14's (656, 753, 1 076 ms) | `audit` **183** (rel21 177), `clearing` **170** (169), `stats` **451** (426) ms. All are within 6 % of rel21 and far below rel14. The stats lag's highest hourly minute was 482 ms (rel21 515): met |
| LIMIT collar refusals ≤ 0.1 % | **0.03 %** (440 of 1 400 615; rel21 0.03 %): met |
| No gateway with more than 100 `STATIC_COLLAR_BREACH` refusals in a sim day | **0** static refusals in the run. 1 056 dynamic (rel21 1 086); worst gateway-day AI134 day 5 with 6: met |
| STOP_LIMIT collar refusals ≤ 3 % | **2.09 %** (569 of 27 237; rel21 2.14 %): met |
| Every MM01 quote inside the band from its first quote, except races | **48** of 327 956 outside (rel21 927); 0 before any band. Each of the 48 is inside against a trade price at most 102 ms older (median 20 ms); 7 of them came 8–30 ms after a reopening print. No MM01 trade outside the static band (0 of 593 590): met |
| No CONTINUOUS trade between a close and the next open | **0** (rel21 59); 0 stops triggered while CLOSED: met |
| The backstop reference | **Not exercised.** The one backstop, OXY's on day 5 (03:08:40 CET), traded 992 lots at 247.14, so its reference stays the last trade. WP-REL20's scenario test stands for the no-trade case, as §13 provides |
| The opens (not pass/fail) | engine queue p99 at the seven opens 204, 782, 486, 509, 388, 411 and 391 ms, mean **453 ms** (rel21 418). Above 435 ms, so the For-Later item §12.2 called for (17.3) |
| Latency elsewhere within the wp24–rel21 range; no `THRESHOLD` event for `engine_queue_p99_ms` | `engine.queue_ms_p99` 486 ms (436–551), `gwy.order_ack_ms_p99` 460 ms (438–537), `swarm.feed_lag_ms` p99 49–62 ms. `engine.handle_us_p99` **4 665 µs** (3 210–4 536). Only three minutes of the run are above 4 536 µs: the opens of day 3 and day 7, and 02:09Z, a "Slow dispatch … in CLOSED" of 16 ms with 0.6 ms of CPU. 0 `THRESHOLD` events of any kind: met |
| No unexplained new WARNING template against rel21 | one: "Ended the L1 halt on EOG at the restart (halt_source CB)", 5 lines at 23:04:19.79Z for EOG, ES (L3), PLD, SCHW and TXN. These symbols were halted at the kill. A restart ends every timed halt (L021, X57, `engine/main.py:1567`). rel17 had 3 such lines; rel21 had none, because nothing was halted at its kill: met |

Method: `verdict.py --previous ~/soaks/rel21-runs --watch
~/soaks/rel30-watch --previous-watch ~/soaks/rel21-watch`, `analyze.py`,
`halts.py`; the watcher's `rel30-audit-{events,footprint}.csv` and
`rel30-wal.csv`; `300-threads.csv`; metrics.db `counter_last`,
`v_samples_raw` and `events`; log.db; `audit/manifest.jsonl`;
`pm-audit-cli --log-file ~/soaks/rel30-runs/300/audit.log verify`; the
audit's `system.gateway_auth`, `risk.kill_switch`,
`system.book_checkpoint`, `session.transition`, `order.triggered`,
`trade.executed`, `risk.band`, `quote.new`, `circuit_breaker.resume` and
`auction.result` lines; `lsattr`. The scripts are in the session
scratchpad *(measured)*.

### 17.2 The lags, against the earlier runs

The p99 of the per-minute maximum, as §14.2:

| Series | rc2 | rel14 | rel17 | rel21 | rel30 |
|---|---|---|---|---|---|
| `engine.handle_us_p99` | 3 278 | 3 338 | 3 629 | 3 210 | 4 665 |
| `engine.queue_ms_p99` | 449 | 488 | 551 | 463 | 486 |
| `audit.feed_lag_ms` | 616 | 656 | 237 | 177 | 183 |
| `stats.feed_lag_ms` | 1 062 | 1 076 | 397 | 426 | 451 |
| `clearing.feed_lag_ms` | 779 | 753 | 142 | 169 | 170 |
| `gwy.order_ack_ms_p99` (ALF) | 438 | 473 | 537 | 445 | 460 |
| `engine.msgs_in` | 6.52 M | 6.29 M | 6.41 M | 6.38 M | 6.52 M |

The highest minute of each run hour:

| Series | h1 | h2 | h3 | h4 | h5 | h6 | h7 |
|---|---|---|---|---|---|---|---|
| `proc.loop_lag_ms` pm-clearing | 301 | 301 | 301 | 301 | 301 | 301 | 301 |
| `proc.loop_lag_ms` pm-stats | 305 | 301 | 301 | 301 | 301 | 301 | 330 |
| `audit.feed_lag_ms` | 195 | 389 | 162 | 183 | 181 | 163 | 200 |
| `clearing.feed_lag_ms` | 129 | 176 | 174 | 170 | 241 | 141 | 216 |
| `stats.feed_lag_ms` | 415 | 376 | 453 | 451 | 452 | 482 | 453 |

- **Flat**, as in rel17 and rel21. The audit lag's 389 ms in hour 2 is the
  hour of the midnight archive and the restart.
- **The host** was quiet: `host.cpu_pct` averaged 4.4 % (rel21 4.4 %).
- **`engine.handle_us_p99`** is the one series above the earlier runs. It
  comes from three minutes (17.1), each a single slow dispatch outside
  continuous trading or at the open. A p99 over about 420 minute maxima is
  the fifth-highest minute, so three minutes move it.
- **`gwy.order_ack_ms_p99` max 786 ms** at 22:52:16Z, the open of day 2,
  the same open whose queue p99 was 782 ms (17.3).

### 17.3 Observations

- **The opens: mean 453 ms, above 435 ms.** The seven opens were 204, 782,
  486, 509, 388, 411 and 391 ms. Without day 2's 782 ms the mean is 398 ms.
  §12.2 found no cause for rel17's 498 ms: CPU, the engine's capacity, load
  and engine stalls were ruled out. It set the rule that a second mean
  above 435 ms makes a For-Later item: a run with off-CPU sampling of the
  engine and the gateways at the opens. The opens stay sub-second and
  nothing is lost. R-D28.
- **At one open the WAL gauge read less than the file held.** *(measured;
  cause not found)*
  - At 00:52:15Z the `-wal` file was 176 471 992 bytes, which is
    32 + 42 833 × 4 120: **42 833 frames**.
  - The gauge samples around it (00:52:12, :23, :33, :44Z) read 144,
    14 183, 10 529 and 8 424 frames. No sample in that hour read more than
    14 378.
  - By inspection of `wal_checkpointer.py` and SQLite's WAL rules, a
    committed frame cannot be checkpointed, and so cannot let the WAL start
    over, without a pass that reports at least that many frames.
  - So either the file held frames that were never committed (a large
    transaction that spilled and rolled back), or another connection
    checkpointed `stats.db`. The run cannot tell which.
  - At the other large open (23:52Z) the two agree: the gauge read 56 786
    frames, and the 30 s file samples missed that peak.
  - Either way the file came back to the limit 30 s later, and the lags
    were flat. The gauge is a lower bound, not the exact peak. R-D29.
- **Halts** 3 173 (L1 3 130, L2 42, L3 1); reopen no-cross 36 of 3 167
  (**1.1 %**, rel21 1.1 %). ES halted at L3 on day 2 (last trade before
  it 22:56:57Z). The restart ended the halt at 23:04:19Z, and ES traded 218
  times until the close. That is the documented rule: a breaker halt is
  timed, and a restart ends it and publishes the resume (operator book,
  persistence step 6a; WP-FL03 Q2 (a)). An L3 that halts for the rest of
  the day ends with it too. This is the first soak to show it for an L3:
  rel17's restart ended three L1 halts.
- **Warnings** as rel21: 291 "Slow dispatch" lines (rel21 255, rel17 317);
  18 "[MM01] quote REJECTED: Spread 21 ticks exceeds max 20" (rel21 4,
  rel17 4, all ABBV in this run); 18 "reject breaker tripped" lines, all
  at the restart.
- **Forensics INFO** against rel21: H2 298 (273), H3 135 (136), H4 11
  (10), H5 11 combinations.

### 17.4 Decisions

| # | Decision | Recommendation |
|---|---|---|
| R-D28 | The opens' mean of 453 ms. (a) A For-Later item, as §12.2 set: a soak with off-CPU sampling (`perf sched` or `py-spy --idle`) of the engine and gateways at the opens; (b) investigate before 1.0.0 | **(a)**. The rule was set in advance. The opens stay sub-second, and one open (782 ms) carries most of the excess |
| R-D29 | The WAL gauge read below the file at one open. (a) A For-Later item: find which, a rolled-back spill or another checkpointing connection, by a bench that logs every pass and the file size at an opening burst; (b) investigate before 1.0.0 | **(a)**. The gauge did its job at the larger peak, the file limit works, and nothing in the recorders' output depends on the gauge |
| R-D30 | The release gate. (a) WP-REL30 passes: go on with WP-REL12 (docs/PDF build, the Quick Start on the TestPyPI package, 1.0.0 with VM01 and the Known limitations section of §15.4); (b) another soak | **(a)**. Every §16 criterion is met, and the two open items are measurement questions, not defects in what the exchange does |

| # | WP | What | Exit |
|---|---|---|---|
| 31 | WP-REL31 | Text only: R-D28 (a) and R-D29 (a) as For-Later rows L052 and L053 with their sections | The rows and sections written |

Decided 2026-12-23: **R-D28 (a)** and **R-D29 (a)** ("do rel31").

**WP-REL31 outcome (2026-12-23).** For-Later rows and sections
**L052** (the opens' queue p99, with the eight runs' means and ranges and
the off-CPU sampling run as the next step) and **L053** (the WAL gauge as
a lower bound, with the 00:52Z numbers and a replay bench as the next
step), placed after L051. Text only; no book links them.

Then WP-REL12 as in §8.4.

## 18. The For-Later items with a 1.0 contract, planned 2026-12-23

Question (2026-12-23): are any open For-Later items priority one,
with a fix that would break an API after 1.0.0? None is priority one, and
none changes the client protocols, the REST API or the authored
configuration. Three touch a contract 1.0.0 fixes:

| Item | Contract | Decision (2026-12-23) |
|---|---|---|
| L049 | How the CLI treats `EDUMATCHER_DATA_DIR`: an explicit directory that does not exist is replaced by `./data`. Making that an error after 1.0.0 changes the variable's meaning | **Fix before 1.0.0**: WP-REL32 |
| L039 | ALF `POS|GW=` gives any participant's positions to everyone, by design. Closing it after 1.0.0 breaks ALF clients that use it | **Positions stay public.** The requester field on the internal bus messages is additive and stays a 1.x fix |
| L020 | `pm-index-admin-cli split` and `dividend` adjust the index only. An exchange-side corporate action adds a command, and may change what these two do | **A WP before 1.0.0**: WP-REL33 |

The rest (L031, L041, L046–L048, L050, L051) are internal fixes or market
behaviour, not contracts. L046 changes the compiled artifact's format, but
the authored `api_keys.yaml` stays as it is and the artifact is rebuilt by
`pm-config-deploy`.

### WP-REL32: an explicit data directory is never replaced (L049)

`config._resolve_data_dir` (`src/edumatcher/config.py:230-250`) falls back
to `./data` of the current directory when the directory it resolved does
not exist, with a stderr warning. The fallback was written for a host tool
beside a container whose `EDUMATCHER_DATA_DIR` is a container path. It also
catches an operator who exported a new directory and runs
`pm-config-deploy` before `pm-setup`.

Rule: when `EDUMATCHER_DATA_DIR` is set, it is the data directory, whether
it exists or not. The `./data` fallback stays only when the variable is
unset. A command that needs the directory to exist stops with
"EDUMATCHER_DATA_DIR=<path> does not exist; run pm-setup first". A command
that creates data (`pm-setup`, `pm-config-deploy`) creates it.

Tests first:
1. With `EDUMATCHER_DATA_DIR` set to a missing path and a `./data` in the
   current directory, `_resolve_data_dir` returns the set path (fails
   today: it returns `./data`).
2. `pm-config-deploy --example s300-sim` with that setting writes under the
   set path and leaves `./data` untouched (fails today, the L049 repro).
3. A reading command (for example `pm-stats-cli`) with that setting exits
   non-zero with the message above (fails today).
4. Unchanged: with the variable unset, the existing fallback order and its
   warning.

Then the code and the docs that describe the resolution order: the
reference manual's environment chapter
(`reference-manual/part-1-command-line/010-processes-environment-and-ports.md`)
and the operator book's setup pages that mention the fallback. L049 is
closed in the For-Later list.

Exit: the four tests; full suite; `make _check`; `mkdocs build --strict`.

**Outcome (2026-12-23).**
- **The code.** `config._resolve_data_dir` returns the directory
  `EDUMATCHER_DATA_DIR` names even when it does not exist, with the stderr
  warning `EDUMATCHER_DATA_DIR=<path> does not exist; run pm-setup first`.
  The `./data` fallback is kept for the source-tree and installed defaults
  only. The module docstrings of `config.py` and `data_dir.py` say so.
- **One deviation from the plan:** a reading command does not stop at
  import. The directory is resolved when `edumatcher.config` is imported,
  before a command knows whether it creates data, so the check cannot
  refuse there without also stopping `pm-config-deploy`. Instead the
  warning names the fix, and the command fails on its own missing file,
  naming the set path. For example, `pm-stats-cli symbols` exits 1 with
  "Statistics DB not found: <path>/stats.db". `pm-config-deploy` already
  creates the artifact's parent directories, so it needed no change.
- **The tests.**
  - `tests/test_config_runtime.py::test_a_missing_env_directory_is_not_replaced_by_cwd_data`,
    plus `tests/test_data_dir_explicit.py` (new). That file runs
    `pm-config-deploy --example s300-sim` and `pm-stats-cli symbols` in a
    process of their own, from a directory holding a `./data`.
  - All three failed first for the right reason: `./data` won, the
    artifact went to `./data/ref_data`, and the stats error named
    `./data/stats.db`.
  - The unset-variable test, `test_missing_source_directory_warns`, is
    unchanged and passes.
  - `test_env_var_wins` lost its comment saying the variable was honoured
    only when its directory exists.
- **The docs.**
  - The reference manual's "How the default is selected" (steps 1 and 4).
  - The setup FAQ's fallback paragraph.
  - The development-practice chapter.
  - The "Data directory" row is removed from "Known Limitations & Bugs",
    and its bullet from the §15.4 CHANGELOG draft. L049 is Fixed.
- **Verification.** `make _check` clean; full suite 17 888 passed, 3
  skipped; `mkdocs build --strict` clean.

### WP-REL33: exchange-side corporate actions (L020)

WP-FL21 planned this for 1.x, design first, risk "very high": it touches
the engine's books, the collars and references, pm-mm-bot and pm-market-sim
anchors, pm-index, and the stores that hold prices.

**Part 1, before 1.0.0: the design** (`docs-design/EduMatcher-Corporate-Actions.md`).
It decides:
- **The command.** Name, arguments and message (for example
  `pm-admin-cli corporate-action split --sym X --ratio 2:1` and a
  `system.corporate_action` command), who may send it (ADMIN), and what it
  answers.
- **What happens to `pm-index-admin-cli split` and `dividend`.** Whether
  they stay as the index-only tools, call the new command, or go. This is
  the part that fixes a 1.0 contract.
- **When it applies.** A session boundary only (CLOSED), or refused
  otherwise.
- **Resting orders.** Adjusted in price and quantity, or cancelled with a
  new cancel reason, as many venues do on an ex-date. GTC orders and the
  persisted books (`gtc_orders.json`, checkpoints).
- **Prices.** The reference price, last trade, `prev_close` in
  `book_stats.json`, the static and dynamic collars, the circuit-breaker
  reference.
- **The participants' side.** Positions in pm-clearing (a split multiplies
  the quantity and divides the average cost; a dividend is cash), pm-stats'
  history, pm-eod.
- **The simulation.** pm-market-sim's value model and pm-mm-bot's anchor.
- **pm-index.** It takes the action from the engine's message instead of
  its own command.
- **The audit and forensics.** The new message is recorded, and the
  replay and the checks that compare prices across a boundary accept it.

Its first test, written before any code, is the acceptance test of
WP-FL21: a 2:1 split at a session boundary leaves a two-name index level
unchanged after the next trade, and every resting order of the symbol is
adjusted or cancelled as decided. The design splits the implementation
into its own WPs (WP-REL33a, b, …), each test-first.

**Part 2: the implementation.** When it lands is the decision R-D31:

| # | Decision | Recommendation |
|---|---|---|
| R-D31 | When the corporate-action implementation lands. (a) Before 1.0.0, then a new final soak, since WP-REL30's soak no longer covers the tag commit (R-D23); (b) the design and the decided command surface before 1.0.0, the implementation in 1.1.0 | **(b)**. A new command is a minor version under semver, and it does not change 1.0's behaviour. What 1.0.0 must not get wrong is the surface: if the design changes or removes `pm-index-admin-cli split`/`dividend`, that change goes into 1.0.0 (a deprecation note at least). The implementation is several days across six processes, and it would need its own soak |

Decided 2026-12-23: **R-D31 (b)**. The design and the command
surface come before 1.0.0, and the implementation lands in 1.1.0.

Exit for part 1: the design document written; the For-Later L020 row points to it; the change to the existing commands, if any, made in 1.0.0.

Order: WP-REL31 and WP-REL32 (small, independent), WP-REL33 part 1, then
WP-REL12 (docs/PDF build, Quick Start on TestPyPI, 1.0.0). WP-REL32 changes
code on the start-up path of every process, so the tag commit is no longer
the one WP-REL30 soaked. A process start in the full suite and the Quick
Start run on TestPyPI cover the path, so it needs no new soak unless R-D31
is (a).

### 18.1 WP-REL33 part 1: the design, and what it adds to 1.0.0

**Outcome so far (2026-12-23).** The design is
`docs-design/EduMatcher-Corporate-Actions.md`. It covers:
- what exists in 1.0 and every piece of state an ex-date touches, with
  `file:line` references;
- decisions Q0 to Q13, each with a recommendation;
- the acceptance test, and eight 1.1.0 work packages (CA1 to CA8, 6 to 9
  days).

Every API change that can be
anticipated needs to go into 1.0.0, even at the cost of a new soak. §6 of the
design therefore checks each public interface against what 1.1.0 adds:
- **Already non-breaking.** The bus, REST and WebSocket `cancel_reason`, and
  BALF's cancel codes, promise that new values may be added and must be
  ignored.
- **No rule.** ALF says nothing about what a client does with an unknown
  message type, field or value from the gateway. CALF, RALF and drop copy
  cover fields and some values, not message types.
- **Breaking by construction.** BALF has no length prefix, so any server
  message type added in 1.x breaks every 1.0 client.

So the design adds three decisions that change 1.0.0 beyond Q0:
- **Q11:** a forward-compatibility rule in every text protocol, with our
  own clients tested against it;
- **Q12 (a):** a BALF client receives only the message types of the
  version it logged on with;
- **Q13:** a position can change without a fill.

These are useful for every later 1.x addition, not only this one.

New work packages, each after its decision:

| # | WP | What | Exit |
|---|---|---|---|
| 34 | WP-REL34 | Q0 (c): remove `split` and `dividend` from `pm-index-admin-cli` (the `index.corp_action` message keeps both actions for the engine in 1.1). Exercise 5 of the training guide's index chapter is rewritten around `shares`; the operator chapters `070-market-index.md` and `080-index-administration.md`, the admin-console chapter, pm-help, shell completion, the known limitation and the §15.4 CHANGELOG draft are updated | Tests of the removed subcommands go, a test that `split` is refused as an unknown command; full suite; `make _check`; `make completion`; `mkdocs build --strict` |
| 35 | WP-REL35 | Q11–Q13: the rules in each protocol's "Scope & conformance" (ALF, CALF, RALF, drop copy, BALF); tests that `alf_client`, `calf_client`, the ALF console, pm-mm-bot, the AI traders and the web apps' parsers ignore an unknown message type and an unknown value, with fixes where they do not; the position paragraph | The tests, first failing where a client does not comply; full suite; web-app suites; `mkdocs build --strict` |
| 36 | WP-REL36 | The final soak on the commit to be tagged (WP-REL32, 34 and 35 change it), plan and criteria as §16 | As §16 |

Then WP-REL12 (docs/PDF build, Quick Start on TestPyPI, 1.0.0).

Decided 2026-12-23 (Johan): **Q0 to Q13 as recommended** ("as
recommended, do rel34").

**WP-REL34 outcome (2026-12-23).**
- **The code.** `pm-index-admin-cli` has no `split` or `dividend`
  subcommand any more. Removed with them: `_cmd_split`, `_cmd_dividend`,
  `_parse_ratio`, the `_SPLIT` and `_CASH_DIVIDEND` constants and the two
  `--help` examples. pm-index and the `index.corp_action` message keep
  both actions for the engine in 1.1.0, so a script calling
  `ExchangeCommandClient.index_corp_action` can still send them; the
  known limitation covers that.
- **The tests.**
  - `test_split_and_dividend_are_not_commands` (both subcommands exit 2
    with "invalid choice") and the help test (lists neither) failed first,
    then passed.
  - The split, dividend and ratio tests are gone.
  - Four tests that used `split` only to exercise a timeout, an unknown
    index and `main()`'s exit codes now use `delist`.
- **pm-help and completion.** The pm-help entry has no `split` or
  `dividend`; the shell completion was regenerated.
- **The books.**
  - **Index Administration:** a note on why there is no split or dividend.
    The examples now use `shares` and `delist`. The `--dry-run` example
    puts the flag before the subcommand; the old one put it after, which
    never parsed.
  - **Market Index:** the "Apply corporate actions" box became "No split or
    dividend in 1.0.0", and the action table says the engine sends `SPLIT`
    and `CASH_DIVIDEND` from 1.1.0.
  - **The admin console chapter and the reference manual.** The reference
    manual's `--delta` text also said the CLI resolves the delta through
    `history` and sends an absolute count. That was wrong: it sends
    `shares_delta`, and pm-index applies it (C6). Fixed in the same
    paragraph.
  - **The training guide's index chapter.** Exercise 5 is now a share
    buy-back (the divisor falls with the cap and the level holds).
    Exercise 6 is a paper exercise, with answers, on why an index-only
    split is undone by the next trade. The numbers of Exercises 7 to 10 are
    unchanged.
  - **Known limitations and the §15.4 CHANGELOG draft:** "no stock split or
    cash dividend in 1.0.0; planned for 1.1.0".
- **The older design.** `EduMatcher-Engine-Corp-Actions.md` (2026-06-14),
  found during this WP, is marked superseded. §7 of the new design records
  what it keeps from it and where it differs.
- **For the 1.0.0 CHANGELOG** (written at the bump): "Removed
  `pm-index-admin-cli split` and `dividend` (an index-only adjustment was
  undone by the next trade; exchange-wide corporate actions come in
  1.1.0)."
- **Verification.** `make _check` clean; full suite 17 872 passed, 3
  skipped (the removed split, dividend and ratio tests account for the
  drop from 17 888); `mkdocs build --strict` clean.

**WP-REL35 outcome (2026-12-23).**

*The clients checked.* Every client of ALF, BALF, CALF, RALF and drop copy,
in the package and in `docs/examples` (Johan asked for the ALF and BALF
examples in particular):
- **In the package:** `alf_client`, the AI traders' transport,
  `calf_client` and its `MarketState`, and the CALF, RALF and DC spies.
- **The examples:** the ALF clients in Python and C, the BALF parsers in
  Python and C, and the CALF, RALF and DC subscribers in Python and C.
- **The web apps:** the CALF session bridges of book-gui, dash-gui and
  log-gui.
- **Not affected:** the ALF console talks to the engine bus, which needs
  the same version at both ends, so it is not a wire client.

*Two clients broke the rule, and both are fixed test-first:*
- **`calf_client.MarketState.apply`** chose the state to update by channel
  alone. A new message type on a known channel (an `ADJUST|CH=TOP|BID=…`,
  say) would have been merged into the top of book; the same held for
  STATE, DEPTH and CB. It now applies only `SNAP` and each channel's own
  update type (`_STATE_TYPES`).
  `test_the_calf_market_state_applies_only_the_types_it_knows` failed
  first: the bid became 50.00.
- **The DC examples (`dc_subscriber.py` and `.c`)** counted `SEQ` only on
  `DC_FILL`. `SEQ` is one counter per gateway ID (`engine/drop_copy.py:157`),
  so a later event type sharing it would have been reported as lost fills.
  Both now count `SEQ` on every line that carries one, and the gap message
  says "message(s)". Both `…counts_seq_on_a_message_it_does_not_know` tests
  (Python, and C against a scripted DC1 gateway) failed first with "SEQ gap:
  1 fill(s) missing".

*Every other client already complied.* Tests now pin it:
- `tests/test_protocol_forward_compat.py` (new): the ALF connection, the
  AI traders, the CALF state and client (it counts an unknown type's `SEQ`
  and sends no `RESUME`), and the spies.
- The example test files: the ALF Python handler and the C binary against
  a scripted gateway; the CALF and RALF subscribers; the BALF Python parser
  and a new frame in the C self-test with cancel code 200.
- The three bridge tests.

*The specifications.*
- **ALF, CALF and RALF:** a "Compatibility within …1" rule in "Scope &
  conformance". Message types, fields and enumerated values may be added
  within the version, never removed, renamed or redefined. A client
  ignores what it does not know, reads an unknown value as "other", and
  for CALF and RALF still counts an ignored message's `SEQ`. Before
  `WELCOME` the gateway sends only `ERR` (and `HB` in ALF).
- **BALF (Q12 (a)):** codes may be added. New server message types come
  only with a new version asked for in `LOGON`'s `proto_version`; the
  gateway already refuses an unsupported one with reject `0x03`.
- **Drop copy:** "the field set is fixed … a second event type would be a
  spec change" is replaced by the same rule, with `seq` counted across
  event types. The DC1 chapter has the rule for DC1.
- **Q13:** a paragraph that a position is the exchange's record and may
  change without a fill from 1.1.0, in ALF `POS`, `GET /api/v1/positions`,
  the participant guide's positions chapter and drop copy.

*One deviation from the plan: the bundled web apps' REST schemas.*
clearing-gui and audit-gui validate REST responses with closed `z.enum`
lists (about 45). Among them is clearing-gui's position-change `kind`, which
1.1.0's corporate action would extend (Q6). They break the REST rule ("a
client must ignore … enum values it does not recognise"), but every image
of a deployment runs at one `EM_VERSION` (`deployment/curl/compose*.yaml`),
so a 1.0 web app never meets a 1.1 server. They are left as they are; the
1.1.0 WP that adds an enum member updates the bundled app with it. **This
is for Johan to confirm (R-D32).**

*Verification.*
- `make _check` clean.
- Full suite 17 886 passed, 3 skipped (17 872 + 14 new).
- book-gui 146, dash-gui 524, log-gui 122 tests pass, typecheck clean.
- `mkdocs build --strict` clean.

Decided 2026-12-23 (Johan): **R-D32 accepted.** The bundled web apps keep
their strict REST schemas; every image runs at one `EM_VERSION`.

## 19. WP-REL36: the final soak on `af787d2`, planned 2026-12-23

Johan, 2026-12-23: "start soak ASAP and don't wait for midnight". So this
run does not cross midnight; rel30 (§17) covered the day archive and the
X62 restart on the code before WP-REL32–35.

What it is to confirm, on the commit to be tagged:
- **WP-REL32:** every process starts with the run's explicit
  `EDUMATCHER_DATA_DIR`, which exists.
- **WP-REL34:** a change to the CLI and the docs only; nothing in the
  soak uses `pm-index-admin-cli`.
- **WP-REL35:** `calf_client`'s state change (the bridges and the AI
  traders do not use `MarketState`); docs and examples otherwise.
- **Nothing else moved:** everything §16 checked holds as in rel30.

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc3-rel36` (id `96985922ab68`), built 2026-12-23 08:09 by `tools/soak/build-image.sh rel36` from `af787d2` (clean tree: WP-REL32, 33 part 1, 34, 35 on top of rel30's `d94ae76`) |
| Run | 2026-12-23 08:20 → 15:20 CET (7 h), 300 traders, `EM_SPEED=24`; forensics until about 16:10. Run root `~/soaks/rel36-runs`, timer `edumatcher-rel36-soak`, log `~/soaks/rel36-runs.log` |
| Phases | Start minute :20: continuous trading :21:39–:37:54 of each hour; no session crosses midnight |
| Kill | `pm-engine` SIGTERM, `long` (down about 60 s), at 09:33, 12 minutes into day 2's continuous phase (rel21 killed at the same point of its day 2) |
| Watchers | `auditwatch.py` (timer `edumatcher-rel36-watch`) and `walwatch.sh` (timer `edumatcher-rel36-wal`), from 08:20:30 for 7 h 10 min, into `~/soaks/rel36-watch/` |
| Host | The full suite passed on the same tree before the build (17 886 passed, 3 skipped, WP-REL35); web apps book, dash and log pass. A daytime run: nothing on the host from 08:20 until the forensics end, about 16:10 |

**Pass criteria.** As §16, less the midnight items (no day archive is
expected; `pm-audit-cli verify` reports 0 days and 0 problems), compared
with rel30 (§17) and rel21 (the last daytime run):
- 53 PASS + 6 INFO, 2 engine starts; H6 `down_s` ≥ 55 s, `missing` empty;
  every AI gateway holding orders KILLs within 2 s of its first logon; 300
  SHUTDOWN checkpoints at the kill and at the stop.
- Audit, storage, checkpoint threads, the WAL file and gauge, the lags,
  the collars, MM01 against the bands (races only), no trade after a close,
  as §16.
- The opens: queue p99 at the opens reported (L052), not pass/fail.
- No unexplained new WARNING template against rel30.

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/rel36-runs
--previous ~/soaks/rel30-runs --watch ~/soaks/rel36-watch --previous-watch
~/soaks/rel30-watch`, then the soak skill's steps.

## 20. WP-REL36: the final soak on `af787d2`, analysed 2026-12-23

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc3-rel36` (id `96985922ab68`), commit `af787d2`, as planned in §19 |
| Run | 2026-12-23 08:20:41 → 15:20:52 CET, 7 h; forensics until 16:10:31 (exit 0) |
| Storage | `status`: `storage fs=btrfs attrs=---------------C------`; `lsattr` shows `C` on the run root, `stats.db`, `clearing.db`, `metrics.db`, `log.db`, `audit.log` and `audit/` |
| Restart | `pm-engine` SIGTERM 09:33:15 (`long`), down **63.0 s**, 6 999 orders restored in 0.29 s, back in phase 0.92 s, all sessions back 1.16 s, first trade 0.90 s (H6) |
| Health | 0 `AUTH_FAILED`; 820 `AUTH_REQUIRED` from 172 gateways, all between 08:34:19.96Z and 08:34:20.59Z, right after the restart (rel30 288, rel21 586, rel17 912); 0 ERROR or CRITICAL lines in log.db; 0 `MAX_ERRORS` and 0 tracebacks in the container log |
| Audit | 55 parts closed, 55 compressed; no day archive, as planned |
| Forensics | **53 PASS, 6 INFO**, 0 FAIL |

Verdict: **the commit to be tagged passes.** WP-REL32–35 change nothing
the soak measures, and every §16 item that applies without midnight is
as in rel30:
- **WP-REL32.** The container sets `EDUMATCHER_DATA_DIR=/data`, which
  exists. The container log has 0 "does not exist; run pm-setup first"
  lines.
- **WP-REL34 and WP-REL35** touch no process in the soak (§19).
- **Backstop reference.** This was the first final soak to use it. INCY's
  closing auction on day 5 (12:38:40Z) traded nothing, and the next
  reference equals the print (10 588 ticks), as WP-REL20 requires.

### 20.1 The pass criteria of §19

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**; `engine start (run 2): restored 6999 resting order(s), 6863 of them DAY`: met |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.0 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | none in the container log or log.db: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300** KILLs; logon → KILL p50 **0.57 s**, p99 0.77 s, max **0.77 s** (rel30 0.68 s): met |
| 300 SHUTDOWN checkpoints at the kill and at the stop; scheduler restart line | **300** at 08:33Z and **300** at 14:20Z; one "engine restarted; bringing it from CLOSED to the schedule" (pm-scheduler): met |
| `pm-audit-cli verify` reports 0 days and 0 problems | "OK: 0 day(s) in the manifest, 0 problem(s)": met |
| At most one plain part per footprint sample (two while one compresses), each gone within 30 s | max **1** in 860 samples; 55 parts gone in 3–7 s (median 6 s): met |
| `audit.parts_compressed` equal to the parts closed; `archive_errors`, `write_errors`, `missed_messages` 0 | **55** = 55; `archives` 0; **0**, **0**, **0** (and `sequence_discontinuities`, `decode_errors` 0): met |
| `storage` line with `C`; `C` on the data files | as in the table above: met |
| Checkpoint and sync threads for the whole run; failures 0 | `pm-stats-checkpoint`, `pm-clearing-checkpoint`, `pm-audit-sync` in all 2 510 samples of `300-threads.csv`, one thread id each. CPU 492 s, 134 s and 10 s (rel30 494, 137, 10). `stats.checkpoint_failures`, `clearing.checkpoint_failures` 0: met |
| The WAL gauges reported, with their maxima | `stats.wal_frames_max` **61 386** frames (252.9 MB) at 13:22:19Z, the open of day 6; `clearing.wal_frames_max` **10 726** (44.2 MB): met. Above 200 MB at its peak, which §16 does not count as a fail |
| `-wal` files at most 200 MB in every sample, and back at or below 64 MB after each peak | `stats.db-wal`: 64 MiB in 834 of 860 samples. It was above that limit in two samples: 85.4 MB at 09:22:14Z and **182.9 MB** at 10:22:15Z. It was back at 64 MiB in the next sample each time. `clearing.db-wal` max **44.2 MB**, never above the limit: met |
| `proc.loop_lag_ms`: hour 7 ≤ hour 2 + 100 ms | pm-clearing 301 / 301, pm-stats 302 / 301: met |
| Recorder lags in rel30's and rel21's range, below rel14's | `audit` **222** (rel30 183, rel21 177), `clearing` **155** (170, 169), `stats` **407** (451, 426) ms; far below rel14's 656, 753, 1 076: met |
| LIMIT collar refusals ≤ 0.1 % | **0.03 %** (378 of 1 397 306; rel30 0.03 %): met |
| No gateway with more than 100 `STATIC_COLLAR_BREACH` refusals in a sim day | **0** static refusals. 982 dynamic (rel30 1 056); worst gateway-day AI058 day 2 with 5: met |
| STOP_LIMIT collar refusals ≤ 3 % | **2.04 %** (558 of 27 313; rel30 2.09 %): met |
| MM01 quotes inside the band, races only | **64** of 328 091 outside (rel30 48); 0 before any band. Each of the 64 is inside against a trade price at most 108 ms older (median 19 ms). No MM01 trade outside the static band (0 of 592 216): met |
| No CONTINUOUS trade between a close and the next open | **0**; 0 stops triggered while CLOSED; 955 closing-auction prints: met |
| The backstop reference | **Exercised once**: INCY, see above: met |
| The opens (not pass/fail, L052) | engine queue p99 at the seven opens 273, 559, 371, 503, 460, 395 and 559 ms, mean **446 ms** (rel30 453) |
| Latency elsewhere; no `THRESHOLD` event for `engine_queue_p99_ms` | `engine.queue_ms_p99` 504 ms (rel30 486), `gwy.order_ack_ms_p99` 489 ms (460), `swarm.feed_lag_ms` p99 49–59 ms. `engine.handle_us_p99` **4 805 µs** (rel30 4 665). Its highest minutes are opens and closes: 08:21, 12:21, 09:21, 13:39 and 11:39Z, the same pattern as rel30 (17.2). 0 `THRESHOLD` events of any kind: met |
| No unexplained new WARNING template against rel30 | one, explained below: met |

Method: as §17.1, with `verdict.py --previous ~/soaks/rel30-runs`, the
watcher's `rel36-*` files, and `pm-audit-cli --log-file
~/soaks/rel36-runs/300/audit.log verify`. The scripts are in the session
scratchpad *(measured)*.

### 20.2 Observations

- **The new WARNING template.** pm-ai-swarm logged "[AI054] cancel of OCO
  AI054-MXZSZVIL-696 never answered; sending it again" 4 times, at
  08:33:31–08:34:17Z, every 15 s while the engine was down. The engine
  accepted that OCO at 08:33:12.705Z, 2.6 s before the kill. At the
  restart, the KILL at AI054's logon cancelled both legs (08:34:20.995Z,
  `KILL_SWITCH`). rel17 logged the same 4 lines at its kill; rel30 had
  none because no cancel was in flight. *(audit)*
- **The restart minute.** `engine.queue_ms_p99` read **1 215 ms** at
  08:34Z (rel30 809 ms at its restart). In that minute the engine
  restored 6 999 orders, took 300 logons and sent 300 KILLs, and 820 orders
  that arrived before their logon were refused. It is one minute, no
  `THRESHOLD` event fired, and the minutes after it are back in range.
- **L053 again.** At both opens where the 30 s file sample caught a peak,
  the gauge read less than the file held:
  - 09:22:14Z: 85 428 232 bytes, which is **20 735 frames**; the gauge's
    maximum in that hour was 14 887.
  - 10:22:15Z: 182 870 352 bytes, which is **44 386 frames**; the gauge's
    maximum in that hour was 13 835.

  The gauge's own peaks (44 452, 48 831 and 61 386 frames, at the opens of
  days 1, 4 and 6) came at opens where the file sample showed 64 MiB. This
  is the For-Later item L053 as recorded, with no new behaviour. The file
  was back at the limit 30 s later each time.
- **Halts** 3 253 (L1 3 200, L2 52, L3 1); reopen no-cross 22 of 3 248
  (**0.7 %**, rel30 1.1 %). pm-mm-bot logged "quote REJECTED: … halted"
  for 21 symbols (rel30 13), one line per symbol: breaker halts during
  continuous trading. There were no operator halts, so this is not L051.
  The cause of each line was not traced.
- **The host** was quiet: `host.cpu_pct` averaged 4.3 % (rel30 4.4 %).

No finding and no decision. Next: WP-REL12, the 1.0.0 bump.

## 21. WP-REL37: a regression soak on `1bbb3f0`, planned 2026-12-23

`1bbb3f0` fixes three For-Later items after the final soak (§20). One of
them changes a process the soak runs:
- **L051 (pm-mm-bot).** A per-symbol halt flag, held over phase changes;
  `system.halt_status` asked at start-up; halts and resumes seen during
  the start-up waits kept. The soak has no operator halts, but every
  breaker halt, every open and the bot's restart with the engine go
  through the new code.
- **L048 (audit job store).** The WAL switch is retried at first creation.
  The three api-gwy instances create `jobs.db` at the container's start.
- **L047 (web apps' log client).** The soak does not run the web apps.

Johan, 2026-12-23: "Set up a new soak and start asap".

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc3-rel37` (id `e79b8c92d3a0`), built 2026-12-23 17:29 by `tools/soak/build-image.sh rel37` from `1bbb3f0` (clean tree) |
| Run | 2026-12-23 17:35 → 2026-12-24 00:35 CET (7 h), 300 traders, `EM_SPEED=24`; forensics until about 01:25. Run root `~/soaks/rel37-runs`, timer `edumatcher-rel37-soak`, log `~/soaks/rel37-runs.log` |
| Phases | Start minute :35: continuous trading :36:39–:52:54 of each hour. Day 7's session (23:35) is CLOSED at midnight, so the day archive is written. No session spans midnight |
| Kill | `pm-engine` SIGTERM, `long` (down about 60 s), at 18:48, 12 minutes into day 2's continuous phase, as in rel36 |
| Watchers | `auditwatch.py` (timer `edumatcher-rel37-watch`) and `walwatch.sh` (timer `edumatcher-rel37-wal`), from 17:35:30 for 7 h 10 min, into `~/soaks/rel37-watch/` |
| Host | The full suite passed on the same tree before the build (17 890 passed, 3 skipped); web apps book 148, dash 526, terminal 767. Nothing on the host from 17:35 until the forensics end, about 01:25 |

**Pass criteria.** As §19, compared with rel36 (§20), plus the midnight
items of §16:
- one day archive (2026-12-23), and `pm-audit-cli verify` after the stop
  reports "OK: 1 day(s)", 0 problems;
- the restart is before midnight, so the X62 case is not exercised (rel30
  covered it).

Added for L051 and L048:
- **pm-mm-bot.** MM01 quotes outside the band are races only, as §16, and
  the count is in rel36's range (64 of 328 091). The "quote REJECTED: …
  halted" lines are at most rel36's 21, and none of them comes after the
  bot logged "circuit breaker HALT" for that symbol and before its RESUME.
  The bot asks `system.halt_status` once at each of its starts (two, with
  the restart): two `system.halt_status.MM01` replies from the engine in
  the audit (pm-audit records what the engine publishes, not the requests).
- **The job store.** 0 `database is locked` lines in log.db and the
  container log; every api-gwy instance starts once (no `PROCESS_STATUS`
  restart of one).

Analysis: `poetry run python tools/soak/verdict.py ~/soaks/rel37-runs
--previous ~/soaks/rel36-runs --watch ~/soaks/rel37-watch --previous-watch
~/soaks/rel36-watch`, then the soak skill's steps.


## 22. WP-REL37: the regression soak on `1bbb3f0`, analysed 2026-12-24

| Item | Value |
|---|---|
| Image | `localhost/edumatcher-ai-sim:1.0.0rc3-rel37` (id `e79b8c92d3a0`), commit `1bbb3f0`, as planned in §21 |
| Run | 2026-12-23 17:35:41 → 2026-12-24 00:35:52 CET, 7 h; forensics until 01:25:34 (exit 0) |
| Storage | `status`: `storage fs=btrfs attrs=---------------C------`; `lsattr` shows `C` on the run root, `stats.db`, `clearing.db`, `metrics.db`, `log.db`, `audit.log` and `audit/` |
| Restart | `pm-engine` SIGTERM 18:48:15 (`long`), down **63.3 s**, 6 997 orders restored in 0.24 s, back in phase 0.82 s, all sessions back 1.10 s, first trade 0.79 s (H6) |
| Health | 0 `AUTH_FAILED`; 801 `AUTH_REQUIRED` from 159 gateways, all between 17:49:20.13Z and 17:49:20.50Z, right after the restart (rel36 820); 0 ERROR or CRITICAL lines in log.db; 0 `MAX_ERRORS` and 0 tracebacks in the container log |
| Audit | 54 parts closed, 53 compressed; one day archive (2026-12-23) |
| Forensics | **53 PASS, 6 INFO**, 0 FAIL |

Verdict: **`1bbb3f0` passes.** The L051 and L048 fixes behave as
planned, and everything §19 checked is as in rel36:
- **L051.** pm-mm-bot asked `system.halt_status` at both its starts. The
  engine answered at 16:35:45.915Z, 0.20 s after the first start, and at
  17:49:20.497Z, 1.19 s after the restart. Both answers were
  `{"halted": []}`. The restarted engine had ended COST's L1 halt itself
  ("Ended the L1 halt on COST at the restart"), so nothing was halted.
  Each halt-refused quote is a race (22.2).
- **L048.** 0 `database is locked` lines in log.db and the container log.
  The three api-gwy instances kept their first pids (57, 59, 61) to the
  stop, and the only `PROCESS_STATUS` events for them are the stop at
  23:35:48Z.
- **Midnight.** One day archive, `audit-2026-12-23.log.zst` (1.10 GB),
  manifest entry at 23:04:02Z; `pm-audit-cli verify` reports "OK: 1 day(s)
  in the manifest, 0 problem(s)".

### 22.1 The pass criteria of §21

| Criterion | Result |
|---|---|
| 53 PASS + 6 INFO, 2 engine starts | **53 + 6**; `engine start (run 2): restored 6997 resting order(s), 6864 of them DAY`: met |
| H6 `down_s` ≥ 55 s; `missing` empty | **63.3 s**; `missing` [], 0 discarded, 0 failed: met |
| 0 `MAX_ERRORS` | none in the container log or log.db: met |
| Every AI gateway holding orders KILLs within 2 s of its first logon | **300** KILLs; logon → KILL p50 **0.46 s**, p99 0.69 s, max **0.70 s** (rel36 0.77 s): met |
| 300 SHUTDOWN checkpoints at the kill and at the stop; scheduler restart line | **300** at 17:48Z and **300** at 23:35Z; one "engine restarted; bringing it from CLOSED to the schedule" (pm-scheduler): met |
| Midnight: one day archive | `audit-2026-12-23.log.zst`, manifest entry at 23:04:02Z: met |
| `pm-audit-cli verify` after the stop | "OK: 1 day(s) in the manifest, 0 problem(s)": met |
| At most one plain part per footprint sample (two while one compresses), each gone within 30 s | max **1** in 860 samples. 53 parts gone in 4–7 s (median 6 s). Part 54, closed at midnight, was gone in 241 s: the day archive reads it plain and removes it, as §29.1 of the rc2 criteria and rel30's part 13 (62 s). The archive took longer than rel30's because it holds 6.5 h of audit (54 parts) against rel30's 13: met |
| `audit.parts_compressed` equal to the parts closed, less one per day archived; `archive_errors`, `write_errors`, `missed_messages` 0 | **53** = 54 − 1; `archives` **1**; **0**, **0**, **0** (and `sequence_discontinuities`, `decode_errors` 0): met |
| `storage` line with `C`; `C` on the data files | as in the table above: met |
| Checkpoint and sync threads for the whole run; failures 0 | `pm-stats-checkpoint`, `pm-clearing-checkpoint`, `pm-audit-sync` in all 2 510 samples of `300-threads.csv`, one thread id each. CPU 482 s, 132 s and 10 s (rel36 492, 134, 10). `stats.checkpoint_failures`, `clearing.checkpoint_failures` 0: met |
| The WAL gauges reported, with their maxima | `stats.wal_frames_max` **48 955** frames (201.7 MB) at 18:37:18Z, the open of day 3; `clearing.wal_frames_max` **7 405** (30.5 MB): met |
| `-wal` files at most 200 MB in every sample, and back at or below 64 MB after each peak | `stats.db-wal`: above 64 MiB in one of 858 samples, **91.8 MB** at 18:37:14Z, back at 64 MiB 30 s later. `clearing.db-wal` max **38.2 MB**: met |
| `proc.loop_lag_ms`: hour 7 ≤ hour 2 + 100 ms | pm-clearing 301 / 301, pm-stats 361 / 301: met |
| Recorder lags in rel36's range | `audit` **188** (rel36 222), `clearing` **142** (155), `stats` **409** (407) ms: met |
| LIMIT collar refusals ≤ 0.1 % | **0.03 %** (373 of 1 397 737; rel36 0.03 %): met |
| No gateway with more than 100 `STATIC_COLLAR_BREACH` refusals in a sim day | **0** static refusals. 961 dynamic (rel36 982); worst gateway-day AI067 day 5 with 5: met |
| STOP_LIMIT collar refusals ≤ 3 % | **2.00 %** (541 of 27 098; rel36 2.04 %): met |
| MM01 quotes inside the band, races only, count in rel36's range | **79** of 328 259 outside (rel36 64, rel30 48); 0 before any band. Each of the 79 is inside against a trade price at most 117 ms older (median 12 ms). No MM01 trade outside the static band (0 of 590 955): met |
| At most 21 "quote REJECTED: … halted" lines, none after the bot saw the halt | **19** (22.2): met |
| Two `system.halt_status.MM01` replies | **2**, see the verdict: met |
| 0 `database is locked`; no api-gwy restart | **0**; pids 57, 59, 61 from start to stop: met |
| No CONTINUOUS trade between a close and the next open | **0**; 0 stops triggered while CLOSED; 1 061 closing-auction prints: met |
| The backstop reference | **Exercised twice**: SBUX (day 3, 18:53:40Z) and CARR (day 7, 22:53:40Z) traded nothing in their closing auctions, and the next reference equals the print (13 189 and 5 545 ticks): met |
| The opens (not pass/fail, L052) | engine queue p99 at the seven opens 369, 370, 373, 406, 315, 292 and 389 ms, mean **359 ms** (rel36 446) |
| Latency elsewhere; no `THRESHOLD` event | `engine.queue_ms_p99` 379 ms (rel36 504), `gwy.order_ack_ms_p99` 394 ms (489), `swarm.feed_lag_ms` p99 51–53 ms. `engine.handle_us_p99` **4 349 µs** (rel36 4 805). 0 `THRESHOLD` events: met |
| No unexplained new WARNING template against rel36 | none (verdict section 7): met |

Method: as §20.1, with `verdict.py --previous ~/soaks/rel36-runs`, the
watcher's `rel37-*` files, `pm-audit-cli --log-file
~/soaks/rel37-runs/300/audit.log verify`, and scratch scripts over the
audit, `metrics.db` and `log.db` *(measured)*.

### 22.2 The halt-refused quotes

pm-mm-bot's INFO lines ("circuit breaker HALT") reach neither log.db nor
the container log, so the bot's own view of each halt cannot be read
back. The audit has what decides the criterion: the engine's
`circuit_breaker.halt.<SYM>` and `.resume.<SYM>`, and its refusal of each
quote in `quote.ack.MM01` *(measured)*:
- **19** quotes were refused as halted, one per halt, all L1. Each came
  **0–112 ms** after the engine published the halt (median 14 ms), and
  each was the only refusal of that halt. A bot that kept quoting a
  symbol it knew was halted would show more than one refusal per halt,
  spread over the halt's 8 s or more.
- rel36 had **17** such refusals, 0–75 ms after their halts (median 18 ms).
  §20.2 counted 21 lines, but four of them were "Spread 21 ticks exceeds
  max 20" refusals at the first open, not halts. rel37 has three of those,
  at 16:37:13Z.

So each refusal is a quote sent before the halt reached the bot, as the
outside-band quotes are. None comes from the halt flag being lost, which
was L051's failure.

### 22.3 Observations

- **The day archive** took 3 min 15 s (23:00:47Z to 23:04:02Z) for 6.5 h
  of audit, during which the footprint peaked at 2.44 GB while the
  `.part` file grew next to the parts. The time grows with the day's
  audit (rel30: 62 s for 13 parts). It is within what §29.1 allows.
- **The WAL gauge and the file agreed this time.** At the one open where
  the file sample was above the limit (18:37:14Z, 22 286 frames), the gauge
  read 48 955 four seconds later. L053 did not show.
- **Halts** 3 118 (L1 3 081, L2 35, L3 2); reopen no-cross 33 of 3 110
  (**1.1 %**, rel36 0.7 %, rel30 1.1 %).
- **The OCO cancel warning** came back: "[AI137] cancel of OCO … never
  answered; sending it again", 4 times while the engine was down, as
  rel36's AI054 (§20.2).
- **The host** was quiet: `host.cpu_pct` averaged 4.5 % (rel36 4.3 %).

No finding and no decision. Next: the L031 decision, then WP-REL12, the
1.0.0 bump.
