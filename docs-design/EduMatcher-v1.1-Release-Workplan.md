# EduMatcher v1.1.0: release workplan (2026-12-24)

Status: proposed 2026-12-24 from 1.0.0 (`cefde2f`). Decisions V-D1 to V-D9
(§3) are open. No code has been changed.

Goal: 1.1.0 is a stability release on top of 1.0.0. It resolves the postponed
items that have priority, gives the eight web applications one top bar, and
fixes the new defects this review found. Changes that break a client, a
configuration or a protocol wait for 2.0.0 (§8).

> **2026-12-25:** V01, V02, V04, V05 and V14, and the L060 part of V13, were
> done together as the base of 1.0.1. V-D2 and V-D6 to V-D9 were taken as
> recommended. The result is in the For-Later list, L054 to L064.

## 1. How this was reviewed

- **Read:** the For-Later list (L001 to L053), the 1.0 release workplan, every
  open row in the other workplans, the deferred notes in the 2026-11 and
  2026-12 reviews, `TODO.md`, the CHANGELOG and the project notes.
- **Checked against the 1.0.0 code.** An old note was only taken over if the
  code still shows the defect. §7.2 lists the notes that were already fixed.
- **Run:** the unit tests of all eight web applications (2 973 tests, all
  pass) and `npm audit --omit=dev` in each.
- **Rendered:** all eight top bars in headless Chrome at 1440 and 1024 px,
  dark and with the OS set to light. Five came from the running 1.0.0
  containers. Trader, clearing and audit came from local dev servers with no
  gateway, so their badges read "unreachable" or "reconnecting".

Not done: no component was reviewed line by line, the Python dependencies were
not audited, and whether an `npm audit` advisory can be reached in our use was
not assessed.

## 2. Findings

### 2.1 New findings

Recorded in the For-Later list as L054 to L062.

| ID | Prio | Finding | Evidence |
|---|---|---|---|
| L054 | **High** | **The chart library's attribution is missing.** Lightweight Charts asks for its attribution notice and a link to tradingview.com on a page users can see. terminal-gui turns the logo off in three charts and has no link or notice instead. trader-gui keeps the default logo, so it has the link, but no notice. No image carries third-party notices for any library | `attributionLogo: false` in `PriceChart.tsx:87`, `IndexChart.tsx:37`, `MinuteBars.tsx:44`; the library's README, "License"; no match for "tradingview" in the web app sources, `LICENSE` or the root README |
| L055 | **High** | **CI never tests the web applications.** `ci.yml` has no npm step, so 2 973 tests, eight type checks and the design-token guards run only by hand. `publish-images.yml` publishes all eight images on a release without them. CI also omits pyright for the main package, and runs only on `main` and on pull requests, so direct commits to `develop` are first tested at a release | `.github/workflows/ci.yml:3-7`, `publish-images.yml:15-17` |
| L056 | Med | **Known vulnerabilities in the production npm dependencies** of seven of the eight apps (clearing-gui is clean). Five have one rated critical (`cross-spawn`, a transitive dependency), and book, dash, log and terminal have `ws` rated high | `npm audit --omit=dev`, 2026-12-24 |
| L057 | **High** | **`upgrade` has no tested path across a format change.** `edumatcher.sh upgrade` keeps the data directory and the deployed configuration, and the FAQ says data files "are not touched". `stats.db`, `log.db` and the compiled configuration are refused unless their version is exactly the build's own. `clearing.db`, `eod.db` and `metrics.db` carry no version, so a changed layout there is not even noticed. Any version bump in 1.1.0 would leave an upgraded exchange with processes that do not start. No test starts a new build on an old data directory | `stats/main.py:887`, `log_srv/schema.py:211`, `config_artifact.py:478`, `edumatcher.sh:593` |
| L058 | Med | **The web applications do not share one top bar** (§5). Below 1440 px (trader) and 1280 px (clearing, audit) the log-out button is outside the window | §5.1 |
| L059 | Med | **A refused cancel or amend tells the sender another participant's private order tag.** The `NOT_OWNER` reject carries the resting order's `client_tag`. Found 2026-10-29 as Q4 of the test-quality plan, with "drop it" recommended, and never decided | `engine/main.py:7752`, `:7894` |
| L060 | Med | **Findings of the terminal-gui review of September are still open:** auction gaps are not shown (H2); the Index view has no outage message (M1) and hides open, high and low on intraday ranges (M2); symbol statistics stay on screen as current after a history failure (M6); chart windows do not move at midnight UTC (M7); "fade off" is stored as `Infinity`, which JSON turns into `null` (M8) | `useLiveStore.ts:329`, `IndexView.tsx:60-78`, `SymbolDetail.tsx:135-146`, `usePrefsStore.ts:55` |
| L061 | Low | **pm-alf-gwy disconnects a client for being fast.** Each `RATE_LIMITED` refusal counts towards `MAX_ERRORS` (L6 of the 2026-11-05 review). A heartbeat the engine's full queue refuses is recorded as sent, without a log line (L9) | `alf_gwy/gateway.py:2586-2643`, `:2330` |
| L062 | Low | **Published text that is wrong.** The 1.0.0 CHANGELOG says a refused id leaves "a small session record" (fixed in WP-FL02; only a counter remains) and has the typo "relese". `TODO.md` opens with an engine bug that is fixed. `web-apps/README.md`, `web-apps/Makefile` and `publish-images.yml` have old application and image counts | files named |

