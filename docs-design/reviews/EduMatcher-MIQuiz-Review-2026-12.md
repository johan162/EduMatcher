# miquiz Review — 2026-12 (pre-1.0.0)

**Scope:** `miquiz/src/miquiz/` at `7136beeea` (miquiz v0.2.2), every
Python module (about 10 800 lines): the domain core (`attempts.py` 897,
`students.py` 877, `bank.py` 556, `selection.py` 523, `db.py` 433,
`stats.py` 396, `assignments.py` 381, `profile_store.py` 363, `groups.py`
351, `audit.py` 345, `datadir.py` 334, `eligibility.py` 272,
`profiles.py` 275, `registration.py` 269, `grading.py` 187, …), the
request plumbing (`app.py`, `security.py`, `auth.py`, `sessions.py`,
`throttle.py`, `templating.py`, `flash.py`, `oneshot.py`), the routes
(`routes/*.py`, about 3 500 lines), `cli.py` (`miquiz-srv`,
`miquiz-admin`) and `healthcheck.py`; the templates and `static/js` were
read where they decide what a page shows (exam, result, review, student
list, settings). The user docs `miquiz/docs/admin-guide.md`,
`student-guide.md`, `operations.md` and `install.md` were checked against
the code. Not reviewed: `deploy/`, `scripts/`, `docs-build/`, the
Containerfile and the CSS (see §9).

**Focus:** correctness, edge-case handling, performance, and whether the
comments, help texts and `miquiz/docs/` say what the code does.

**Previous work:** design `docs-design/EduMatcher-MIQuiz-WebApp.md` and
workplan `docs-design/EduMatcher-MIQuiz-WebApp-Workplan.md` (MQ0–MQ16,
each with an "As built" note), and the MQ15 review of 2026-12-10. Their
fixes are in place and are not repeated here: the lock file re-locked on
PyPI, login with a non-ASCII e-mail, pending → disable → enable no longer
skipping approval, the in-process write gate against SQLite lock
starvation, the rootless-Podman bind-mount ownership.

**Method:** every line of the Python files above was read. Findings marked
*(repro)* were reproduced with a scratch script against the tree at
`7136beeea`, driving the real code: `students.apply_import`,
`registration.claim`, `attempts.start/save_answer/submit/void`,
`profile_store.archive/unarchive`, and the HTTP routes through
`TestClient(create_app(...))` with a real sign-in. *(measured)* means timed
on this host against a database built with those same writers: the real
`questions.json` of the book (514 questions, 694 KB) with a synthetic
`answers.json` (1.3 MB, explanations of about 300 characters), 600
students, 3 000 submitted attempts (2 400 practice of 20 questions, 600
real of 40). The other findings are by inspection, with line numbers.

Status: **Done, uncommitted.** WP-MQZ01–06 completed 2026-12-12; Q1–Q4 taken as recommended. Full suite 1934 passed (1903 before). Beyond the plan: the student list also shows "In progress"; bar labels read "70.0 %" for a round value. Outcomes in §8.

---

## Delivery rule: test first

Every WP follows true TDD:

1. Add one or more tests that express the externally observable behaviour
   the WP must deliver (rows in `miquiz.db`, the HTML a page shows, a CSV
   download, a CLI exit code).
2. Run the focused test command and record the expected failure. The test
   must fail because the behaviour is absent, not because of an import,
   fixture or assertion mistake.
3. Implement the smallest production change that makes those tests pass.
4. Add the boundary and regression cases discovered on the way.
5. Run the WP's focused tests, then the whole miquiz suite from `miquiz/`
   (`poetry run pytest tests/ -n logical --no-cov -q`), then black, flake8,
   mypy and pyright. Do not start the next WP with a known failing test.

Tests are not backfilled after an implementation. A defect found while
working a WP becomes a failing regression test before its fix is written.
One WP at a time; stop after each for review and commit.

Domain tests use the `db`, `bank` and `frozen_clock` fixtures of
`tests/conftest.py` and the factories in `tests/factories.py`; page tests
use the `web` / `admin_id` fixtures of `tests/webhelpers.py` and
`tests/route_world.py`, which sign in through the real login form. Work
from `miquiz/` with its own `.venv`; miquiz stays standalone (nothing
outside `miquiz/` is referenced).

## Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit) · ⚠ blocked

