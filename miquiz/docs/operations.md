# Running miquiz

How to run a course with miquiz once it is installed
([Installing miquiz](install.md)). Commands are shown for the container
(`podman compose exec miquiz …`). For a native install, run the same
`miquiz-admin` command with `--data-dir`. Docker users replace `podman`
with `docker`.

- [The time zone](#the-time-zone)
- [Getting students in: claim codes and registration codes](#getting-students-in)
- [The privacy notice](#the-privacy-notice)
- [Backup](#backup)
- [Restore](#restore)
- [Upgrade](#upgrade)
- [Stop and restart](#stop-and-restart)
- [The end of a course: deleting student data](#the-end-of-a-course)
- [Confidential files](#confidential-files)
- [Logs and troubleshooting](#logs-and-troubleshooting)

## The time zone

Set *Admin → Settings → General → Time zone* first, to an IANA name such as
`Europe/Stockholm`. Until it is saved, the dashboard shows a reminder and
times are shown in UTC.

The server's own clock zone is never used: inside the container it is UTC,
and an exam window typed as 09:00 would otherwise open an hour or two off.
Every time an admin types in (exam windows, date filters) is read in the
school zone and stored as UTC. Every time shown is converted back, with the
zone name next to it. Changing the zone changes how times are shown, not
when a window opens.

## Getting students in

There are two ways, and they can be combined.

**1. The teacher adds the students (recommended).** *Admin → Students → Add
a student*, or *Import from CSV* with the columns `name,email[,groups]` (a header
row; several groups separated by `;`). Imported accounts are *unclaimed*:
each student sets their own password on the *Set up your account* page with
their e-mail address.

- **Claim codes** (on by default: *Settings → Accounts and registration →
  Require a claim code to set up the account*). Anyone who knows a classmate's e-mail could
  otherwise claim that account first. With the setting on, every added or
  imported student gets an 8-character code, and claiming needs both the
  e-mail and the code.
- After an import, the codes are offered **once** as `claim-codes.csv`.
  The download is held in memory for ten minutes and is never written to
  the server's disk. Print it and hand each student their slip. After
  *Add a student* the single code is shown on the page.
- A lost code can be replaced on the student's page (*New claim code*)
  while the account is unclaimed.
- Treat `claim-codes.csv` like passwords: delete it after printing, and
  never commit it (`.gitignore` excludes it).
- If an account is claimed by the wrong person anyway: disable it, reset
  its password, and give the student the temporary password.

**2. Students register themselves** (off by default: *Settings → Accounts
and registration → Students may create their own account*).

- **Registration codes.** Each group can have its own code (*Groups →* the
  group *→ Registration code*). A student who registers with it joins that
  group. While *Require a group's registration code* is on, a missing or
  wrong code is refused. With it off, students join the *Default group*,
  if one is set.
- **Allowed e-mail domains.** Restricts registration to, for example,
  `school.se` or `*.school.se`.
- **Approval.** With *A teacher approves each new account* on, new accounts
  wait on the dashboard until an admin approves or rejects them.

## The privacy notice

*Settings → Privacy notice* takes Markdown. It is shown on the registration
and account set-up pages and linked from every page's footer. A template to
adapt (replace the parts in brackets):

```markdown
**What we store.** Your name, your e-mail address, the groups you are in,
and your exam attempts: the questions you were given, the answers you
marked, your scores and when you took each exam.

**Why.** To run the practice and real exams of [course name] and to
give you and your teachers your results.

**Who can see it.** Your teachers at [school name] (the admins of this
site). Other students cannot see your name or results. Where a comparison
is shown, it is an average or a percentile over at least five students.

**Where.** On a server run by [school name] at [location]. Nothing is sent
to other companies, and the site loads nothing from the internet.

**How long.** Until the end of [course name], when all student accounts
and their attempts are deleted. Backups made before then are kept for
[N days] and then deleted.

**Your rights.** You can ask [contact] to see, correct or delete your
data at any time.
```

## Backup

```bash
podman compose exec miquiz miquiz-admin backup
podman compose exec miquiz miquiz-admin backup --keep 14   # and prune old ones
```

A backup is safe while the server runs. It writes the directory
`miquiz-data/backups/miquiz-<UTC timestamp>/` with three files: a
consistent copy of `miquiz.db` (SQLite online backup, then an integrity
check), `secret.key` and `miquiz.toml`. `miquiz-admin backup OUT` writes to
the directory `OUT` instead (it must not exist yet).

- **Retention.** `--keep N` deletes all but the newest *N* timestamped
  backups in `backups/`. Other entries there are never touched. A nightly
  host cron job, for example:

  ```cron
  30 2 * * * cd /srv/miquiz && podman compose exec -T miquiz miquiz-admin backup --keep 14
  ```

- **Off the machine.** Copy `miquiz-data/backups/` to another disk by your
  usual means. Backups are confidential (below).
- **Never copy the live `miquiz.db` itself**: while the server runs, part
  of the data is in `miquiz.db-wal`, and such a copy is unreliable.
- **Before a risky step** (an upgrade, a bulk delete), make a backup first.

## Restore

1. Stop the server: `podman compose down`.
2. Move `miquiz.db`, `miquiz.db-wal` and `miquiz.db-shm` out of
   `miquiz-data/`. Never leave a `-wal` file next to a restored database:
   SQLite would apply it.
3. Copy `miquiz.db` and `secret.key` from the backup directory into
   `miquiz-data/`, and fix their ownership as in the
   [ownership table](install.md#ownership-of-the-data-directory)
   (`podman unshare chown 10001:10001 miquiz-data/*`).
4. Start again: `podman compose up -d`.

Sessions in the backup have usually expired, so everyone signs in again.
Certificates printed before the backup still verify, because the backup
holds the same `secret.key`. Without that key, printed certificates no
longer verify and everyone is signed out.

## Upgrade

1. Make a backup.
2. Set the new version in `.env`: `MIQUIZ_TAG=1.1.0`.
3. `podman compose pull && podman compose up -d`. The container is
   recreated, and the data directory carries over.

If the new version has a different database schema, the server refuses to
start against the old database and says so. Keep the old tag for that
database. A schema change is named in the release notes.

Native install: `git pull` (or check out the new `miquiz-v*` tag),
`poetry install --only main`, and restart the service.

## Stop and restart

`podman compose stop` (or SIGTERM to a native server) stops the server
cleanly. It finishes open requests, folds the WAL into `miquiz.db` and exits
within the 15-second grace period.

Exams in progress survive a restart. Their deadlines are stored, so any
exam that ran out while the server was down is graded at the deadline as
soon as it is back, and students resume where they were.

## The end of a course

Student data should not be kept longer than needed. At the end of a course:

1. Export what you must keep: *Admin → Reports* (CSV files or the printable
   group report).
2. Make a backup if you want a safety copy, and note that **backups still
   hold the data** until you delete them.
3. Delete the students:
   - a whole group: *Groups →* the group *→ Delete the students in the
     group…* (the group itself is kept for the next course), or
   - any selection: *Students*, select, *Delete…* (with *Apply to all …
     matching the filters* for more than one page).

   The confirmation page shows how many students and attempts will be
   removed, and you type the number of students to confirm. Admin accounts
   are never included.
4. Delete old backups that still hold the deleted students, as your privacy
   notice promises.

Deleting a student removes the account, sessions, group memberships,
assignments, extra attempts and every attempt with its answers. In the
audit log, the student's name and e-mail are replaced by a keyed
pseudonym (`deleted:…`), so the log keeps its shape without naming them.

## Confidential files

Treat these like a gradebook:

- `miquiz.db` and **every backup**: they hold the answer key and all
  student data.
- `secret.key`: whoever has it can forge sessions and certificate ids.
- A decrypted `answers.json` and `claim-codes.csv`: delete them after use.

`init` creates the database and key with mode 0600 and `backups/` with
0700, and each backup's files are written 0600.

## Logs and troubleshooting

- Logs go to standard output: `podman compose logs -f miquiz`.
- **The container restarts at once**: read the log. It is almost always
  the [ownership](install.md#ownership-of-the-data-directory) step or a
  `secret.key` without a database.
- **"Time zone is not set" on the dashboard**: save *Settings → General*.
- **A student cannot sign in**: the student's page shows a lockout
  (*Clear the lock*). Failed sign-ins are throttled per account and
  computer. *Reset password* gives a temporary password that must be
  changed at the next sign-in. On the command line:
  `miquiz-admin reset-password student@school.se`.
- **All admins locked out**: `miquiz-admin create-admin` or
  `miquiz-admin reset-password` on the server.
- **A certificate's authenticity**: *Attempts → Verify a certificate* takes
  the id printed on it.
