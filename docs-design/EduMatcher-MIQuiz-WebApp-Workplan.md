# Market Infrastructure Quiz (`miquiz`): Workplan

Companion design: [EduMatcher-MIQuiz-WebApp.md](EduMatcher-MIQuiz-WebApp.md)

Status: **Not started.** All design questions Q1–Q7 were resolved on
2026-12-09 (design §15); nothing blocks MQ0.

Started: —

## Delivery rule: test first

Every WP follows TDD:

1. Write tests that state the WP's externally observable behaviour. Pure
   modules (selection, grading, eligibility, profiles) get unit tests over
   the synthetic bank fixture. Routes get `TestClient` tests against a
   temporary SQLite file.
2. Run the focused tests and check that they fail because the behaviour is
   missing, not because of an import or fixture error.
3. Implement the smallest change that passes. Add the edge cases found along
   the way as new failing tests first.
4. Run `black --check`, `flake8`, `mypy`, `pyright` and the full `miquiz`
   test suite (`pytest -n logical`, coverage ≥ 85 %) before the WP is marked
   done.

Work one WP at a time. After each WP, do a holistic review, then stop for
the owner to commit.

## Status

Legend: ☐ not started · ◐ in progress · ☑ done · ⚠ blocked

| # | WP | Content | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|
| 0 | MQ0 | Project scaffold, config, app factory, test harness, synthetic bank fixture | — | 0.5 d | ☐ | |
| 1 | MQ1 | Database schema, connection policy, `miquiz-admin init/backup` | MQ0 | 1 d | ☐ | |
| 2 | MQ2 | Bank schema 1.1 (conventions into questions.json, quizgen reads it); bank import: validation, versions, activation, CLI | MQ1 | 1.5 d | ☐ | |
| 3 | MQ3 | Pure core: profile model, selection, grading, weak areas, eligibility | MQ0 | 2 d | ☐ | |
| 4 | MQ4 | Auth: scrypt, sessions, CSRF, throttling, role guards, forced password change, `create-admin` | MQ1 | 1.5 d | ☐ | |
| 5 | MQ5 | UI shell and theme: base layout, dark/light tokens, components, vendored HTMX, print.css | MQ4 | 1.5 d | ☐ | |
| 6 | MQ6 | Admin: students, groups, CSV import, bulk actions, password reset, admins, audit log | MQ5 | 2 d | ☐ | |
| 7 | MQ7 | Self-registration and claim; settings page | MQ6 | 1 d | ☐ | |
| 8 | MQ8 | Admin: profiles editor with pool check, assignments, defaults, grants, resolution | MQ3, MQ6 | 1.5 d | ☐ | |
| 9 | MQ9 | Exam taking: dashboard eligibility, start, paging, autosave, flags, timer, submit, sweeper, resume | MQ3, MQ8 | 2.5 d | ☐ | |
| 10 | MQ10 | Results and feedback levels, weak areas + chapter labels/links, comparison with others, *My results* | MQ9 | 1.5 d | ☐ | |
| 11 | MQ11 | Admin attempts: list, review, force submit, void, raise level; dashboard alerts | MQ10 | 1 d | ☐ | |
| 12 | MQ12 | Statistics, item analysis, SVG charts | MQ11 | 1.5 d | ☐ | |
| 13 | MQ13 | Reports: CSV exports, printable group/student reports, certificates + verify | MQ12 | 1.5 d | ☐ | |
| 14 | MQ14 | Hardening and docs: end-to-end flow, concurrency/load smoke, accessibility pass, README/admin guide | all | 1.5 d | ☐ | |
| 15 | MQ15 | Container: Containerfile, compose.yaml, `--init-if-missing`, ownership checks, container smoke test, docs | MQ1, MQ2, MQ4 | 1 d | ☐ | |
| 16 | MQ16 | GHCR publishing: `publish-miquiz-image.yml` (verify → amd64/arm64 build → manifest merge) on `miquiz-v*` tags, `make container-push`, release docs | MQ15 | 1 d | ☐ | |

