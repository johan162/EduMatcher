# Market Infrastructure Quiz (`miquiz`): Web App Design

Version: 0.1.0-design

Date: 2026-12-09

Status: **Design, not implemented.** The requirements come from the request of
2026-12-09 and a design interview held the same day (decisions in §2). The
open questions were settled in a second interview the same day (§15). The
companion workplan is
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
- Grading uses the knowledge-check rules: five statements per question, 1-5 of
  them correct, +1 for each correct statement marked, −2 for each wrong one,
  with a floor at 0 (§7).
- Feedback to students ranges from full review to pass/fail plus "areas to
  work on" with book chapters. Each profile sets the level.
- Statistics, item analysis, CSV export, printable reports and certificates.
- Dark and light themes in both the student and the admin interface.

Out of scope for version 1:

- Email (SMTP), password-reset links, OAuth/SSO.
- Question formats other than five true/false statements.
- Editing the question bank inside the app. The JSON files stay the source,
  and the app only imports them.
- Running several server processes against one database. HTTPS inside the
  app: it targets a classroom LAN (§12).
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
| D12 | Repeats | A real exam does not reuse a question the student has seen in practice. If the pool runs short, the least-practised questions fill the gap and the reuse is recorded on the attempt (§6.3, Q4). |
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
| D23 | Practice before real | Per profile, the admin can set a minimum: *M* practice attempts and/or at least one passed practice attempt before the real exam unlocks. |
| D24 | Name | "Market Infrastructure Quiz", command prefix `miquiz`. |
| D25 | Container | (added 2026-12-09) The app ships a `Containerfile` and `compose.yaml` that work unchanged with Docker and Podman (rootful or rootless). All state lives in a single **data directory**, `/data` in the container, which is a mounted host directory or named volume (§12.3). |
| D26 | Published image | (added 2026-12-09) Every miquiz release is built for linux/amd64 and linux/arm64 by GitHub Actions and pushed to **`ghcr.io/johan162/miquiz`**, so deploying needs only `compose.yaml` and a container runtime, with no checkout and no build (§12.4). |
| D27 | Comparison with others | Admin setting: none, group average, or percentile (§8.1, Q7). |

## 3. Architecture

```
miquiz/
  pyproject.toml            own Poetry project; console scripts below
  Containerfile             OCI image build (Docker and Podman), §12.3
  compose.yaml              deployment compose file: pulls ghcr.io/johan162/miquiz, /data mount
  compose.build.yaml        developer override that builds the image locally
  .containerignore          keeps tests, .venv, *.db out of the build context
  src/miquiz/
    app.py                  FastAPI app factory, middleware, router mounting
    config.py               data directory, TOML config, env + CLI overrides (§12.1)
    db.py                   connection, schema DDL, SCHEMA_VERSION check
    bank.py                 bank import, schema + cross-validation, snapshots
    selection.py            question draw (pure functions)
    grading.py              scoring, pass/fail, weak areas (pure functions)
    eligibility.py          may this student start a practice/real attempt now?
    profiles.py             profile model (pydantic), resolution student>group>default
    auth.py                 password hashing, sessions, CSRF, throttling
    repo/                   SQL access per aggregate (users, groups, attempts, ...)
    routes/                 student.py, exam.py, admin_*.py, auth.py
    stats.py                aggregates, item analysis
    reports.py              CSV writers, report view models
    sweeper.py              background task: auto-submit expired attempts
    cli.py                  miquiz-admin subcommands
    templates/              Jinja2 (base, components, student/, admin/, print/)
    static/                 css/theme.css, js/htmx.min.js, js/app.js, fonts/
  tests/
```

- **Processes.** `miquiz-srv` runs uvicorn with a single worker. The sweeper
  (§6.6) is an asyncio task started in the app's lifespan. With one worker,
  it never runs twice.
- **Request model.** Route handlers are plain `def`, so FastAPI runs them in
  its thread pool. Each request opens its own SQLite connection with
  `journal_mode=WAL`, `foreign_keys=ON` and `busy_timeout=5000`. Writes are
  short transactions. A few hundred autosave writes per minute is well within
  what SQLite handles.