### 2.2 Postponed items taken into 1.1.0

| Source | Prio | Item | WP |
|---|---|---|---|
| L050 | Med | The breaker halts after a sweep, not before its first outlying fill. Seen in rel17 (17.8 % off) and rel21 | V10 |
| L020 | Med | Exchange-wide corporate actions, announced for 1.1.0 in the CHANGELOG and the Reference Manual | V15 |
| L039 | Low | Order queries carry no requester | V06 |
| L041 | Low | A symbol without a reference price has no static collar until the next start | V07 |
| L046 | Low | API keys are in plaintext in the compiled configuration | V08 |
| L052, L053 | Low | Cause of the queue p99 at the opens; the WAL gauge reads low | V12 |
| L031 | Low | One unused counter per refused id | V05: close as Accepted, as recommended 2026-12-23 |
| ZeroMQ factory plan | Low | WP-ZMQ01 to 04. ZMQ03 is a defect: a `pm-news` command that timed out can still run later | V09 |
| VM plan | Med | VM02 to VM09, VM11. VM04 is the VM side of L057 | V11 |
| GUI plan | Med | WP-UI09 to UI11: theme default, shortcuts, drift test. Planned 2026-10-22 and not started | V14 |
| Component reviews | Med | CR11 (trader-gui, which sends orders) and CR12 (terminal-gui) | V13 |
| Dashboard plan E3 | Low | The container test suite has never run on Docker/Linux or Podman/macOS | V16 |

### 2.3 Mistakes behind these findings

1. **A harmonization plan was left at 8 of 11 packages.** WP-UI11, the test
   that catches drifting copies, was the last one and was never done. Clearing
   and audit were then built from trader's old bar.
   `ConnectionBadge.tsx` says it is "the same in every web app"; three of the
   eight apps do not have it.
2. **"The suite is green" meant the Python suite.** The web tests depended on
   someone remembering to run them.
3. **A licence condition was filed as a feature.** `TODO.md` had the
   attribution under "replace the chart library, target Nov 2026", while the
   setting that removes it had already shipped.
4. **`upgrade` was published without an upgrade test**, and the rule "no
   migrations" was not revisited when 1.0.0 gave users data worth keeping.
5. **Open decisions lived only in the document that raised them.** L059 and
   L060 were missed because they never reached the For-Later list. The list is
   only useful if it is the only one.

## 3. Decisions needed

