# Market Infrastructure Quiz (`miquiz`): Web App Design

Version: 0.3.0-design

Date: 2026-12-09

Status: **Design, not implemented.** The requirements come from the request of
2026-12-09 and a design interview held the same day (decisions in §2). The
open questions were settled in a second interview the same day (§15). A
design review then corrected defects and closed gaps; §16 lists what it
changed, and D28–D31 / Q8–Q10 record the decisions it took. A second
interview confirmed those and added D32–D34 / Q11–Q18. The companion
workplan is
[EduMatcher-MIQuiz-WebApp-Workplan.md](EduMatcher-MIQuiz-WebApp-Workplan.md).

## 1. Purpose and scope

`miquiz` is a standalone web application. Students use it to take exams
built from the question bank of *How a Financial Exchange Works*
(`docs-exchange-intro/knowledge-check/question-bank/`). Administrators use it
to run those exams. Each exam is a random draw from the bank. Students can sit
**practice** exams, which are stored but never count, and **real** exams,
which are registered and count towards pass/fail. Administrators manage
students, groups, exam profiles and the bank, and can view statistics and
export reports.

In scope for version 1:

- Login for students and administrators. Students can self-register,
  optionally: they choose their own password and no email is ever sent.
- Students are added by hand, imported from CSV (name + e-mail) or come in
  through self-registration. Students can be put in groups.
- Named **exam profiles** set the size, areas, filters, time limit, pass mark,
  attempt rules and feedback level. Profiles can be assigned to a single
  student, to a selection of students or to a group. Defaults apply to anyone
  with no assignment.
- Taking an exam: one question per page with free navigation, autosave, a
  server-side timer and resume after a crash.
- Grading uses the knowledge-check rules: five statements per question (a profile
  may show 3 or 4 of them), at least one of them correct, +1 for each correct statement marked, −2 for each wrong one,
  with a floor at 0 (§7).
- Feedback to students ranges from full review to pass/fail plus "areas to
  work on" with book chapters. Each profile sets the level.
- Statistics, item analysis, CSV export, printable reports and certificates.
- Dark and light themes in both the student and the admin interface.
- Seven text sizes, XS to XXXL, chosen in the header like in the other
  EduMatcher web apps (D35, §13).

Out of scope for version 1:

- Email (SMTP), password-reset links, OAuth/SSO.
- Question formats other than five true/false statements.
- Editing the question bank inside the app. The JSON files stay the source,
  and the app only imports them.
- Running several server processes against one database. HTTPS inside the
  app: it targets a classroom LAN (§12).
- Admins limited to their own groups. All admins are equal (D9, Q18).
- A "download my data" export for students. An admin can produce a
  student's data with the printable student report (§10.4).
- Languages other than English.

## 2. Decisions from the design interview (2026-12-09)

| # | Topic | Decision |
|---|---|---|
| D1 | Location | New top-level directory `miquiz/` in the EduMatcher repository, with its own `pyproject.toml`. It does **not** import `edumatcher`, so it can later move to its own repository unchanged. |
| D2 | Stack | FastAPI + Jinja2 templates + HTMX (vendored, no CDN). No Node build step. |
| D3 | Database | SQLite (WAL), accessed through the stdlib `sqlite3` module. |
| D4 | Deployment | Classroom LAN. A single process and single worker. HTTP is acceptable; HTTPS can be added with a reverse proxy (§12). Runs either directly (Poetry/pipx) or as an OCI container under Docker or Podman (D25). |
| D5 | Student passwords | Students choose their own password. No email. If a password is forgotten, an admin sets a temporary one, which the student must change at the next login. |
| D6 | First login of imported/added students | **Claim**: the student opens the registration page, enters the e-mail the admin imported, and sets a password. |
| D7 | Self-registration protection | Three independent switches: registration code, e-mail domain allow-list, and admin approval. Self-registration as a whole can be switched on and off. |
| D8 | Answer key | An admin uploads `questions.json` + `answers.json` in the UI. Both are validated against the schemas and stored in the database as a versioned bank snapshot. |
| D9 | Admins | Several equal admins. The first is created with the CLI, and admins can then add further admins. |
| D10 | Question filters | Area, difficulty mix, numerical (include/exclude/only), source (quiz/knowledge_check), and optionally a fixed number of questions per area. |
| D11 | Exam UI | One question per page, previous/next, a question grid showing answered/flagged questions, autosave, resume, and auto-submit when the time runs out. |
| D12 | Repeats | A real exam does not reuse a question the student has seen in practice, or whose key a real attempt showed (D33). If the pool runs short, the least-exposed of those questions fill the gap and the reuse is recorded on the attempt (§6.3, Q4). |
| D13 | Real-exam rules | Maximum number of retries after a fail, a cooldown between attempts, an exam window (open/close), no retake after a pass, and per-student extra attempts granted by an admin. |
| D14 | Feedback detail | The admin chooses the detail level per profile. The first *N* attempts (admin-set, for practice as well) get full detail, and later attempts fall back to the profile's level. |
| D15 | Weak areas | The areas scored below the pass mark, each with the book chapters (`book_refs`) of the questions missed there. |
| D16 | Reports | CSV export, printable HTML reports (print to PDF in the browser), charts in the admin UI, and a printable certificate for each passed real exam. |
| D17 | Grouping | Named groups, plus ad-hoc multi-select in the student list. |
| D18 | Settings model | Named exam profiles. Resolution order is student > group > default. |
| D19 | Bank updates | Each attempt stores a snapshot of what it used. Past results never change. |
| D20 | Abandoned attempts | A started attempt counts. With a time limit it is graded at the deadline. An admin can **void** an attempt, so that it no longer counts. |
| D21 | Score floor | The admin chooses per profile: per question, or the exam total only. |
| D22 | Practice limit | *N* practice attempts per student and profile. *N* = 0 means unlimited. Admins can grant extra attempts. |
| D23 | Practice before real | Per profile, the admin can set a minimum: *M* practice attempts and/or at least one passed practice attempt before the real exam unlocks. They are counted on the practice profile that the real profile names as its prerequisite (D32). |
| D24 | Name | "Market Infrastructure Quiz", command prefix `miquiz`. |
| D25 | Container | (added 2026-12-09) The app ships a `Containerfile` and `compose.yaml` that work unchanged with Docker and Podman (rootful or rootless). All state lives in a single **data directory**, `/data` in the container, which is a mounted host directory or named volume (§12.3). |
| D26 | Published image | (added 2026-12-09) Every miquiz release is built for linux/amd64 and linux/arm64 by GitHub Actions and pushed to **`ghcr.io/johan162/miquiz`**, so deploying needs only `compose.yaml` and a container runtime, with no checkout and no build (§12.4). |
| D27 | Comparison with others | Admin setting: none, group average, or percentile (§8.1, Q7). |
| D28 | One open attempt | (review) A student has at most one `in_progress` attempt of **any** kind. Practice cannot run beside a real exam, so a full-detail practice review can never reveal the key during a real exam. When an open practice attempt blocks a real exam, the real-exam confirmation offers to submit it first (§6.4, §6.6, Q8, Q11). |
| D29 | Window and time limit | (review) A real attempt's deadline is `min(started_at + limit, closes_at)`. The confirmation page states the shortened time (§6.5, Q9). |
| D30 | Claim codes | (review) Optional per-student claim code, generated at import or creation and printed by the admin. When the setting is on, claiming needs the code as well as the e-mail (§5.2, Q10). |
| D31 | CI | (review) A separate workflow, `miquiz-ci.yml`, runs the miquiz gates and the question-bank tests on changes under `miquiz/**` or the question bank (§14). |
| D32 | Prerequisite practice profile | (second interview) A real profile names the practice profile whose attempts count towards its practice minimum. The count no longer depends on how the student's practice profile resolves (§6.1, §6.4, Q15). |
| D33 | Known questions | (second interview) A question whose key a real attempt showed (`full` feedback) is treated like a practice-seen question in later real draws (§6.3, Q13). |
| D34 | Retention and privacy | (second interview) Bulk delete of a selection or a group, and a privacy-notice text shown on the registration and claim page (§5.2, §6.2, §11, Q16). |
| D35 | Text size | (owner request, sizes decided in a follow-up) A text-size setting in a *Display* menu in the header of every page, as in the other `web-apps/` GUIs. XS–XXL have exactly the web apps' labels and factors, plus one larger step, XXXL. miquiz scales the root font size rather than using CSS `zoom` (§13). |

## 3. Architecture

```
miquiz/
  pyproject.toml            own Poetry project and tool config; console scripts below
  poetry.toml               in-project .venv
  .gitignore                miquiz-data/, answers.json, claim-codes.csv
  Containerfile             OCI image build (Docker and Podman), §12.3
  compose.yaml              deployment compose file: pulls ghcr.io/johan162/miquiz, /data mount
  compose.build.yaml        developer override that builds the image locally
  .containerignore          build-context whitelist (.dockerignore: identical copy)
  src/miquiz/
    app.py                  FastAPI app factory, middleware, router mounting
    config.py               data directory, TOML config, env + CLI overrides (§12.1)
    db.py                   connection policy, write guard, transaction(), schema DDL, SCHEMA_VERSION check
    datadir.py              init, startup checks, backup (§12.1, §12.3)
    bank.py                 bank import, schema + cross-validation, snapshots
    selection.py            question draw (pure functions)
    grading.py              scoring, pass/fail, weak areas (pure functions)
    eligibility.py          may this student start a practice/real attempt now?
    profiles.py             profile model (pydantic), resolution student>group>default
    auth.py                 require_user/admin/student, CSRF checks, PUBLIC_ROUTES
    passwords.py            scrypt hashing, password policy, temporary passwords
    sessions.py             session tokens (stored hashed), idle/absolute expiry
    throttle.py             three-key login throttle
    accounts.py             create admin, reset and change password (+ audit)
    security.py             middleware: CSP and headers, Origin check, body limit
    deps.py                 request dependencies: config, clock, sleep, db
    templating.py           Jinja2 setup, page shell context, error pages, CSP hashes of inline scripts
    navigation.py           header navigation per role; a link shows only if its route exists
    settings.py             admin settings in the setting table (§11)
    healthcheck.py          python -m miquiz.healthcheck, the container health check
    repo/                   SQL access per aggregate (users, groups, attempts, ...)
    routes/                 auth.py, home.py; later student.py, exam.py, admin_*.py
    stats.py                aggregates, item analysis
    reports.py              CSV writers, report view models
    sweeper.py              background task: auto-submit expired attempts
    cli.py                  miquiz-admin subcommands
    templates/              Jinja2: base.html (page shell), error.html, _theme.js (inline, hashed), pages
    static/                 css/theme.css, css/print.css, js/app.js, js/htmx.min.js, favicon.svg
  tests/
    fixtures/bank/          synthetic questions.json + answers.json (§14)
  scripts/container-smoke.sh   make container-test (§14)
```

- **Processes.** `miquiz-srv` runs uvicorn with a single worker. The sweeper
  (§6.6) is an asyncio task started in the app's lifespan. With one worker,
  it never runs twice. Its database work is blocking, so each pass runs in a
  worker thread (`asyncio.to_thread`) and never stalls the event loop.
- **Request model.** Route handlers are plain `def`, so FastAPI runs them in
  its thread pool. Each request opens its own SQLite connection with
  `autocommit=True` (Python ≥ 3.12), `journal_mode=WAL`, `foreign_keys=ON`
  and `busy_timeout=5000`. **Every** write goes through one
  `transaction()` context manager that issues `BEGIN IMMEDIATE`. This
  matters: with the module's default implicit (deferred) transactions, a
  transaction that reads and then writes can fail at once with
  `SQLITE_BUSY` in WAL mode, because `busy_timeout` does not cover a lock
  upgrade. Taking the write lock up front lets `busy_timeout` queue writers.
  The rule is enforced at run time: connections from `db.connect` refuse an
  INSERT, UPDATE, DELETE, REPLACE or DDL statement outside `transaction()`
  (`WriteOutsideTransaction`), and a static test keeps other modules from
  opening connections or issuing BEGIN/COMMIT themselves. Connections open
  the file with `mode=rw`, so a missing database is an error, never a new
  empty file. Writes are short. A few hundred autosave writes per minute is well within
  what SQLite handles.
- **Pure core.** `selection`, `grading`, `eligibility` and `profiles` have no
  I/O. They take plain data and return plain data, so most rules are tested
  as unit tests with no server.