- **Pure core.** `selection`, `grading`, `eligibility` and `profiles` have no
  I/O. They take plain data and return plain data, so most rules are tested
  as unit tests with no server.
- **Reuse of `quizgen.py`.** The app does **not** import `quizgen.py`.
  Selection grows beyond it (per-area counts, difficulty proportions,
  exclusions), and D1 keeps the app independent. The filter semantics and the
  "book (area) order" output are kept the same.
- **Dependencies.** fastapi, uvicorn, jinja2, python-multipart (forms),
  pydantic (via fastapi), jsonschema (bank validation). No ORM and no JS
  framework. Charts are server-rendered inline SVG (§10.3), so no chart
  library is needed.

## 4. Question bank

### 4.1 Import

The upload form on *Admin → Question bank* takes `questions.json` and
`answers.json`. On upload the app:

1. Validates both files against the two schemas, shipped as package data.
   The schemas are copied from `question-bank/`, and a test asserts that the
   copies are byte-identical.
2. Cross-checks the two files: every question has exactly one answer, the
   statement ids match one to one, each question has at least one correct
   statement, `max_points` equals the number of correct statements, and every
   area used appears in `areas`. Every `conventions` id must have a text
   (§4.3).
3. Computes SHA-256 over the two files. Re-uploading an identical pair is
   reported as "already present" and creates nothing.
4. Stores a `bank_version` row holding both documents, `book_version`, the
   counts, the uploader and the time.
5. Asks the admin whether to make the new version **active**. New attempts
   always draw from the active version.

`miquiz-admin import-bank QUESTIONS ANSWERS [--activate]` does the same from
the command line. It is meant for the first install and for scripted updates.

The plaintext answer key exists only inside the database, and the database
file therefore counts as confidential (§12). The decrypted `answers.json` can
be deleted after the upload.

### 4.2 Snapshots

When an attempt starts, each drawn question is copied into its attempt item
(§9): title, scenario, conventions text, area id and name, difficulty,
book_refs, the five statements in the order shown, the correct flags,
explanations, the note and max_points. Grading, review and statistics read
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
- `miquiz` accepts only schema 1.1 (no backwards compatibility). This bank
  change is part of workplan MQ2.

### 4.4 Rendering text

Bank texts are Markdown-ish: emphasis, inline code, the occasional table in a
scenario. They are rendered with a small, safe Markdown subset (HTML-escaped
first, then a limited set of inline and table rules), so a bank text can
never inject HTML. Explanations and notes have their `{statement_id}`
placeholders replaced with the letter that statement received in that
attempt.

## 5. Users, groups and authentication

### 5.1 Accounts

One `user` table holds both roles. A student's login is their e-mail address,
compared case-insensitively. Admins log in by e-mail too.

| Field | Notes |
|---|---|
| `role` | `admin` or `student` |
| `status` | `unclaimed` (imported, no password yet), `pending` (self-registered, awaiting approval), `active`, `disabled` |
| `password_hash` | `hashlib.scrypt` (stdlib) with a per-user salt, stored as `scrypt$n$r$p$salt$hash`; NULL while `unclaimed` |
| `must_change_password` | set by an admin reset; until it is changed, every page redirects to the change-password page |

Password policy: at least 10 characters, and the password must not equal the
e-mail. There are no composition rules.

### 5.2 Ways a student account is created

1. **Admin adds one student.** The admin enters a name, an e-mail and
   optional groups. The account starts as `unclaimed`.
2. **CSV import.** Columns are `name,email[,groups]`, with a header row.
   Groups are separated by `;` inside the field. The file is UTF-8, and a BOM
   is tolerated. The delimiter (`,` or `;`) is detected automatically. The
   app first shows a preview that classifies each row as new, existing
   (groups are added, the name is unchanged) or invalid (with a reason). The
   admin then confirms. Imported accounts are `unclaimed`.