| # | Question | Recommendation |
|---|---|---|
| V-D1 | Ship V02, the lock-file part of V03, and V05 as **1.0.1** now? | **Yes.** L054 concerns images that are already published, and none of the three changes the exchange. V01 goes first, so 1.0.1 is tested by CI |
| V-D2 | What does 1.1.0 promise for a 1.0.0 data directory? (a) It starts, with all data kept. (b) It refuses old files and the operator deletes them, as today | **(a), limited to the previous minor release.** Only additive steps are allowed (a table, a column, an index), and the configuration is recompiled from the installed YAML. This is an exception to the standing rule of no compatibility code, so it needs your explicit yes |
| V-D3 | L050 changes how far an order fills in a thin book. Is that acceptable in a minor release? | **Yes.** No message or configuration changes, and both soaks that hit it lost a symbol for the rest of the day. It goes in as one commit with its own soak, so it can be taken out |
| V-D4 | Corporate actions are the largest and riskiest item in a release meant to be stable. (a) Last in 1.1.0, with a cut line. (b) Move to 1.2.0 | **(a).** It is announced, and it does nothing until an operator uses it. V15 starts only after soak 1 passes. If its own soak fails, 1.1.0 ships without it |
| V-D5 | The audit GUI needs 105 GiB to prepare a full simulation day (AGF126, P1 in its own plan) | **1.2.0.** AGR1 to AGR6 rewrite the preparation. The limit is documented, and the failure is reported and tested |
| V-D6 | One accent colour? Six apps use orange, log and config use blue | **Orange everywhere.** In log-gui, check it against the amber of WARNING first |
| V-D7 | One application name? The bar says `pm-clearing-gui`, the login page `pm-clearing-ui`, trader has `pm-trader` and `pm-trading-ui` | **Short names in the interface:** `pm-trader`, `pm-terminal`, `pm-book`, `pm-dash`, `pm-log`, `pm-config`, `pm-clearing`, `pm-audit`. Image, container and directory names stay, since installations depend on them. **Changed 2026-12-25 (Johan):** every name ends in `-ui`, on screen and in the books: `pm-trading-ui`, `pm-terminal-ui`, `pm-book-ui`, `pm-dash-ui`, `pm-log-ui`, `pm-config-ui`, `pm-clearing-ui`, `pm-audit-ui`. `pm-clearing` and `pm-audit` are backend processes |
| V-D8 | Light theme for clearing and audit, which are dark only? | **Yes.** Without it the theme button is missing in two apps. It is the largest part of V14 |
| V-D9 | How is the shared top bar shared? (a) One master, copied by a script, with a CI check. (b) An npm package | **(a).** Each image is built from its own app directory, so a package means changing eight Dockerfiles and the compose files. The generated message bindings already work this way |

## 4. Work packages

Sizes compare scope only: S is one area and a few files, M is one component,
L is several components. Every package follows the test-first rule of the
For-Later list, one at a time, with a stop for review and commit.

| # | WP | Content | Findings | Prio | Risk | Size | Depends on | Status |
|---|---|---|---|---|---|---|---|---|
| | **A. Safety net and 1.0.1** | | | | | | | |
| 1 | V01 | CI tests the web applications and runs pyright | L055 | High | Low | S | | ☑ 1.0.1 |
| 2 | V02 | Third-party notices and chart attribution | L054 | High | Low | S | | ☑ 1.0.1 |
| 3 | V03 | npm dependency updates | L056 | Med | Med | M | V01 | ☐ |
| 4 | V05 | Correct the published text and the lists | L062, L031 | Low | Low | S | | ☑ 1.0.1 |
| | *Release 1.0.1 (V-D1)* | | | | | | | |
| 5 | V04 | A 1.0.0 data directory starts on 1.1.0 | L057 | High | Med | M | V-D2 | ☑ 1.0.1 |
| | **B. Exchange** | | | | | | | |
| 6 | V06 | Participants cannot read each other's orders or tags | L039, L059 | Med | Med | S | | ☐ |
| 7 | V07 | The collar arms at the first reference price | L041 | Low | Med | S | | ☐ |
| 8 | V08 | Key digests in the compiled configuration | L046 | Low | Med | M | V04 | ☐ |
| 9 | V09 | Gateway and socket fixes | L061, ZMQ01-04 | Low | Med | M | | ☐ |
| 10 | V10 | The breaker halts before the first outlying fill | L050 | Med | **High** | M | V-D3 | ☐ |
| 11 | V11 | VM route | VM02-09, VM11 | Med | Low | M | V04 | ☐ |
| 12 | V12 | Soak 1, with off-CPU sampling at the opens | L052, L053 | | | | V06-V10 | ☐ |
| | **C. Web applications** | | | | | | | |
| 13 | V13 | Review trader-gui and terminal-gui; fix L060 | L060, CR11, CR12 | Med | Med | L | V01 | L060 ☑ 1.0.1; reviews ☐ |
| 14 | V14 | One top bar and frame in all eight applications (§5) | L058, UI09-11 | Med | Med | L | V01, V03, V13 | ☑ 1.0.1 |
| | **D. Corporate actions and release** | | | | | | | |
| 15 | V15 | Corporate actions, CA1 to CA8 | L020 | Med | **Very high** | L | V12, V04, V-D4 | ☐ |
| 16 | V16 | Release gate and 1.1.0 | | | | | all | ☐ |

