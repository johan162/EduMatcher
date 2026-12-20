# Admin guide

A one-page tour for the teacher who runs the exams. Each screen is shown in
the light and the dark theme (*Display* menu, top right). Setting up the
server is in [Installing miquiz](install.md); backups, upgrades and the end of a
course are in [Running miquiz](operations.md).

## 1. Dashboard

The first page after signing in. It counts active students, accounts
waiting for approval and exams in progress, and lists what *needs your
attention*: an unsaved time zone, no active question bank, unclaimed
students without a claim code, profiles the bank
cannot satisfy, students in two groups with different profiles, real exams
that had to reuse questions the student had already seen, and untimed exams
left open for more than a day. Each alert links to the page that fixes it.

| Light | Dark |
|---|---|
| ![Dashboard, light theme](images/admin-home-light.webp) | ![Dashboard, dark theme](images/admin-home-dark.webp) |

## 2. Settings and the question bank

Start with *Settings*: the **time zone** first, then the institution name
(shown on reports and certificates), how students get accounts, the
comparison students see, and the privacy notice. Under *Look* you can have
the big numbers on *Dashboard* and *Statistics* drawn as glowing **nixie
tubes**; this applies to every admin, and printouts keep ordinary numbers.
For certificates, choose a **modern straight frame** or an **old fashioned
curly frame**. The choice applies to existing certificates as well as new
ones, on screen and when printed or saved as PDF.

The **book link** turns the chapter names on result pages into links. By
default it points at the published book, and `{anchor}` at its end stands
for the heading of each chapter, so leave it in place. Only a copy of the
book with a separate page per chapter needs another address, built from the
parts the page explains under the field. *Check link* tries the address
before you save it: the server opens it and looks for the chapters that the
active bank refers to, so that server needs internet access.

Then upload the bank on *Question bank*: `questions.json` and either
`answers.json` or the encrypted `answers.json.gpg`. For a `.gpg` file, enter
its passphrase; the server decrypts it in memory without writing a plaintext
file. Use HTTPS on a network. The database and backups contain the decrypted
answers. Tick *Activate* to use the bank. Each upload is a version. Exams
already started keep the questions they drew, so activating a new version
mid-course is safe. *Browse* shows every question with its key.
*Delete…* removes a version uploaded by mistake. It is offered only while
the version is not active and no exam has been drawn from it.

| Light | Dark |
|---|---|
| ![Settings, light theme](images/admin-settings-light.webp) | ![Settings, dark theme](images/admin-settings-dark.webp) |
| ![Dashboard with nixie tubes, light theme](images/admin-home-nixie-light.webp) | ![Dashboard with nixie tubes, dark theme](images/admin-home-nixie-dark.webp) |
| ![Question bank, light theme](images/admin-bank-light.webp) | ![Question bank, dark theme](images/admin-bank-dark.webp) |

## 3. Exam profiles

A **profile** says what an exam draws and how it is marked: the number of
questions (or a number per area, or a mix of difficulties), areas,
difficulties, the time limit, the pass mark, and how much feedback the
student gets. A **real** profile also sets the number of attempts, a
cooldown between them, and a practice minimum before the first attempt.

The *Pool check* on the right updates as you type and says whether the
active bank can satisfy the profile. A yellow note warns when a student
could have seen most of a real exam's questions in practice.

*Statements per question* is 3, 4 or 5. Every question in the bank has
five; with 3 or 4, each exam shows a random choice of them, always with at
least one true statement. A question is then worth the number of true
statements shown, so two students can have different maximum scores, and the
pass mark applies to each one's own maximum. An explanation that refers to a
statement the student did not get quotes it. Changing the setting does not
affect exams already started.

| Light | Dark |
|---|---|
| ![Profile editor, light theme](images/admin-profile-light.webp) | ![Profile editor, dark theme](images/admin-profile-dark.webp) |

## 4. Students and groups

*Students → Add a student* or *Import from CSV* (`name,email[,groups]`).
Hand out the claim codes from the one-time `claim-codes.csv`. Select
students for bulk actions: add to or remove from a group, assign a profile,
grant extra attempts, reset passwords, make new claim codes, approve,
disable, or delete.

A **group** gives all its members the same practice and real profile,
optionally with a time window for the real exam (in the school time zone).
Its **registration code** lets students who register themselves join it.
A student's own assignment overrides the group's, and the student page shows
where each profile comes from.

| Light | Dark |
|---|---|
| ![Students, light theme](images/admin-students-light.webp) | ![Students, dark theme](images/admin-students-dark.webp) |
| ![A group, light theme](images/admin-group-light.webp) | ![A group, dark theme](images/admin-group-dark.webp) |

## 5. Attempts

*Attempts* lists every exam, filterable by student, group, profile, kind,
status and date. The review always shows the full key with the student's
marks, whatever feedback level the student saw. From the review you can:

- **Force submit** an exam that is still open (it is graded at once).
- **Void** an attempt, with a reason (a fire alarm, a technical fault). It
  then does not count towards the student's attempts, pass status or
  statistics. The student's result page says "Void: does not count" and
  shows your reason, so write it for the student.
- **Raise the feedback level** after the exam period, so students can see
  more. A warning says when that would reveal questions the student may
  meet again in a retake.

*Verify a certificate* checks a printed certificate id.

| Light | Dark |
|---|---|
| ![Attempt review, light theme](images/admin-attempt-light.webp) | ![Attempt review, dark theme](images/admin-attempt-dark.webp) |

## 6. Statistics and reports

*Statistics* covers a selection (profile, kind, group, dates): attempts,
pass rate, mean and median score, a score histogram with the pass mark, the
average per area, and an **item analysis**. For each question, facility is
how much of it students got right, and discrimination says whether strong
students did better on it than weak ones. Questions that are very hard or
discriminate negatively are flagged for a second look. Practice attempts
are left out unless you choose them, and voided attempts always are.

*Reports* exports the same selection as CSV (attempts, students, items)
for a spreadsheet, and prints a group report or a student's report. The
CSV files open directly in Excel, and the delimiter follows *Settings*.

| Light | Dark |
|---|---|
| ![Statistics, light theme](images/admin-statistics-light.webp) | ![Statistics, dark theme](images/admin-statistics-dark.webp) |
| ![Reports, light theme](images/admin-reports-light.webp) | ![Reports, dark theme](images/admin-reports-dark.webp) |

## Good to know

- Every change an admin makes is in the *Audit log*.
- All admins have the same rights. Add colleagues on *Admins*.
- Times are always shown in the school time zone, with the zone named.
- An exam that runs out is graded at its deadline, even if the student
  closed the browser. Answers are saved as they are marked.