- **Reuse of `quizgen.py`.** The app does **not** import `quizgen.py`.
  Selection grows beyond it (per-area counts, difficulty proportions,
  exclusions), and D1 keeps the app independent. The filter semantics and the
  "book (area) order" output are kept the same.
- **Dependencies.** fastapi, uvicorn, jinja2, python-multipart (forms),
  pydantic (via fastapi), jsonschema (bank validation), tzdata (so
  `zoneinfo` works everywhere, §11). No ORM and no JS framework. Charts are
  server-rendered inline SVG (§10.3), so no chart library is needed. Dev
  dependencies add hypothesis for the property tests (§14).
- **Tooling.** `miquiz/` has its own `poetry.toml` (in-project `.venv`), and
  its own black, flake8, mypy (strict) and pyright (strict) configuration,
  matching the root project's settings. The root `pyproject.toml` adds
  `miquiz` to pyright's `exclude`, so the root virtualenv never analyses it.
- **Package data.** Templates, static files and the two schemas ship inside
  the wheel. A test builds the wheel and checks that they are present, since
  the container installs only the wheel (§12.3).

## 4. Question bank

### 4.1 Import

The upload form on *Admin → Question bank* takes `questions.json` and
`answers.json`. On upload the app:

1. Rejects either file above 5 MB (the real pair is well under 2 MB),
   anything that is not UTF-8 JSON, `NaN`/`Infinity`, and nesting deeper
   than 32 levels (a 5 MB file of brackets would otherwise exhaust the
   stack). Errors about `answers.json` never quote its content. Then validates both files against the
   two schemas, shipped as package data. The schemas are copied from
   `question-bank/`, and a test asserts that the copies are byte-identical.
   That test is skipped when `../docs-exchange-intro/` does not exist, so
   the app still passes its tests after a move to its own repository (D1).
2. Cross-checks the two files: every question has exactly one answer, the
   statement ids match one to one, each question has at least one correct
   statement, `max_points` equals the number of correct statements, and every
   area used appears in `areas`. Area ids in `areas` are unique, question
   ids are unique, and every `{statement_id}` placeholder in a note or
   explanation names a statement of the same question. Every `conventions`
   id must have a text (§4.3). Each error names its rule (`schema`,
   `duplicate-question`, `missing-answer`, `statement-ids`,
   `no-correct-statement`, `max-points`, `unknown-area`,
   `undefined-conventions`, `placeholder`, …) and the question id. All
   errors are reported together, and nothing is stored.
3. Computes SHA-256 over the two files. Re-uploading an identical pair is
   reported as "already present" and creates nothing.
4. Stores a `bank_version` row holding both documents, `book_version`, the
   counts, the uploader and the time.
5. Asks the admin whether to make the new version **active**. New attempts
   always draw from the active version.

The identity of a pair is `sha256(sha256(questions) ‖ sha256(answers))`
over the uploaded bytes. Insert, activation and their audit rows
(`bank.upload`, `bank.activate`) happen in one transaction; validation runs
before it, so the write lock is not held while parsing.

`miquiz-admin import-bank QUESTIONS ANSWERS [--activate]` does the same from
the command line. It is meant for the first install and for scripted updates.

The plaintext answer key exists only inside the database, and the database
file therefore counts as confidential (§12). The decrypted `answers.json` can
be deleted after the upload.

### 4.2 Snapshots

When an attempt starts, each drawn question is copied into its attempt item
(§9): title, scenario, conventions text, area id and name, difficulty,
book_refs, the statements in the order shown, the correct flags,
explanations, the note and max_points (the number of correct statements
shown). When the profile shows fewer than five statements, the id and text
of those left out are kept too, for the notes that name them (§4.4). Grading, review and statistics read
only these snapshots. A later bank upload, for instance one that fixes a
wrong key, never changes past results (D19). Item analysis (§10.2) groups by
`question_id`, and it also shows the bank version so that a key fix can be
seen in the data.

### 4.3 Conventions text (questions schema 1.1)

The "implied-spread" conventions box exists today only as a constant in
`quizgen.py` (`CONVENTIONS`). The bank refers to it by id but does not
contain it. **Decided (Q1):**

- `questions.json` gets a required top-level `conventions` object
  (`{id: markdown}`). It is required because the bank does use conventions.
- `questions.schema.json` goes to `schema_version` `"1.1"` and adds that
  property. Each key must be one of the `conventions` enum values.
- The current text moves out of `quizgen.py` into the bank, and quizgen
  reads it from there. Its `CONVENTIONS` constant is removed.
- `miquiz` accepts only questions schema 1.1 (no backwards compatibility).
  `answers.schema.json` does not change and stays at `"1.0"`.
- `extract_from_markdown.py` writes questions schema 1.1 with the
  `conventions` map, so re-running the migration cannot produce a bank that
  miquiz rejects.
- quizgen's output must not change because of the move. A golden quiz file
  is recorded **before** the move and compared after it.
- This bank change is part of workplan MQ2.

### 4.4 Rendering text

Bank texts are Markdown-ish: emphasis, inline code, the occasional table in a
scenario. They are rendered with a small, safe Markdown subset (HTML-escaped
first, then a limited set of inline and table rules), so a bank text can
never inject HTML. Explanations and notes have their `{statement_id}`
placeholders replaced with the letter that statement received in that
attempt. A statement the attempt left out has no letter, so its placeholder
is replaced with its quoted text; an unknown placeholder stays visible. `render.render_markdown`
handles block texts (scenarios, notes, explanations, conventions) with
paragraphs, `- ` lists and pipe tables; `render.render_inline` handles
titles and statements, which sit inside headings and `<label>`, with inline
rules only. Supported inline rules: `` `code` ``, `**strong**`, `*em*`.
`_` is literal (the bank has names like `PRE_OPEN`), table alignment colons
are ignored (the CSP forbids `style=`), and there are no links or images.

## 5. Users, groups and authentication

### 5.1 Accounts

One `user` table holds both roles. A student's login is their e-mail address,
compared case-insensitively. Admins log in by e-mail too.

| Field | Notes |
|---|---|
| `role` | `admin` or `student` |
| `status` | `unclaimed` (imported, no password yet), `pending` (self-registered, awaiting approval), `active`, `disabled` |
| `password_hash` | `hashlib.scrypt` (stdlib) with a 16-byte random per-user salt, stored as `scrypt$n$r$p$salt$hash`; NULL while `unclaimed` |
| `must_change_password` | set by an admin reset; until it is changed, every page redirects to the change-password page |
| `claim_code_hash` | hash of the optional claim code (D30); NULL once claimed or when no code was issued |

**scrypt parameters** are pinned: n = 2^14, r = 8, p = 1, dklen = 64,
`maxmem = 64 MiB`. They are stored in each hash, so they can be raised
later without breaking old hashes. n = 2^15 with r = 8 exceeds OpenSSL's
default 32 MiB limit and raises an error unless `maxmem` is set, which is
why `maxmem` is passed explicitly. Comparison uses
`hmac.compare_digest`. A login for an unknown e-mail still runs one scrypt
against a dummy hash, so the response time does not reveal whether the
account exists.

Password policy: at least 10 characters and at most 128, and the password
must not equal the e-mail. There are no composition rules. Every logged-in
user can change their password voluntarily from the user menu (current
password required); the change revokes their other sessions.

### 5.2 Ways a student account is created

1. **Admin adds one student.** The admin enters a name, an e-mail and
   optional groups. The account starts as `unclaimed`.
2. **CSV import.** Columns are `name,email[,groups]`, with a header row.
   Groups are separated by `;` inside the field. The file is UTF-8, and a BOM
   is tolerated. The delimiter (`,` or `;`) is detected automatically. The
   file is limited to 1 MB and 5,000 rows. The app first shows a preview
   that classifies each row as new, existing (groups are added, the name is
   unchanged) or invalid (with a reason: missing name, invalid e-mail,
   duplicate e-mail inside the file, existing admin account). Group names
   that do not exist yet are listed as "new group" and are created on
   confirm. The admin then confirms. Imported accounts are `unclaimed`.
3. **Claim.** An unclaimed student opens */register*, enters the imported
   e-mail (and the claim code below, while that setting is on) and sets a
   password. No registration code is needed: the claim code is the
   per-student proof (as built, MQ7). The account becomes `active` at once. The admin created it, so the domain
   allow-list and the approval step do not apply.
   - **Claim code (D30).** Anyone who knows a classmate's e-mail could claim
     that account first. When *Require claim code* is on (§11), each added
     or imported student gets a random 8-character code (unambiguous
     alphabet, stored hashed). The admin downloads the codes once as
     `claim-codes.csv` after the import, or sees the single code after
     *Add student*, and can regenerate a student's code later. The claim
     then needs the e-mail and the code. A wrong code gives the same generic
     response as an unknown e-mail, and failed claims are throttled like
     logins (§5.4).
   - If a claim is hijacked anyway, the admin disables the account, resets
     the password and hands the student the temporary password (§5.3).
4. **Self-registration** (only while it is switched on). The student enters
   a name, an e-mail, a password and the registration code if codes are on.
   - **Registration code.** Each group can have its own code, and a valid
     code puts the student in that group. If codes are on, an empty or
     unknown code is rejected. With codes off, the student joins the default
     group, if one is set.
   - **Domain allow-list.** If the list is non-empty, the e-mail's domain
     must match an entry. An entry is either an exact domain or `*.domain`.
   - **Approval.** If approval is on, the account is `pending` and the
     student sees "waiting for approval". Admins approve or reject pending
     accounts from a queue, singly or in bulk. Rejecting deletes the
     account (it has no attempts), so the student can register again later.

   If the e-mail already exists, the student gets the same "check your
   details" response as for other registration errors.

   This avoids
   confirming that an account exists, and an existing password is never
   overwritten.
**Privacy notice (D34).** When the *Privacy notice* setting (§11) is
non-empty, the registration and claim forms show it above the submit
button, and a public */privacy* page shows it in full, linked from the
footer of every page. It is rendered with the safe Markdown subset of §4.4.
The text is the school's to write: what is stored (name, e-mail, answers,
results), why, who can see it, how long it is kept, and whom to ask for
deletion. The README gives a template.

### 5.3 Password reset

An admin chooses *Reset password* on a student or another admin. The app
generates a random temporary password (12 characters, unambiguous alphabet),
shows it once and sets `must_change_password`. All of that user's sessions
are revoked, and their login lockouts are cleared. Admins can reset each
other, so a lost admin password has a remedy, and
`miquiz-admin reset-password EMAIL` is the last resort.

**Disabling** an account also revokes all of its sessions. An attempt the
student had in progress stays `in_progress` and is graded at its deadline
by the sweeper (or stays open, if untimed, until an admin force-submits or
voids it).

### 5.4 Sessions and request security

- **Session cookie.** An opaque random token is stored hashed in a `session`
  table. The cookie is `HttpOnly`, `SameSite=Lax`, and `Secure` when
  `cookie_secure = true` (set this behind HTTPS). Sessions expire after
  12 hours idle and 7 days at most, both configurable. Logout deletes the
  row. The cookie has no `Max-Age`, so it also ends when the browser
  closes, which suits shared lab computers. Every sign-in creates a new
  session (no fixation), and `last_seen_at` is refreshed at most once a
  minute.
- **Exam sessions** are not cut off by the idle timeout while an attempt is
  in progress. Autosave refreshes the session.
- **CSRF.** Each session has its own CSRF token. Forms carry it as a hidden
  field. HTMX sends it as an `X-CSRF-Token` header, set once on `<body>` with
  `hx-headers`. Every state-changing request checks it.
  - **Forms before login** (login, register, claim) have no session yet.
    They use a double-submit token: a random `pre_csrf` cookie
    (`HttpOnly`, `SameSite=Strict`) whose value is also a hidden form field,
    and the two must match.
  - **Origin check.** On top of the tokens, every unsafe request must carry
    an `Origin` (or, failing that, `Referer`) header whose host matches the
    request's `Host`. A request with neither header is rejected.
