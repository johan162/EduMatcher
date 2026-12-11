# Market Infrastructure Quiz (`miquiz`): Workplan

Companion design: [EduMatcher-MIQuiz-WebApp.md](EduMatcher-MIQuiz-WebApp.md)
(version 0.3.0-design)

Status: **Not started.** All design questions Q1–Q18 are resolved and
confirmed by the owner (design §15). Nothing blocks MQ0.

Started: 2026-12-10 (MQ0)

## Delivery rule: test first

Every WP follows TDD:

1. Write tests that state the WP's externally observable behaviour. Pure
   modules (selection, grading, eligibility, profiles) get unit tests over
   the synthetic bank (`tests/fixtures/bank/`). Routes get `TestClient`
   tests against a temporary SQLite file.
2. Run the focused tests and check that they fail because the behaviour is
   missing, not because of an import or fixture error.
3. Implement the smallest change that passes. Add the edge cases found along
   the way as new failing tests first.
4. From `miquiz/`, run `black --check`, `flake8`, `mypy`, `pyright` and the
   full test suite (`pytest -n logical`, coverage ≥ 85 %) before the WP is
   marked done. A WP that touches the question bank or quizgen also runs the
   question-bank tests. `miquiz-ci.yml` (from MQ0) runs the same gates on
   every pull request.

Work one WP at a time. After each WP, do a holistic review, then stop for
the owner to commit.

Cross-cutting rules that every WP keeps, so that no later WP has to retrofit
them:

- Every write goes through `db.transaction()` (`BEGIN IMMEDIATE`, design §3).
  Connections from `db.connect` refuse any write outside it at run time
  (`WriteOutsideTransaction`), and a static test keeps other modules from
  opening connections or issuing BEGIN/COMMIT themselves (both from MQ1).
- Every new route is either public by design (listed in one module-level
  set that a test checks) or guarded by `require_admin`/`require_student`.
- Every state-changing admin action writes one audit row.
- Every form and HTMX call carries the CSRF token; every authenticated page
  gets the security headers from MQ4.
- Times are stored as UTC, and admin input is read in the configured zone
  (design §11).

## Status

Legend: ☐ not started · ◐ in progress · ☑ done · ⚠ blocked

| # | WP | Content | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|
| 0 | MQ0 | Project scaffold and tooling, config, app factory, test harness, synthetic bank files, `miquiz-ci.yml` | — | 1 d | ◐ | |
| 1 | MQ1 | Database schema with foreign keys, transaction policy, `miquiz-admin init/backup`, restore procedure | MQ0 | 1.5 d | ☑ | 2026-12-10 |
| 2 | MQ2 | Bank schema 1.1 (conventions into questions.json, quizgen reads it), quizgen pass rounding; bank import: validation, versions, activation, CLI | MQ1 | 1.5 d | ☑ | 2026-12-10 |
| 3 | MQ3 | Pure core: profile model, selection, grading, weak areas, eligibility | MQ0 | 2 d | ☑ | 2026-12-10 |
| 4 | MQ4 | Auth: scrypt, sessions, CSRF and Origin checks, throttling, security headers, role guards, password change, `create-admin` | MQ1 | 2 d | ☑ | 2026-12-10 |
| 5 | MQ5 | UI shell and theme: base layout, dark/light tokens, text sizes XS–XXXL, components, vendored HTMX with hardened config, print.css | MQ4 | 2 d | ☑ | 2026-12-10 |
| 6 | MQ6 | Admin: dashboard skeleton, students, groups, CSV import, bulk actions incl. bulk delete, password reset, admins, audit log, GDPR delete | MQ5 | 2.5 d | ☑ | 2026-12-10 |
| 7 | MQ7 | Self-registration, claim with claim codes, privacy notice; settings page incl. time zone | MQ6 | 1.5 d | ☑ | 2026-12-10 |
| 8 | MQ8 | Admin: question bank pages; profiles editor with pool check, assignments, defaults, grants, resolution | MQ2, MQ3, MQ6 | 2.5 d | ☑ | 2026-12-10 |
| 9 | MQ9 | Exam taking: dashboard eligibility, start, paging, autosave, flags, timer, submit, sweeper, resume | MQ3, MQ8 | 2.5 d | ☑ | 2026-12-10 |
| 10 | MQ10 | Results and feedback levels, weak areas + chapter labels/links, comparison with others, *My results* | MQ9 | 1.5 d | ☑ | 2026-12-10 |
| 11 | MQ11 | Admin attempts: list, review, force submit, void, raise level; dashboard alerts | MQ10 | 1 d | ☑ | 2026-12-10 |
| 12 | MQ12 | Statistics, item analysis, SVG charts | MQ11 | 1.5 d | ☑ | 2026-12-10 |
| 13 | MQ13 | Reports: CSV exports, printable group/student reports, certificates + verify | MQ12 | 1.5 d | ☑ | 2026-12-10 |
| 14 | MQ14 | Hardening and docs: end-to-end flow, concurrency/load smoke, security and accessibility pass, README/admin guide | all | 1.5 d | ☑ | 2026-12-11 |
| 15 | MQ15 | Container: Containerfile, compose.yaml, `--init-if-missing`, ownership checks, container smoke test, docs | MQ1, MQ2, MQ4 | 1 d | ☑ | 2026-12-10 |
| 16 | MQ16 | GHCR publishing: `publish-miquiz-image.yml` (verify → amd64/arm64 build → manifest merge) on `miquiz-v*` tags, `make container-push`, release docs | MQ15 | 1 d | ◐ | |

Critical path: **MQ0 → MQ1 → MQ4 → MQ5 → MQ6 → MQ8 → MQ9 → MQ10 → MQ11 →
MQ12 → MQ13 → MQ14**. MQ2 and MQ3 can run in parallel with MQ4/MQ5, and
both must be done before MQ8. MQ7 can run any time after MQ6. MQ15 can be
done as soon as MQ1, MQ2 and MQ4 are done. Doing it early means every later
WP can be tried in the container. MQ14's docs then describe both ways to
install. MQ16 follows MQ15. The first real `miquiz-v*` tag should wait until
MQ14 is done, but the workflow can be tested earlier with a pre-release tag
such as `miquiz-v0.1.0-rc1`, which never moves `latest`.

Estimated sequential effort: about 28 days (the sum of the table),
excluding review. The review
added about 4 days over the first plan, mostly for the question-bank admin
pages (missing before), security headers and throttling, claim codes, the
time-zone setting, backup/restore and CI. The second interview added about
half a day (bulk delete, privacy notice, prerequisite practice profile,
*Submit practice and start*, known-question rule), absorbed in the
existing WP estimates.

## WP details

### MQ0: Scaffold

- `miquiz/pyproject.toml` (Poetry; `python = "^3.14"` as in the main repo):
  - deps: fastapi, uvicorn, jinja2, python-multipart, jsonschema, tzdata;
  - dev: pytest, pytest-xdist, pytest-cov, hypothesis, httpx2, black,
    flake8, mypy, pyright, build (Starlette's test client deprecates
    `httpx` in favour of `httpx2`);
  - console scripts `miquiz-srv` and `miquiz-admin`;
  - package data: `templates/`, `static/`, `schemas/`;
  - tool config for black (88, py314), mypy (strict) and pyright (strict),
    copied from the root `pyproject.toml` and trimmed to what miquiz uses;
    pytest `testpaths = ["tests"]`, `--strict-markers`, coverage of
    `src/miquiz`.