| # | WP | Content | Findings | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|---|
| 1 | WP-MQZ01 | Every unclaimed student can get a claim code | C1 | Q3 | 0.5 d | ☑ | 2026-12-12 |
| 2 | WP-MQZ02 | "Real result" means the same on every page and export | C2 | Q1 | 0.5 d | ☑ | 2026-12-12 |
| 3 | WP-MQZ03 | Registration codes cannot be guessed unnoticed | C3 | Q4 | 0.5 d | ☑ | 2026-12-12 |
| 4 | WP-MQZ04 | A void attempt reads as void everywhere | C4, C6 | Q2 | 0.25 d | ☑ | 2026-12-12 |
| 5 | WP-MQZ05 | Small items: prerequisites, upload limit, chart rounding, `--keep`, numbers in CSV, one bank parse per start | C5, C7, C8, C9, C10, P1 | — | 0.5 d | ☑ | 2026-12-12 |
| 6 | WP-MQZ06 | Comments, docstrings and docs say what the code does | D1–D6 | WP-MQZ01–05 | 0.25 d | ☑ | 2026-12-12 |

Suggested order: **WP-MQZ01 → WP-MQZ02 → WP-MQZ03 → WP-MQZ04 →
WP-MQZ05 → WP-MQZ06**. WP-MQZ01 is the only finding that keeps students
out of the app altogether, and a school meets it on the first course
where the setting is changed after an import. WP-MQZ02 decides what a
teacher reads as a student's result. WP-MQZ03 and WP-MQZ04 wait for
decisions. WP-MQZ06 goes last so every text describes the final code.

Estimated sequential effort: about 2.5 days, excluding review time and
findings discovered on the way.

---

## 1. Overall assessment

The core is sound. Writes go through one `BEGIN IMMEDIATE` transaction
behind an in-process gate, and the cursor-level guard refuses a write
outside it (`db.py:65-124`, `174-200`); every state change that matters
(start, autosave, submit, timeout, void, import, delete) re-reads its row
inside that transaction. Grading uses integers for the pass threshold and
rounds the shown percent down, so a fail never shows as the pass mark
(`grading.py:107-119`). Exam pages carry only texts and the student's own
marks (`templates/exam_question.html`), and every student query filters by
`user_id` (`attempts.get_for_student`). Bank texts are escaped before the
Markdown subset is applied (`render.py`). Sessions, CSRF, the Origin check,
the login and claim throttle, the claim-code HMAC and the certificate HMAC
are as the design describes them. Performance is fine at the owner's
scale (§4).

The defects are in four places:

- **Claim codes after a settings change (C1).** Students imported while
  *Require a claim code* was off get no code. Turning the setting on
  afterwards makes their accounts impossible to claim, and the only remedy
  is one *New claim code* click per student.
- **"Real result" (C2).** The student list shows the *latest* real
  attempt; `students.csv` and the group progress table say *passed* if any
  real attempt passed. The same student is "Not passed" on one page and
  "passed" in the export.
- **Registration codes (C3).** `/register` is not throttled and records
  nothing. A four-character code an admin typed falls to an exhaustive
  search in hours, and nobody can see it happening.
- **Void attempts (C4, C6).** A voided pass still says "Passed" to the
  student, the void reason is shown to the student without the admin being
  told, and the review offers *Raise the feedback level* on a void attempt,
  which then always fails.

Severity key: **High**: a result or an account lost or misattributed
without a warning. **Med**: a wrong or misleading figure; students locked
out; a failure invisible to the admin. **Low**: hardening, clarity,
hygiene.

---

## 2. Summary of findings

| ID | Sev | Area | Finding | WP |
|----|-----|------|---------|----|
| C1 | Med | Accounts | Students imported with *Require a claim code* off can never claim once it is switched on; no bulk remedy *(repro)* | MQZ01 |
| C2 | Med | Reports | Student list says "Not passed", `students.csv` and group progress say "passed" for the same student *(repro)* | MQZ02 |
| C3 | Med | Registration | `/register` is unthrottled and unrecorded: 2 000 wrong codes in 24 s, nothing logged; a 4-character code falls in ≈ 5.6 h *(repro, measured)* | MQZ03 |
| C4 | Low | Results | A voided pass still reads "Passed"; the void reason is shown to the student unannounced; saving into a voided exam says "already submitted" *(repro)* | MQZ04 |
| C5 | Low | Profiles | Unarchiving a real profile ignores an archived prerequisite; its students are blocked by the practice minimum for good *(repro)* | MQZ05 |
| C6 | Low | Attempts | The review offers *Raise the feedback level* on a void attempt; the action always fails | MQZ04 |
| C7 | Low | Bank upload | Each file may be 5 MB, but the request is capped at 6 MB: a valid pair over 6 MB gets a bare 413, not the validation report | MQZ05 |
| C8 | Low | Charts | The area chart rounds the mean half up (69.96 → "70 %") while the table beside it floors (69.9) | MQZ05 |
| C9 | Low | CLI | `miquiz-admin backup --keep 0` exits 1 as a refusal, not 2 as a usage error | MQZ05 |
| C10 | Low | Reports | `items.csv` writes a negative discrimination as the text `'-0.250`: the formula guard hits exactly the flagged items *(repro)* | MQZ05 |
| P1 | Low | Start | A start parses the 694 KB bank three times inside the write lock (16 of 19 ms) *(measured)* | MQZ05 |
| D1–D6 | — | Texts | See §5 | MQZ06 |

