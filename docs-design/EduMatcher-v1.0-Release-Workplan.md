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
| 13 | WP-REL13 | Company database for every setup (added 2026-12-20). `pm-setup` builds `<DATA_DIR>/companies.db` whenever it is missing, for every configuration and with `--no-config` (decided 2026-12-21: predictable, and every bundled example's symbols have a profile); never replaced, `--force` included. The entrypoint's own s300-only build step goes, because the container runs `pm-setup` on every start; docs: *AI Traders* "A Complete Set-up by Hand" (step text and data-directory table), the Quick Start's "A Market That Trades Itself" (Step 4), the reference manual's `pm-setup` and `pm-compdb-cli` sections, the `pm-help` entry. Test-first: `tests/test_setup_cmd_company_db.py` | The new tests fail before the `setup_cmd.py` change and pass after; the entrypoint tests pass; full suite and `make _check` after the soak; `mkdocs build --strict`; an image built after the commit builds `companies.db` at a first start (`podman run` on an empty data volume). Before the 1.0.0 bump in WP-REL12 | ☐ |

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