3. **Claim.** An unclaimed student opens */register*, enters the imported
   e-mail and the registration code if codes are on, and sets a password. The
   account becomes `active` at once. The admin created it, so the domain
   allow-list and the approval step do not apply.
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
     accounts from a queue, singly or in bulk.

   If the e-mail already exists, the student gets the same "check your
   details" response as for other registration errors. This avoids
   confirming that an account exists, and an existing password is never
   overwritten.

### 5.3 Password reset

An admin chooses *Reset password* on a student or another admin. The app
generates a random temporary password (12 characters, unambiguous alphabet),
shows it once and sets `must_change_password`. All of that user's sessions
are revoked. Admins can reset each other, so a lost admin password has a
remedy, and `miquiz-admin reset-password EMAIL` is the last resort.

### 5.4 Sessions and request security

- **Session cookie.** An opaque random token is stored hashed in a `session`
  table. The cookie is `HttpOnly`, `SameSite=Lax`, and `Secure` when
  `cookie_secure = true` (set this behind HTTPS). Sessions expire after
  12 hours idle and 7 days at most, both configurable. Logout deletes the
  row.
- **Exam sessions** are not cut off by the idle timeout while an attempt is
  in progress. Autosave refreshes the session.
- **CSRF.** Each session has its own CSRF token. Forms carry it as a hidden
  field. HTMX sends it as an `X-CSRF-Token` header, set once on `<body>` with
  `hx-headers`. Every state-changing request checks it.
- **Login throttling.** Failures are counted per e-mail and per client IP in
  a sliding 15-minute window. After 5 failures the app adds a delay, and
  after 20 it blocks for 15 minutes. The same generic error message is shown
  whether the e-mail is unknown or the password is wrong.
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

## 6. Exam profiles, assignment and the attempt lifecycle

### 6.1 Profile

A profile is a named, reusable set of exam settings of kind `practice` or
`real`. It is stored as JSON and validated by a pydantic model. Every attempt
stores a copy of the profile it used.

| Setting | Type | Applies to | Notes |
|---|---|---|---|
| `name`, `description` | text | both | shown to students |
| `question_count` | int ≥ 1 | both | ignored when `per_area_counts` is set (the total is then the sum of the counts) |
| `areas` | set of area ids | both | empty = all |
| `per_area_counts` | {area: int} or null | both | fixed number per area (D10) |
| `difficulties` | set ⊆ {Easy, Medium, Hard} | both | allowed levels |
| `difficulty_mix` | {level: percent} or null | both | target proportions. Rounded with largest remainders; if a level runs short, the rest is filled from the other allowed levels |
| `numerical` | include / exclude / only | both | as in quizgen |
| `sources` | set ⊆ {quiz, knowledge_check} | both | |
| `time_limit_minutes` | int or null | both | null = unlimited |
| `pass_percent` | 1–100 | both | passed ⇔ score ≥ ⌈pass% × max_score / 100⌉ (rounded up, §7) |
| `score_floor` | `per_question` / `exam` | both | D21, §7 |
| `feedback_level` | see §8 | both | level after the first *N* attempts |
| `full_detail_attempts` | int ≥ 0 | both | the first *N* attempts of this student on this profile get `full` (D14) |
| `practice_limit` | int ≥ 0 | practice | 0 = unlimited (D22) |
| `max_retries` | int ≥ 0 | real | real attempts allowed = 1 + max_retries + grants |
| `cooldown_hours` | number ≥ 0 | real | minimum time from the end of one real attempt to the start of the next |
| `min_practice_attempts` | int ≥ 0 | real | counts submitted practice attempts on the student's resolved practice profile (D23) |
| `require_practice_pass` | bool | real | at least one passed practice attempt is needed |
| `lock_after_pass` | bool, default true | real | no real attempt after a pass (D13) |

The editor shows a live **pool check**: how many bank questions match the
filters, per area and per difficulty. It also warns when the profile cannot
be satisfied, for example when `question_count` > pool or a per-area count
exceeds that area's pool. A profile that cannot be satisfied cannot be saved.

Profiles in use are not deleted. They are archived, so they can no longer be
assigned, but past attempts still show their name.