---

## 3. Correctness findings

### C1. Students imported without a claim code cannot claim once codes are required *(repro)* — Med

`students.py:65-86` `_create_unclaimed` makes a code only while
`require_claim_code` is on; `registration.py:214-226` `_claimable` then
demands a matching HMAC whenever the setting is on, and
`claims.verify` (`claims.py:39-42`) returns False for a stored value of
None. Nothing regenerates the missing codes: `regenerate_claim_code`
(`students.py:630-658`) works on one student, and the bulk menu
(`routes/admin_students.py:59-71`) has no claim-code action.

Repro: import two students with the setting off, then switch it on (the
operations guide recommends it on), then claim:

```
imported 2 claim codes issued: 0
claim refused with code ''         -> The account could not be set up. … ask your teacher.
claim refused with code 'ABCDEFGH' -> The account could not be set up. … ask your teacher.
login_failure rows: 2
claim_code_hash: None
bulk actions offering claim codes: []
```

Consequence: every student of that import is locked out with the generic
message, and each try counts as a failed sign-in (ten block the pair for
15 minutes). The admin sees "Has not claimed the account yet" without the
"(a claim code is waiting)" suffix on each student page, but the dashboard
says nothing. The remedies are one *New claim code* per student, or a bulk
*Reset password* (temporary passwords instead of codes). How it happens: a
school imports with codes off for a first trial, then reads
`operations.md` ("Anyone who knows a classmate's e-mail could otherwise
claim that account first") and switches them on.

**Fix.** See Q3: a bulk *New claim codes* action for unclaimed students
that hands out a one-time `claim-codes.csv` like the import does, and a
dashboard alert while codes are required and some unclaimed students have
none.

### C2. The student list and the exports disagree on a student's real result *(repro)* — Med

Three readers, two rules:

- `students.py:455-465` `_latest_real` (student list): the result of the
  **latest** submitted real attempt.
- `routes/admin_stats.py:302-304` (`students.csv`): "passed" if **any**
  submitted real attempt passed.
- `stats.py:373-386` `group_progress` (statistics page, printable group
  report): "passed" if any passed, unless the latest is in progress. Its
  `real_count` also counts in-progress attempts (`stats.py:373`), while
  `students.csv` counts only submitted ones (`admin_stats.py:289-293`).

Repro (real profile with `max_retries = 2`, `lock_after_pass = false`; the
student passes, then fails a retake), through the real routes:

| Where | Shows |
|---|---|
| `/admin/students` | Not passed |
| `/admin/reports/students.csv` | `…,2,passed` |
| `stats.group_progress` | passed |

Consequence: a teacher filtering the list for who still has to pass sees
this student; the export handed to the school office says the student
passed, and a valid certificate exists for the first attempt
(`certificates.issuable` checks the attempt, not the latest). Which one is
right is Q1; that they differ is the defect.

**Fix.** One function in `students.py` that every reader uses, with the
rule chosen in Q1; the same counting rule for "real attempts".

### C3. Registration codes can be guessed without limit or trace *(repro, measured)* — Med

`routes/register.py:78-107` calls `registration.register` with no
throttle check; `registration.py:136-152` `_group_for` refuses a wrong code
with `Refused` and records nothing (no `login_failure` row, no audit row).
The claim route next to it is throttled (`register.py:122-136`). Typed codes
may be four characters (`groups.py:20`, `^[A-Za-z0-9_-]{4,32}$`), and the
column is `COLLATE NOCASE`, so the space is 36⁴ = 1 679 616.

Measured in-process, one client, wrong four-digit codes:

```
2000 wrong-code registrations in 24.2 s = 83/s; statuses {400: 2000}
login_failure rows recorded: 0
audit rows: 0
right code (any case): 303 /
36^4 = 1,679,616 codes -> 5.6 h at this rate; 8-char generated: 32^8 = 1.1e+12
```

Consequence: with *Self-registration* on and approval off, anyone who can
reach the server gets an active student account in a group, with that
group's exams, and the admin cannot see the attempt in any log. The domain
allow-list and approval mitigate it; generated codes (8 characters, 32⁸)
are out of reach.

**Fix.** See Q4: count a wrong registration code as a failed sign-in for
the client address (the existing per-IP delay then applies and the
attempts are visible), and require at least 8 characters for a typed code.

### C4. A voided pass still reads "Passed" to the student *(repro)* — Low

`templates/result.html:16` picks the verdict from `attempt.passed`, which
voiding keeps (`attempts.py:762-766`). The design says "Voiding a passed
real attempt therefore removes the pass" (§6.6). Repro through the student
result page after the admin voids a passing real attempt with the reason
"copied answers":

```
student result page of voided pass: Passed | void alert: True | reason shown: True
```

Two smaller parts of the same flow:

- `result.html:13` shows the void reason to the student
  (`{% if admin or attempt.void_reason %}`, and a reason is always
  required), but the void form (`attempt_review.html:33-34`) does not tell
  the admin the student will read it. Whether students should see it is Q2.
- `attempts.py:567-568` answers an autosave into an attempt voided while
  in progress with "This exam is already submitted."; `routes/exam.py:316-322`
  then flashes "The exam was already submitted." Neither is true.

**Fix.** Verdict "Void: does not count" for a void attempt (the score
stays visible to the admin only); the void form says what the student sees
(Q2); `Closed` says "This exam was voided by your teacher." for a void
attempt.

### C5. Unarchiving a real profile ignores an archived prerequisite *(repro)* — Low

`profile_store.py:291-308`: `archive` allows archiving a practice profile
whose only user is an archived real profile (`uses` looks at live real
profiles only, line 285), and `unarchive` restores the real profile without
`check_prerequisite`. Repro:

```
real live, prereq archived: False True
assign prerequisite: Drill is archived and cannot be assigned.
real exam: ['practice_minimum']
re-saving the real profile: The prerequisite 'Drill' is archived.
```

Consequence: students assigned the real profile are blocked by the
practice minimum, and the prerequisite cannot be assigned to them; the
dashboard's profile alert only checks the bank (`unsatisfiable_in_use`).

**Fix.** `unarchive` runs `check_prerequisite` and refuses with its message.

### C6. *Raise the feedback level* is offered on a void attempt — Low

`routes/admin_attempts.py:145-154` builds `higher` from
`attempt.feedback_level` whatever the status, so a void attempt that was
submitted first shows the raise form; `attempts.raise_level`
(`attempts.py:793-794`) then refuses with "Only a submitted attempt has a
feedback level."

**Fix.** Offer the form only for submitted attempts.

### C7. The bank upload's request cap is smaller than the two file limits — Low

`bank.py:38` allows 5 MB per file and reports a larger file by name;
`security.py:38-40` caps the whole upload request at 6 MB. A valid pair of
3.5 MB + 3 MB is refused by `BodyLimit` with the generic "Request too
large" page before validation can say which file is too big. Today's bank
is 694 KB + about 0.3–1.3 MB, so this is headroom, not a current failure.

**Fix.** `LARGE_BODY_LIMIT = 2 * MAX_FILE_BYTES` plus the multipart
overhead, so the validation report, not the middleware, speaks.

### C8. The area chart rounds the mean up — Low

`charts.py:24-25` `_num` formats with `.1f`, which rounds half up, and
`charts.py:91` prints each area's mean with it; the table on the same page
uses `stats.floor_tenth` (`admin_stats.py:103-104`). An area mean of
69.96 % is drawn as "70 %" next to "69.9" in the table, against the rule
of §7 that a percent is shown rounded down.

**Fix.** Label the bars with `stats.floor_tenth`.

### C9. `--keep 0` is a refusal, not a usage error — Low

`cli.py:291-296` parses `--keep` as any int; `datadir.py:250-251` then
raises `DataDirError` and the CLI exits 1 ("refused"), while the module
docstring promises 2 for usage errors (`cli.py:3-5`). Nothing is lost: the
check runs before any backup is made.

**Fix.** A positive-int argparse type, so `--keep 0` exits 2 with argparse's
message.

### C10. `items.csv` turns a negative discrimination into text *(repro)* — Low

`routes/admin_stats.py:358` writes `f"{q.discrimination:.3f}"`, and
`csvio.write_csv` passes every cell through `csv_safe`
(`csvio.py:181-183`), which prefixes an apostrophe to anything starting
with `-`:

```
question_id,discrimination
KC-01-02,'-0.250
```

A spreadsheet shows `'-0.250` as text, so the column cannot be sorted or
filtered numerically, and it happens exactly to the items flagged
"negative discrimination", the ones an admin exports to look at.

**Fix.** Leave cells that parse as a plain number (`-?\d+(\.\d+)?`)
unguarded; a number cannot be a formula. Every other cell keeps the guard.

---

## 4. Performance findings

Nothing here matters at the owner's scale (groups under 30, fewer than 600
students). Measured on the database described under *Method*:

| What | Result | Grows with |
|---|---|---|
| One exam start (40 questions) | 19 ms, of which 16 ms parse the bank JSON | bank size |
| 30 simultaneous starts (threads) | 1.30 s in all; an autosave meanwhile waited up to 1.24 s | class size |
| 120 / 200 simultaneous starts (threads) | 4.95 s / 81 of 200 failed with "write gate timeout" | class size |
| Statistics, kind *real* (600 attempts) | 0.69 s | history |
| Statistics, kind *both* (3 000 attempts) | 2.20 s | history |
| Delete one student with 100 000 audit rows | 0.63 s (full audit scan, `audit.scrub`) | audit history |
| Backup of the 311 MB database | 0.5 s | history |

The 200-thread run overstates a real class: HTTP requests reach the sync
handlers through Starlette's thread pool, whose default limiter is 40
tokens, so at most about 40 starts queue on the gate at once, about 1.7 s.
The database grew to 311 MB for 3 000 attempts because every item stores
its full snapshot with explanations (D19); the synthetic explanations are
longer than the book's, so a real course is smaller. Statistics read every
matching attempt and its items (`stats.load`, one query per attempt), so
the page slows linearly with history; the owner has ruled that no work is
needed at this scale.

### P1. A start parses the bank three times inside the write lock *(measured)* — Low