The order puts the tests that protect everything else first, then the engine
changes, so they get the most soak time. The web reviews come before V14, so
known defects are not carried into the new frame. B and C do not touch the
same files and can be swapped.

### V01: CI tests the web applications and runs pyright

- A `web-apps` job with one entry per application: `npm ci`, `typecheck`,
  `test`, `build`.
- `npm audit --omit=dev --audit-level=high` as a report until V03 is done,
  then as a failure.
- pyright in the `code-check` job.
- CI also on pushes to `develop`.
- `publish-images.yml` builds an image only after that application's tests
  pass at the tag.

**Exit:** a branch with one broken web test and one with a pyright error both
fail CI.

### V02: third-party notices and chart attribution

- Test first: every chart page of trader-gui and terminal-gui has a link to
  `https://www.tradingview.com/`.
- Remove `attributionLogo: false`, or keep it and put the notice and link in
  the page footer. The About popup alone is a weak place, since the terms ask
  for a page the user sees.
- Take the notice text from the library's NOTICE file on GitHub; the npm
  package does not include it.
- Generate `THIRD-PARTY-NOTICES.txt` per application from its production
  dependencies, put it in the image and link it from About. ECharts (Apache-2.0)
  in audit-gui needs the same check.

**Exit:** the test passes, and all eight images contain the file. Replacing the
library with ECharts stays a later option, not a requirement.

### V03: npm dependency updates

1. Lock files only (`npm audit fix`). This covers `cross-spawn`, `ws`,
   `fast-uri` and `semver`. Goes into 1.0.1. **Done 2026-12-25;** what is left
   and whether it can be reached is in L056.
2. Major versions, one library at a time across all applications:
   `@fastify/static` 11, `react-router-dom` 7 in the five apps still on 6,
   zod 4 in trader and config, ECharts 6 in audit. For each, say in the
   outcome whether the advisory could be reached.

Not included: React 18 to 19. Five applications are on 18, three on 19, and
the shared top bar works on both.

**Exit:** no high or critical advisory, or a written reason for each one left;
`make test-e2e` passes; the audit step in CI fails the build.

### V04: a 1.0.0 data directory starts on 1.1.0

1. **Fixture now.** Record a small data directory with the released 1.0.0
   package: one trading day, a close, resting GTC orders, positions, and all
   databases. This is easiest while 1.0.0 is the current release.
2. **Test first.** Start every process of the new build on a copy of it.
   Nothing refuses its file; positions, orders, statistics and logs are there.
3. **Rule.** A version bump needs an additive step from the version before it,
   and this test. Older versions are still refused, with the current message.
4. **Versions.** `clearing.db`, `eod.db` and `metrics.db` get a version number,
   and a file without one counts as 1.0.0.
5. **Configuration.** `pm-setup` recompiles the installed YAML when the
   artifact has an older version, so `upgrade` needs no manual step.
6. `edumatcher.sh upgrade` names the backup command before it stops the
   exchange. The FAQ and the simulation chapter say what is kept.

**Exit:** the test runs in CI, and `edumatcher.sh upgrade` from 1.0.0 to a
candidate image works with data in place.

### V05: correct the published text and the lists

- CHANGELOG 1.0.0 and the GitHub release: the L031 sentence and the typo.
- `TODO.md`: remove the fixed duplicate-login bug and the finished
  `alf_gateway` item; move the rest here or to the For-Later list.
- The counts in `web-apps/README.md`, `web-apps/Makefile` and
  `publish-images.yml`.
- Close L031 as Accepted.
- Copy every open row of an older workplan into the For-Later list or §7, so
  one list is complete.

### V06: participants cannot read each other's orders or tags

- The `NOT_OWNER` reject carries only the requester's own `request_tag`. The
  two tests that pin the current behaviour change. **Done 2026-12-25, in
  1.0.1 (L059).**
- `order.orders_request` gets a requester field, as the kill switch has. The
  engine answers for another gateway only to an ADMIN. Positions stay public
  (decided 2026-12-23).
- The bus already requires every process to have the same version, so this is
  not a client change. It does not authenticate the bus: a process that can
  reach port 5555 can still claim to be someone else.

**Exit:** engine tests for owner, other participant, ADMIN and missing
requester; the ALF, BALF and REST replies are unchanged for a participant's own
orders.