- `miquiz/poetry.toml` (in-project `.venv`), `miquiz/.flake8` (as the root
  one), `miquiz/.gitignore` (`miquiz-data/`, `answers.json`,
  `claim-codes.csv`).
- Root `pyproject.toml`: add `miquiz` to pyright's `exclude`, so the root
  virtualenv does not analyse it. Check that the root `make check` and
  test suite are unaffected.
- `config.py` resolves the data directory (`--data-dir` >
  `MIQUIZ_DATA_DIR` > `./miquiz-data`, design §12.1). It reads
  `<data-dir>/miquiz.toml` (bind, port 8700, cookie_secure,
  forwarded_allow_ips). Precedence is CLI > `MIQUIZ_*` env > TOML >
  default. The database and secret-key paths are always derived from the
  data directory.
- `app.create_app(config, clock=...)` is the factory. It provides an
  injectable clock and a `/healthz` route (no database write, no auth).
- **Synthetic bank** as committed files: `tests/fixtures/bank/questions.json`
  (schema 1.1, with a `conventions` map) and `answers.json`, about 60
  questions over 4 areas with mixed difficulty, numerical and source,
  at least one question with conventions, one with a note using
  `{statement_id}` placeholders and one with a Markdown table in its
  scenario. A `make_bank.py` next to them regenerates them deterministically.
  Its schema validity is tested in MQ2, once the schemas are in the package.
- `tests/conftest.py` provides a temporary data directory, an app with a
  frozen clock, a `client`, and the synthetic bank loaded from the files.
- Makefile targets: `test`, `lint` (black, flake8, mypy, pyright), `run`.
- **CI (design D31).** `.github/workflows/miquiz-ci.yml`: on pull requests
  to `develop`/`main` and pushes to `main`, filtered to `miquiz/**`,
  `docs-exchange-intro/knowledge-check/question-bank/**` and the workflow
  file. Python 3.14, Poetry in `miquiz/`, then the four linters, pytest with
  coverage ≥ 85 %, and the question-bank tests run with the miquiz
  virtualenv (quizgen needs only the standard library). The existing
  `ci.yml` is not changed.
- Done when `/healthz` returns 200 under test, all linters are clean, and
  the workflow passes on a pull request (`actionlint` locally first).

### MQ1: Database

- DDL from design §9, with the foreign keys and cascades, the `CHECK`
  constraints, the indexes, and the `one_open` partial unique index on
  `attempt(user_id)` (one open attempt of any kind, D28). `SCHEMA_VERSION`
  check: refuse to start on mismatch; no migrations.