Critical path: **MQ0 → MQ1 → MQ4 → MQ5 → MQ6 → MQ8 → MQ9 → MQ10 → MQ11 →
MQ12 → MQ13 → MQ14**. MQ2 and MQ3 can run in parallel with MQ4/MQ5. MQ7 can
run any time after MQ6. MQ15 can be done as soon as MQ1, MQ2 and MQ4 are
done. Doing it early means every later WP can be tried in the container.
MQ14's docs then describe both ways to install. MQ16 follows
MQ15. The first real `miquiz-v*` tag should wait until MQ14 is done, but the
workflow can be tested earlier with a pre-release tag such as
`miquiz-v0.1.0-rc1`, which never moves `latest`.

Estimated sequential effort: about 24 days, excluding review.

## WP details

### MQ0: Scaffold

- `miquiz/pyproject.toml` (Poetry; Python version as in the main repo;
  deps fastapi, uvicorn, jinja2, python-multipart, jsonschema; dev: pytest,
  pytest-xdist, pytest-cov, httpx, black, flake8, mypy, pyright). Console
  scripts `miquiz-srv` and `miquiz-admin`.
- `config.py` resolves the data directory (`--data-dir` >
  `MIQUIZ_DATA_DIR` > `./miquiz-data`, design §12.1). It reads
  `<data-dir>/miquiz.toml` (bind, port 8700, cookie_secure,
  forwarded_allow_ips). Precedence is CLI > `MIQUIZ_*` env > TOML >
  default. The database and secret-key paths are always derived from the
  data directory.
- `app.create_app(config, clock=...)` is the factory. It provides an
  injectable clock and a `/healthz` route.
- `tests/conftest.py` provides a temporary database, an app with a frozen
  clock, a `client`, and a synthetic bank of about 60 questions over 4 areas
  with mixed difficulty, numerical and source, plus its answers.
- Makefile targets: `test`, `lint`, `run`.
- Done when `/healthz` returns 200 under test and all linters are clean.

### MQ1: Database

- DDL from design §9, the `one_open` partial unique index, `SCHEMA_VERSION`
  check (refuse to start on mismatch; no migrations).
- Per-request connection with WAL, foreign keys and busy_timeout. A
  `transaction()` context manager using `BEGIN IMMEDIATE` for writes that
  must not race (attempt start, grading).
- `miquiz-admin init` creates the data-directory layout (design §12.1):
  the database with mode 0600, `secret.key`, a default `miquiz.toml`,
  `backups/` and `imports/`. It refuses to overwrite an existing database.
  `miquiz-admin backup [OUT]` uses the online backup API and by default
  writes `backups/miquiz-<UTC timestamp>.db`.
- The startup check covers a missing or unwritable data directory (the
  message names the process UID).
- Tests: a fresh init yields the expected tables, indexes and layout; a
  version mismatch refuses to start; init on an existing database refuses;
  the backup of a database with an open writer can be opened.

### MQ2: Bank import

- Copy both schemas into the package and add a test that they are
  byte-identical to `docs-exchange-intro/knowledge-check/question-bank/`.
- `bank.validate(questions, answers) -> list[Error]`: schema errors, then
  each cross-check in design §4.1, each with one failing test.
- Store versions with SHA-256 de-duplication, *activate* (exactly one
  active), and `miquiz-admin import-bank Q A [--activate]`.
- **Bank schema 1.1** (design §4.3), done first and test-first in the
  question-bank tests:
  - `questions.schema.json` gets `schema_version` `"1.1"` and a required
    top-level `conventions` map.
  - The `implied-spread` text moves from `quizgen.CONVENTIONS` into
    `questions.json`, and quizgen renders the conventions from the bank. Its
    output for an implied-orders quiz must stay byte-identical (golden
    test).
  - `extract_from_markdown.py` carries the map over.
  - `README.md` is updated.