- **Login throttling.** Failures are counted in a sliding 15-minute window,
  keyed three ways, with different consequences so that no student can lock
  out a classmate or a whole classroom:
  - per (e-mail, client IP) pair: after 5 failures the app adds a delay
    that grows to 5 s, and after 10 the pair is blocked for 15 minutes;
  - per e-mail across all IPs: after 20 failures, a delay only, no block;
  - per IP across all e-mails: after 50 failures, a delay only, no block.
    A whole class often arrives from one address (behind a proxy, or
    through rootless Podman's port forwarding, which hides client IPs,
    §12.3).

  The same generic error message is shown whether the e-mail is unknown or
  the password is wrong, and the login page does not echo the e-mail back,
  so the two responses are byte-identical. A blocked pair is refused
  before the password is checked, and those refusals are not counted. The
  delay is an `await asyncio.sleep` in an `async` login handler, so a
  brute-force run cannot tie up the server's worker threads. A successful login clears that pair's failures.
  Admins can clear a student's lockout from the student page, and a
  password reset also clears it. Failed claims (§5.2) use the same counter.
- **Response headers.** Every response carries
  `Content-Security-Policy: default-src 'self'; script-src 'self'
  'sha256-<hash of the inline theme script>'; style-src 'self';
  img-src 'self' data:; frame-ancestors 'none'; form-action 'self';
  base-uri 'none'`, plus `X-Content-Type-Options: nosniff` and
  `Referrer-Policy: same-origin`. Every response except static assets also
  carries `Cache-Control: no-store` (a superset of "every page of a
  logged-in user and every exam and result page", and simpler), so that on
  a shared lab computer the Back button cannot show the previous user's
  pages after logout. A test computes the script hash from the
  template, so the CSP cannot drift from it.
- **Error pages.** Every error is an HTML page in the same shell: from a
  route or dependency (403, 404, 405, 400 for a bad form), from a
  middleware before any route runs (cross-origin 403, 413), and an
  unexpected exception (500, logged with its traceback, never shown). The
  page shows a fixed text per status. Only 400, 401, 403 and 413 may carry
  a message written by our own code; nothing from the request, such as the
  path or a form value, is echoed. A form that fails validation answers 400,
  not FastAPI's 422 JSON, which quotes the input. Static files get
  `Cache-Control: no-cache` (revalidate with the ETag) instead of
  `no-store`.
- **HTMX configuration.** `htmx.config.allowEval = false`,
  `allowScriptTags = false`, `selfRequestsOnly = true`,
  `historyCacheSize = 0` (HTMX would otherwise keep page snapshots in
  `localStorage`) and `includeIndicatorStyles = false` (its injected
  `<style>` would break the CSP; the indicator CSS lives in `theme.css`),
  set in a `<meta name="htmx-config">` tag. Because the CSP has no
  `'unsafe-inline'` for styles, templates and SVG charts use classes, not
  `style=` attributes.
- **Request size.** Request bodies are capped at 6 MB (bank upload) and
  64 KB elsewhere.
- **Authorization.** `require_admin` and `require_student` dependencies
  guard the routes. A student can only read their own attempts, and every
  attempt query is filtered by `user_id`, not only by the id in the URL.
- **Admin audit log.** Every admin action that changes state is logged with
  who did it, what, the target and a JSON detail: user created/imported/
  approved/disabled/deleted, password reset, profile and assignment changes,
  grants, voids, bank upload/activation and settings changes.

### 5.5 Groups

A group has a name, an optional description and an optional registration
code (unique, case-insensitive, regenerable). A student can belong to any
number of groups. Groups are used for registration codes, bulk assignment
(§6.2) and filters in statistics and reports.

**Deleting a group** removes its memberships and its assignments. Students
and their attempts are untouched, and their profiles resolve again by the
rules of §6.2. The confirmation page lists how many students will change
resolved profile (as built: it shows the number of members and of the
group's assignments, not a per-student resolution). The default group for self-registration (§11) cannot be
deleted until the setting is changed.

## 6. Exam profiles, assignment and the attempt lifecycle

### 6.1 Profile

A profile is a named, reusable set of exam settings of kind `practice` or
`real`. It is stored as JSON and validated by a pydantic model. Every attempt
stores a copy of the profile it used.

| Setting | Type | Applies to | Notes |
|---|---|---|---|
| `name`, `description` | text | both | shown to students |
| `question_count` | int ≥ 1 | both | ignored when `per_area_counts` is set (the total is then the sum of the counts) |
| `statements_per_question` | int 3–5, default 5 | both | below 5, each question shows a random choice of its five statements with at least one correct one (§6.3) |
| `areas` | set of area ids | both | empty = all |
| `per_area_counts` | {area: int} or null | both | fixed number per area (D10) |
| `difficulties` | set ⊆ {Easy, Medium, Hard} | both | allowed levels |
| `difficulty_mix` | {level: percent} or null | both | target proportions. Rounded with largest remainders; if a level runs short, the rest is filled from the other allowed levels |
| `numerical` | include / exclude / only | both | as in quizgen |
| `sources` | set ⊆ {quiz, knowledge_check} | both | |
| `time_limit_minutes` | int or null | both | null = unlimited |
| `pass_percent` | int 1–100 | both | passed ⇔ score ≥ ⌈pass% × max_score / 100⌉ (rounded up, integer arithmetic, §7) |
| `score_floor` | `per_question` / `exam` | both | D21, §7 |
| `feedback_level` | see §8 | both | level after the first *N* attempts |
| `full_detail_attempts` | int ≥ 0 | both | the first *N* attempts of this student on this profile get `full` (D14) |
| `practice_limit` | int ≥ 0 | practice | 0 = unlimited (D22) |
| `max_retries` | int ≥ 0 | real | real attempts allowed = 1 + max_retries + grants |
| `cooldown_hours` | number ≥ 0 | real | minimum time from the end of one real attempt to the start of the next |
| `prerequisite_practice_profile_id` | practice profile id or null | real | the practice profile on which the two settings below are counted (D32) |
| `min_practice_attempts` | int ≥ 0 | real | submitted, non-void attempts needed on the prerequisite profile (D23) |
| `require_practice_pass` | bool | real | at least one passed, non-void attempt on the prerequisite profile is needed |
| `lock_after_pass` | bool, default true | real | no real attempt after a pass (D13) |

**Validation rules** (pydantic, besides the types above):

- `per_area_counts` and `difficulty_mix` are mutually exclusive. Combining
  per-area and per-difficulty quotas is out of scope for v1.
- `per_area_counts` keys must be known area ids, and a subset of `areas`
  when `areas` is non-empty. Each count is ≥ 1.
- `difficulty_mix` keys must be a subset of `difficulties`, and the percents
  are integers that sum to 100.
- `difficulties` and `sources` are non-empty.
- A profile's `kind` is fixed when it is created. Settings of the other
  kind must keep their defaults (`practice_limit` is practice-only;
  `max_retries`, `cooldown_hours`, the prerequisite and practice-minimum
  settings and `lock_after_pass` are real-only).
- Set-valued settings are stored in a canonical order, so equal profiles
  serialise to identical JSON.
- Unknown area ids are checked against the active bank: in
  `per_area_counts` they block saving, in `areas` they only warn (they
  match nothing).
- `prerequisite_practice_profile_id` is required when
  `min_practice_attempts > 0` or `require_practice_pass` is true, and must
  name a practice profile that is not archived. The editor warns when the
  prerequisite profile is not resolved for some of the students the real
  profile is assigned to, since those students could not meet the minimum
  without an extra assignment.

The editor shows a live **pool check**: how many bank questions match the
filters, per area and per difficulty. It also warns when the profile cannot
be satisfied, for example when `question_count` > pool or a per-area count
exceeds that area's pool. A profile that cannot be satisfied by the active
bank cannot be saved. Activating a new bank version that would make an
assigned or default profile unsatisfiable shows those profiles and needs a
second confirmation; the dashboard then flags them (§10.1).

Profiles in use are not deleted. They are archived, so they can no longer be
assigned, but past attempts still show their name. A profile that is still
assigned, is a default profile, or is the prerequisite of a non-archived
real profile, cannot be archived: the editor lists where it is used.

### 6.2 Assignment and resolution

An **assignment** links a profile to a scope, `student` or `group`, for one
kind, `practice` or `real`. It can carry an optional exam window
(`opens_at`, `closes_at`), which only matters for real exams.

The profile a student gets for a given kind is resolved in this order:

1. The student's own assignment for that kind.
2. Otherwise a group assignment for that kind. If several of the student's
   groups have one, the most recently created assignment wins (ties on
   `created_at` go to the higher id), and the admin student page and the
   dashboard flag the conflict (decided, Q3). A conflict is only reported
   when no student assignment exists. The admin resolves it with a
   student-level assignment.
3. Otherwise the global default profile for that kind (*Admin → Settings*).

**Bulk assignment** works two ways (D17). From the group page, the admin
assigns to a group. From the student list, the admin filters, ticks students
and chooses *Assign practice/real profile…*, which creates student
assignments. Bulk actions on a selection also cover: add to group or remove
from group, grant extra attempts, approve, disable, reset passwords
(the resulting temporary passwords are offered as a CSV for printing), and
**delete** (D34).

**Bulk delete** applies the GDPR delete of §9 to every selected student in
one transaction. The group page offers the same for all members of a group
("delete all students in this group"); the group itself is kept. The
confirmation page shows the number of students and attempts that will be
removed, and suggests running a backup first only as a safety copy (the
README notes that backups then still hold the data, §9). The admin must
type the number of students to confirm. Admin accounts are never included
in a bulk delete. One audit row is written per deleted student, plus one
for the bulk action.

Self-registered students with no assignment get the defaults. That is the
"default exam" in the requirements.

### 6.3 Question draw

`selection.draw(bank, profile, history, rng) -> list[question_id]`:

1. **Pool.** Filter the bank by areas, difficulties, numerical and sources.
2. **Exclusions** (D12, D33). For a real attempt, remove every question
   whose key the student may know. A question is **known** when it
   appeared in any practice attempt, or in a real attempt whose stored
   feedback level is `full` (the student was shown the key, D33). This
   holds whatever the bank version, and includes void attempts, because
   voiding does not unsee a question. An admin who later raises an attempt
   to `full` (§8) makes its questions known for the next draw. Then
   prefer questions the student has not seen in earlier real attempts. If the
   pool falls short, the questions seen least recently in real attempts
   (without their key) are added back. If it is still short, known
   questions fill the gap (see "Shortfall" below).
   For a practice attempt, prefer questions the student has not seen in
   earlier practice attempts. A practice draw never removes questions because
   they appeared in a real exam.
3. **Quota.** With `per_area_counts`, draw each area independently.
   Otherwise, with `difficulty_mix`, draw per difficulty (largest-remainder
   rounding; ties go to the easier level). A level is *short* only when its
   whole pool, known questions included, is below its quota; the gap then
   comes from every allowed level. A level with enough questions but too
   few unknown ones reuses known questions inside the level first.
   Otherwise draw uniformly. Exposure times in step 2 are attempt start
   times.
4. **Order.** Sort by book (area) order and then by id, as quizgen does.
   Shuffle each question's statements with the attempt's seed and show the
   first `statements_per_question`. If none of those is correct, the question
   could earn no points, so shuffle again until one is.

**Shortfall (decided, Q4).** The rule in step 2 can run out of questions:
unlimited practice on a narrow profile eventually shows a student every
question. When the real pool, after removing known questions, is
smaller than needed, the real exam **still starts**:

- The gap is filled with known questions in order of the fewest
  exposures (the number of attempts, practice or real with the key shown,
  that contained the question), then the oldest last exposure, then at
  random. With quotas (step 3), the fill is done inside each area or
  difficulty bucket.
- The attempt records `reused_known_questions` (a count). Each reused
  item has `reused_known = 1`, and the admin review marks those
  items.
- Admins see the count in the attempt list, on the student page and as a
  dashboard notice. The student sees nothing.
- The profile editor warns in advance. When a real profile is saved, the
  app takes its prerequisite practice profile (§6.1), or the default
  practice profile if none is named, and compares
  `real pool − practice_limit × practice size` with the real size. With
  unlimited practice, the warning is always shown. If the real profile
  allows retries and gives `full` feedback to any real attempt, the
  warning also counts the retries' questions as known.

The seed is stored on the attempt, so the draw can be reproduced in an
investigation. It is 63 bits (`secrets.randbits(63)`), because SQLite's
INTEGER is a signed 64-bit value and a 64-bit seed ≥ 2^63 would overflow.
The draw is reproducible only together with the exposure history that was
the input; the attempt therefore also stores the drawn ids, which is what
an investigation actually reads.

### 6.4 Eligibility

`eligibility.check(student, kind, now) -> Allowed | Blocked(reason, until?)`
is evaluated on the student dashboard and again inside the *start*
transaction, so two browser tabs cannot both start an attempt.

| Check | Practice | Real |
|---|---|---|
| Account active, password not pending a change | ✓ | ✓ |
| A resolved profile exists and the active bank satisfies it | ✓ | ✓ |
| No attempt of **any** kind in progress (D28; offer *Resume*, or for an open practice attempt before a real exam *Submit practice and start*, §6.6) | ✓ | ✓ |
| Attempts used < limit + grants (void attempts do not count) | `practice_limit` (0 = ∞) | 1 + `max_retries` |
| Not passed already | — | if `lock_after_pass` |
| Cooldown elapsed since the last real submission | — | ✓ |
| Inside the assignment's window | — | if a window is set |
| Practice minimum met (count, or count plus a pass) | — | ✓ |

**Row details.** An in-progress attempt counts as used. The window is open
for `opens_at ≤ now < closes_at`. The cooldown runs from the latest
non-void real submission on the profile. The practice minimum counts only
submitted attempts, so an open one does not help. `unclaimed`, `pending`
and `disabled` accounts are all "not active".

**Counting scope.** Every count above is per (student, profile): attempts
used, grants, "passed already" and the last real submission for the
cooldown. A student who is moved to a different real profile starts afresh
on it; an admin who wants otherwise keeps the same profile and changes its
assignment (decided, Q14). Grants (§9 `grant_`) are tied to one profile.
The practice minimum counts submitted, non-void attempts on the real
profile's prerequisite practice profile (D32), so it does not change when
the student's group or practice assignment changes. The student page shows
the counts.

The dashboard shows *why* the student is blocked and, where it applies,
*until when*: "Next attempt possible from 2026-12-10 14:00",
"2 of 3 attempts used", "Complete 1 more practice exam first".

Starting a real exam needs a confirmation step that states that the attempt
counts and gives the time limit. When the window closes before the limit
would run out, the deadline is `closes_at` (D29), and the confirmation
states the shorter time ("The window closes at 14:00: you will have 23
minutes, not 45").

### 6.5 Taking the exam

- **Page.** One question per page: the title, the scenario, the conventions
  box if any, the statements with checkboxes labelled from A, and a
  *Flag for review* toggle. Below it are *Previous / Next* and a question
  grid (numbered tiles showing unanswered / answered / flagged). The header
  shows the remaining time when there is a limit.
- **Autosave.** Each checkbox or flag change sends an HTMX `POST` of that
  item's whole selection (a bitmask, not a toggle), so a retried or
  duplicated request is harmless. The server rejects writes to an
  attempt that is not in progress or is past its deadline, and the client
  then reloads to the result. Writes arriving up to 5 s after the deadline
  are still accepted (network grace), but only while the attempt is still
  `in_progress`; the lazy grade (§6.6) and the sweeper both wait for the
  grace to pass before grading. The displayed timer is not extended. A small
  "saved ✓ / saving… / offline" indicator shows the save state. If an
  autosave fails, the page keeps its state and retries, and *Next* does not
  move on until the save has gone through.
- **Answer state.** An item counts as *answered* if at least one statement
  is marked. Marking none is allowed and scores 0 on that question.
- **Timer.** The server is the authority:
  `deadline = min(started_at + limit, closes_at)` (D29), where a missing
  limit or window drops out of the `min`. It is stored on the attempt at
  start.
  The page counts down from the server's `remaining_seconds`, which every
  response refreshes, so clock skew on the student's machine does not
  matter. At 0 the page submits. The sweeper is the backstop.
- **Resume.** Logging in again, or using another browser, brings the
  student to the same attempt at the first unanswered question with every
  saved mark. The timer keeps running while the student is away.
- **Submit.** A review page lists unanswered and flagged questions before
  the final confirmation. After submission the attempt is read-only, and the
  student lands on the result page (§8).
- **Leak control.** No exam page contains correct flags, explanations or
  question ids beyond the attempt-local position. Right-click and copy are
  **not** blocked: it would be theatre on a LAN where students own the
  machines.

### 6.6 Attempt states

```
in_progress ──submit (student)──▶ submitted
     │       ──deadline (sweeper / next request)──▶ submitted (reason=timeout)
     │       ──admin "force submit"──▶ submitted (reason=admin)
     └──────────────── admin void ───────────────▶ void
submitted ──admin void──▶ void            (void is terminal; it records who and why)
```

- The sweeper runs every 30 s, in a worker thread (§3). It grades every
  `in_progress` attempt whose deadline plus the 5 s grace (§6.5) has
  passed, deletes expired sessions and deletes `login_failure` rows older
  than one day. Any request that touches an expired attempt also grades it
  on the spot, so a sweeper delay is never visible. Grading runs in a
  `BEGIN IMMEDIATE` transaction that re-reads the status, so the sweeper and
  a request racing on the same attempt grade it once.
- An attempt with no time limit stays `in_progress` until the student
  submits it, the assignment's window closes (`closes_at` is then stored as
  its deadline, D29), or an admin force-submits or voids it (D20). An
  untimed attempt with no window is listed on the admin dashboard once it
  has been open for more than 24 hours.
- Because of D28, an open practice attempt blocks the real exam. The
  dashboard says so and links to it. When every other real-exam check
  passes, the real card still offers *Start*. Its confirmation page names
  the open practice attempt and offers **Submit practice and start the
  real exam** (Q11). That one action, in one `BEGIN IMMEDIATE` transaction,
  grades the practice attempt with `submit_reason = student`, checks
  eligibility again and starts the real attempt. The practice result stays
  available under *My results*; the student is not sent to it, so the key
  is not on screen while the real exam runs. A timed practice attempt is
  handled the same way. An open **real** attempt is never submitted on the
  student's behalf.
- A **void** attempt is kept for the record and shown struck through, but
  it does not count towards limits, statistics or pass status. Voiding a
  passed real attempt therefore removes the pass.

## 7. Grading

For each question *q*, with *c* = correct statements marked and
*w* = wrong (false) statements marked:

```
raw_q   = c − 2·w
max_q   = number of correct statements shown (1..5)

score_floor = per_question:   score = Σ max(0, raw_q)
score_floor = exam:           score = max(0, Σ raw_q)

max_score = Σ max_q
percent   = 100 · score / max_score   (shown rounded down to one decimal)
threshold = (pass_percent · max_score + 99) // 100     -- integer ceiling
passed    = score ≥ threshold
```

Statements left unmarked score 0 whether they are true or false, matching
the knowledge-check rules. The pass threshold rounds **up**, so "70 %" means
at least 70 %. For example, 70 % of 43 points is 30.1, so the threshold is
31 (decided, Q2), and 70 % of 10 is exactly 7. The threshold is computed
with integers only. `pass_percent` is an integer, so no float can land a
hair above a whole number and push the threshold up by one.

**Displayed percent.** Percentages are shown **rounded down** to one
decimal, computed as `(1000 · score // max_score) / 10`. Ordinary rounding
could show a failing score as the pass mark: with 203 points and a 70 %
pass mark, the threshold is 143, and 142 points fails at 69.95 %, which
would round to "70.0 %". Rounded down it shows "69.9 %". A fail therefore
always shows below the pass mark. The
same rule applies to area percentages, group averages and reports. The
stored `percent` keeps full precision.

`quizgen.py` changes to the same rule in its key, both the calculation and
the "rounded down" sentence, so the two tools agree. Its current
`int(max_points * 0.7)` is a float calculation and is already wrong for some
totals: for 90 points it gives 62, not 63, because `90 * 0.7` is
62.99999999999999. The fix replaces `PASS_FRACTION = 0.7` with
`PASS_PERCENT = 70` and the same integer ceiling. That change is in
workplan MQ2, right after the conventions move, so that the quizgen golden
files change only once and on purpose.

**Per-question points in `exam` floor mode.** With `score_floor = exam`, a
question's contribution is `raw_q`, which can be negative. Wherever points
per question are shown (the `per_question` and `full` levels, the admin
review, reports), they show `raw_q` in exam mode and `max(0, raw_q)` in
per-question mode, so that the shown points always add up to the total
before the exam floor. `attempt_item.score` stores that shown value.

**Per-area result.** For each area,
`area_percent = Σ max(0, raw_q) / Σ max_q` over that area's questions. The
per-question floor is used even in `exam` floor mode, so that one disastrous
question does not hide strength elsewhere in the area. An area is **weak**
when `area_percent < pass_percent`.

Grading is a pure function of the attempt's item snapshots and the stored
profile, and it is idempotent. The result is stored on the attempt (score,
max, percent, passed, per-area JSON).

## 8. Feedback to students

Feedback levels, from most to least detailed:

| Level | Student sees after submission |
|---|---|
| `full` | Score, %, pass/fail, the per-area table, and for each question the statements with the student's marks, the correct flags, points, the explanations, the note and book chapters |
| `per_question` | Score, %, pass/fail, the per-area table, and points per question (out of max) with the question text, but **not** which statements were true |
| `per_area` | Score, %, pass/fail and the per-area table |
| `pass_fail` | Pass or fail. On a fail, the weak areas, each with the book chapters to re-read (D15) |

The level for an attempt is fixed when it is submitted. It is `full` if this
is the student's attempt number ≤ `full_detail_attempts` on this profile
(void attempts are not counted), and otherwise the profile's
`feedback_level`. The level is stored on the attempt, so a later profile
change does not reveal more for old attempts. An admin can raise an
attempt's level by hand, and the change is audited. A real attempt at
`full` makes its questions *known* for later real draws (D33, §6.3), and
the raise dialog says so.

**Book chapters (decided, Q5: label from the path plus a link).** For each
weak area, the app collects the `book_refs` of that area's questions where
the student scored below `max_q`, de-duplicates them and keeps book order.

- **Label.** Each ref is a path such as
  `01-foundation/01-before-the-exchange-how-companies-raise-capital.md`.
  It is shown as "Part 1 · Ch. 01: Before the exchange how companies
  raise capital": the part number comes from the directory prefix, the
  chapter number from the file prefix, and the rest of the slug is
  de-hyphenated with the first letter capitalised. Nothing has to be
  maintained, and the titles are recognisable though not exact.
- **Link.** If the *Book link template* setting (§11) is non-empty, each
  label becomes a link that opens in a new tab. The template has the
  placeholders `{path}` (the ref as is), `{dir}`, `{stem}` (file name
  without `.md`) and `{html}` (`{dir}/{stem}.html`). Examples:
  - The Markdown sources on GitHub, which work today:
    `https://github.com/johan162/EduMatcher/blob/develop/docs-exchange-intro/src/{path}`.
  - A future HTML edition: `https://…/book/{html}`.

  The template is validated on save: it must be `http(s)://` and may contain
  only known placeholders. An empty template means plain-text labels.
- The same labels and links appear in the `full` review next to each
  question and in the printable student report.

**Student history** (*My results*) lists every attempt, practice and real,
with date, profile, kind, score/% (when the level allows more than
pass/fail), pass/fail, the time used, and a link to the result page at its
stored level. Real attempts are clearly marked as counted. Void attempts are
shown as void.

### 8.1 Comparison with others (decided, Q7)

The admin setting *Show students a comparison* (§11) has three values:

| Value | Student sees on a result page |
|---|---|
| `none` (default) | nothing |
| `group_average` | "Group average: 68.4 %" next to their own % |
| `percentile` | "You scored better than 64 % of your group" |

- **Cohort.** Other students' attempts on the **same profile and kind**.
  Each student contributes only their latest submitted, non-void attempt.
  Profiles are normally per course, so the "group" is the students who sat
  the same exam, whichever admin group they are in.
- **Privacy.** The comparison is hidden unless the cohort has at least 5
  *other* students, and the page then says "not enough results yet". No
  ranks and no names are ever shown.
- **Live values.** The figures are computed when the page is viewed, not
  stored, so they change as more students finish.
- **Feedback level wins.** A `pass_fail` attempt never shows a comparison,
  because the comparison would reveal the student's own score band.

## 9. Data model (SQLite)

`SCHEMA_VERSION = 1`, stored in `meta`. The server refuses to start against a
different version. There is no migration code (project rule); a schema
change bumps the version.

```sql
meta(key TEXT PRIMARY KEY, value TEXT)                 -- schema_version, created_at
setting(key TEXT PRIMARY KEY, value TEXT)              -- JSON values, see §11

user(id INTEGER PK, email TEXT UNIQUE COLLATE NOCASE, name TEXT,
     role TEXT CHECK(role IN ('admin','student')),
     status TEXT CHECK(status IN ('unclaimed','pending','active','disabled')),
     password_hash TEXT, must_change_password INT, claim_code_hash TEXT,
     theme TEXT CHECK(theme IN ('system','light','dark')),   -- NULL = never chose
     font_size TEXT CHECK(font_size IN ('XS','S','M','L','XL','XXL','XXXL')),
     created_at TEXT,
     created_by INT REFERENCES user(id) ON DELETE SET NULL,
     last_login_at TEXT)
session(token_hash TEXT PK,
        user_id INT NOT NULL REFERENCES user(id) ON DELETE CASCADE,
        csrf TEXT, created_at TEXT, last_seen_at TEXT, expires_at TEXT)
login_failure(id INTEGER PK, email TEXT, ip TEXT, at TEXT)

grp(id INTEGER PK, name TEXT UNIQUE COLLATE NOCASE, description TEXT,
    reg_code TEXT UNIQUE COLLATE NOCASE)
grp_member(grp_id INT REFERENCES grp(id) ON DELETE CASCADE,
           user_id INT REFERENCES user(id) ON DELETE CASCADE,
           PRIMARY KEY(grp_id, user_id))

bank_version(id INTEGER PK, sha256 TEXT UNIQUE, book_version TEXT,
             questions_json TEXT, answers_json TEXT, n_questions INT,
             active INT,
             uploaded_by INT REFERENCES user(id) ON DELETE SET NULL,
             uploaded_at TEXT)
profile(id INTEGER PK, name TEXT UNIQUE,
        kind TEXT CHECK(kind IN ('practice','real')), settings_json TEXT,
        archived INT, created_at TEXT, updated_at TEXT)
assignment(id INTEGER PK, scope TEXT CHECK(scope IN ('student','group')),
           target_id INT,       -- user.id or grp.id: no FK, see below
           kind TEXT CHECK(kind IN ('practice','real')),
           profile_id INT NOT NULL REFERENCES profile(id),
           opens_at TEXT, closes_at TEXT, created_by INT, created_at TEXT,
           UNIQUE(scope, target_id, kind))
grant_(id INTEGER PK,
       user_id INT NOT NULL REFERENCES user(id) ON DELETE CASCADE,
       kind TEXT, profile_id INT NOT NULL REFERENCES profile(id), extra INT,
       reason TEXT, granted_by INT, granted_at TEXT)

attempt(id INTEGER PK,
        user_id INT NOT NULL REFERENCES user(id) ON DELETE CASCADE,
        kind TEXT CHECK(kind IN ('practice','real')),
        profile_id INT NOT NULL REFERENCES profile(id),
        profile_json TEXT,
        bank_version_id INT NOT NULL REFERENCES bank_version(id),
        seed INT,               -- 63-bit, §6.3
        status TEXT CHECK(status IN ('in_progress','submitted','void')),
        started_at TEXT, deadline_at TEXT, submitted_at TEXT,
        submit_reason TEXT CHECK(submit_reason IN ('student','timeout','admin')),
        score INT, max_score INT, percent REAL,
        passed INT, area_json TEXT, feedback_level TEXT,
        reused_known_questions INT DEFAULT 0,
        voided_by INT, voided_at TEXT, void_reason TEXT)
attempt_item(attempt_id INT REFERENCES attempt(id) ON DELETE CASCADE,
             pos INT, question_id TEXT, snapshot_json TEXT,
             selected INT,      -- bitmask over displayed letters A..E
             flagged INT, raw INT,
             score INT,         -- points as shown, §7
             max_points INT,
             reused_known INT DEFAULT 0,
             PRIMARY KEY(attempt_id, pos))

audit(id INTEGER PK, at TEXT, actor_id INT, action TEXT, target TEXT,
      detail_json TEXT)
```

`audit.actor_id`, `assignment.created_by`, `grant_.granted_by` and
`attempt.voided_by` deliberately have no foreign key: they must survive the
deletion of the admin they name. (`user.created_by` and
`bank_version.uploaded_by` have one, with `ON DELETE SET NULL`.)

The sketch above shows columns and keys. The DDL in `db.py` adds to it:
every table is `STRICT` (SQLite ≥ 3.37), columns are `NOT NULL` wherever a
value is always present, booleans are `0`/`1` with a `CHECK`, an active or
pending account must have a password hash and an unclaimed one must not, a
window must open before it closes, and a submitted or void attempt must
have its timestamp. Times are fixed-width text
(`2026-12-10T09:00:00.000000Z`), so they compare and sort as strings.
`assignment.target_id` points at a user or a group depending on `scope`, so
it cannot have a foreign key either. Deleting a user or a group therefore
deletes its assignments explicitly, in the same transaction.

Indexes: `attempt(user_id, kind, status)`, `attempt(profile_id, status)`,
`attempt_item(question_id)`, `session(user_id)`,
`login_failure(email, ip, at)`, `login_failure(email, at)`,
`login_failure(ip, at)`, `audit(at)`, `grp_member(user_id)` and
`grant_(user_id, profile_id)` (the last two for cascades and eligibility).
A second partial unique index, `one_active_bank ON bank_version(active)
WHERE active = 1`, makes "exactly one active bank version" a database rule.
Times are stored as ISO-8601 UTC and
displayed in the time zone set in *Admin → Settings* (§11).

A partial unique index enforces **one in-progress attempt per student, of
any kind** (D28):
`CREATE UNIQUE INDEX one_open ON attempt(user_id) WHERE status='in_progress'`.

**Deleting a student** (GDPR) removes, in one transaction, the user, their
sessions, memberships, assignments and grants, and their attempts with
their items (the foreign keys cascade all but the assignments). It also
deletes their `login_failure` rows and scrubs the audit log: every row
whose target or detail names the student (created, imported, approved,
reset, grants, voids) has the e-mail and name replaced by
`deleted:<12 hex>`, a keyed hash (HMAC with `secret.key`) of the e-mail.
Rows written by miquiz hold ids only and never an e-mail or a name; the
page looks the labels up live ("deleted user #42" afterwards), and the scrub
is a second line of defence for text typed into a detail by older code. A
new audit row records the deletion in the same form.
Statistics computed afterwards no longer include that student. Backups
taken before the deletion still contain the data; the README says so, and
says how long backups should be kept.

## 10. Admin interface

Navigation: **Dashboard · Students · Groups · Profiles · Attempts ·
Statistics · Reports · Question bank · Settings · Admins · Audit log**.

### 10.1 Pages

- **Dashboard.** Counts (active students, pending approvals, attempts in
  progress, attempts today), alerts (pending approvals, no active bank,
  profiles the active bank cannot satisfy, recent real attempts with reused
  known questions, group assignment conflicts, untimed attempts open for
  more than 24 h, time zone not yet confirmed (§11)), and the latest
  submissions.
- **Students.** A filterable, sortable table (name, e-mail, groups, status,
  real result, attempts used), paged 50 at a time. Row checkboxes drive the
  bulk actions of §6.2. The detail page shows the profile, groups,
  resolved profiles with their origin (student/group/default), the
  eligibility status and why, the attempt history, grants, reset password,
  regenerate claim code (while unclaimed), clear login lockout,
  disable/enable and delete. Pages for *Add student* and *Import CSV*
  (preview, then confirm). Bulk delete of a selection (§6.2).
- **Groups.** Create, rename, delete (§5.5), set/regenerate/clear the
  registration code, list members, add or remove members, assign
  practice and real profiles with an optional window, and delete all
  member students (§6.2).
- **Profiles.** List (kind, assigned-to counts, archived) and an editor
  with the live pool check (§6.1). Two profiles are marked as the defaults.
- **Attempts.** A filterable list (student, group, profile, kind, status,
  date). Each attempt opens a full review with marks against the key,
  regardless of the student's level. The actions are *Force submit*,
  *Void* (a reason is required) and *Raise feedback level*.
- **Question bank.** Versions, with active flag, book version, counts and
  uploader. Upload form (validation errors listed per rule and question
  id), *Activate* (with the profile check of §6.1), and a read-only browser
  of the bank (filters by area, difficulty and source) for checking
  content, showing the key and explanations to admins.
- **Settings.** §11.
- **Admins.** List, add (name, e-mail, temporary password), reset, disable.
  An admin cannot disable themselves or the last remaining admin.
- **Audit log.** Paged, filterable by actor, action and date.

### 10.2 Statistics

Filters: profile, kind (default *real*; practice can be included), group,
and date range. Void attempts are always excluded.

- **Summary:** attempts, unique students, pass rate, mean/median %, and the
  mean time used.
- **Score distribution:** a histogram of % in 5 % bins, with the pass line
  marked.
- **Per area:** mean area-% and the share of students weak in each area.
- **Item analysis**, per `question_id`:
  - *n*, the number of times it was drawn.
  - *Facility* = mean(score_q / max_q).
  - *Discrimination* = the point-biserial correlation between score_q/max_q
    and the attempt's percent, excluding that item.
  - *Per statement*: the share who marked it of the students who saw it,
    with its correct flag. A true statement that few mark, or a false one that many mark,
    shows up here, which is the signal for a wrong key.

  Questions with low facility or negative discrimination are flagged. Rows
  link to the bank browser. The bank version is shown when the item was
  answered under more than one version.
- **Student progress:** for a group, a matrix of students × (practice
  count, best practice %, real attempts, real result).

### 10.3 Charts

Charts are server-rendered inline SVG (histogram, horizontal bars per area,
small multiples), built by a small `charts.py` helper. Their colours come
from the theme's CSS custom properties, so they follow dark and light
automatically and print cleanly. There is no JavaScript chart library and no
CDN.

### 10.4 Reports and exports

- **CSV** (UTF-8 with a BOM so Excel opens it correctly; `,` delimiter, or
  `;` as a setting):
  - `attempts.csv`: one row per attempt, with per-area percentages as
    columns.
  - `students.csv`: one row per student, with status, groups, attempt
    counts, best practice result and real result.
  - `items.csv`: the item analysis.
  - `passwords.csv`: from a bulk reset only, shown once.
- **Printable reports** use a `print.css` (A4, light theme forced, no
  navigation). The browser's *Print → Save as PDF* produces the PDF, so no
  server-side PDF library is needed.
  - **Group/profile report:** summary, distribution, per-area table and the
    student results table.
  - **Student report:** details, every attempt and the per-area results of
    the latest real attempt, with weak areas and chapters.
- **Certificate** for each passed, non-void real attempt: the student's name,
  the profile name, the date, the score % and a certificate id (attempt id
  plus the first 10 base32 characters of an HMAC-SHA256 over the attempt id,
  keyed with `secret.key`). The id lets an admin check a printed certificate
  under *Attempts → Verify certificate*, which also shows the attempt so
  the printed name and score can be compared. Students can print their own
  certificate from *My results*. Ids stay valid only as long as
  `secret.key` does, which is why the backup includes it (§12.3).

### 10.5 How the admin pages behave (as built, MQ6)

- **Routes.** `/admin` (dashboard), `/admin/students` (query `q`, `status`,
  `group` = id or `none`, `sort`, `dir`, `page`), `/admin/students/new`,
  `/admin/students/import` and `/import/confirm`, `/admin/students/{id}`
  with POST `disable`, `enable`, `approve`, `reset`, `claim-code`,
  `clear-lockout` and `delete` (GET shows the impact), `/admin/students/bulk`
  and `/bulk/delete`, `/admin/groups` with `new`, `{id}`, `rename`, `code`,
  `members`, `delete` and `delete-students`, `/admin/admins` with `new`,
  `{id}/reset|disable|enable`, `/admin/audit` (read only) and
  `POST /admin/download/{token}`. A student id on an admin route, an admin
  id on a student route, and a non-numeric or oversized id are all 404.
- **After a change** the admin is redirected and sees a one-time message.
  The message travels in a signed, short-lived cookie (`miquiz_flash`, HMAC
  with `secret.key`, five minutes), which the next page shows and deletes.
  A **secret** (claim code, temporary password) is never put in it: the
  request that makes it answers with the page that shows it, `no-store`.
- **Bulk lists are one-time downloads.** The CSV of claim codes or temporary
  passwords is held in memory for ten minutes under an unguessable token,
  only for the admin who made it, and taken by a `POST` (a link prefetch or
  a reload must not use it up). Nothing is written to disk.
- **CSV import** is two steps. The preview reads and classifies the file
  and stores the bytes in memory under a token owned by the admin; the
  confirm re-reads them and classifies every row again *inside the write
  transaction*, so a student added in the meantime counts as existing.
- **Bulk reset** hashes the passwords before it opens the write
  transaction (about 50 ms each), then writes them all in one short one, so
  300 resets never hold the database for 15 s.
- **Typed-count deletes.** The confirmation page carries the ids and the
  count it counted. The server counts again, and the request must contain
  the same number three times (what was typed, the form's `expected`, the
  recount). Admins are never deleted by a student action.
- **Select all matching.** On a list of more than one page the admin can
  apply a bulk action to every student the filters match, not only the page.
  The server runs the filter itself; the ids are not trusted. Starlette's
  1,000-field form limit is raised to 40,000 on the two bulk routes.
- **Dashboard alerts** link to the page that fixes them only when that page
  exists, so MQ6 shows no dead link to the bank or settings pages. The
  later alerts of §10.1 (profile problems, reused known questions, group
  conflicts, long-open untimed attempts) arrive with MQ8 and MQ11.
- **Times** on these pages are in the school time zone (§11), `UTC` until
  one is saved; the audit filters read `YYYY-MM-DD` in that zone, with
  "to" meaning the end of that day.

## 11. Settings (*Admin → Settings*)

| Setting | Default |
|---|---|
| Self-registration enabled | off |
| Require registration code | on |
| E-mail domain allow-list | empty (any domain) |
| Require admin approval | off |
| Require claim code for imported/added students (D30) | on |
| Default group for self-registered students without a code | none |
| Default practice profile / default real profile | none until set. Students with no resolved profile see "no exam assigned" |
| Session idle timeout / max lifetime | 12 h / 7 d |
| Time zone (IANA name, e.g. `Europe/Stockholm`) | `UTC`, flagged on the dashboard until an admin saves it |
| CSV delimiter | `,` |
| Institution name (shown on reports and certificates) | "" |
| Privacy notice (D34): Markdown text shown on */register* and the claim form, and linked from the footer | "" (nothing shown) |
| Book link template for chapter references (§8) | empty (plain labels) |
| Show students a comparison: `none` / `group_average` / `percentile` (§8.1) | `none` |
| Dashboard numbers: `standard` / `nixie` (§13) | `standard` |

**Time zone.** The server's own zone is not used: inside the container it
is UTC, and exam windows typed in by a teacher would be off by an hour or
two. Every date/time an admin enters (windows, statistics date ranges) is
read in the configured zone and stored as UTC with `zoneinfo`, and every
date/time input shows the zone name next to it. Changing the zone changes
how stored times are shown, not the stored instants. A test covers a
window that crosses a daylight-saving change.

Server-level settings, such as the bind address, port, data directory and
`cookie_secure`, live in `miquiz.toml` (or environment variables, §12.1) and
not in the database.

## 12. Deployment and operations

### 12.1 Data directory

All persistent state lives in one **data directory**. Nothing the app writes
goes anywhere else, which is what makes the container mount (§12.3) a single
directory.

```
<data-dir>/
  miquiz.toml        server config; written with defaults by init, editable
  miquiz.db          SQLite database (+ miquiz.db-wal, miquiz.db-shm while running)
  secret.key         session/HMAC secret, mode 0600
  backups/           default target of `miquiz-admin backup`, mode 0700
    miquiz-<UTC timestamp>/   miquiz.db + secret.key + miquiz.toml
  imports/           optional drop folder for CLI bank import (§12.3), mode 0700
```

- **Location.** Resolved as `--data-dir` (CLI), then `MIQUIZ_DATA_DIR`
  (environment), then `./miquiz-data`. In the container image
  `MIQUIZ_DATA_DIR=/data`. Every path in the layout above is relative to the
  data directory and is not configured separately.
- **Config precedence.** CLI flag > environment variable > `miquiz.toml` >
  built-in default. The environment variables are `MIQUIZ_BIND`,
  `MIQUIZ_PORT`, `MIQUIZ_COOKIE_SECURE` and `MIQUIZ_FORWARDED_ALLOW_IPS`, so a
  container can be configured from its compose file without editing the TOML.
- **Init.** `miquiz-admin init` creates the layout: schema, `secret.key`,
  a default `miquiz.toml`, and the two subdirectories. It refuses to
  overwrite an existing database. It keeps an existing `secret.key` or
  `miquiz.toml` and creates only what is missing. `miquiz-srv
  --init-if-missing` runs the same init on start when `miquiz.db` does not
  exist and otherwise does nothing; the container uses it (§12.3). The
  trigger is the missing database, not an empty directory, because a fresh
  host directory often holds files such as `.DS_Store` or `lost+found`. It
  refuses when the directory has a `secret.key` but no `miquiz.db`: that
  looks like a lost or half-finished restore, and starting empty would hide
  it.
- **Startup checks.** The server refuses to start, with one clear message,
  when the data directory is missing or not writable by the process UID
  (the message names the UID and points at §12.3), when `miquiz.db` or
  `secret.key` is missing (without `--init-if-missing`), or when the schema
  version differs. The check writes and removes a probe file, since a
  permission check alone misses read-only mounts.
- **Filesystem.** SQLite in WAL mode needs a local filesystem with working
  file locks. The data directory must not be on NFS or SMB.

### 12.2 Native install

```bash
cd miquiz && poetry install
poetry run miquiz-admin init --data-dir /srv/miquiz                 # schema, secret key, miquiz.toml
poetry run miquiz-admin create-admin --data-dir /srv/miquiz --email t@school.se --name "Teacher"   # prompts for the password
poetry run miquiz-admin import-bank --data-dir /srv/miquiz questions.json answers.json --activate
poetry run miquiz-srv --data-dir /srv/miquiz                        # 0.0.0.0:8700 by default
```

`create-admin` and `reset-password` prompt for the password twice, without
echo. For scripts and the container smoke test they also accept
`--password-stdin`, which reads one line from standard input. A password is
never accepted as a command-line argument, because it would end up in the
shell history and the process list.

### 12.3 Container (Docker or Podman)

The repository ships `miquiz/Containerfile`, `miquiz/compose.yaml` and
`miquiz/compose.build.yaml`. All three work unchanged with Docker
(`docker build`, `docker compose`) and Podman (`podman build`,
`podman compose` / `podman-compose`), rootful or rootless. `Containerfile` is
the name both tools pick up by default.

- `compose.yaml` **pulls** the published image from GHCR (§12.4). This is
  the deployment file, and it is the only file a school needs.
- `compose.build.yaml` is an override for developers that adds `build: .`.
  `podman compose -f compose.yaml -f compose.build.yaml up --build` runs a
  locally built image instead.

**Image.**

- Two stages, both on `python:3.14-slim` (matching the repository's Python).
  The build stage installs a pinned Poetry, runs `poetry build` for the
  wheel and `poetry export` for a hash-pinned `requirements.txt` from
  `poetry.lock`. The runtime stage installs exactly those packages
  (`pip install --require-hashes`) and then the wheel with `--no-deps`, so
  the image matches the lock file and holds no Poetry, compiler or source
  tree. It is about 210 MB.
- **TLS-intercepting proxies.** `pip` in the build accepts an optional
  build secret `build_ca` (the proxy's CA bundle), mounted only while
  `pip` runs and never part of a layer. `make container-build` passes
  `$SSL_CERT_FILE`; CI passes nothing.
- Runs as a fixed non-root user, `miquiz`, UID/GID **10001**. The image
  creates `/data` owned by 10001, so a fresh named volume gets the right
  ownership automatically.
- `ENV MIQUIZ_DATA_DIR=/data MIQUIZ_BIND=0.0.0.0 PYTHONDONTWRITEBYTECODE=1
  PYTHONUNBUFFERED=1`, `EXPOSE 8700`, `VOLUME /data`. The wheel is
  installed with `pip install --compile`, so the bytecode exists in the
  image and Python never tries to write `__pycache__` to the read-only root
  filesystem.
- `CMD ["miquiz-srv", "--init-if-missing"]`. The first start on an empty
  mount creates the database; later starts just run.
- Health check: `python -m miquiz.healthcheck` (slim has no curl). It
  asks `/healthz` on the configured port and ignores proxy variables:
  Podman and a proxy-configured Docker pass the host's `http_proxy` into
  the container, and a request for the container itself must not go to a
  proxy. It is a module rather than a `python -c "…"` one-liner because a
  compose provider split the one-liner at its spaces. It is declared in
  `compose.yaml` as well as in the `Containerfile`, because Podman ignores
  `HEALTHCHECK` in OCI-format images (`make container-build` builds with
  `--format docker` under Podman, which keeps it).
- The `tzdata` Python package is a dependency, so `zoneinfo` works in the
  slim image. The display time zone is the app setting of §11; the
  container's own `TZ` does not matter, and it defaults to UTC.
- Labels: `org.opencontainers.image.title/version/revision/source`. The
  version is taken from `miquiz/pyproject.toml`. `source` points at the
  GitHub repository, which links the GHCR package to it.
- `.containerignore` is a whitelist: only `pyproject.toml`, `poetry.lock`,
  `README.md` and `src/` go to the build, and `answers.json`, `*.db`,
  `secret.key` and `claim-codes.csv` are excluded even inside `src/`. The
  answer key therefore can never be baked into an image. `.dockerignore`
  is an identical copy, because Docker reads only that name; a test keeps
  the two equal.

**`compose.yaml`** (one service):

```yaml
services:
  miquiz:
    image: ghcr.io/johan162/miquiz:${MIQUIZ_TAG:-latest}
    ports: ["${MIQUIZ_PORT:-8700}:8700"]
    volumes:
      - ${MIQUIZ_DATA:-./miquiz-data}:/data:Z
    environment:
      MIQUIZ_COOKIE_SECURE: "false"
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    restart: unless-stopped
    stop_grace_period: 15s
    healthcheck:
      test: ["CMD", "python", "-m", "miquiz.healthcheck"]
      interval: 30s
      timeout: 5s
      start_period: 10s
      retries: 3
```

- **The image tag** defaults to `latest`. For a course, pin a version
  (`MIQUIZ_TAG=1.0.0` in a `.env` file next to `compose.yaml`), so a
  `pull` in the middle of an exam period cannot change the app.
- **The default mount** is `./miquiz-data` next to `compose.yaml`. Setting
  `MIQUIZ_DATA=/srv/miquiz` points it at another host directory. The `:Z`
  suffix relabels the directory for SELinux (Fedora, RHEL). Docker and
  Podman ignore it on hosts without SELinux.
- **The root filesystem is read-only.** The app writes only to `/data` and
  `/tmp`, and an attempt to write anywhere else is a bug that this setting
  makes visible.

**Ownership of a bind-mounted directory.** The process runs as UID 10001, so
the host directory must be writable by that UID inside the container:

| Runtime | One-time preparation |
|---|---|
| Docker (rootful) | `mkdir miquiz-data && sudo chown 10001:10001 miquiz-data` |
| Podman rootless | `mkdir miquiz-data && podman unshare chown 10001:10001 miquiz-data` (maps to a subordinate UID on the host) |
| Podman rootless, files owned by you on the host | `podman run --userns=keep-id:uid=10001,gid=10001 ...` instead of the chown |
| Named volume (either runtime) | nothing: the volume inherits `/data`'s ownership from the image |

If this is skipped, the startup check of §12.1 stops the container with a
message naming the UID and this table.

**First run from the published image** (no checkout, no build):

```bash
mkdir miquiz && cd miquiz
curl -fsSLO https://raw.githubusercontent.com/johan162/EduMatcher/miquiz-v1.0.0/miquiz/compose.yaml
echo "MIQUIZ_TAG=1.0.0" > .env
mkdir miquiz-data && podman unshare chown 10001:10001 miquiz-data   # see the ownership table
podman compose up -d                            # or: docker compose up -d  (pulls from GHCR)
podman compose exec miquiz miquiz-admin create-admin --email t@school.se --name "Teacher"   # prompts
```

Without compose, a single command does the same:

```bash
podman run -d --name miquiz -p 8700:8700 \
  -v ./miquiz-data:/data:Z --read-only --tmpfs /tmp \
  ghcr.io/johan162/miquiz:1.0.0
```

The image is public, so `pull` needs no login.

The admin then logs in at `http://<host>:8700` and uploads the question bank
on *Admin → Question bank*. That is the preferred route, because the
plaintext answer key never touches the host filesystem. For a scripted
import, copy both files into `miquiz-data/imports/`, run
`podman compose exec miquiz miquiz-admin import-bank /data/imports/questions.json /data/imports/answers.json --activate`,
and then delete them.

**Operations.**

- **Backup.** Run `... exec miquiz miquiz-admin backup` while the container
  is up. It writes the directory `/data/backups/miquiz-<UTC timestamp>/`
  containing `miquiz.db` (made with SQLite's online backup API, then
  checked with `PRAGMA integrity_check`), `secret.key` and `miquiz.toml`.
  `secret.key` is needed because certificate ids are signed with it
  (§10.4); a restore without it invalidates every printed certificate and
  logs everyone out. The host then backs up `miquiz-data/backups/` by its
  usual means, and treats it as confidential like the database. Do not copy
  `miquiz.db` itself while the server runs: the WAL file makes such a copy
  unreliable. The copy in the backup is switched to rollback-journal mode, so
  it is one self-contained file. `miquiz-admin backup OUT` writes to the
  directory `OUT` instead (it must not exist yet). `--keep N` then deletes
  all but the newest *N* timestamped backups in `backups/`; other entries
  there are never touched.
- **Restore.** Stop the server or container. Move the current `miquiz.db`,
  `miquiz.db-wal` and `miquiz.db-shm` aside (do not leave a `-wal` file next
  to a restored database: SQLite would apply it). Copy `miquiz.db` and
  `secret.key` from the backup directory into the data directory, fix their
  ownership as in the table above, and start again. Sessions in the backup
  have usually expired, so users log in again. A test runs this procedure
  and checks that a certificate issued before the backup still verifies.
- **Stop and restart.** Uvicorn shuts down on SIGTERM and the WAL is
  checkpointed on exit. Attempts in progress survive a restart. Their
  deadlines are stored in the database, so the sweeper grades any that
  expired while the container was down, and students resume where they
  were.
- **Upgrade.** Set the new `MIQUIZ_TAG`, then run `podman compose pull`
  and `podman compose up -d`, which recreates the container; the data
  directory carries over. Run a backup first. If the new version has a different
  `SCHEMA_VERSION`, the server refuses to start (§9), and a database from
  the old version must be kept with the old image.
- **Logs** go to stdout/stderr, so `docker logs` / `podman logs` show them.
- **Single instance.** One container per data directory. The app is a
  single process (§3), and two containers on the same SQLite file are not
  supported.
- **Client addresses under rootless Podman.** With rootless Podman's
  default port forwarding, the app may see every request as coming from the
  same internal address. Login throttling is designed so that this does not
  lock a class out (§5.4), but per-IP figures in the audit log are then
  meaningless. Rootful Podman, Docker, or a reverse proxy with
  `forwarded_allow_ips` gives real client addresses.

### 12.4 Publishing the image to GHCR

The image is built and pushed by a new workflow,
`.github/workflows/publish-miquiz-image.yml`. It follows the pattern of the
existing `publish-images.yml`:

- One native build per architecture: amd64 on `ubuntu-24.04` and arm64 on
  `ubuntu-24.04-arm`, with no QEMU.
- Each build is pushed by digest. A merge job joins the two digests into one
  multi-arch manifest list and checks that there are exactly two.
- Login uses `GITHUB_TOKEN` with `packages: write`.
- The GitHub Actions build cache is enabled.

**Trigger: its own tag, not a GitHub release.** miquiz has its own version
(D1), and the existing `publish-to-pypi.yml` and `publish-images.yml` run on
*every* published GitHub release. A miquiz release must not publish an
EduMatcher wheel or images, and the reverse must not happen either. The
workflow therefore runs on a **tag push** matching `miquiz-v*`, for example
`miquiz-v1.0.0`, plus `workflow_dispatch` with a `tag` input for re-runs.
Existing EduMatcher tags are `vX.Y.Z` and never match.

**Jobs:**

1. **`verify`** (ubuntu-24.04):
   - Check that the tag's version equals `version` in `miquiz/pyproject.toml`,
     and fail otherwise.
   - Run the miquiz gates (black, flake8, mypy, pyright and pytest with
     coverage).
   - Build the image locally and run the container smoke test of §14 with
     `make container-test ENGINE=docker BUILD_CA=`. Docker and Podman are
     both preinstalled on GitHub's Ubuntu runners.
2. **`build`** (matrix amd64/arm64, needs `verify`): `docker buildx` with
   context `miquiz/`, push by digest, and the OCI labels
   (`source`, `version`, `revision`).
3. **`merge`** (needs `build`): `docker buildx imagetools create` with
   these tags:

| Tag | When |
|---|---|
| `X.Y.Z` | always (the tag's version) |
| `X.Y` | only for a final version (`miquiz-vX.Y.Z` with no suffix) |
| `latest` | only for a final version. A pre-release such as `miquiz-v1.1.0-rc1` gets only its own tag, the same rule as `publish-images.yml` |

   Then `imagetools inspect` prints the result in the job log.

**One-time setup.**

- After the first push, check on GitHub that the `miquiz` package is
  **public** (*Package settings → Change visibility*) and linked to the
  EduMatcher repository. This is the same as for the `edumatcher-*`
  images.
- Nothing else is needed: `GITHUB_TOKEN` has push rights to packages linked
  to the repository.

**Releasing.**

```bash
# bump version in miquiz/pyproject.toml, commit, then:
git tag miquiz-v1.0.0 && git push origin miquiz-v1.0.0
```

**Local fallback.** `make container-push` in `miquiz/` builds and pushes
`ghcr.io/johan162/miquiz:<version>` from the developer's machine, for one
architecture only. It is meant for testing a pre-release on the classroom
server. It needs `podman login ghcr.io` with a personal access token that
has `write:packages`, and it refuses to push `latest`.

**Not in v1.** Image signing (cosign) and a published SBOM. Buildx's default
provenance attestation is kept.

### 12.5 Common to both

- **LAN and HTTP.** On a trusted classroom LAN, plain HTTP is acceptable
  (D4). Passwords then cross the LAN in clear text, and the README says so.
  For HTTPS, put Caddy or nginx in front, set `cookie_secure = true` and
  `forwarded_allow_ips`. The README has a 10-line Caddy example; in a
  container setup, Caddy can be a second service in the same compose file.
- **Confidential files.** The database and the backups hold the answer key
  and student data. `init` creates the database with mode 0600 and
  `backups/` with mode 0700, and `backup` writes its files 0600. The root
  `.gitignore` already excludes `*.db`; `miquiz/.gitignore` adds
  `miquiz-data/`, `answers.json` and `claim-codes.csv`.
- **Offline.** All assets (HTMX, fonts) are vendored, so the app works on a
  LAN without internet access once the image is built.
- **Port 8700**, chosen to stay clear of the EduMatcher gateway and GUI
  ports. This is configurable.

## 13. Visual design

Goal: modern, calm, and "slightly futuristic" without being loud. Both
themes are built from the same CSS custom properties.

- **Tokens** (`theme.css`):
  - `--bg`, `--surface`, `--surface-2`, `--border` (1 px),
    `--text`, `--text-muted`.
  - `--accent`: electric cyan `#00d4ff` dark / cyan-teal `#0c7885` light.
  - `--accent-glow`: the accent at about 15–20 % alpha.
  - Semantic colours `--ok`, `--warn` and `--bad`.
- **Dark.** The midnight blue of the EduMatcher web site
  (`web_site/assets/css/site.css`): a deep navy background (`#03122b`) with
  two blue glows at the top, clearly lighter navy panels, and panel borders
  in the accent at about 40 % alpha. The first version (near-black grey,
  8 % white borders, a muted teal) had too little contrast between page,
  panels and accent.
- **Light.** An off-white background (`#f6f8fa`-ish), white surfaces,
  borders at about 10 % black, and the same accent in a darker shade to meet
  contrast.
- **The "hint of the future":**
  - Cards with a 1 px border and a faint inner gradient.
  - A subtle accent glow (`box-shadow 0 0 0 1px var(--accent-glow)`) on
    focus and on the current question tile.
  - Tabular monospace numerals for scores and the timer.
  - Small-caps section labels.
  - A thin animated progress line under the header during HTMX requests.
  - **Liquid glass** for the header menus (`.menu-panel`), and a plain
    frosted version for the sticky exam bar. The page shows through the panel
    blurred and more saturated (`backdrop-filter`), under a tint, a shine and
    a rim lit from above. In Chromium the rim also bends the page like a
    lens: an SVG `feDisplacementMap` in `base.html` with the map in
    `static/glass-map.svg`. Safari and Firefox get the same panel without the
    lens, and `prefers-reduced-transparency` or a missing `backdrop-filter`
    gives a solid panel. The tint keeps menu text at 4.5:1 even over a solid
    accent button (tested). Reading text on pages never sits on glass.
- **Nixie figures (optional).** With *Settings → Look → Nixie tubes*
  (`figure_style`), the figures on Dashboard and Statistics are drawn as
  nixie tubes: inline SVG from `nixie.py`, coloured in `theme.css`. A tube has
  the full stack of ten wire cathodes, with the unlit ones visible behind and
  in front of the lit one, a mesh anode, a glass envelope and a socket. On
  load each tube runs once through its cathodes, then settles; with
  `prefers-reduced-motion` it is simply lit. The panel behind the tubes is
  dark in both themes. Screen readers and print get the figure as text.
- **Typography.** A system UI font stack (Inter was an option and is not shipped: a font
  licence and about 300 KB for little gain on a LAN) and a
  monospace font for numbers. The base size is 16 px with comfortable line
  height for reading statements.
- **Theme switching.** The default follows `prefers-color-scheme`. A toggle
  in the header stores the choice in `localStorage` and in `user.theme`,
  and a tiny inline script in `<head>` sets `data-theme` before first paint,
  so there is no flash.
- **Text size (D35).** Seven sizes: the six the other EduMatcher web apps
  (`web-apps/*-gui`) offer in their settings popover, with the same labels
  and factors, plus one larger step, XXXL, for students who need very
  large text:

  | Size | XS | S | M | L | XL | XXL | XXXL |
  |---|---|---|---|---|---|---|---|
  | Factor | 1 | 1.15 | 1.25 | 1.4 | 1.55 | 1.85 | 2.1 |
  | Base text at a 16 px browser default | 16 px | 18.4 px | 20 px | 22.4 px | 24.8 px | 29.6 px | 33.6 px |

  A label means the same factor in every EduMatcher tool. XS is miquiz's
  normal 16 px size and the default, as in most of the web apps (book,
  dash, log and terminal GUIs). XXXL exists only in miquiz.
  - **Where.** A *Display* menu in the header of every page, the login
    page included, next to the account menu. It is a `<details>` disclosure
    whose panel is positioned against the header bar and never wider than
    it, so it stays on screen at every size. Only one header menu is open
    at a time, and Escape closes it and returns focus. It holds two radio groups,
    *Theme* (System / Light / Dark) and *Text size* (XS … XXXL). The
    controls are real `<input type="radio">` elements in a `<fieldset>`
    with a `<legend>`, so the menu works from the keyboard and with screen
    readers.
  - **How it scales.** `theme.css` maps `:root[data-font-size="L"]` and
    the other sizes to `--font-scale`, and sets
    `html { font-size: calc(100% * var(--font-scale, 1)) }`. Every font
    size, spacing value, column width and SVG chart dimension is in `rem`,
    `em` or `ch`, so text, spacing and the exam's ~70-character reading
    column grow together; only hairline borders stay in `px`. This differs
    from the web apps on purpose: they use CSS `zoom` because their
    Tailwind classes use fixed pixels, and `zoom` has to be undone for
    `100vh` layouts. miquiz's own CSS is `rem`-based from the start, so
    scaling the root font size works in every browser and still builds on
    the user's own browser font-size setting.
  - **Saving the choice.** It is saved in `localStorage` under
    `miquiz-font-size`, the web apps' `<app>-font-size` pattern. For a
    signed-in user it is also saved in `user.font_size`, like `user.theme`,
    so it follows a student to another lab computer. The server writes the
    user's `data-theme` and `data-font-size` onto `<html>`. The inline
    script in `<head>` uses those when they are present and copies them to
    `localStorage`. Otherwise it uses `localStorage`, and it accepts only
    the seven labels. No flash, and no inline style, so the CSP is unchanged.
  - **Changing it.** `app.js` applies a change at once and stores it. When
    signed in, it also sends `POST /preferences` through HTMX with the CSRF
    token. Without JavaScript the menu is an ordinary form with an *Apply*
    button posting to the same route. The route accepts only the known
    themes and sizes and is guarded by `require_user`; it writes no audit
    row, being a personal display preference.
  - **Colours.** Every colour is one token defined once with
    `light-dark(light, dark)` under `color-scheme`, so *System* needs no
    script and the two themes cannot drift apart. `data-theme="light"` or
    `"dark"` only overrides `color-scheme`. Browsers older than Chrome/Edge
    123, Firefox 120 or Safari 17.5 do not know `light-dark()` and show the
    page in plain black on white; that is accepted for a classroom tool. The
    light accent is `#0c7885`, slightly darker than the `#0f7f8c` first
    sketched, because `#0f7f8c` is 4.45:1 on the page background and AA
    needs 4.5:1. A test computes every text/background pair in both themes.
  - **Signed out.** A signed-out visitor has nothing to save on, so the
    Display menu is shown only with JavaScript (`.js-only`) and keeps the
    choice in this browser. Without JavaScript they get the system theme at
    XS. A signed-in user without JavaScript still gets their saved choice,
    written onto `<html>` by the server, and changes it with the *Apply*
    button.
  - **What is saved.** htmx posts the whole form when anything changes, and
    the radios show what the page is using, so the account stores the pair
    the user sees (a first change of size also stores theme *System*). The
    server accepts one field or both. A user who has never chosen has NULL
    and keeps whatever this browser saved at the login screen.
  - **Print.** `print.css` resets `--font-scale` to 1, so reports and
    certificates print at the A4 layout they were designed for, whatever
    the screen size is.
  - **Layout at large sizes.** At XXXL on a narrow screen the exam page
    still reflows without horizontal scrolling down to 320 CSS px (WCAG
    1.4.10): the question grid wraps, the header and its menus wrap, and
    long words break. Wide admin tables scroll inside their own container.
    Media queries cannot see the text size (an `em` in a media query is the
    browser default, not our root size), so layouts use wrapping flex rows
    and auto-fit grids rather than breakpoints. The header is not sticky:
    at XXXL on a small screen it fills much of the screen and would cover
    the page; the exam page (MQ9) keeps its own timer bar in view. This was
    checked in headless Chrome at 320, 400 and 1280 px, at XS, XL and XXXL,
    with the menu open and closed, by measuring horizontal overflow.
- **Accessibility.** Contrast meets WCAG AA in both themes. Every control
  can be reached from the keyboard, with visible focus. In an exam, keys 1–5
  toggle the statements and ←/→ navigate. These single-key shortcuts act
  only while focus is inside the question area (not in a text field or the
  header), and a header toggle turns them off (WCAG 2.1.4). The timer is
  announced to screen readers only at 5 minutes and 1 minute, not every
  second. The text size (above) complements, and does not replace, the
  browser's own zoom and font setting (WCAG 1.4.4). Checkboxes are real `<input>`
  elements with labels. Animations are disabled under
  `prefers-reduced-motion`.
- **Exam page.** One reading column of about 70 characters. The statement
  rows are large click targets showing a selected state through the border
  and accent. The timer turns `--warn` at 5 minutes and `--bad` at 1 minute.

## 14. Testing strategy

- **Unit tests** cover selection (every filter, per-area counts, difficulty
  mix, exclusions, shortfall), grading (both floors, rounding at the pass
  line, per-area weak detection), eligibility (every row of §6.4) and
  profile resolution. These use a synthetic bank of about 60 questions over
  4 areas, not the real bank. The pass threshold is checked against the
  integer formula for every `pass_percent` 1–100 and every total 1–1,000.
- **Synthetic bank.** It is committed as two JSON files,
  `tests/fixtures/bank/questions.json` and `answers.json`, valid against
  schema 1.1 and generated once by a small script kept next to them. The
  pytest fixtures and the container smoke test both use these files. The
  synthetic answer key is not secret.
- **Property tests** (hypothesis) cover the draw: no duplicates, every
  filter respected, quotas met, and known questions (D33) in a real draw
  only when the pool without them is too small.
- **Bank tests** check schema and cross-validation failures, one per rule,
  and confirm that the shipped schemas match `question-bank/` (skipped
  outside this repository, §4.1). One test validates the real
  `questions.json` (no answers needed).
- **Security tests**: the CSP header on every page and its script hash
  matching the template; `Cache-Control: no-store` on authenticated pages;
  an unsafe request with a foreign `Origin` rejected; the throttling matrix
  of §5.4 (one student cannot lock out another; one IP with many e-mails is
  slowed but not blocked); XSS through bank text, names and CSV fields
  rendered escaped.
- **Packaging.** A test builds the wheel and checks that it contains the
  templates, static files and schemas.
- **HTTP tests** use FastAPI `TestClient` with a temporary database. They
  cover auth flows (claim, self-registration with each switch, approval,
  throttling, forced password change, CSRF rejection), role isolation (a
  student cannot read another student's attempt or reach admin routes), the
  exam flow (start, autosave, resume, timeout through an injected clock,
  submit) and admin actions.
- **Clock.** Time comes from an injectable `clock()` dependency, so cooldown,
  windows and deadlines are tested without sleeping.
- **Concurrency.** A test starts attempts from two threads (same kind, and
  practice plus real) and expects exactly one attempt to be created. Another
  races the sweeper against a request on an expired attempt and expects one
  grading. A load smoke test runs about 100 simulated students autosaving
  through `TestClient` threads against one SQLite file, with no
  `database is locked` errors.
- **Data directory.** Unit tests cover path resolution (flag > env >
  default), config precedence, `--init-if-missing` on an empty directory,
  on a directory holding only unrelated files, and on an initialised
  directory, the startup refusal on a read-only directory, and backup plus
  restore (a certificate issued before the backup verifies after the
  restore).
- **Container smoke test** (a script, `make container-test`, outside the
  pytest suite; run locally and by the `verify` job of the GHCR publish
  workflow, §12.4, so no image is pushed unless it passes). It takes about
  20 s, and its data directory lives under `./.smoke`, because Podman on
  macOS can only bind-mount from `/Users`. It does the following with
  Podman, and with Docker where available:
  - Builds the image and starts it with an empty bind-mounted directory.
  - Waits until it is healthy.
  - Creates an admin with `exec … create-admin --password-stdin`, logs in
    over HTTP, copies the synthetic bank files (§14 *Synthetic bank*) into
    the mounted `imports/` directory and imports them with `exec`.
  - Restarts the container and checks that the admin and bank are still
    there.
  - Runs `backup`, and checks that the files on the host are owned as
    §12.3 describes and that the image contains no `answers.json`.
- The same gates as the main repo apply: black, flake8, mypy, pyright and
  pytest with coverage ≥ 85 %, run from `miquiz/`.
- **CI (D31).** `.github/workflows/miquiz-ci.yml` runs those gates on pull
  requests to `develop` and `main`, and on pushes to `main`, when a path
  under `miquiz/**`, `docs-exchange-intro/knowledge-check/question-bank/**`
  or the workflow itself changes. It also runs the question-bank tests,
  which no CI job covers today. The existing `ci.yml` is unchanged. The
  container smoke test stays in the publish workflow (§12.4), because it is
  slow.

## 15. Resolved questions

Q1–Q7 were settled in the interview of 2026-12-09, Q8–Q10 in the design
review (§16), and Q11–Q18 in a second interview after it. None are open.

| # | Question | Decision |
|---|---|---|
| Q1 | Where does the conventions text live? | In `questions.json` as a top-level `conventions` map; questions schema 1.1; quizgen reads it from there (§4.3). |
| Q2 | Pass threshold rounding | Round **up** in both miquiz and quizgen (§7). |
| Q3 | Conflict between two groups' assignments | The most recent assignment wins and the conflict is flagged on the student page and the dashboard (§6.2). |
| Q4 | Real exam shortfall after heavy practice | Fill the gap with the least-practised questions and record the count on the attempt; admins are told, students are not (§6.3). |
| Q5 | Chapter names for book_refs | A label derived from the path, plus an optional link built from an admin-set URL template (§8). |
| Q6 | Do practice attempts appear in admin statistics? | Yes, behind a *kind* filter that defaults to *real* (§10.2). |
| Q7 | Should students see how they compare? | An admin setting: none / group average / percentile, with a minimum cohort of 5 (§8.1). |
| — | GHCR release trigger | Its own `miquiz-v*` tag push, with no GitHub release (§12.4). |
| Q8 | (review) Can a practice attempt run beside a real exam? | No. One open attempt per student, of any kind, so a practice review cannot leak the key during a real exam (D28). |
| Q9 | (review) A timed real exam started shortly before `closes_at` | The deadline is the earlier of the time limit and `closes_at`; the confirmation page says so (D29). |
| Q10 | (review) How do imported students prove who they are when claiming? | An optional per-student claim code, on by default (D30). |
| Q11 | (2nd interview) An open practice attempt blocks the real exam | The real-exam confirmation offers *Submit practice and start* (D28, §6.6). |
| Q12 | (2nd interview) Confirm Q9 | Confirmed: deadline = min(limit, `closes_at`) (D29). |
| Q13 | (2nd interview) Retakes after a real attempt showed the key | Those questions are *known* and only fill a shortfall (D33, §6.3). |
| Q14 | (2nd interview) Counting scope after moving to another real profile | Per (student, profile): the student starts afresh (§6.4). |
| Q15 | (2nd interview) Which practice attempts count for the minimum? | Those on the real profile's prerequisite practice profile (D32, §6.1). |
| Q16 | (2nd interview) Retention and privacy | Bulk delete of a selection or a group, and a privacy-notice setting (D34). |
| Q17 | (2nd interview) Confirm Q10 | Confirmed: claim codes on by default (D30). |
| Q18 | (2nd interview) Admin scope | All admins stay equal in v1 (D9). Group-scoped admins are out of scope. |
| — | (2nd interview) Displayed percentages | Rounded down to one decimal, so a fail never shows as the pass mark (§7). |

Q8–Q10 were proposed in the design review and confirmed by the owner in a
second interview (Q11–Q18), which accepted every recommended option.

## 16. Changes from the design review

The review checked the design against the repository (bank schemas,
`questions.json`, `quizgen.py` and its tests, the book's `src/` layout, the
workflows and the root tooling) and changed the following.

| Area | Change | Section |
|---|---|---|
| Correctness | Pass threshold computed with integers; quizgen's float `int(n * 0.7)` is wrong for some totals (90 → 62 instead of 63) | §7 |
| Correctness | Every write uses `BEGIN IMMEDIATE` on an autocommit connection; deferred transactions fail with `SQLITE_BUSY` on lock upgrade in WAL mode | §3 |
| Correctness | Foreign keys with cascades; explicit assignment cleanup; group deletion defined | §5.5, §9 |
| Correctness | 63-bit seed (SQLite INTEGER is signed 64-bit) | §6.3 |
| Correctness | `--init-if-missing` keys on a missing `miquiz.db`, not an empty directory | §12.1 |
| Correctness | Backups include `secret.key`; restore procedure documented and tested | §12.3 |
| Correctness | `per_area_counts` and `difficulty_mix` are mutually exclusive; mix keys ⊆ difficulties | §6.1 |
| Correctness | Per-question points in `exam` floor mode show `raw_q` | §7 |
| Correctness | Counting scope for limits, grants, pass lock and cooldown is per profile | §6.4 |
| Correctness | Time zone is an explicit setting, not the server's (UTC in the container) | §11 |
| Security | One open attempt of any kind (D28) | §6.4, §9 |
| Security | Claim codes (D30) | §5.2 |
| Security | Throttling keyed so one student cannot lock out another or a class | §5.4 |
| Security | Origin check, pre-session CSRF, CSP, `no-store`, HTMX hardening, size limits | §5.4 |
| Security | Pinned scrypt parameters with explicit `maxmem`; constant-time and dummy-hash checks | §5.1 |
| Security | GDPR delete also scrubs older audit rows and login failures | §9 |
| Gaps | Voluntary password change; reject = delete; disable revokes sessions; CSV creates unknown groups | §5 |
| Gaps | Archiving blocked while assigned; activation warns about profiles it breaks | §6.1 |
| Gaps | Autosave grace of 5 s at the deadline; sweeper in a thread; session and login-failure pruning | §6.5, §6.6 |
| Gaps | Shortcut keys scoped to the question area (WCAG 2.1.4) | §13 |
| Gaps | Answers schema stays 1.0; extractor writes questions 1.1; golden quizgen file recorded before the move | §4.3 |
| Tooling | Own poetry/mypy/pyright config; root pyright exclude; hypothesis; wheel content test; `--password-stdin`; synthetic bank as committed files; `miquiz-ci.yml` (D31) | §3, §12.2, §14 |