`attempts._start_in` (`attempts.py:437-452`) calls `assess`, whose
`_bank_satisfies` parses `questions_json` (6.4 ms, line 317-319), then
parses `questions_json` again (6.4 ms) and `answers_json` (3.3 ms), all
inside `BEGIN IMMEDIATE`. That is 16 of the 19 ms during which every
autosave waits.

**Fix.** Parse `questions_json` once per start and pass the view to the
satisfiability check; the answers parse stays.

---

## 5. Comments and docstrings

| ID | Where | Problem |
|----|-------|---------|
| D1 | `miquiz/docs/install.md:336-338` | "per-address figures in the audit log are then meaningless": the audit log records no address (`audit.record`, `audit.py:36-52`); addresses only key the login throttle. |
| D2 | `security.py:17-19` | Module docstring lists 64 KB and 6 MB only; the code also has the 1.5 MB CSV limit and the 512 KB bulk limit (`security.py:41-55`). |
| D3 | `settings.py:4-7`, `21-22` | "Later work packages add their keys (MQ8, MQ10)" and "The settings page (MQ7) edits it; until then it is UTC": all built; stale plan talk. |
| D4 | `dashboard.py:4-9`, `routes/home.py:38-39`, `navigation.py:3-7` | "an alert may name a page a later work package builds", "a later work package builds the page and the link appears": every page exists; the mechanism is kept, the reason is stale. |
| D5 | `miquiz/docs/operations.md:43-52` | Claim codes: nothing says that students imported while the setting was off have no code (C1), nor how to give them one after WP-MQZ01. |
| D6 | `docs-design/EduMatcher-MIQuiz-WebApp.md` §5.5 | "The confirmation page lists how many students will change resolved profile": `group_delete.html` shows members and assignments (`groups.delete_impact`). Mark as built. |

---

## 6. Verified as correct

- **Write discipline.** `connect` runs autocommit; the cursor guard refuses
  INSERT/UPDATE/DELETE/DDL outside `transaction()` (including through
  `Connection.execute`); the gate is per resolved path and released on
  every path; a failing COMMIT rolls back (`db.py:65-200`).
- **Attempt lifecycle.** Start re-checks eligibility under the write lock;
  `one_open` backs it up; autosave writes a whole bitmask, accepted until
  deadline + 5 s; a timeout is recorded at the deadline, not when noticed
  (`attempts.py:643-644`); a second submit is harmless; the sweeper and a
  request cannot grade twice (`expire_if_due` re-reads in the transaction);
  *Submit practice and start* is all or nothing.
- **Grading.** `raw = c − 2w`, both floor modes, integer threshold
  ⌈p·max/100⌉, percent floored to a tenth; area figures use the
  per-question floor in both modes; feedback level fixed at submit from the
  count of non-void attempts.
- **Selection.** Reproducible from the seed; ranking tiers as documented;
  void attempts still count as seen (D33); `reused_known` only on real
  draws; quotas by largest remainder.
- **Eligibility.** Every row of §6.4 in table order; per (student,
  profile, kind) counting; windows for real exams only; deadline =
  min(start + limit, window close).
- **Leak control.** Exam pages and the autosave fragment carry titles,
  scenarios, conventions, statement texts and the student's marks only; the
  result page is cut to the stored level before rendering.
- **Security plumbing.** Session tokens stored as SHA-256; CSRF checked in
  the one gate for every unsafe request; double-submit token before sign-in;
  Origin/Referer check; CSP with hashed inline script; `no-store` on every
  dynamic response; error pages never echo input; login timing equal for
  unknown, unclaimed and wrong-password accounts (dummy scrypt).
- **Throttle.** Pair block at 10, delays per pair/e-mail/IP as documented;
  a blocked pair is refused before the password is checked; failed claims
  share it; rows older than a day are swept.
- **Rendering.** Escape first, then a fixed Markdown subset with no
  attributes and no links (`render.py`); charts escape labels.