### 6.2 Assignment and resolution

An **assignment** links a profile to a scope, `student` or `group`, for one
kind, `practice` or `real`. It can carry an optional exam window
(`opens_at`, `closes_at`), which only matters for real exams.

The profile a student gets for a given kind is resolved in this order:

1. The student's own assignment for that kind.
2. Otherwise a group assignment for that kind. If several of the student's
   groups have one, the most recently created assignment wins, and the admin
   student page and the dashboard flag the conflict (decided, Q3). The
   admin resolves it with a student-level assignment.
3. Otherwise the global default profile for that kind (*Admin → Settings*).

**Bulk assignment** works two ways (D17). From the group page, the admin
assigns to a group. From the student list, the admin filters, ticks students
and chooses *Assign practice/real profile…*, which creates student
assignments. Bulk actions on a selection also cover: add to group or remove
from group, grant extra attempts, approve, disable, and reset passwords
(the resulting temporary passwords are offered as a CSV for printing).

Self-registered students with no assignment get the defaults. That is the
"default exam" in the requirements.

### 6.3 Question draw

`selection.draw(bank, profile, history, rng) -> list[question_id]`:

1. **Pool.** Filter the bank by areas, difficulties, numerical and sources.
2. **Exclusions** (D12). For a real attempt, remove every question the
   student has seen in any practice attempt, whatever its bank version. Then
   prefer questions the student has not seen in earlier real attempts. If the
   pool falls short, the questions seen least recently in real attempts are
   added back. If it is still short, practice-seen questions fill the gap
   (see "Shortfall" below).
   For a practice attempt, prefer questions the student has not seen in
   earlier practice attempts. A practice draw never removes questions because
   they appeared in a real exam.
3. **Quota.** With `per_area_counts`, draw each area independently.
   Otherwise, with `difficulty_mix`, draw per difficulty. Otherwise draw
   uniformly.
4. **Order.** Sort by book (area) order and then by id, as quizgen does.
   Shuffle each question's statements with the attempt's seed.

**Shortfall (decided, Q4).** The rule in step 2 can run out of questions:
unlimited practice on a narrow profile eventually shows a student every
question. When the real pool, after removing practice-seen questions, is
smaller than needed, the real exam **still starts**:

- The gap is filled with practice-seen questions in order of the fewest
  practice exposures (the number of practice attempts that contained the
  question), then the oldest last exposure, then at random. With quotas
  (step 3), the fill is done inside each area or difficulty bucket.
- The attempt records `reused_practice_questions` (a count). Each reused
  item has `reused_from_practice = 1`, and the admin review marks those
  items.
- Admins see the count in the attempt list, on the student page and as a
  dashboard notice. The student sees nothing.
- The profile editor warns in advance: when the real profile and the
  practice profile resolved alongside it are saved, the app compares
  `real pool − practice_limit × practice size` with the real size. With
  unlimited practice, the warning is always shown.

The seed (64-bit) is stored on the attempt, so the draw can be reproduced in
an investigation.

### 6.4 Eligibility

`eligibility.check(student, kind, now) -> Allowed | Blocked(reason, until?)`
is evaluated on the student dashboard and again inside the *start*
transaction, so two browser tabs cannot both start an attempt.

| Check | Practice | Real |
|---|---|---|
| Account active, password not pending a change | ✓ | ✓ |
| A resolved profile exists and the active bank satisfies it | ✓ | ✓ |
| No attempt of this kind in progress (else offer *Resume*) | ✓ | ✓ |
| Attempts used < limit + grants (void attempts do not count) | `practice_limit` (0 = ∞) | 1 + `max_retries` |
| Not passed already | — | if `lock_after_pass` |
| Cooldown elapsed since the last real submission | — | ✓ |
| Inside the assignment's window | — | if a window is set |
| Practice minimum met (count, or count plus a pass) | — | ✓ |

The dashboard shows *why* the student is blocked and, where it applies,
*until when*: "Next attempt possible from 2026-12-10 14:00",
"2 of 3 attempts used", "Complete 1 more practice exam first".

