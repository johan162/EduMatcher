# config-gui Review — 2026-12 (pre-1.0.0)

**Scope:** `web-apps/config-gui/` at `a48b0e725` (v0.92.0; the app itself is
1.3.0): the codec `packages/yaml-codec` (parse, build, render: what the GUI
reads from and writes to `engine_config.yaml`), the diagnostics
`packages/diagnostics` (what blocks Download), the draft model
`packages/schema`, the server `apps/server` (import, generate, validate and
the `pm-cverifier` call) and the web app's store and Review & Export tab.
The tabs' forms were read where they decide a value. Read for what the
GUI's output feeds: the Python section loaders, `pm-cverifier`
(`cverifier/layer3_semantic.py`) and `pm-config-deploy`.

**Focus:** whether a file the GUI writes means what the GUI showed, whether
a file it imports keeps its meaning when saved again, whether it lets the
operator download a file `pm-config-deploy` will refuse, and whether its
texts say what the code does. Operator chapter:
`docs/books/operator-setup/part-2-configure/030-config-gui.md`.

**Previous work:** the Config GUI design (`EduMatcher-Config-GUI.md`) and its
monitor extension, the config-gui bulk and split work (symbol and
participant CSV/JSON, split output, multi-file import with
`credentials_file`), and `scripts/verify-python.sh`, which runs the GUI's
fixtures through `load_engine_config` and `compile_config`. Not repeated
here: the GUI-to-Python validity of its fixtures, the include and
credentials-file import rules (they mirror `config_include.py`).

**Method:** every line of the codec, the diagnostics' rules for ports,
credentials, schedules and indices, the server and the Review & Export tab
was read; the rest of the diagnostics and the forms where they decide a
value. Findings marked *(repro)* were reproduced with scratch scripts that
drive the real `parseConfigFiles`, `generateFiles`/`generateYaml`,
`evaluateDiagnostics`, Python's `compile_config` and the installed
`pm-cverifier`. Baseline: `npm test` 218 passed, `npm run typecheck`
clean. The other findings are by inspection, with line numbers given.

Status: **Done, uncommitted (2026-12-16).** All three WPs done in one go;
`npm test` 228 passed (218 before), `npm run typecheck`, the web build,
`npm run verify:python` and `mkdocs build` clean. No decision was needed.

---

## Delivery rule: test first

Every WP follows true TDD:

1. Add one or more tests that express the externally observable behaviour
   the WP must deliver (the imported draft, the import's notes, a
   diagnostic's severity, what the Review tab shows).
2. Run the focused test command (`npx vitest run <file>` from
   `web-apps/config-gui`) and record the expected failure. The test must
   fail because the behaviour is absent, not because of an import, fixture
   or assertion mistake.
3. Implement the smallest production change that makes those tests pass.
4. Add the boundary and regression cases discovered on the way.
5. Run `npm test` and `npm run typecheck`; for codec changes also
   `npm run verify:python`. Do not start the next WP with a known failing
   test.

## Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit) · ⚠ blocked

| # | WP | Content | Findings | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|---|
| 1 | WP-CGU01 | An imported file keeps every value the engine would read from it | C1 | — | 0.5 d | ☑ | 2026-12-16 |
| 2 | WP-CGU02 | Download is blocked for every file pm-config-deploy refuses for ports and credentials | C2, D1 | — | 0.25 d | ☑ | 2026-12-16 |
| 3 | WP-CGU03 | Verify shows pm-cverifier's findings and tells warnings from errors | C3 | — | 0.25 d | ☑ | 2026-12-16 |

Suggested order: **WP-CGU01 → 02 → 03**: the silent change of meaning
first.

Estimated sequential effort: about 1 day.

---

## 1. Overall assessment

The codec is faithful where it is exercised. All 32 bundled example
configurations (`docs/examples/ref_data/*/engine_config.yaml`, 1 to 300
participants, with and without includes) were imported and exported again
unchanged, as a user who opens a file and saves it does; Python's
`compile_config` compiles the original and the export to identical
artifacts, 0 differing values in 32 *(repro)*. Of the 168 keys the Python
loaders read, the codec names 167; the last, `time_scale`, is kept as an
unmapped top-level key and written back. Names YAML 1.1 would read as
booleans, null or numbers (`ON`, `Y`, `NO`, `NULL`, `1E3`, a participant
`YES`) are quoted, and PyYAML reads them back as written *(repro)*.

The defects are in three places:

- **Import (C1).** A value of another type than the GUI expects is
  replaced by a default without a word. The Python loaders accept a quoted
  number (`"250"`), so a valid file opened and saved again changes meaning.
- **Diagnostics (C2).** Two rules the GUI reports as warnings are errors in
  `pm-cverifier`: a port two listeners share (M018) and an API key for a
  participant that does not exist (M022). The GUI lets the operator
  acknowledge the warning and download; `pm-config-deploy` then refuses the
  file.
- **Verify (C3).** The optional server-side `pm-cverifier` run shows only
  its exit code, not what it found.

Severity key: **High**: a configuration that is deployed means something
the operator did not choose. **Med**: a silently changed value, or a file
that is refused only at deploy. **Low**: clarity.

---

## 2. Summary of findings

| ID | Sev | Area | Finding | WP |
|----|-----|------|---------|----|
| C1 | Med | Import | Quoted numbers (valid for the engine) become defaults on import: `snapshot_interval_sec` 7 → 0.5, `recent_trades_maxlen` 250 → 20, `auction_indicative_interval_sec` 2 → 1, with no note *(repro)* | CGU01 |
| C2 | Med | Diagnostics | Port collision and an API credential for an unknown participant are GUI warnings but `pm-cverifier` ERRORs (M018, M022): Download is allowed, deploy refuses *(repro)* | CGU02 |
| C3 | Low | Verify | The Review tab shows "reported issues (exit N). See server-side report." and nothing else; warnings (exit 1) and errors (exit 2) read the same | CGU03 |
| D1 | — | Comments | See §5 | CGU02 |

---

## 3. Correctness findings

### C1. Import replaces a value it cannot read with a default, silently *(repro)* — Med

`packages/yaml-codec/src/parse.ts:75-82`:

```ts
const asNumber = (v: unknown): number | undefined => typeof v === "number" ? v : undefined;
const asBool = (v: unknown, fallback: boolean): boolean => typeof v === "boolean" ? v : fallback;
```

and every reader that uses them falls back to a default when they return
nothing (`parse.ts:323-352` and the section parsers). The engine's loaders
coerce with `config_coerce.as_int`/`as_float`, which accept a numeric string:
`as_int("250")` is 250. So a value written `"250"` is valid for the
exchange, and the GUI reads it as absent.

Repro: the `s3-basic` example with four values quoted, imported and
exported, both compiled with `compile_config`:

| Value | Original | After open and save |
|---|---|---|
| `engine_tuning.snapshot_interval_sec` | 7 | 0.5 |
| `engine_tuning.recent_trades_maxlen` | 250 | 20 |
| `auction_indicative_interval_sec` | 2 | 1 |
| `symbols.AAPL.tick_decimals` | 2 | 2 (the default) |

The import's notes are empty and no diagnostic fires: the draft holds a
valid default. An operator who opens the deployed configuration to change
one participant and saves it has changed three engine settings. The same
path turns a value the engine *refuses* (`enforce_collars: "false"`, which
`as_bool` rejects) into the default `true`, so a broken file comes back
fixed in a direction nobody chose.

**Fix.** Read numbers as `config_coerce` does (an integer or float, or a
string that is one; booleans only as booleans), and add an import note for
every value that is present but cannot be read, naming the key, the value
and the default the draft holds instead.

### C2. Two GUI warnings are deploy-blocking errors *(repro)* — Med

`packages/diagnostics/src/index.ts:375-495` (`portCollision`, severity
`warning`, its comment citing "warnings.py: _port_collision_warnings") and
`:842-850` (`api-credential-gateway-unknown`, severity `warning`).
`pm-cverifier` reports both as ERROR: M018 "… port … conflicts with …"
(`layer3_semantic.py:1065-1120`) and M022 "API gateway credential
gateway_id '…' is not defined in participants" (`:1144`). An ERROR blocks
`pm-config-deploy` (`config_deploy.validate`).

Repro: single edits the GUI's forms allow, on the `s3-basic` example, each
judged by `evaluateDiagnostics` and by `pm-cverifier` on the YAML the GUI
writes:

| Edit | GUI errors | `pm-cverifier` |
|---|---|---|
| market-data gateway on the ALF gateway's port | 0 (a warning) | exit 2, M018 |
| an API key for participant `NOBODY` | 0 (a warning) | exit 2, M022 |
| index constituent not in symbols | 1 | exit 2, M009 |
| duplicate participant id | 1 | exit 2, S021 |
| `tick_decimals: 9` | 1 | exit 2, S010 |
| schedule out of order | 1 | exit 2, M006 |
| none (baseline) | 0 | exit 0 |

Review & Export blocks Download on errors only and lets the operator
acknowledge warnings (`ReviewTab.tsx:33-35`). For the first two rows the
operator downloads, runs `pm-config-deploy`, and is told "failed
validation … Nothing was deployed".

**Fix.** Both rules become errors, as their verifier counterparts are. A
test pins each against `pm-cverifier` so the two cannot drift apart again
unnoticed.

### C3. Verify discards what pm-cverifier found — Low

`apps/web/src/tabs/ReviewTab.tsx:62-72` shows only "pm-cverifier: no issues
found." for exit 0 and "pm-cverifier reported issues (exit N). See
server-side report." otherwise. The server returns the JSON report
(`apps/server/src/verify.ts:60-67`, `report`), but the web app never shows
it, and the server does not log it either, so there is no "server-side
report" to see. Exit 1 is warnings only and exit 2 errors that will stop
`pm-config-deploy` (`cverifier/cli.py:33-35`); both read as "reported
issues". The GUI's own fixtures `every-block` and `minimal-two-trader`
produce exit 1 (one and two warnings): the operator learns that something
was found and not what.

**Fix.** Show the report's WARNING and ERROR checks (code, message, path)
under the button, and word the verdict from it: "no issues", "N warnings
(deploy will accept the file)", "N errors (pm-config-deploy will refuse the
file)".

---

## 4. Performance findings

None measured that matters: an import of the s300 configuration (150 KB
base file plus two 50-participant includes) parses and round-trips in the
codec without delay. The import body limit is `MAX_IMPORT_BYTES + 64 KB`
for all files together (`apps/server/src/index.ts:44`) while each file may
be `MAX_IMPORT_BYTES` (`:53`); a split configuration over 1.06 MB in total
is refused with 413. No shipped configuration comes near it.

---

## 5. Comments and docstrings

| ID | Where | Problem |
|----|-------|---------|
| D1 | `packages/diagnostics/src/index.ts:375` | "warnings.py: _port_collision_warnings" names a warning the verifier no longer has: port collisions are M018, an ERROR (fixed with C2). |

---

## 6. Verified as correct

- **Round trip.** 32 example configurations, 0 differing compiled values;
  167 of 168 loader keys named, `time_scale` kept as unmapped.
- **YAML 1.1 names.** Symbol and participant ids that PyYAML would read as
  booleans, null or numbers are quoted.
- **What is verified.** The Review tab verifies
  `generateYaml(inlineCredentials(draft))`, the one file the split output
  merges back into, so includes and credentials files are verified too.
- **The verifier call.** `execFile` with a fixed argv, a temporary file,
  a 15 s timeout; "not installed" is a 503 the page explains.
- **Secrets.** Drafts, generated keys included, are kept in the browser's
  `localStorage` and in the downloaded files, as the chapter's security notes
  say (`030-config-gui.md:1239-1243`); the server keeps nothing.
- **Schedules, indices, duplicate ids, tick sizes.** The GUI's errors agree
  with `pm-cverifier` (table in C2).

---

## 7. Decisions

None.

---

## 8. Work packages

### WP-CGU01 — An imported file keeps every value the engine would read from it (C1)

**Tests first** (`packages/yaml-codec/test/import-coercion.test.ts`):

1. A file with `snapshot_interval_sec: "7"`, `recent_trades_maxlen: "250"`
   and `auction_indicative_interval_sec: "2"` imports as 7, 250 and 2.
   (Fails today: 0.5, 20, 1.)
2. A value that is present but not readable (`recent_trades_maxlen: "lots"`,
   `enforce_collars: "false"`) keeps the default and adds an import note
   naming the key, the value and the default. (Fails today: no note.)
3. Numbers and booleans written as such import as before, unchanged.

**Change.** As in C1, in `parse.ts`.

**Exit criteria.** Tests pass; `npm test`, `npm run typecheck` and
`npm run verify:python` green; the repro's quoted file round-trips with 0
differing values.

**Outcome (2026-12-16).** `asNumber` in `parse.ts` also reads a string
that is a number (the regular expression accepts what `float()` accepts,
without `nan`/`inf`), as `config_coerce` does; `asBool` still takes only
booleans. A value that is present but cannot be read is recorded while one
file is imported, and `draftFromMapping` turns each into an import note
naming every key that holds it (found by value in the mapping), the value,
and that the default stands in. Tests 1 and 2 failed first (0.5 instead of
7; no notes); test 3 passed before and after. Re-run of the round trip: the
32 examples and the quoted case compile identically (0 differing values in
33), and no example gains a note (s300's layout note is the existing one).
`npm run verify:python`: 4 of 4 OK.

### WP-CGU02 — Download is blocked for every file pm-config-deploy refuses for ports and credentials (C2, D1)

**Tests first** (`packages/diagnostics/test/rules.test.ts`):

1. Two enabled listeners on one port is an error. (Fails today: warning.)
2. An API credential for a participant that is not configured is an error.
   (Fails today: warning.)
3. A read-only credential (`gateway_id: null`) is not judged, unchanged.

**Change.** Both severities; D1's comment names M018.

**Exit criteria.** Tests pass; `npm test` green; the repro's two edits give
one GUI error each.

**Outcome (2026-12-16).** `port-collision` and
`api-credential-gateway-unknown` are errors, each with a comment naming its
`pm-cverifier` code (D1's comment replaced). Both new severity tests failed
first ("warning"); the read-only-key test passed before and after. No
existing test pinned the old severity; two test texts and a source comment
that called the collision a warning were reworded. Re-run of the repro: the
two edits now give one GUI error each.

### WP-CGU03 — Verify shows pm-cverifier's findings and tells warnings from errors (C3)

**Tests first** (`apps/web/test/review-verify.test.tsx`):

1. A verify answer with exit 2 and one ERROR check shows the check's code
   and message and says pm-config-deploy will refuse the file. (Fails
   today.)
2. Exit 1 with two WARNING checks shows both and says deploy will accept
   the file. (Fails today.)
3. Exit 0 says no issues, unchanged.

**Change.** As in C3, in `ReviewTab.tsx` (the report's `checks` and
`verdict`).

**Exit criteria.** Tests pass; `npm test` and `npm run typecheck` green.

**Outcome (2026-12-16).** `src/lib/verifySummary.ts` turns the server's
answer into a headline ("no issues" / "N warnings. pm-config-deploy will
accept the file." / "N errors… will refuse the file", worded from the exit
code even when the report cannot be read) and the ERROR and WARN checks,
errors first; the Review tab shows them as a list under the button. The web
app has no React testing setup, so the behaviour was put in a pure function
and tested there (`apps/web/test/verify-summary.test.ts`, four tests, which
failed first on the missing module); the tab only renders it. The chapter's
"Optional: server-side verification" says what is shown (it claimed an
inline report before).

---

## 9. Out of scope, noted

Nothing outside config-gui.