- **GDPR delete.** Account, sessions, memberships, own assignments, grants,
  attempts and failures go in one transaction; the audit log is scrubbed
  with word-bounded patterns and a keyed pseudonym.
- **Data directory.** `init` never overwrites a database and creates files
  0600 without following symlinks; `--init-if-missing` refuses a
  `secret.key` without a database; backup uses the online API, an integrity
  check, removes a failed copy, and prunes only timestamped directories.
- **CSV.** Import is strict about the file and lenient about spreadsheets;
  every exported cell is guarded against formula injection. Scores and
  percents are never negative; the one negative export is C10.
- **Certificates.** HMAC over the attempt id; a voided or deleted attempt no
  longer verifies.

---

## 7. Decisions

Answered 2026-12-12: Q1–Q4 taken as recommended (the owner chose each recommendation).

| # | Question | Recommendation |
|---|---|---|
| Q1 | What is a student's "real result" in the student list, `students.csv` and group progress (C2)? (a) passed if any counted real attempt passed; (b) the latest counted real attempt; (c) both columns. | **(a)**. A pass earned stays a pass: its certificate stays valid, `lock_after_pass` treats it as final, and the design defines the effect of a void as "removes the pass", which only makes sense if a pass is otherwise kept. (b) would make the list contradict a valid certificate; (c) adds a column nobody asked for. |
| Q2 | Should a student see the void reason (C4)? (a) yes, and the void form says so; (b) no, admin only; (c) a separate optional "message to the student". | **(a)**. It is today's behaviour, students deserve to know why a result was removed, and the guide's examples (fire alarm, technical fault) are meant for them. Only the admin's surprise is the defect. (b) leaves the student with an unexplained void; (c) is a feature. |
| Q3 | How do unclaimed students without a code get one (C1)? (a) a bulk *New claim codes* action (unclaimed students only) with a one-time `claim-codes.csv`, plus a dashboard alert while codes are required and some have none; (b) generate codes automatically when the setting is switched on; (c) let a student with no stored code claim without one. | **(a)**. It uses the import's existing one-time download. (b) makes codes nobody can see until an admin downloads them anyway, from the settings page of all places; (c) reopens exactly the hijack the setting exists to stop. |
| Q4 | How are registration codes protected (C3)? (a) record a wrong code as a failed sign-in for the client address, so the per-IP delay applies and the admin can see it; (b) require at least 8 characters for a typed code; (c) both. | **(c)**. (a) alone slows one client but not a script with several addresses; (b) alone still leaves the attempts invisible. Neither touches a student who types the right code. |

---

## 8. Work packages

### WP-MQZ01 — Every unclaimed student can get a claim code (C1; after Q3)

**Tests first** (`tests/test_students.py`, `tests/test_students_web.py`,
`tests/test_dashboard.py`):

1. Import two students with `require_claim_code` off, switch it on, run
   `students.regenerate_claim_codes(conn, secret, ids, …)`: each gets a
   code, `registration.claim` with that code succeeds, and one audit row
   per student is written. (Fails today: no such function.)
2. The bulk action *New claim codes* on a selection of one unclaimed, one
   active and one pending student answers with the one-time download page;
   the CSV holds only the unclaimed student. (Fails today.)
3. Dashboard alert `unclaimed_without_code` appears while codes are
   required and some unclaimed student has none, and disappears after (1).
   (Fails today.)
4. A student with a code keeps it when not selected; *New claim code* on
   one student, unchanged.

**Change.** `students.regenerate_claim_codes` (the loop around the
existing single-student function); `"claim_codes"` in `BULK_ACTIONS` with
the `_offer` download; one alert in `dashboard.alerts`; operations guide
(D5 moves here with it).

**Exit criteria.** Tests 1–4 pass; the miquiz suite, black, flake8, mypy
and pyright are green.

**Outcome (2026-12-12).** `students.regenerate_claim_codes` loops the
existing single-student function over the unclaimed students of a
selection; the bulk menu has *New claim codes* (`claim_codes`), which offers
the codes once as `claim-codes.csv` through the import's one-time store
(new template `students_claim_codes.html`); `dashboard.alerts` adds
`unclaimed_without_code` while codes are required. Docs: operations guide
(claim codes, D5) and admin guide (bulk list, dashboard alerts). The five
new tests and the changed bulk-menu test failed first on the missing
function, alert and action (400). Full suite 1912 passed.

### WP-MQZ02 — "Real result" means the same on every page and export (C2; after Q1)

**Tests first** (`tests/test_students.py`, `tests/test_stats.py`,
`tests/test_reports_web.py`):

1. Pass, then fail a retake: `/admin/students`, `students.csv` and
   `stats.group_progress` all say passed (Q1 a). (Fails today in the
   student list.)
2. Void the pass: all three say "not passed", unchanged (every reader
   already skips void attempts).