Starting a real exam needs a confirmation step that states that the attempt
counts and gives the time limit.

### 6.5 Taking the exam

- **Page.** One question per page: the title, the scenario, the conventions
  box if any, five statements with checkboxes labelled A–E, and a
  *Flag for review* toggle. Below it are *Previous / Next* and a question
  grid (numbered tiles showing unanswered / answered / flagged). The header
  shows the remaining time when there is a limit.
- **Autosave.** Each checkbox or flag change sends an HTMX `POST` of that
  item's selection, which is idempotent. The server rejects writes to an
  attempt that is not in progress or is past its deadline, and the client
  then reloads to the result. A small "saved ✓ / saving… / offline" indicator
  shows the save state. If an autosave fails, the page keeps its state and
  retries, and *Next* does not move on until the save has gone through.
- **Answer state.** An item counts as *answered* if at least one statement
  is marked. Marking none is allowed and scores 0 on that question.
- **Timer.** The server is the authority: `deadline = started_at + limit`.
  The page counts down from the server's `remaining_seconds`, which every
  response refreshes, so clock skew on the student's machine does not
  matter. At 0 the page submits. The sweeper is the backstop.
- **Resume.** Logging in again, or using another browser, brings the
  student to the same attempt at the first unanswered question with every
  saved mark. The timer keeps running while the student is away.
- **Submit.** A review page lists unanswered and flagged questions before
  the final confirmation. After submission the attempt is read-only.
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

- The sweeper runs every 30 s and grades every `in_progress` attempt whose
  deadline has passed. Any request that touches an expired attempt also
  grades it on the spot, so a sweeper delay is never visible.
- An attempt with no time limit stays `in_progress` until the student
  submits it, the assignment's window closes (the sweeper treats `closes_at`
  as the deadline), or an admin force-submits or voids it (D20).
- A **void** attempt is kept for the record and shown struck through, but
  it does not count towards limits, statistics or pass status. Voiding a
  passed real attempt therefore removes the pass.

## 7. Grading

For each question *q*, with *c* = correct statements marked and
*w* = wrong (false) statements marked:

```
raw_q   = c − 2·w
max_q   = number of correct statements (answers.max_points, 1..5)

score_floor = per_question:   score = Σ max(0, raw_q)
score_floor = exam:           score = max(0, Σ raw_q)

max_score = Σ max_q
percent   = 100 · score / max_score   (shown with one decimal)
passed    = score ≥ ceil(pass_percent · max_score / 100)
```

Statements left unmarked score 0 whether they are true or false, matching
the knowledge-check rules. The pass threshold rounds **up**, so "70 %" means
at least 70 %. For example, 70 % of 43 points is 30.1, so the threshold is
31 (decided, Q2). `quizgen.py` changes to the same rule in its key, both
the calculation and the "rounded down" sentence, so the two tools agree.
That change is in workplan MQ3.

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
attempt's level by hand, and the change is audited.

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
     password_hash TEXT, must_change_password INT, theme TEXT,
     created_at TEXT, created_by INT, last_login_at TEXT)
session(token_hash TEXT PK, user_id INT, csrf TEXT, created_at TEXT,
        last_seen_at TEXT, expires_at TEXT)
login_failure(id INTEGER PK, email TEXT, ip TEXT, at TEXT)

grp(id INTEGER PK, name TEXT UNIQUE COLLATE NOCASE, description TEXT,
    reg_code TEXT UNIQUE COLLATE NOCASE)
grp_member(grp_id INT, user_id INT, PRIMARY KEY(grp_id, user_id))

bank_version(id INTEGER PK, sha256 TEXT UNIQUE, book_version TEXT,
             questions_json TEXT, answers_json TEXT, n_questions INT,
             active INT, uploaded_by INT, uploaded_at TEXT)
profile(id INTEGER PK, name TEXT UNIQUE, kind TEXT, settings_json TEXT,
        archived INT, created_at TEXT, updated_at TEXT)