- miquiz accepts only schema 1.1. A cross-check rejects a `conventions` id
  used by a question but missing from the map.
- A safe Markdown subset renderer with `{statement_id}` → letter
  substitution, with an XSS test (a `<script>` inside a statement renders
  escaped).
- Test: the real `questions.json` passes schema validation.

### MQ3: Pure core

- `profiles.Profile` (pydantic) holds every design §6.1 field, with
  validation such as `per_area_counts` keys ⊆ areas and mix sums of 100.
  `resolve(student, groups, assignments, defaults)` returns the profile and
  where it came from (student/group/default).
- `selection.pool()`, `selection.check_satisfiable()` (per-area and
  per-difficulty counts, for the editor) and `selection.draw()` with the
  exclusion rules. Shortfall is handled as decided in Q4 (design §6.3):
  the gap is filled with the least-practised questions, inside each quota
  bucket, ordered by exposures, then last exposure, then the seed. The draw
  returns the reused count and a per-item flag. Draws are deterministic per
  seed.
- `grading.grade(items, profile)` covers both floors, pass rounding up
  (design §7; 70 % of 43 → 31),
  per-area percentages with the per-question floor, weak areas, and chapter
  collection in book order.
- `eligibility.check()` implements each row of design §6.4 and returns a
  structured reason and an `until` time.
- `quizgen.py` switches its pass score to rounding up, in both the
  calculation and the key sentence, with its tests (Q2).
- Tests: a table-driven test per rule, with property tests that a draw has
  no duplicates, respects every filter, and includes practice-seen
  questions in a real draw only when the pool without them is too small.
  In that case it uses exactly the missing number, chosen least-practised
  first.

### MQ4: Auth

- scrypt hashing (with a parameter test), opaque session tokens stored
  hashed, idle and absolute expiry, and the CSRF token checked by a
  dependency on every unsafe method.
- Login/logout, a throttle with an injected clock, and a generic error
  message. Forced password change redirects everything except change
  password and logout. Session refresh while an attempt is in progress.
- The `require_admin` and `require_student` dependencies.
- `miquiz-admin create-admin` and `reset-password`.
- Tests cover: a wrong password and an unknown e-mail give identical
  responses; lockout after 20 failures and its expiry; a missing or wrong
  CSRF token returns 403; a student hitting `/admin/*` gets 403; and a reset
  revokes the user's sessions.

### MQ5: UI shell and theme

- `base.html` holds the header (wordmark, nav by role, theme toggle, user
  menu), the flash messages and the HTMX progress line. `hx-headers`
  carries the CSRF token.
- `theme.css` holds the tokens and components from design §13: card,
  table, form, button, badge, tile grid, alert, empty state. The no-flash
  theme script goes in `<head>`. `print.css` styles printed reports.
- Vendored `htmx.min.js` with its version recorded, and an optional Inter
  font.
- Tests: pages render in both `data-theme` values; there are no external
  URLs in templates or static files (grep test). A contrast check computes
  the WCAG ratios of the token pairs in both themes and requires ≥ 4.5 for
  text.

### MQ6: Admin people

- The student list with filter, sort and paging, row selection, and the
  bulk actions available at this stage: add/remove group, approve, disable,
  reset passwords with a CSV of temporary passwords.
- Add student and CSV import with a preview (new/existing/invalid,
  delimiter detection, BOM, `;`-separated groups), then confirm.
- Groups CRUD and registration codes. The student detail page (without the
  attempts section, which comes in MQ11). Delete student (GDPR cascade).
- Admins list, add, reset and disable, with protection for self and the
  last admin. An audit log writer for every action, and the audit log page.
- Tests: CSV edge cases (missing header, duplicate e-mail inside the file,
  invalid e-mail, existing user), the delete cascade, last-admin protection,
  and one audit row per action.