### V07: the collar arms at the first reference price

The symbol's first trade or opening print registers the static collar. A wired
test shows that the second order after the first trade is collared. The oracle
in `sim_forensics` changes in the same commit. Check that pm-mm-bot and the AI
traders, which read their band at start, pick up a band that appears later.

### V08: key digests in the compiled configuration

As designed in L046: `sha256(key)` per credential, artifact version 6. With V04
in place, an upgrade recompiles the file. Authored `api_keys.yaml` files and
client keys do not change. The guide must say that the YAML still holds the
keys and has to stay private.

### V09: gateway and socket fixes

- `RATE_LIMITED` no longer counts towards `MAX_ERRORS` in pm-alf-gwy.
- A heartbeat that could not be sent is retried on the next pass and logged
  once.
- WP-ZMQ01 to ZMQ04 as written in
  [the socket-factory plan](EduMatcher-ZeroMQ-Socket-Factory-Workplan.md),
  ZMQ03 first.

### V10: the breaker halts before the first outlying fill

1. Baseline: `make mutate` on the unchanged engine (the open T9 of the
   test-quality plan), so a weaker suite is noticed.
2. Tests first: rebuild the HMC case (rel17) and the UNP case (rel21). The
   sweep stops before the first fill that would cross a level, the symbol
   halts, and the rest of the order follows the halt rules that apply to a new
   order today.
3. Cover the combinations: IOC, FOK, icebergs, stop cascades, OCO legs, quotes,
   self-match prevention, and an auction that reopens beyond a level.
4. Update the reference matcher and the forensics oracle in the same commit.
5. Measure the engine's handling time before and after; the check runs per
   fill.
6. Correct the timing warning in the risk-controls chapter and the Known
   Limitations row.

**Exit:** both cases halt without the outlying print, the randomized
comparisons with the reference matcher pass, and no forensics check regresses
in V12.

### V11: VM route

VM02 to VM09 as planned. VM04 uses V04's recompile step. VM11, the live run,
needs a host where Multipass networking works; on this machine it did not. If
no such host is available, 1.1.0 ships with that stated in the README.

### V12: soak 1

Seven hours with 300 traders across midnight, one engine kill, criteria as §19
of the 1.0 release workplan, compared with rel37. Two additions:

- off-CPU sampling of pm-engine, pm-alf-gwy and pm-stats for 60 s at each open
  (L052);
- a start on the V04 fixture before the soak.

The L053 bench runs separately on a copy of the soak's `stats.db`.

**Exit:** no forensics FAIL, and L050's case either occurs and halts correctly
or is reported as not exercised.

### V13: review trader-gui and terminal-gui

- CR11 and CR12 with the `component-review` skill, each with its own document
  and packages. Both last had a review in September.
- The L060 findings, each with the test the September review names.
- Re-check M3, M4, M5 and L2 to L4 of that review; they were not verified here.
- While in trader-gui: the participant drawer showed no remaining quantity and
  "WITH FILLS 0" for an account with fills (seen 2026-11-29, not
  investigated).

### V15: corporate actions

CA1 to CA8 of [the design](EduMatcher-Corporate-Actions.md), with two changes
since it was written:

- CA2 changes `clearing.db` and CA4 adds a table to `stats.db`. Both go through
  V04.
- CA8's soak is soak 2 of the release.

**Cut line:** if soak 2 finds a defect in the exchange that takes more than one
fix-and-repeat round, V15 moves to 1.2.0 and the CHANGELOG and Known
Limitations say so. It is developed on its own branch until soak 2 passes, so
leaving it out needs no reverts.

### V16: release gate and 1.1.0

- Full suite, `make _check`, all web suites, `make test-e2e`.
- `make test-container` on Podman/Linux and Docker/Linux. Podman/macOS if you
  can run it on a Mac.
- Soak 2 on the release-candidate commit.
- `edumatcher.sh upgrade` from the published 1.0.0 images, with data.
- The Quick Start on the candidate package. The container and `--sim` chapters
  were not re-run for 1.0.0.
- Books and CHANGELOG; "Known limitations" without the items fixed here.

## 5. V14: one top bar and frame

### 5.1 What differs today

![All eight top bars at 1440 px](assets/web-top-bars-1.0/top-bars-1440.png)

![All eight top bars at 1024 px](assets/web-top-bars-1.0/top-bars-1024.png)

Measured at the default settings; "x" is the distance from the left edge.