assignment(id INTEGER PK, scope TEXT CHECK(scope IN ('student','group')),
           target_id INT, kind TEXT, profile_id INT,
           opens_at TEXT, closes_at TEXT, created_by INT, created_at TEXT,
           UNIQUE(scope, target_id, kind))
grant_(id INTEGER PK, user_id INT, kind TEXT, profile_id INT, extra INT,
       reason TEXT, granted_by INT, granted_at TEXT)

attempt(id INTEGER PK, user_id INT, kind TEXT, profile_id INT,
        profile_json TEXT, bank_version_id INT, seed INT,
        status TEXT CHECK(status IN ('in_progress','submitted','void')),
        started_at TEXT, deadline_at TEXT, submitted_at TEXT,
        submit_reason TEXT, score INT, max_score INT, percent REAL,
        passed INT, area_json TEXT, feedback_level TEXT,
        reused_practice_questions INT DEFAULT 0,
        voided_by INT, voided_at TEXT, void_reason TEXT)
attempt_item(attempt_id INT, pos INT, question_id TEXT, snapshot_json TEXT,
             selected INT,      -- bitmask over displayed letters A..E
             flagged INT, raw INT, score INT, max_points INT,
             reused_from_practice INT DEFAULT 0,
             PRIMARY KEY(attempt_id, pos))

audit(id INTEGER PK, at TEXT, actor_id INT, action TEXT, target TEXT,
      detail_json TEXT)
```

Indexes: `attempt(user_id, kind, status)`, `attempt(profile_id, status)`,
`attempt_item(question_id)`, `session(user_id)`, `login_failure(email, at)`,
`login_failure(ip, at)`, `audit(at)`. Times are stored as ISO-8601 UTC and
displayed in the server's configured time zone.

A partial unique index enforces **one in-progress attempt per student and
kind**:
`CREATE UNIQUE INDEX one_open ON attempt(user_id, kind) WHERE status='in_progress'`.

**Deleting a student** (GDPR) removes the user, their sessions, memberships,
assignments and grants, and their attempts with their items. The audit log
keeps the action, with the e-mail replaced by a hash. Statistics computed
afterwards no longer include that student.

## 10. Admin interface

Navigation: **Dashboard · Students · Groups · Profiles · Attempts ·
Statistics · Reports · Question bank · Settings · Admins · Audit log**.

### 10.1 Pages

- **Dashboard.** Counts (active students, pending approvals, attempts in
  progress, attempts today), alerts (pending approvals, profiles the active
  bank cannot satisfy, recent real attempts with reused practice
  questions, group assignment conflicts), and the latest submissions.
- **Students.** A filterable, sortable table (name, e-mail, groups, status,
  real result, attempts used), paged 50 at a time. Row checkboxes drive the
  bulk actions of §6.2. The detail page shows the profile, groups,
  resolved profiles with their origin (student/group/default), the
  eligibility status and why, the attempt history, grants, reset password,
  disable/enable and delete. Pages for *Add student* and *Import CSV*
  (preview, then confirm).
- **Groups.** Create, rename, set/regenerate/clear the registration code,
  list members, add or remove members, and assign practice and real
  profiles with an optional window.
- **Profiles.** List (kind, assigned-to counts, archived) and an editor
  with the live pool check (§6.1). Two profiles are marked as the defaults.
- **Attempts.** A filterable list (student, group, profile, kind, status,
  date). Each attempt opens a full review with marks against the key,
  regardless of the student's level. The actions are *Force submit*,
  *Void* (a reason is required) and *Raise feedback level*.
- **Question bank.** Versions, with active flag, book version, counts and
  uploader. Upload form, *Activate*, and a read-only browser of the bank
  (filters by area, difficulty and source) for checking content.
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
  - *Per statement*: the share of students who marked it, with its correct
    flag. A true statement that few mark, or a false one that many mark,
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
  plus a short HMAC). The id lets an admin check a printed certificate under
  *Attempts → Verify certificate*. Students can print their own certificate
  from *My results*.

## 11. Settings (*Admin → Settings*)

| Setting | Default |
|---|---|
| Self-registration enabled | off |
| Require registration code | on |
| E-mail domain allow-list | empty (any domain) |
| Require admin approval | off |
| Default group for self-registered students without a code | none |
| Default practice profile / default real profile | none until set. Students with no resolved profile see "no exam assigned" |
| Session idle timeout / max lifetime | 12 h / 7 d |
| Display time zone | server local |
| CSV delimiter | `,` |
| Institution name (shown on reports and certificates) | "" |
| Book link template for chapter references (§8) | empty (plain labels) |
| Show students a comparison: `none` / `group_average` / `percentile` (§8.1) | `none` |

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
  backups/           default target of `miquiz-admin backup`
  imports/           optional drop folder for CLI bank import (§12.3)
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
  overwrite an existing database. `miquiz-srv --init-if-missing` runs the
  same init on first start when the directory is empty and otherwise does
  nothing; the container uses it (§12.3).
- **Startup checks.** The server refuses to start, with one clear message,
  when the data directory is missing or not writable by the process UID
  (the message names the UID and points at §12.3), or when the schema
  version differs.
- **Filesystem.** SQLite in WAL mode needs a local filesystem with working
  file locks. The data directory must not be on NFS or SMB.

### 12.2 Native install

```bash
cd miquiz && poetry install
poetry run miquiz-admin init --data-dir /srv/miquiz                 # schema, secret key, miquiz.toml
poetry run miquiz-admin create-admin --data-dir /srv/miquiz --email t@school.se --name "Teacher"
poetry run miquiz-admin import-bank --data-dir /srv/miquiz questions.json answers.json --activate
poetry run miquiz-srv --data-dir /srv/miquiz                        # 0.0.0.0:8700 by default
```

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
  The build stage runs `poetry build` and produces a wheel. The runtime
  stage `pip install`s only that wheel, so there is no Poetry, compiler or
  source tree in the final image.
- Runs as a fixed non-root user, `miquiz`, UID/GID **10001**. The image
  creates `/data` owned by 10001, so a fresh named volume gets the right
  ownership automatically.
- `ENV MIQUIZ_DATA_DIR=/data MIQUIZ_BIND=0.0.0.0`, `EXPOSE 8700`,
  `VOLUME /data`.
- `CMD ["miquiz-srv", "--init-if-missing"]`. The first start on an empty
  mount creates the database; later starts just run.
- Health check: `python -c` fetching `http://127.0.0.1:8700/healthz` (slim
  has no curl). It is declared in `compose.yaml` and not only in the
  `Containerfile`, because Podman ignores `HEALTHCHECK` in OCI-format
  images.