3. An in-progress real attempt is counted the same way in `students.csv`
   and `group_progress` ("real attempts" = submitted, non-void). (Fails
   today: 2 vs 1.)
4. A student without real attempts shows "–"/empty everywhere, unchanged.

**Change.** One `students.real_results(conn, ids) -> dict[int, str]` (and
the attempt count) used by `list_students`, `students_csv` and
`group_progress`.

**Exit criteria.** Tests 1–4 pass; suite and linters green.

**Outcome (2026-12-12).** One rule in `students.real_results` (Q1 a): a
counted pass stands; otherwise an open real attempt is "in progress";
otherwise any submitted real attempt is "failed"; void attempts never
count, and "real attempts" means submitted, non-void ones. The student
list, `students.csv` and `stats.group_progress` all use it; the student
list now also shows "In progress", and `group_progress` no longer counts
an open attempt. `_latest_real` is gone. The tests went into
`tests/test_reports_web.py` (one place that sees all three readers) rather
than three files: the pass-then-fail test failed first on the student list
(`failed`), the open-attempt test on `students.csv` (`''`). The existing
"latest" test still passes (its latest attempt is the pass). Full suite
1914 passed.

### WP-MQZ03 — Registration codes cannot be guessed unnoticed (C3; after Q4)

**Tests first** (`tests/test_registration.py`, `tests/test_register_web.py`,
`tests/test_groups.py`):

1. A registration with a wrong code records one `login_failure` row for
   the client address. (Fails today: none.)
2. After 50 wrong codes from one address in the window, the next
   `/register` POST waits the per-IP delay (recorded by the `sleeps`
   fixture). (Fails today.)
3. `groups.set_reg_code` refuses a 7-character code and accepts an
   8-character one; regenerated codes are unchanged. (Fails today.)
4. A registration with the right code, a form mistake (password mismatch)
   and a refused existing e-mail: no failure row for the form mistake,
   unchanged generic messages.

**Change.** `/register` becomes `async` like `/claim`: `throttle.assess`
for the address before the work, `throttle.record_failure` on a wrong code
(keyed by a fixed pseudo e-mail such as `register:`, so only the per-IP
rule applies); `_CODE` minimum 8. Docs: the operations guide's
registration-code paragraph.

**Exit criteria.** Tests 1–4 pass; suite and linters green.