### MQ7: Registration and claim

- The */register* page and the claim flow (design §5.2), with the three
  switches and the default group. The pending-approval page and the
  approval queue on the dashboard.
- *Admin → Settings* page for design §11 (registration part and general).
- Tests: the matrix of {registration on/off} × {code on/off, valid/invalid}
  × {allow-list empty/match/miss} × {approval on/off}; a claim bypasses the
  allow-list and approval; re-registering an existing e-mail does not
  overwrite the password and gives the generic response.

### MQ8: Profiles and assignments

- The profile editor with an HTMX live pool check from
  `selection.check_satisfiable`. Unsatisfiable profiles cannot be saved.
  Archive instead of delete.
- Assignments for a group or a student (single or bulk), with an optional
  window. Default profiles in settings. Grants of extra attempts (single or
  bulk).
- The student detail page shows the resolved profiles and where each came
  from, and flags group conflicts (Q3). A practice/real exhaustion warning
  appears in the editor (design §6.3).
- Tests: resolution precedence, conflict detection, archived profiles
  cannot be assigned, and grants are counted by eligibility.

### MQ9: Exam taking

- The student dashboard shows practice and real cards with their
  eligibility, reasons and *Start/Resume*. A confirmation step comes before
  a real exam.
- Start runs in a `BEGIN IMMEDIATE` transaction: eligibility is checked
  again, the draw is made, and the snapshots and seed are stored.
- The question page with the tile grid, autosave (idempotent `POST`
  returning the save state and remaining time), flags, keyboard shortcuts
  and the submit review page.
- The server-side deadline: late writes are rejected and lazy grading
  happens on access. The sweeper task runs every 30 s and also closes
  attempts with no limit when their window closes.
- Tests: the full happy path; two concurrent starts create one attempt; a
  write after the deadline is rejected and the attempt is graded with
  `reason=timeout`; resume restores the marks; the exam HTML never contains
  correct flags or explanations (assert on rendered HTML); a student cannot
  touch another student's attempt.

### MQ10: Results and feedback

- The result page at each of the four levels; the first-*N* full-detail
  rule (void attempts excluded); the stored level stays fixed.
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
  correct flags); attempt N+1 drops to the profile level; placeholder
  letters in notes match the displayed order; label derivation from paths;
  a link template with each placeholder, and an unknown placeholder or
  non-http URL rejected; comparison values on a hand-built cohort; the
  comparison hidden with 4 others and shown with 5; void and older
  attempts excluded.

### MQ11: Admin attempts

- The attempt list with filters, the full review regardless of level,
  *Force submit*, *Void* (reason required), *Raise feedback level*, all
  audited.
- The reused-practice-question count in the attempt list and on the student
  page; reused items marked in the review (design §6.3).
- Dashboard alerts (pending approvals, unsatisfiable profiles, recent real
  attempts with reused practice questions, group assignment conflicts).
- Tests: voiding removes the attempt from limits and pass status; voiding a
  passed real attempt re-opens eligibility (subject to the other rules);
  force submit grades the attempt.

### MQ12: Statistics

- `stats.py` covers the summary, the histogram, per-area figures, item
  analysis (facility, discrimination with the item excluded, per-statement
  marking rate) and the group progress matrix. All of it uses SQL with
  aggregation in Python, and void attempts are excluded.
- The `charts.py` SVG helpers (histogram, horizontal bars) use the theme
  variables.
- Tests: hand-computed statistics on a small fixed set of attempts;
  discrimination for a constructed perfect and inverse item; filters by
  group, date and kind.

### MQ13: Reports

- CSV exports `attempts.csv`, `students.csv` and `items.csv` (BOM,
  configurable delimiter).
- Printable group/profile and student reports using `print.css`.
- Certificates with HMAC ids, the admin *Verify certificate* page, and
  printing from *My results*.