- The `tzdata` Python package is a dependency, so `zoneinfo` works in the
  slim image. The display time zone is the app setting of §11; the
  container's own `TZ` does not matter, and it defaults to UTC.
- Labels: `org.opencontainers.image.title/version/revision/source`. The
  version is taken from `miquiz/pyproject.toml`. `source` points at the
  GitHub repository, which links the GHCR package to it.
- `.containerignore` excludes `tests/`, `.venv/`, `*.db`, `miquiz-data/` and
  any `answers.json`, so the answer key can never be baked into an image.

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
      test: ["CMD", "python", "-c", "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8700/healthz', timeout=3)"]
      interval: 30s
      timeout: 5s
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
podman compose exec miquiz miquiz-admin create-admin --email t@school.se --name "Teacher"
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
  is up. It writes `/data/backups/miquiz-<UTC timestamp>.db` with SQLite's
  online backup API, and the host then backs up `miquiz-data/backups/` by
  its usual means. Do not copy `miquiz.db` itself while the server runs:
  the WAL file makes such a copy unreliable.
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
   - Build the image locally and run the container smoke test of §14. Docker
     and Podman are both preinstalled on GitHub's Ubuntu runners.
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
- **Confidential files.** The database holds the answer key and student
  data. `init` creates it with mode 0600. `.gitignore` excludes `*.db` and
  `miquiz-data/`.
- **Offline.** All assets (HTMX, fonts) are vendored, so the app works on a
  LAN without internet access once the image is built.