**Outcome (2026-12-12).** `registration.register` takes the client
address and records a wrong or missing code as a failed sign-in under
`REGISTER_KEY = "register:"` (a private `_WrongCode(Refused)` tells it
apart from the other refusals; the student still sees the one generic
message) and logs a WARNING. `/register` is `async` like `/claim`: it asks
`throttle.assess` with the typed e-mail, so only the per-address rule (a
2 s delay from 50 failures in 15 minutes) can apply and a class behind one
address is slowed, never blocked. Typed codes are 8 to 32 characters
(`groups._CODE`, the message and the group page's field). Docs: operations
guide. Tests failed first on the missing `ip` argument, on the 4- and
7-character codes being accepted, and on 0 recorded failures. Full suite
1920 passed.

### WP-MQZ04 — A void attempt reads as void everywhere (C4, C6; after Q2)

**Tests first** (`tests/test_exam_web.py`, `tests/test_admin_attempts_web.py`,
`tests/test_attempts.py`):

1. A voided pass: the student's result page says "Void: does not count",
   not "Passed", and offers no certificate. (Fails today.)
2. The void form on the review says the student will see the reason (Q2
   a). (Fails today.)
3. Autosave into an attempt voided while in progress raises `Closed` with
   "voided" in the message; the page flashes it. (Fails today.)
4. The review of a void attempt offers no *Raise the feedback level*
   form; a submitted one still does. (Fails today for the void case.)

**Change.** `result.html` verdict branch for `status == "void"`; the void
hint; `save_answer`'s message by status; `higher = []` unless submitted.

**Exit criteria.** Tests 1–4 pass; suite and linters green.

**Outcome (2026-12-12).** The result page's verdict reads "Void: does not
count" for a void attempt (no pass/fail colour); the void form says the
student sees the reason (Q2 a); `save_answer` raises `Closed("Your teacher
voided this exam; it takes no more answers.")` for a void attempt and the
exam route flashes the exception's own text instead of a fixed "already
submitted"; the review offers *Raise the feedback level* only for a
submitted attempt. Admin guide: the void bullet. Deviation from the C4
**Fix** text: the score line of a voided attempt is still shown to the
student (at its stored level); only the verdict was wrong, and the student
guide promises nothing more. The certificate link was already absent
(`certificate` requires `submitted`); test 1 keeps that as a regression
check. Tests failed first on "Passed", the hint text, the raise form and
the "already submitted" message. Full suite 1924 passed.

### WP-MQZ05 — Small items (C5, C7, C8, C9, C10, P1)

**Tests first** (`tests/test_profile_store.py`, `tests/test_web_plumbing.py`,
`tests/test_stats.py` or `tests/test_reports_web.py`, `tests/test_cli.py`,
`tests/test_attempts.py`):

1. `profile_store.unarchive` of a real profile whose prerequisite is
   archived raises `ProfileError` naming it. (Fails today.)
2. A bank upload of 6.5 MB whose `questions.json` is 5.2 MB answers 400
   with the `size` error for `questions.json`, not 413. (Fails today.)
3. `charts.bars([("A", 69.96)], …)` labels "69.9 %". (Fails today: "70 %".)
4. `miquiz-admin backup --keep 0` exits 2. (Fails today: 1.)
5. `attempts.start` parses `questions_json` once: patch `json.loads` with
   a counter and expect 2 calls (questions, answers). (Fails today: 3.)
6. `csvio.write_csv` keeps `-0.250` and `12` as they are and still guards
   `-1+2`, `=SUM(A1)` and `@x`; `items.csv` with a negative discrimination
   has no apostrophe. (Fails today for the numbers.)

**Change.** As in each finding's **Fix**.

**Exit criteria.** Tests 1–6 pass; suite and linters green; one start of
the 40-question profile on the measurement database ≤ 14 ms (from 19 ms;
the target is the measured parse share, not a guess).

**Outcome (2026-12-12).** C5: `profile_store.unarchive` runs
`check_prerequisite` first. C7: `LARGE_BODY_LIMIT = 2 * bank.MAX_FILE_BYTES
+ 64 KB`, so a 5.2 MB `questions.json` gets the validation report's size
error (the body-limit test changed with it). C8: bar labels use
`stats.floor_tenth` (they now read "70.0 %", not "70 %", for a round
value). C9: `--keep` has a positive-int argparse type; `--keep 0` exits 2
before anything is made. C10: `csv_safe` leaves a plain number
(`-?\d+(\.\d+)?`) alone; `-1+1` and `-1e3` stay guarded, and the old test
that listed `-1` as a formula starter now lists `-1+1` instead; the number
rule is tested on `csv_safe` itself, not through `items.csv`. P1:
`_start_in` parses `questions_json` once and hands the view to `assess`
(new keyword `view`); the review's "three parses" counted the answers
parse, so the test expects one questions parse (it was two). Measured on
the database of §4: one start 11.7–12.2 ms (from 19 ms; target ≤ 14 ms
met), 30 simultaneous starts 0.95–1.06 s (from 1.30 s), longest autosave
wait 0.87–0.89 s (from 1.24 s). D2 (the `security.py` docstring) was fixed
here with the limit it describes. Tests failed first on each item. Full
suite 1934 passed.

### WP-MQZ06 — Comments, docstrings and docs say what the code does (D1–D6)

**Tests first.** None of behaviour; `tests/test_docs.py` stays green.

**Change.** The texts of §5, re-checked against the code as it ends up
after WP-MQZ01–05; re-walk the operations guide's "Getting students in"
and "End of a course" sections and the admin guide's attempts section
against the new behaviour (lessons-learned §B1).

**Exit criteria.** Every row of §5 fixed; `make docs-all` (or `mkdocs
build`) clean; suite green.


**Outcome (2026-12-12).** D1 (install guide: throttling, not the audit
log, counts a class as one address), D3 (settings docstring and comment),
D4 (dashboard, navigation and home texts: the link check is kept, the
"later work package" reasons removed) and D6 (design §5.5 marked as built)
fixed here; D2 went with WP-MQZ05 and D5 with WP-MQZ01. Re-walked the
operations guide's "Getting students in" and the admin guide's students and
attempts sections against the new code; both were updated in their WPs.
`tests/test_docs.py` and `mkdocs build` clean. Full suite 1934 passed.

---

## 9. Out of scope, noted

- `miquiz/deploy/` (installer and `miquiz.sh`), `miquiz/scripts/`
  (`mkrelease.sh`, `mkbump`), `miquiz/docs-build/`, the Containerfile and
  compose files, and `static/css/theme.css` were not reviewed; they have
  their own tests (`test_deploy_scripts.py`, `test_mkrelease.py`,
  `test_container_files.py`, `test_handbook.py`).
- `/healthz` is liveness only and never touches the database
  (`app.py:179-182`), so a container whose database became unreadable stays
  "healthy". This is the documented design (§12.3), not a defect; noted
  because lessons-learned §A2 asks for it.
- The one-time download store is shared by all admins and holds at most
  20 items (`oneshot.py:36-41`); a 21st offer within ten minutes evicts the
  oldest, which then reads as "expired". Not reachable by one school's
  admins in practice; no change proposed.

No out-of-scope defect was found, so no `Lnnn` entry was added to
`EduMatcher-For-Later-ToDo.md`.