- Tests: CSV headers and row counts; formula-injection guard (cells that
  start with `= + - @` are prefixed with `'`); a tampered certificate id
  fails verification; no certificate for failed or void attempts.

### MQ14: Hardening and docs

- An end-to-end test: the admin imports the bank, creates a group with a
  code, profiles and assignments; a student registers, does practice,
  fails the real exam, waits out the cooldown, passes and prints a
  certificate; the admin exports reports.
- A load smoke test: 100 threaded simulated students autosave on one
  database, with no lock errors and p95 under 100 ms on the developer
  machine.
- An accessibility pass covering keyboard-only exam completion, focus
  order, labels and reduced motion.
- `miquiz/README.md` covers install, the first-run commands, the LAN/HTTP
  note with a Caddy example, backup, and handling of the decrypted
  `answers.json`. A short admin guide and a student guide (one page each)
  have screenshots in both themes.
- Add `miquiz` to the repo's CI as a separate job, or document why it is
  run locally only.

### MQ15: Container

- `miquiz/Containerfile`: two stages on `python:3.14-slim` (build the
  wheel, then install only the wheel), user `miquiz` with UID/GID 10001,
  `/data` owned by 10001, `ENV MIQUIZ_DATA_DIR=/data MIQUIZ_BIND=0.0.0.0`,
  `EXPOSE 8700`, `VOLUME /data`, `CMD ["miquiz-srv", "--init-if-missing"]`,
  and OCI labels with the version from `pyproject.toml`.
- `.containerignore` excludes tests, `.venv`, `*.db`, `miquiz-data/` and
  `answers.json`.
- `compose.yaml` as in design §12.3: `image:
  ghcr.io/johan162/miquiz:${MIQUIZ_TAG:-latest}` (no `build:`), the
  `${MIQUIZ_DATA:-./miquiz-data}:/data:Z` mount, read-only root filesystem with a `/tmp` tmpfs, `cap_drop: ALL`,
  `no-new-privileges`, a health check via `python -c`, `restart:
  unless-stopped` and a 15 s stop grace period. `compose.build.yaml`
  is a developer override that adds `build: .`.
- `miquiz-srv --init-if-missing`. The WAL is checkpointed on SIGTERM.
  `tzdata` is added as a dependency.
- Makefile targets `container-build` and `container-test` (the smoke
  script from design §14; the runtime is chosen with `ENGINE=podman|docker`,
  default podman).
- The README gets a container section: the ownership table for Docker,
  Podman rootless (`podman unshare chown` and `--userns=keep-id`) and named
  volumes; first run; bank upload versus `imports/`; backup; upgrade; and
  the single-instance rule.
- Tests (pytest): `--init-if-missing` on an empty directory initialises it
  and on an initialised one leaves it untouched; a read-only data directory
  gives the startup refusal message.
- Smoke test (`make container-test`, Podman on the developer machine,
  Docker if present): build; run with an empty bind mount; wait for the
  health check; `exec create-admin`; log in over HTTP; import the synthetic
  bank; restart; check the data persisted; run backup; check the
  host-side file ownership; confirm that no `answers.json` is in the image
  (`find /`).

### MQ16: GHCR publishing

- `.github/workflows/publish-miquiz-image.yml` as in design §12.4:
  - Triggers: tag push `miquiz-v*` and `workflow_dispatch` with a `tag`
    input. It never runs on GitHub releases, so the EduMatcher PyPI and
    image workflows are unaffected, and the reverse holds too.
  - `verify`: the tag version must equal `miquiz/pyproject.toml`; then the
    miquiz lint, type and test gates; then `make container-test`.
  - `build`: a native amd64/arm64 matrix that pushes by digest, with OCI
    labels and the GitHub Actions cache.
  - `merge`: a manifest list with exactly two digests checked. Tags are
    `X.Y.Z` always, and `X.Y` plus `latest` only for final versions.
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