| | trader | clearing | audit | terminal | book | dash | log | config |
|---|---|---|---|---|---|---|---|---|
| Height (px) | 43.75 | 43.75 | 43.75 | 48 | 48 | 48 | 48 | 48 |
| Default size | M, 125 % | M, 125 % | M, 125 % | XS, 100 % | XS, 100 % | XS, 100 % | XS, 100 % | no setting |
| Root font size (px) | 14 | 14 | 14 | 16 | 16 | 16 | 16 | 16 |
| Wordmark x (px) | 51 | 51 | 51 | 44 | 44 | 44 | 44 | 44 |
| Bar colour | `#12121a` | `#12121a` | `#12121a` | `#12151c` | `#12151c` | `#12151c` | `#161b22` | `#171d26` |
| Accent | orange | orange | orange | orange | orange | orange | **blue** | **blue** |
| Theme button | yes | **no** | **no** | yes | yes | yes | yes, no label | a text glyph |
| Follows the OS theme | no | no | no | no | no | no | no | **yes** |
| Session indicator | centred, own version | **no** | **no** | left | left | left | left | no |
| Connection badge | shared | "API connected" | "API connected" | shared | shared | shared | shared | none |
| Settings button | yes | yes | yes | yes | yes | yes | yes | **no** |
| Name shown | `pm-trader` | `pm-clearing-gui` | `pm-audit-gui` | `pm-terminal` | `pm-book` | `pm-dash` | `pm-log` | `pm-config` |
| Minimum page width (px) | **1440** | **1280** | **1280** | none | none | none | none | none |

Also seen:

- In trader, clearing and audit the settings gear sits higher than the icons
  beside it.
- At 1024 px, dash wraps the name, session and time range onto two lines, and
  book cuts off the clock. In trader, clearing and audit the log-out button
  (x 1403 and 1243) is outside the window.
- config has bordered buttons in the bar; the others have icons.
- The role is written `ADMIN`, `Admin` and `OPS01 · Admin`.
- Page titles follow four patterns; log-gui's is `pm-log-ui`. No application
  has an icon in the browser tab, and trader links to a `/vite.svg` that does
  not exist.
- `SettingsPopover` exists in six versions, `SessionIndicator` in four,
  `useFontSizeStore` in seven and `AboutButton` in three.

### 5.2 The common top bar

```
[About] MarketSim pm-xxx v1.1.0 | context | session ........ tools | Theme  Settings  Help | connection | identity  Log out
```

| Part | Rule |
|---|---|
| Size | 48 px high, same positions in every app at the same size setting |
| Type | One font stack; wordmark 14 px, name and version 12 px |
| Colours | `--shell-*` variables, one dark and one light set. Pages keep their own tokens |
| Default size | 16 px root and 100 % everywhere. For trader, clearing and audit, 14 px at 125 % (17.5 px) becomes 16 px, slightly smaller. The setting gets a new storage key, so an old choice is not reused with a new meaning |
| Theme | The stored choice, else the OS setting, applied before the first paint |
| Session indicator | One component, left, wherever the app shows the running market |
| Connection | `LIVE`, `CONNECTING`, `RECONNECTING`, `OFFLINE`, with the source behind it |
| Icon buttons | 28 px square with a 16 px icon, a label and a tooltip |
| Narrow windows | Down to 1024 px nothing wraps, is cut off or leaves the window. The clock goes first, then the next phase, then the text beside icons. Log out always stays |
| Keyboard | `Ctrl+/` toggles help, `Esc` closes any panel |
| Browser tab | `MarketSim Trader`, `MarketSim Terminal` and so on, with one icon |

### 5.3 What stays different, because the function differs

| App | Context (left) | Tools (right) | Left out on purpose |
|---|---|---|---|
| trader | | search, notifications | |
| terminal | | density | identity; it has no login. Its view tabs stay as a second row |
| book | symbol picker | company | identity |
| dash | exchange status | time range, refresh | identity |
| log | unacknowledged count | | identity |
| clearing | "read-only" | Explain | |
| audit | evidence collection | Views, Basket, Explain | session: it reviews recorded evidence |
| config | experience level | Comment defaults, Import, New, Save | session, connection, identity: it edits a file |

Sidebars, rails and tabs below the bar keep their form.

### 5.4 Steps