- **Port 8700**, chosen to stay clear of the EduMatcher gateway and GUI
  ports. This is configurable.

## 13. Visual design

Goal: modern, calm, and "slightly futuristic" without being loud. Both
themes are built from the same CSS custom properties.

- **Tokens** (`theme.css`):
  - `--bg`, `--surface`, `--surface-2`, `--border` (1 px, low-contrast),
    `--text`, `--text-muted`.
  - `--accent`: one cool cyan-teal, such as `#2bb3c0` dark / `#0f7f8c`
    light.
  - `--accent-glow`: the accent at about 15 % alpha.
  - Semantic colours `--ok`, `--warn` and `--bad`, all muted.
- **Dark.** A near-black blue-grey background (`#0d1117`-ish), surfaces one
  step lighter, hairline borders at about 8 % white, and the accent used
  sparingly for focus rings, the active nav item, progress and the timer.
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
  - No heavy shadows, no neon, and no glass blur on text.
- **Typography.** A system UI font stack (vendored Inter as an option) and a
  monospace font for numbers. The base size is 16 px with comfortable line
  height for reading statements.
- **Theme switching.** The default follows `prefers-color-scheme`. A toggle
  in the header stores the choice in `localStorage` and in `user.theme`,
  and a tiny inline script in `<head>` sets `data-theme` before first paint,
  so there is no flash.
- **Accessibility.** Contrast meets WCAG AA in both themes. Every control
  can be reached from the keyboard, with visible focus. In an exam, keys 1–5
  toggle the statements and ←/→ navigate. Checkboxes are real `<input>`
  elements with labels. Animations are disabled under
  `prefers-reduced-motion`.
- **Exam page.** One reading column of about 70 characters. The statement
  rows are large click targets showing a selected state through the border
  and accent. The timer turns `--warn` at 5 minutes and `--bad` at 1 minute.

## 14. Testing strategy

- **Unit tests** cover selection (every filter, per-area counts, difficulty
  mix, exclusions, shortfall), grading (both floors, rounding at the pass
  line, per-area weak detection), eligibility (every row of §6.4) and
  profile resolution. These use a synthetic bank fixture of about 60
  questions over 4 areas, not the real bank.
- **Bank tests** check schema and cross-validation failures, one per rule,
  and confirm that the shipped schemas match `question-bank/`. One test
  validates the real `questions.json` (no answers needed).
- **HTTP tests** use FastAPI `TestClient` with a temporary database. They
  cover auth flows (claim, self-registration with each switch, approval,
  throttling, forced password change, CSRF rejection), role isolation (a
  student cannot read another student's attempt or reach admin routes), the
  exam flow (start, autosave, resume, timeout through an injected clock,
  submit) and admin actions.
- **Clock.** Time comes from an injectable `clock()` dependency, so cooldown,
  windows and deadlines are tested without sleeping.
- **Concurrency.** A test starts the same attempt from two threads and
  expects exactly one attempt to be created. A load smoke test runs about
  100 simulated students autosaving through `TestClient` threads against one
  SQLite file, with no `database is locked` errors.
- **Data directory.** Unit tests cover path resolution (flag > env >
  default), config precedence, `--init-if-missing` on an empty and on an
  initialised directory, and the startup refusal on a read-only directory.
- **Container smoke test** (a script, `make container-test`, outside the
  pytest suite; run locally and by the `verify` job of the GHCR publish
  workflow, §12.4, so no image is pushed unless it passes). It does the following with Podman, and with
  Docker where available:
  - Builds the image and starts it with an empty bind-mounted directory.
  - Waits until it is healthy.
  - Creates an admin with `exec`, logs in over HTTP, and imports the
    synthetic bank.
  - Restarts the container and checks that the admin and bank are still
    there.
  - Runs `backup`, and checks that the files on the host are owned as
    §12.3 describes and that the image contains no `answers.json`.
- The same gates as the main repo apply: black, flake8, mypy, pyright and
  pytest with coverage ≥ 85 %, run from `miquiz/`.

## 15. Resolved questions

All seven were settled in the interview of 2026-12-09. None are open.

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