- Per-request connection opened with `autocommit=True`, then
  `journal_mode=WAL`, `foreign_keys=ON` and `busy_timeout=5000`. A
  `transaction()` context manager issues `BEGIN IMMEDIATE` and commits or
  rolls back. **All** writes use it (design §3). The connection's cursors
  refuse write statements outside `transaction()` at run time, and a static
  test keeps `sqlite3.connect`, BEGIN/COMMIT and `executescript` out of
  every module but `db.py`. (Built this way instead of the planned grep:
  a grep cannot see SQL passed through variables, and repository functions
  that run inside a caller's transaction would trip it.)
- `miquiz-admin init` creates the data-directory layout (design §12.1):
  the database with mode 0600, `secret.key` (32 random bytes, 0600), a
  default `miquiz.toml`, `backups/` and `imports/` (0700). It refuses to
  overwrite an existing database and keeps an existing `secret.key` or
  `miquiz.toml`.
- `miquiz-admin backup [OUT] [--keep N]` writes
  `backups/miquiz-<UTC timestamp>/` with `miquiz.db` (online backup API,
  then `PRAGMA integrity_check`), `secret.key` and `miquiz.toml`, all
  0600.
- The startup check covers a missing or unwritable data directory (a probe
  file is written and removed; the message names the process UID), a
  missing `miquiz.db` or `secret.key`, and the schema version.
- Tests: a fresh init yields the expected tables, indexes and layout with
  the right modes; foreign keys are on (deleting a user cascades to
  sessions and attempts); a second open attempt for the same user, of
  either kind, violates `one_open`; a version mismatch refuses to start;
  init on an existing database refuses; the backup of a database with an
  open writer can be opened and contains the secret; the restore procedure
  of design §12.3 (stop, move the old files including `-wal`/`-shm`, copy,
  start) yields a working database.

### MQ2: Bank schema 1.1, quizgen and bank import

Done in this order, because the quizgen golden files must be recorded
before quizgen changes.

1. **Golden files first.** Add a test in the question-bank tests that
   renders a quiz and key from the existing quizgen test fixture with a
   fixed seed, including an implied-orders question, and compares them with
   committed golden files. Record the golden files from the current code.
2. **Bank schema 1.1** (design §4.3), test-first in the question-bank tests:
   - `questions.schema.json` gets `schema_version` `"1.1"` and a required
     top-level `conventions` map whose keys are the `conventions` enum
     values. `answers.schema.json` stays at `"1.0"`.
   - The `implied-spread` text moves from `quizgen.CONVENTIONS` into
     `questions.json`, and quizgen renders the conventions from the bank.
     The quizgen test fixture gets the map and schema `"1.1"`. The golden
     quiz and key must stay byte-identical.
   - quizgen fails with a clear message when a question names a convention
     that the map lacks.
   - `extract_from_markdown.py` writes questions schema 1.1 with the map.
   - `README.md` is updated (schema version, where the conventions live).
3. **quizgen pass rounding** (Q2, design §7): replace `PASS_FRACTION = 0.7`
   with `PASS_PERCENT = 70` and the integer ceiling
   `(PASS_PERCENT * max_points + 99) // 100`; change the "rounded down"
   sentence in the quiz and the README. Update the existing assertion in
   `test_rendered_quiz_and_key`, add a test that 90 points gives 63 and 43
   gives 31, and regenerate the golden files deliberately, reviewing the
   diff (only the key's PASS line and the scoring sentence change).
4. **miquiz bank module:**
   - Copy both schemas into the package and add a test that they are
     byte-identical to `docs-exchange-intro/knowledge-check/question-bank/`,
     skipped when that directory does not exist (D1).
   - A packaging test builds the wheel and checks that the schemas are in
     it (design §14); MQ5 extends it to templates and static files.
   - `bank.validate(questions, answers) -> list[Error]`: size and encoding
     limits, schema errors, then each cross-check in design §4.1, each with
     one failing test. A cross-check rejects a `conventions` id used by a
     question but missing from the map. Errors name the rule and the
     question id.
   - A minimal `audit.record()` writer, created here for the bank actions
     (`bank.upload`, `bank.activate`, target `bank_version:<id>`); MQ6
     builds the audit log page on it.
   - Store versions with SHA-256 de-duplication, *activate* (exactly one
     active, in one transaction), and
     `miquiz-admin import-bank Q A [--activate]`.
   - A safe Markdown subset renderer with `{statement_id}` → letter
     substitution, with XSS tests (a `<script>` and an `onerror=` attribute
     inside a statement, scenario and note render escaped) and a table test.
5. Tests: the synthetic bank files and the real `questions.json` both pass
   schema validation.

### MQ3: Pure core

- `profiles.Profile` (pydantic) holds every design §6.1 field, with the
  validation rules listed there: `per_area_counts` and `difficulty_mix`
  mutually exclusive, `per_area_counts` keys ⊆ known areas (and ⊆ `areas`
  when set), mix keys ⊆ `difficulties` with integer percents summing to
  100, non-empty `difficulties` and `sources`, `pass_percent` an integer,
  and `prerequisite_practice_profile_id` required when a practice minimum
  is set (D32; that it names a non-archived practice profile is checked
  against the database in MQ8).
  `resolve(student, groups, assignments, defaults)` returns the profile and
  where it came from (student/group/default) and reports group conflicts.
- Signatures as built: `selection.draw(bank, profile, history, rng)` (the
  kind comes from `profile.kind`), `grading.grade(items, profile,
  area_order)`, `eligibility.check(kind, now, *, account, profile, ...)`.
  `check_satisfiable` also reports unknown area ids. The editor's
  exhaustion warning (design §6.3) compares two profiles and is left for
  MQ8.
- `selection.pool()`, `selection.check_satisfiable()` (per-area and
  per-difficulty counts, for the editor) and `selection.draw()` with the
  exclusion rules: a question is *known* if it appeared in any practice
  attempt or in a real attempt stored at `full` (D33), void attempts
  included. Shortfall is handled as decided in Q4 (design §6.3): the gap is
  filled with the least-exposed known questions, inside each quota bucket,
  ordered by exposures, then last exposure, then the seed. The draw returns the reused count and a
  per-item flag. Draws are deterministic per seed and history. Seeds are 63
  bits.
- `grading.grade(items, profile)` covers both floors, the integer pass
  threshold (design §7; 70 % of 43 → 31, 70 % of 10 → 7, and a sweep over
  every percent 1–100 and total 1–1,000 against the formula), the shown
  per-question points in each floor mode, per-area percentages with the
  per-question floor, weak areas, and chapter collection in book order.
  A `display_percent(score, max)` helper rounds down to one decimal with
  integers (design §7), and every template uses it.
- `eligibility.check()` implements each row of design §6.4, with the
  counting scope per (student, profile), the practice minimum counted on
  the prerequisite practice profile (D32), and "no open attempt of any
  kind". It returns a structured reason and an `until` time, and marks the
  case "blocked only by an open practice attempt" so that MQ9 can offer
  *Submit practice and start*. A helper computes the deadline
  `min(started_at + limit, closes_at)` (D29).
- Tests: a table-driven test per rule, with hypothesis property tests that
  a draw has no duplicates, respects every filter and quota, and includes
  known questions in a real draw only when the pool without them is too
  small. In that case it uses exactly the missing number, chosen
  least-exposed first. Further tests: a question from a real attempt at
  `full` is known and one from a real attempt at `per_area` is not; a
  practice minimum is unaffected by a change of the student's practice
  assignment; `display_percent(142, 203)` is 69.9 while the attempt
  fails, and for every total 1–1,000 a failing score displays below the
  pass percent.

### MQ4: Auth and request security

- scrypt hashing with the pinned parameters of design §5.1 (n = 2^14,
  r = 8, p = 1, dklen = 64, explicit `maxmem`), parameters parsed from the
  stored hash, `hmac.compare_digest`, and a dummy-hash check for unknown
  e-mails. Opaque session tokens stored hashed, idle and absolute expiry.
- CSRF: the session token checked by a dependency on every unsafe method;
  the double-submit `pre_csrf` cookie for login (and, in MQ7, register and
  claim); the `Origin`/`Referer` host check on every unsafe request.
- Login/logout, the three-key throttle of design §5.4 with an injected
  clock, and a generic error message. Admin action and reset both clear a
  lockout (the UI comes in MQ6).
- Forced password change redirects everything except change password and
  logout. Voluntary password change (current password required) revokes
  the user's other sessions. Session refresh while an attempt is in
  progress.
- A middleware that sets the CSP (with the hash of the inline theme
  script), `X-Content-Type-Options`, `Referrer-Policy`, and
  `Cache-Control: no-store` for authenticated responses; request-body size
  limits (6 MB for the bank upload route, 64 KB elsewhere).
- The `require_admin` and `require_student` dependencies, and the
  public-route list checked by a test.
- `miquiz-admin create-admin` and `reset-password`, prompting without echo,
  with `--password-stdin` for scripts.
- Tests cover: a wrong password and an unknown e-mail give identical
  responses; the throttle matrix (the pair blocks after 10; another IP for
  the same e-mail still logs in; 50 failures from one IP across e-mails
  slow but do not block a correct login; expiry after 15 minutes); a
  missing or wrong CSRF token returns 403; a foreign `Origin` returns 403;
  a student hitting `/admin/*` gets 403; a reset revokes the user's
  sessions; the security headers on a public and an authenticated page;
  `--password-stdin` works and a password argument does not exist.

### MQ5: UI shell and theme

- MQ4 left a minimal `base.html` (wordmark, sign-out form with the CSRF
  token, *Change password* link, the inline theme script in `_theme.js`),
  unstyled `login.html` and `password.html`, and placeholder `/admin` and
  `/student` pages. Keep the theme script an include listed in
  `templating.INLINE_SCRIPTS`, so its CSP hash stays automatic. Errors
  (403/413) are still plain or JSON responses; give them pages here.
- **Text size (D35, design §13).** The *Display* menu in the header of
  every page (login included): a `<details>` with *Theme* and *Text size*
  radio groups (XS, S, M, L, XL, XXL, XXXL; factors 1, 1.15, 1.25, 1.4,
  1.55, 1.85, 2.1 — the web apps' ladder plus XXXL; default XS).
  `theme.css` maps `data-font-size` to `--font-scale`
  and sets the root font size from it; all type, spacing and widths in
  `rem`/`em`/`ch`. `_theme.js` also restores `miquiz-font-size` (only the
  seven labels) before first paint, and prefers the server-rendered
  attributes when signed in. `app.js` applies and stores a change and, when
  signed in, sends it with HTMX to `POST /preferences`, which stores
  `user.theme` and `user.font_size`. Without JavaScript the menu is a
  form with an *Apply* button. `print.css` resets the scale to 1.
  - Schema: add `font_size TEXT CHECK (font_size IN ('XS','S','M','L',
    'XL','XXL','XXXL'))` to `user` in `db.py`. miquiz has not been released, so
    this edits schema version 1 in place instead of bumping it; any local
    development database is re-created with `miquiz-admin init`.
  - Tests: every size renders with its `data-font-size` and has a rule in
    `theme.css` with the factor above; a signed-in user's stored size and
    theme are rendered onto `<html>`; `POST /preferences` stores valid
    values, rejects unknown ones (400) and needs the CSRF token; the CSP
    hash still matches the changed `_theme.js`; no `px` font sizes or
    spacing in `theme.css` (grep test, hairline borders excepted);
    `print.css` sets the scale to 1; the menu's radios have labels and a
    legend.
- `base.html` holds the header (wordmark, nav by role, *Display* menu, user
  menu with *Change password*), the flash messages and the HTMX progress
  line. `hx-headers` carries the CSRF token. A `<meta name="htmx-config">`
  sets `allowEval=false`, `allowScriptTags=false`, `selfRequestsOnly=true`,
  `historyCacheSize=0` and `includeIndicatorStyles=false` (design §5.4).
- `theme.css` holds the tokens and components from design §13: card,
  table, form, button, badge, tile grid, alert, empty state, and the HTMX
  indicator styles. The no-flash theme script goes in `<head>`, and its
  hash goes into the CSP (MQ4). `print.css` styles printed reports.
- Vendored `htmx.min.js` with its version and SHA-256 recorded in a
  `VENDORED.md`, and an optional Inter font.
- Tests: pages render in both `data-theme` values; there are no external
  URLs in templates or static files (grep test); no `style=` attributes and
  the wheel contains `templates/` and `static/` (the MQ2 packaging test);
  no inline scripts other than the theme script in templates (grep test,
  so the CSP holds); a contrast check computes the WCAG ratios of the token
  pairs in both themes and requires ≥ 4.5 for text.

As built (2026-12-10), beyond the list above:

- **Colours** are `light-dark()` tokens under `color-scheme` (no duplicated
  dark block, *System* without JavaScript). The light accent became
  `#0c7885` to reach 4.5:1. `user.theme` also allows `'system'`; NULL means
  "never chose" (design §13).
- **Display menu** for signed-out visitors exists only with JavaScript;
  signed-in users also get the *Apply* button. The account stores the pair
  of choices the user sees.
- **Navigation** is built from the real routes (`navigation.py`): a link
  appears when a GET route exists at the path in its table, so MQ6 onward
  get their menu entries by adding the page. The paths there are a contract:
  `/admin/students`, `/admin/groups`, `/admin/profiles`, `/admin/attempts`,
  `/admin/statistics`, `/admin/reports`, `/admin/bank`, `/admin/settings`,
  `/admin/admins`, `/admin/audit`, and `/student/results`.
- **Error pages** for every error, including those from middleware and a
  500 page; FastAPI's 422 became a 400 page (design §5.4).
- `/static` is a mount with `no-cache` and an ETag; `favicon.svg` stops the
  browser asking for `/favicon.ico`.
- The page header is not sticky (design §13).
- The class lists in templates are checked: every class a template or the
  component sheet uses has a rule in `theme.css`. The sheet is
  `tests/fixtures/ui/components.html`; open it in a browser to review both
  themes and all sizes.
- JavaScript is tested in node against a small fake DOM
  (`tests/js/`, run by `tests/test_ui_scripts.py`, skipped without node).
  Browser behaviour was verified separately in headless Chrome through the
  DevTools protocol: sign in, change size and theme, htmx saves it, the
  server restores it after the browser storage is cleared, menus, and no
  console or CSP errors. That check is not in the suite (it needs Chrome).
- The container smoke test now also checks that the page shell, the static
  files and the HTML error page are served from the image.
- **Not done here, by design:** flash messages. The template shows a
  `messages` list as alerts, but nothing fills it yet; MQ6 (the first
  action followed by a redirect) adds the mechanism. Inter is not shipped.

### MQ6: Admin people

- The admin **dashboard skeleton**: the counts of design §10.1 and an
  alerts area that later WPs add to (pending approvals in MQ7, profile and
  bank alerts in MQ8, attempt alerts in MQ11). Time-zone-not-confirmed
  alert once MQ7 adds the setting.
- The student list with filter, sort and paging, row selection, and the
  bulk actions available at this stage: add/remove group, approve, disable,
  reset passwords with a CSV of temporary passwords.
- Add student and CSV import with a preview (new/existing/invalid with the
  reasons of design §5.2, delimiter detection, BOM, `;`-separated groups,
  new groups listed and created on confirm, 1 MB / 5,000-row limit), then
  confirm.
- Groups CRUD including delete (design §5.5) and registration codes. The
  student detail page (without the attempts section, which comes in MQ11),
  with *Clear login lockout*. Disable revokes sessions.
- Delete student (GDPR, design §9): cascade, explicit assignment cleanup,
  `login_failure` cleanup and audit scrubbing, in one transaction.
- **Bulk delete** (D34, design §6.2) of a selection and of all students in
  a group, reusing the single delete in one transaction, with the
  type-the-count confirmation; admins are never included.
- Admins list, add, reset and disable, with protection for self and the
  last admin. An audit log writer for every action, and the audit log page.
- Tests: CSV edge cases (missing header, duplicate e-mail inside the file,
  invalid e-mail, existing user, existing admin e-mail, unknown group,
  formula-like names stored verbatim and rendered escaped); the delete
  cascade, including that no audit row still contains the e-mail or name;
  group delete removes assignments and memberships only; bulk delete of a
  group removes its students but keeps the group and skips an admin who is
  a member; a wrong confirmation count deletes nothing; last-admin
  protection; one audit row per action (and one per deleted student plus
  one for a bulk delete).

As built (2026-12-10), beyond the list above:
- **Layers.** Domain modules with their own tests, then thin routes:
  `csvio`, `groups`, `students`, `admins`, `audit` (write, read, scrub),
  `dashboard`, `claims`, `flash`, `oneshot`, `timefmt`, `paging`. The
  routes are `routes/admin_students.py`, `admin_groups.py`,
  `admin_admins.py` (admins and the audit log) and the dashboard in
  `routes/home.py`. The page contract is in design §10.5.
- **Schema.** `AUTOINCREMENT` on `user`, `grp` and `attempt` ids, so an id
  in an audit row can never point at a later person. Audit rows hold ids
  only; scrub on delete uses an indexed search (30,000 rows, 3,000 people:
  about 0.8 s).
- **Settings added** (read by MQ6, edited on the MQ7 page): `time_zone`
  (`UTC`), `default_group_id`, `require_claim_code`, `csv_delimiter`.
- **Flash messages** exist now (signed cookie), as promised in MQ5.
- **Downloads** of claim codes and temporary passwords are one-time `POST`s.
- **Two-phase bulk reset**, so slow hashing never holds the write lock; a
  test proves a second connection can write while each hash runs.
- **Added beyond the list:** single *Approve* on a pending student's page,
  *select all N matching* across pages, a header "select all" box
  (`app.js`, with JavaScript), and an `Admins` page rule that nobody sees
  buttons that would be refused.
- **Deferred, by design:** dashboard alerts for profile and bank problems
  (MQ8), reused known questions, group conflicts and long-open untimed
  attempts (MQ11); the attempts section of the student page (MQ11); the
  time-zone *setting page* (MQ7; until then it is `UTC` and the dashboard
  says so, linking to `/admin/settings` once that page exists).
- **Checked in headless Chrome** (not in the suite): sign in, bulk select
  and approve, add student, real file upload, preview, confirm, one-time
  download, every new page loads without console or CSP errors, and no page
  scrolls sideways at 320 px and size XXXL (tables scroll inside their own
  box). The container smoke test passes with the new templates.
- Existing tests that assumed an empty admin menu (MQ5) now expect the five
  pages that exist, and use `/admin/profiles` and `/admin/attempts` as the
  pages that "do not exist yet".
### MQ7: Registration and claim

- The */register* page and the claim flow (design §5.2), with the three
  switches, the default group, and the double-submit CSRF of MQ4. The
  pending-approval page and the approval queue on the dashboard; reject
  deletes the account.
- **Claim codes** (D30): generated at add and import while *Require claim
  code* is on, stored hashed, `claim-codes.csv` offered once after import,
  regenerate on the student page; a wrong code gives the generic response
  and counts as a failed login for throttling.
- *Admin → Settings* page for design §11 (registration part and general),
  including the **time zone** (validated against `zoneinfo`), shown next
  to every date/time input from here on, with a dashboard alert until it
  has been saved once.
- **Privacy notice** (D34, design §5.2): the setting, its display on the
  register and claim forms, the public */privacy* page (added to the
  public-route list) and the footer link, rendered with the safe Markdown
  subset.
- Tests: the matrix of {registration on/off} × {code on/off, valid/invalid}
  × {allow-list empty/match/miss} × {approval on/off}; a claim bypasses the
  allow-list and approval; a claim with a missing or wrong claim code fails
  with the generic response; re-registering an existing e-mail does not
  overwrite the password and gives the generic response; an admin-entered
  local time is stored as the right UTC instant on both sides of a
  daylight-saving change; the privacy notice appears on both forms and on
  */privacy* when set, nothing appears when it is empty, and a `<script>`
  in it renders escaped.

As built (2026-12-10), beyond the list above:

- **Layers.** `registration.py` (allow-list, register, claim; pure of HTTP),
  `settings.save/put` (one `settings.update` audit row naming the changed
  keys, never the values), `routes/register.py` (`/register`, `/claim`,
  `/privacy`) and `routes/admin_settings.py`. The pre-session token and
  "sign in and redirect" are shared with the login (`render_pre_session`,
  `signed_in_redirect`).
- **Claim needs no registration code.** Design §5.2 mentioned one; the claim
  code (D30) is the per-student proof, so the claim form asks only for it
  while *Require claim code* is on. A student imported before that switch was
  turned on has no code and needs *New claim code* from the admin.
- **Form mistakes are specific, refusals are generic.** A missing name, a
  weak or mistyped password, or registration being switched off is said
  plainly; a wrong code, a domain off the allow-list or an existing e-mail
  all get one message. The password is checked before anything else, so a
  typo in a claim costs no throttle strike. Claims share the login throttle
  and are `async` like the login.
- **Reject** deletes pending accounts through the GDPR delete with audit
  action `user.reject`; it is on the dashboard queue, the student page and
  the bulk actions. A pending account can no longer be *disabled* (disable
  then enable made it active without approval; review finding).
- **Saving settings confirms the time zone**: every key is written on save,
  so the dashboard alert goes away even when UTC was right. The time zone
  field offers every tzdata zone as suggestions.
- **Footer privacy link** is cached on the app (one read per process) and
  cleared when the settings page saves.
- `timefmt.parse_local_datetime` / `local_input_value` read and fill
  `datetime-local` fields in the school zone (DST tests both ways); MQ8's
  exam windows use them.
- **Review of MQ0–MQ6 + MQ15 (same day):** the Poetry lock still pointed at
  a private package mirror (CI and the image build could not install); the
  lock was regenerated against PyPI with unchanged versions. Login could not
  find an e-mail with non-ASCII capitals (`NOCASE` folds ASCII only;
  `get_by_email` now lower-cases). UI refresh of `theme.css` (glows, dot grid,
  elevation, gradient brand mark, pill navigation, status chips) and a
  branded sign-in page; numeric table heads no longer render in monospace.

### MQ8: Question bank pages, profiles and assignments

- **Question bank admin pages** (design §10.1): the version list, the
  upload form with per-rule validation errors, *Activate* (with the check
  below), and the read-only bank browser with filters, showing the key to
  admins. These use the MQ2 bank module.
- The profile editor with an HTMX live pool check from
  `selection.check_satisfiable`. Unsatisfiable profiles cannot be saved.
  Archive instead of delete, refused while the profile is assigned, a
  default, or the prerequisite of a non-archived real profile.
- The real-profile editor's **prerequisite practice profile** picker
  (D32), required when a practice minimum is set, with the warning for
  assigned students who do not resolve to that practice profile. The
  exhaustion warning (design §6.3) uses the prerequisite profile, or the
  default practice profile when none is named, and counts real retries as
  known when real attempts can get `full` feedback.
- Activating a bank version that would make an assigned or default profile
  unsatisfiable lists those profiles and needs a second confirmation; the
  dashboard then shows them. The dashboard also alerts when no bank is
  active.
- Assignments for a group or a student (single or bulk), with an optional
  window entered in the configured time zone. Default profiles in settings.
  Grants of extra attempts (single or bulk), tied to a profile.
- The student detail page shows the resolved profiles and where each came
  from, and flags group conflicts (Q3), and the practice-minimum progress
  on the prerequisite profile.
- Tests: resolution precedence, conflict detection, archived profiles
  cannot be assigned, an assigned profile or a prerequisite cannot be
  archived, a practice minimum without a prerequisite (or with a real or
  archived one) cannot be saved, grants are
  counted by eligibility on their profile only, activation warns about the
  profiles it breaks, and a student cannot reach the bank pages.

As built (2026-12-10), beyond the list above:

- **Layers.** `profile_store.py` (profiles in the database: names, the
  prerequisite rule, the bank check, archive and its uses, `broken_by` and
  `unsatisfiable_in_use`), `assignments.py` (assign/unassign with upsert on
  `(scope, target, kind)`, `resolve`, `resolve_all`, `prerequisite_gaps`,
  `practice_progress`, grants), `profile_form.py` (form ⇄ `Profile`, pydantic
  errors as sentences), `selection.exhaustion_warning` (pure), and the routes
  `admin_bank.py`, `admin_profiles.py`, `admin_assign.py` with the shared
  `routes/assign_panel.py`.
- **Re-assigning counts as newest**: an upsert refreshes `created_at`, so the
  admin's latest choice wins a group conflict (Q3).
- **Bank upload**: an "activate" box on the form; if activation would break
  profiles in use, the version is stored and the confirmation page lists
  them. The browser is per version (`/admin/bank/{id}`), 25 per page, with
  area/difficulty/source filters; statements are marked by badge text and
  border, not colour alone.
- **Pool check** is an htmx `POST /admin/profiles/check` from a `<div>` inside
  the form (`hx-trigger="change from:closest form, keyup … from:closest
  form"`), so the form itself still submits normally without JavaScript. An
  empty name is not reported there (found in the browser check). Without an
  active bank a profile can still be saved; the check says why it cannot
  count the pool.
- **Bulk**: *Assign a practice/real profile…* and *Grant extra attempts…* are
  a second step after the bulk menu (like delete), posting to
  `/admin/students/bulk/assign|grant` (bulk body and field limits).
- **Dashboard**: an alert for profiles in use the active bank cannot satisfy.
  The group-conflict alert stays with MQ11; the student page flags conflicts
  now.
- **Checked in headless Chrome** against `miquiz-srv`: sign in, the editor's
  live pool check (area tick, impossible count), create a practice and a real
  profile with a prerequisite, group assignment with a window, the bank
  browser; no console or CSP errors.
- **Not done here:** the group-delete page does not yet say how many students
  change resolved profile (design §5.5); a natural fit for MQ11's conflict
  work.

### MQ9: Exam taking

- The student dashboard shows practice and real cards with their
  eligibility, reasons and *Start/Resume*. An open attempt of either kind
  blocks starting the other (D28), and the card links to it. A confirmation
  step comes before a real exam, stating the effective time when the window
  shortens it (D29).
- **Submit practice and start** (Q11, design §6.6): when only an open
  practice attempt blocks the real exam, the confirmation page offers it.
  One `BEGIN IMMEDIATE` transaction grades the practice attempt
  (`submit_reason = student`), re-checks eligibility and starts the real
  attempt, then goes straight to the first real question.
- Start runs in a `BEGIN IMMEDIATE` transaction: eligibility is checked
  again, the draw is made, and the snapshots, seed and deadline are stored.
- The question page with the tile grid, autosave (idempotent `POST` of the
  whole selection, returning the save state and remaining time), flags,
  keyboard shortcuts scoped to the question area with an off switch, and
  the submit review page.
- The server-side deadline with the 5 s write grace (design §6.5): later
  writes are rejected and lazy grading happens on access. The sweeper task
  runs every 30 s in a worker thread, grades expired attempts (including
  untimed ones whose window closed), and prunes expired sessions and old
  login failures.
- After submit, the student lands on a **minimal result page** (score and
  pass/fail at the stored level only); MQ10 replaces it with the full one.
- Tests: the full happy path; two concurrent starts (same kind, and
  practice plus real) create one attempt; a write within the grace is
  saved and one after it is rejected, and the attempt is graded with
  `reason=timeout`; the sweeper and a request racing on an expired attempt
  grade it once; a deadline capped by `closes_at`; resume restores the
  marks; the exam HTML never contains correct flags, explanations or
  question ids (assert on rendered HTML); a student cannot touch another
  student's attempt; exam pages carry `Cache-Control: no-store`. *Submit
  practice and start* submits the practice attempt and starts the real
  one; if the real exam turns out not eligible inside the transaction
  (for example the window just closed), nothing changes and the practice
  attempt stays open; it is never offered for an open real attempt.

### MQ10: Results and feedback

- The result page at each of the four levels; the first-*N* full-detail
  rule (void attempts excluded); the stored level stays fixed. Points per
  question follow the floor mode (design §7: `raw_q` in `exam` mode).
  Every percentage goes through `display_percent` (rounded down).
- Weak areas with chapter labels derived from `book_refs`, linked through
  the *Book link template* setting when it is set (design §8, Q5). The
  setting and its validation are added to *Admin → Settings*.
- Comparison with others (design §8.1, Q7): the setting `none` /
  `group_average` / `percentile`; the cohort is the latest non-void attempt
  per other student on the same profile and kind; hidden below 5 other
  students and on `pass_fail` attempts.
- *My results* history with practice and real attempts and void marking.
- Tests: what is and is not visible at each level (for example,
  `pass_fail` HTML contains no score and `per_question` contains no
  correct flags); attempt N+1 drops to the profile level; shown points in
  `exam` mode add up to the pre-floor total; placeholder letters in notes
  match the displayed order; label derivation from paths; a link template
  with each placeholder, and an unknown placeholder or non-http URL
  rejected; comparison values on a hand-built cohort; the comparison hidden
  with 4 others and shown with 5; void and older attempts excluded.

### MQ11: Admin attempts

- The attempt list with filters, the full review regardless of level,
  *Force submit*, *Void* (reason required), *Raise feedback level*, all
  audited.
- The reused-known-question count in the attempt list and on the student
  page; reused items marked in the review (design §6.3). The *Raise
  feedback level* dialog warns that raising a real attempt to `full` makes
  its questions known for later real draws (D33).
- Dashboard alerts (recent real attempts with reused known questions,
  group assignment conflicts, untimed attempts open for more than 24 h).
- Tests: voiding removes the attempt from limits and pass status; voiding a
  passed real attempt re-opens eligibility (subject to the other rules);
  force submit grades the attempt; a voided practice attempt still counts
  as seen in the next real draw; raising a real attempt to `full` makes
  its questions known in the next real draw.

### MQ12: Statistics

- `stats.py` covers the summary, the histogram, per-area figures, item
  analysis (facility, discrimination with the item excluded, per-statement
  marking rate) and the group progress matrix. All of it uses SQL with
  aggregation in Python, and void attempts are excluded. Date filters are
  read in the configured time zone.
- The `charts.py` SVG helpers (histogram, horizontal bars) use the theme
  variables through CSS classes, not `style=` attributes (CSP, design §5.4).
- Tests: hand-computed statistics on a small fixed set of attempts;
  discrimination for a constructed perfect and inverse item; filters by
  group, date and kind.

### MQ13: Reports

- CSV exports `attempts.csv`, `students.csv` and `items.csv` (BOM,
  configurable delimiter).
- Printable group/profile and student reports using `print.css`.
- Certificates with HMAC ids (design §10.4), the admin *Verify certificate*
  page, and printing from *My results*.
- Tests: CSV headers and row counts; formula-injection guard (cells that
  start with `= + - @`, tab or carriage return are prefixed with `'`); a
  tampered certificate id fails verification; no certificate for failed or
  void attempts; a certificate issued before a backup verifies after the
  restore of MQ1's procedure.

As built (2026-12-10), MQ9–MQ13 together:

- **Layers.** `attempts.py` (start with the draw and snapshots, autosave,
  grading, `expire_if_due`, `sweep`, *Submit practice and start*, force
  submit, void, raise level, the admin search), `results.py` (chapter labels
  and links, link-template check, comparison), `stats.py` (pure figures over
  loaded records), `charts.py` (SVG), `certificates.py`; routes `exam.py`
  (student side), `admin_attempts.py`, `admin_stats.py` (statistics,
  reports, CSV, printable reports, certificate). `exam.js` runs the timer,
  the save state with retry, tile updates and the scoped shortcuts.
- **Sweeper**: `create_app(..., sweep_every=30.0)` starts it in the
  lifespan; tests pass `sweep_every=None` and call `attempts.sweep()`. One
  test runs the real task with a short interval.
- **No-JS exam**: every question-page button (previous, next, tiles,
  review) submits the one form, so moving always saves; htmx adds the save
  on each change (`hx-trigger="change"`). At 0 the timer reloads after the
  grace, so the server grades (`timeout`, recorded at the deadline).
- **Snapshot** holds the statements in displayed order with their key and
  explanations; grading, results, statistics and the admin review read only
  snapshots (D19; tested against a later bank upload).
- **Feedback level** is fixed at grading: attempt number (non-void, same
  profile and kind, by id) ≤ `full_detail_attempts` → `full`.
- **Leak test** strips the rendered texts a student reads and then finds no
  question id, statement id, explanation or note in any exam page (the
  synthetic texts name their own question).
- **Statistics**: item score = `max(0, raw)/max`; discrimination is Pearson
  against the rest-of-attempt percent, from 5 attempts; flags: facility <
  0.3 or negative discrimination. Small numbers are assumed (< 600
  students), so everything is computed in Python.
- **Certificates**: `<attempt id>-<10 base32 of HMAC>`; verify forgives case
  and spaces; a void or failed attempt has none (404) and does not verify;
  a backup restored with its `secret.key` still verifies (tested).
- **Header** now puts the navigation on its own row (eleven admin pages).
- **Checked in headless Chrome** against `miquiz-srv`: student sign-in,
  dashboard, start, ticking timer, keys 1/3 and → with focus in the
  question, the shortcut switch, htmx save state, review, submit, the full
  result with chapter links and percentile, statistics, admin review; no
  console or CSP errors.

### MQ14: Hardening and docs

- An end-to-end test: the admin imports the bank, creates a group with a
  code, profiles and assignments; a student registers, does practice,
  fails the real exam, waits out the cooldown, passes and prints a
  certificate; the admin exports reports.
- A load smoke test: 100 threaded simulated students autosave on one
  database, with no lock errors and p95 under 100 ms on the developer
  machine.
- A security pass: walk every route against the public-route list; check
  headers, `no-store` and CSRF on each; try XSS payloads through every
  admin-entered text field (names, group names, descriptions, profile
  names, institution name, void reasons).
- An accessibility pass covering keyboard-only exam completion, focus
  order, labels, the shortcut scope and off switch, timer announcements and
  reduced motion.
- `miquiz/README.md` covers install, the first-run commands, the LAN/HTTP
  note with a Caddy example, the time-zone setting, backup and restore,
  backup retention and GDPR (bulk delete at the end of a course), a
  privacy-notice template, claim codes, and handling of the decrypted
  `answers.json`. A short admin guide and a student guide (one page each)
  have screenshots in both themes.

As built (2026-12-11):

- **Docs live in `miquiz/docs/`** (owner's decision): `install.md`,
  `operations.md`, `admin-guide.md`, `student-guide.md`, `development.md`
  and `images/` (32 WebP screenshots, every guide screen in light and
  dark). `README.md` is a short entry page with links. `test_docs.py`
  checks every relative link, anchor and image, and that the guides show
  both themes. The startup error messages now point at
  `docs/install.md` and `docs/operations.md` instead of README sections.
- **End to end:** `test_end_to_end.py`, all over HTTP. The admin sends the
  settings form; the student registers with the group code and is shown in
  the group. Only the answer key is read from the database, to play the
  student.
- **Load smoke:** `test_load_smoke.py` starts a real `miquiz-srv`
  subprocess and drives it with 100 `httpx2` threads. First a burst (all
  100 save at once; every save must succeed), then a paced class (4 saves
  each, 1–3 s apart, about 50 saves/s): p95 about 24 ms on the developer
  machine, hard limit 300 ms for CI. A TestClient version in one process
  measured the test's own GIL contention (p95 1.6 s in the burst), not the
  server, so it was replaced.
- **Bug found by the load test: SQLite lock starvation.** With about 100
  concurrent writers in one process, `BEGIN IMMEDIATE` waiters poll with
  growing sleeps and could lose every retry for the whole 5 s busy timeout
  (500s at sign-in). `db.transaction()` now queues on an in-process write
  gate (one `threading.Lock` per database file, taken before `BEGIN
  IMMEDIATE`, released after COMMIT/ROLLBACK, same timeout). SQLite's busy
  timeout still covers other processes. `test_db` reproduces it: 100
  threads × 10 transactions fail 3 of 3 runs without the gate and pass with
  it. uvicorn's 40-thread pool did not hit it in 5 s, so the gate is a
  margin, not a fix for a seen production failure.
- **Security pass:** `test_security_pass.py` walks the app's own route
  table (with `tests/route_world.py`, which fills path parameters from a
  populated world). It checks every GET page's CSP, `nosniff`,
  `Referrer-Policy` and `no-store`. It checks that every unsafe route
  refuses a missing CSRF token and a foreign `Origin` with nothing changed
  in any table. And it puts an XSS payload in student, group and admin
  names, group and profile descriptions, the profile name, the institution
  name, the privacy notice and a void reason, and checks that no page
  (admin, student, anonymous) has it unescaped. CSV is plain text by design
  and guarded by `csvio`. No finding.
- **Accessibility pass:** `test_accessibility.py` checks that every page
  has `lang`, one `main`, one `h1`, unique ids, a name on every control,
  button, image and chart, plus the exam page's live regions, and the
  reduced-motion rule. One finding: the timer was a `span` with
  `aria-label` and no role; it is now `role="timer"` (named, implicit
  `aria-live=off`). A **keyboard-only run** in headless Chrome over CDP
  (real key events only) passed every step with no console or CSP errors:
  - sign in;
  - start a practice exam, with focus starting in the question;
  - key 1 with focus in the header changes nothing;
  - keys 1/3 mark and autosave on all 6 questions; → and ← move;
  - Space on the switch turns the shortcuts off (key 2 then does nothing,
    and the choice is remembered);
  - Tab, then Enter on *Review* and on *Submit*;
  - the 1-minute real exam announces "1 minute left" once and turns red;
  - with reduced motion emulated, transitions are 0s.
- **UI fixes found while taking screenshots:**
  - Date and time cells were right-aligned under left-aligned headers. A
    new `when` class (monospace, tabular, left-aligned) is used in 8
    tables.
  - On the group page, the registration-code input pushed its button onto
    a second line; inline-form fields now share the line.
  - Jinja's `capitalize` lowercased group and student names in the origin
    badge ("Group class 3a") and in the profile's "used by" list. Both now
    keep the names as written, with tests.
- **Healthcheck:** an IPv6 bind address gets brackets in the URL.

### MQ15: Container

- `miquiz/Containerfile`: two stages on `python:3.14-slim` (build the
  wheel, then `pip install --compile` only the wheel), user `miquiz` with
  UID/GID 10001, `/data` owned by 10001,
  `ENV MIQUIZ_DATA_DIR=/data MIQUIZ_BIND=0.0.0.0 PYTHONDONTWRITEBYTECODE=1
  PYTHONUNBUFFERED=1`, `EXPOSE 8700`, `VOLUME /data`,
  `CMD ["miquiz-srv", "--init-if-missing"]`, and OCI labels with the
  version from `pyproject.toml`.
- `.containerignore` excludes tests, `.venv`, `*.db`, `miquiz-data/`,
  `answers.json` and `claim-codes.csv`.
- `compose.yaml` as in design §12.3: `image:
  ghcr.io/johan162/miquiz:${MIQUIZ_TAG:-latest}` (no `build:`), the
  `${MIQUIZ_DATA:-./miquiz-data}:/data:Z` mount, read-only root filesystem
  with a `/tmp` tmpfs, `cap_drop: ALL`, `no-new-privileges`, a health check
  via `python -c`, `restart: unless-stopped` and a 15 s stop grace period.
  `compose.build.yaml` is a developer override that adds `build: .`.
- `miquiz-srv --init-if-missing` initialises when `miquiz.db` is missing
  (design §12.1). The WAL is checkpointed on SIGTERM.
- Makefile targets `container-build` and `container-test` (the smoke
  script `scripts/container-smoke.sh` from design §14; the runtime is
  chosen with `ENGINE=podman|docker`, default podman).
- The README gets a container section: the ownership table for Docker,
  Podman rootless (`podman unshare chown` and `--userns=keep-id`) and named
  volumes; first run; bank upload versus `imports/`; backup and restore;
  upgrade; the single-instance rule; client addresses under rootless
  Podman.
- Tests (pytest): `--init-if-missing` on an empty directory and on one
  holding only `.DS_Store` initialises it, and on an initialised one
  leaves it untouched; a read-only data directory gives the startup
  refusal message.
- Smoke test (`make container-test`, Podman on the developer machine,
  Docker if present): build; run with an empty bind mount; wait for the
  health check; `exec create-admin --password-stdin`; log in over HTTP;
  copy `tests/fixtures/bank/*.json` into the mount's `imports/` and run
  `exec import-bank … --activate`; restart; check the data persisted; run
  backup; check the host-side file ownership and that the backup holds
  `secret.key`; confirm that no `answers.json` is in the image (`find /`);
  confirm the container writes nothing outside `/data` and `/tmp` (the
  read-only root makes such a write fail, and the log is checked for it).

As built (2026-12-10), beyond the list above:

- The health check is `python -m miquiz.healthcheck` (a new module) in
  the image, `compose.yaml` and the smoke test. Podman passes the host's
  proxy into the container, which broke a plain `urlopen` of 127.0.0.1.
  And a compose provider split the planned `python -c` one-liner at its
  spaces.
- Dependencies in the image are pinned by hash from `poetry.lock`
  (`poetry export` in the build stage, `pip --require-hashes` at run
  time). An optional `build_ca` build secret serves TLS-intercepting
  proxies.
- The build context is a whitelist, with an identical `.dockerignore`.
- `--init-if-missing` refuses a `secret.key` without a `miquiz.db`.
- The smoke test was run with Podman 6.2 on macOS (applehv machine). The
  Docker daemon was not running on the developer machine, so the first
  Docker run of the smoke test will be MQ16's `verify` job. Rootless
  Podman on Linux is also untested so far.

Review (2026-12-11):

- **Smoke test broken on Linux, fixed.** It used a fresh host directory as
  the bind mount without the ownership step of the README table. That
  works on macOS (the VM maps owners) but stops on Linux at the startup
  check ("not writable by UID 10001"). It would have failed MQ16's Docker
  `verify` job too. The script now chowns the mount to 10001 from inside a
  throwaway root container, which works for rootful Docker, rootless
  Podman and macOS alike. `wait_healthy` also fails at once when the
  container stops, instead of waiting 60 s.
- **Rootless Podman 5.8 on Linux (Fedora, SELinux): the smoke test
  passes.** The host shows the files owned by a subordinate UID (534288),
  as the ownership table says.
- `healthcheck.url` gave `http://::1:8700` for an IPv6 bind address; it now
  brackets IPv6 literals.
- Checked and fine: the Containerfile (hash-pinned install, `--compile`,
  user 10001, labels), the whitelist build context, the compose hardening,
  `--init-if-missing` and its refusals, the WAL checkpoint at shutdown, and
  the static tests.

### MQ16: GHCR publishing

- `.github/workflows/publish-miquiz-image.yml` as in design §12.4:
  - Triggers: tag push `miquiz-v*` and `workflow_dispatch` with a `tag`
    input. It never runs on GitHub releases, so the EduMatcher PyPI and
    image workflows are unaffected, and the reverse holds too.
  - `verify`: the tag version must equal `miquiz/pyproject.toml`; then the
    miquiz lint, type and test gates; then
    `make container-test ENGINE=docker BUILD_CA=` (the first Docker run of
    the smoke test, see MQ15).
  - `build`: a native amd64/arm64 matrix that pushes by digest, with OCI
    labels and the GitHub Actions cache.
  - `merge`: a manifest list with exactly two digests checked. Tags are
    `X.Y.Z` always, and `X.Y` plus `latest` only for final versions
    (`^miquiz-v[0-9]+\.[0-9]+\.[0-9]+$`).
- `make container-push` in `miquiz/`: a local, single-architecture push of
  `ghcr.io/johan162/miquiz:<version>`. It refuses `latest` and tells the
  user to run `podman login ghcr.io` first if not logged in.
- README:
  - A *Deploy from GHCR* section: download `compose.yaml`, pin
    `MIQUIZ_TAG` in `.env`, prepare the ownership, `compose up -d`,
    `create-admin`. The one-line `podman run` alternative goes there too.
  - An upgrade procedure: backup, new tag, `pull`, `up -d`.
  - The release procedure: bump the version, tag `miquiz-v…`, push.
  - The one-time *make package public* step.
- Checks:
  - `actionlint` on the workflow, locally.
  - A pre-release tag (`miquiz-v0.1.0-rc1`) produces a two-architecture
    manifest (`imagetools inspect` in the job log) and does not move
    `latest`.
  - `podman pull ghcr.io/johan162/miquiz:0.1.0-rc1` works without a login
    once the package is public.
  - The design §12.3 first-run commands, run verbatim on a clean machine (or
    container host) with no checkout, end in a working login page.

As built (2026-12-11), with checks still open:

- `.github/workflows/publish-miquiz-image.yml` as above. **verify** resolves
  the tag (refusing anything that is not `miquiz-vX.Y.Z…`). It compares the
  tag with `pyproject.toml` (an exact string: a pre-release needs
  `version = "1.1.0-rc1"`), runs the four linters and pytest, then
  `make container-test ENGINE=docker BUILD_CA=`. **build** checks out the
  tag and uses `file: miquiz/Containerfile` (build-push-action looks for a
  `Dockerfile` by default), with the VERSION/REVISION build args and the
  OCI labels. **merge** tags `X.Y.Z`, plus `X.Y` and `latest` when final,
  and refuses anything but exactly two digests. Static tests in
  `test_container_files.py` pin the trigger (no `release:`), verify before
  push, and the `latest` rule.
- `make container-push`: refuses `latest` or an empty version, checks the
  login first (`podman login --get-login`; for Docker,
  `docker login ghcr.io </dev/null`), builds, tags and pushes
  `ghcr.io/johan162/miquiz:<version>` for one architecture.
- Docs: *Deploy from GHCR*, the one-line `podman run`, upgrade and the
  ownership table in `docs/install.md` and `docs/operations.md`. The
  release procedure, pre-releases, the one-time *make package public* step
  and the local push are in `docs/development.md`.
- **Open checks (need the owner):** `actionlint` (running it from its
  container image was not allowed in the session); a pre-release tag
  `miquiz-v0.1.0-rc1` with `version = "0.1.0-rc1"` (two-arch manifest in
  the log, `latest` not moved; the first Docker run of the smoke test); the
  package made public and an anonymous `podman pull`; the §12.3 first-run
  commands verbatim on a clean host.

One-command install (2026-12-11, owner's request, after MQ16):

- `curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh | bash`.
  It works like EduMatcher's curl installer, but there is no compose and no
  version in any URL. The installer, served from `HEAD` (the default branch,
  `develop`; `main` is EduMatcher's release branch), picks the newest
  final `miquiz-vX.Y.Z` tag through the GitHub API (miquiz has no GitHub
  releases), pins it in `~/.miquiz/miquiz.env`, and fetches `miquiz.sh`
  from that tag. It chowns the data directory from a throwaway root
  container, starts the hardened container, waits for health, and asks for
  the first admin on `/dev/tty`.
- `miquiz.sh`: status/start/stop/restart/logs/url, admin, reset-password,
  import-bank, backup (copied out, owned by the user), restore, upgrade
  (backup first, rollback when the new version does not start), autostart,
  uninstall.
- Tests: `tests/test_deploy_scripts.py` (shellcheck on every script through
  the `shellcheck-py` dev dependency, the tag picker, usage errors, and no
  version in published install lines). `make installer-test`
  (`scripts/installer-smoke.sh`) passed with rootless Podman, including the
  rollback, and runs with Docker in the publish workflow. The interactive
  admin prompt through a pipe was checked in a pseudo-terminal.
- Docs: `docs/install.md` leads with the one-liner; compose and plain `run`
  are an advanced section. `docs/operations.md` uses `miquiz.sh`.