| Step | Content | Applications |
|---|---|---|
| V14a | Master in `web-apps/shared/shell/`: `AppBar` with slots, About, badge, session indicator, settings frame, theme and size stores, `shell.css`. No icon library or per-app tokens, as `AboutButton` does today. `make shell-sync` copies it to each app's `src/shell/`; `make shell-check` runs in CI and fails on any difference | none yet |
| V14b | Geometry test in headless Chrome, written before the first app moves: height, positions, order, labels, and no overflow at 1024, 1280, 1440 and 1920 px in both themes. It fails today | all |
| V14c | Move the four closest apps | dash, book, terminal, log |
| V14d | Move config; add settings and the component-test setup it lacks | config |
| V14e | Move trader. Five panels are anchored to the old height with `top-10`; they use a `--shell-height` variable instead | trader |
| V14f | Light palette for clearing and audit, including Recharts and ECharts colours, with the contrast tests dash has. Then move both; two help panels are anchored as in trader | clearing, audit |
| V14g | Login pages from one component, names, titles, tab icon, shortcuts | all |
| V14h | Retake the screenshots in the books and correct the text that names colours, buttons or `-ui` names | docs |

Each step leaves every application working, so the release can stop after any of
them. V14c to V14f are one commit per application.

**Exit:** the geometry test passes for all eight, `shell-check` passes, the old
per-app copies are deleted, and the 1.1 version of the two images in §5.1
differs only as §5.3 says.

## 6. Rules for 1.1.0

- **No breaking change** to ALF, BALF, CALF, RALF, drop copy, REST v1, the
  authored YAML, command options or exit codes. `spec/rest/openapi.json` may
  only grow.
- **Oracle with engine.** A changed engine rule updates `sim_forensics` and the
  reference matcher in the same commit.
- **No large refactoring.** `engine/main.py` has 9 194 lines. Splitting it is
  worth discussing, but not in a stability release.
- **One list.** A finding or decision that is not resolved in its package goes
  into the For-Later list the same day.
- **Benchmarks do not close a soak criterion.** A benchmark result is not enough:
  WP-REL22's bench predicted a 58 MB WAL and the soak measured
  257 MB.

## 7. Not in 1.1.0

### 7.1 Deferred to 1.2.0 or later

| Item | Reason |
|---|---|
| AGR1 to AGR12, audit-gui preparation and pinning | V-D5: a rewrite of the preparation; the limit is documented |
| AGR13 to AGR50 | Optional in their own plan |
| REST additions WP-API11 to 13 | New features. Hashed keys are covered by V08 |
| `edumatcher-mcp` on PyPI (WP-MCP09), trusted publishing | Has its own version, so it can be done at any time without waiting for 1.1.0 |
| Reviews CR08 to CR10 and CR14 to CR18 | Read-only GUIs and tools off the trading path. V14's tests cover the frame of the first three |
| Terminal-gui live failure soak (H1) | Needs V13 first |
| AI traders with information do not earn their edge | Tuning of the simulation, not a defect of the exchange |
| Swarm budget: cap or average (Q12) | A decision about wording and pacing, no wrong result |
| CG14, CG15, CG17; T8; K19; S34, S35, S38 | Low-priority hardening of tests and messages |
| `system.eod` for a stalled subscriber | The loss is detectable since WP-FL04 |
| `time_scale` in config-gui and pm-config-gen | config-gui keeps the key when it saves; it only cannot edit it |
| `pm-populate`, model CCP, system-testing framework | Roadmap features |

### 7.2 Old notes that are already fixed

Checked in the code on 2026-12-24 and dropped: two connections with one id
cancelling each other's orders; no liveness check in the terminal bridge; the
engine's weekly schedule using the host's date; AI traders forgetting a
rate-limited cancel; an orphaned quote leg after a disconnect or kill; lines
handled after `EXIT` in pm-alf-gwy; reconciliation across a `tick_decimals`
change; engine packages ENG03, ENG08 and ENG09; the VM version strings (VM01).

## 8. For 2.0.0

These break a client, a configuration or a protocol:

- a secret at logon for ALF and BALF, and authentication on the internal bus,
  the complete answer to L039;
- a length field in the BALF header, so that new server messages can be
  skipped;
- positions visible only to their owner in ALF `POS|GW=`;
- strict numbers in ALF: `1_000` and full-width digits are accepted today;
- renaming images, containers or commands to the names of V-D7;
- one consistent layout for all gateway sections of `engine_config.yaml`.
