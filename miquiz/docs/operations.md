# Running miquiz

How to run a course with miquiz once it is installed
([Installing miquiz](install.md)). Commands are shown for the one-command
install, whose control script is `~/.miquiz/miquiz.sh` (written `miquiz.sh`
below). With compose, the same `miquiz-admin` commands run through
`podman compose exec miquiz …`; on a native install, add `--data-dir`.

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
  while the account is unclaimed. For many students at once, select them
  on *Students* and choose *New claim codes*: unclaimed students get a new
  code (any earlier one stops working), offered once as `claim-codes.csv`;
  everyone else is skipped.
- Students added or imported while the setting was **off** have no code.
  Switching it on later locks them out until they get one; the dashboard
  then says how many unclaimed students have no code. Filter *Students* by
  *Unclaimed*, select all, and choose *New claim codes*.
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
  if one is set. A code you type is 8 to 32 characters (*Make a new code* makes
  an 8-character one). Wrong codes count as failed sign-ins of the
  computer's address, so guessing them slows down; each one is also
  logged as a warning (`registration with a wrong code from …`).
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
miquiz.sh backup
miquiz.sh backup --keep 14     # and keep only the newest 14
```

A backup is safe while the server runs. It makes a backup directory
`miquiz-<UTC timestamp>/` with three files: a consistent copy of
`miquiz.db` (SQLite online backup, then an integrity check), `secret.key`
and `miquiz.toml`. The control script then copies it to
`~/.miquiz/backups/`, owned by you, so it can go to another disk.

- **Retention.** `--keep N` deletes all but the newest *N* timestamped
  backups, both inside the data directory and in `~/.miquiz/backups/`.
  Other entries are never touched. A nightly cron job, for example:

  ```cron
  30 2 * * * $HOME/.miquiz/miquiz.sh backup --keep 14 >/dev/null
  ```

- **Off the machine.** Copy `~/.miquiz/backups/` to another disk by your
  usual means. Backups are confidential (below).
- **With compose:** `podman compose exec miquiz miquiz-admin backup` writes
  to `miquiz-data/backups/` (owned by UID 10001; `miquiz-admin backup OUT`
  writes to a directory of your choice).
- **Never copy the live `miquiz.db` itself**: while the server runs, part
  of the data is in `miquiz.db-wal`, and such a copy is unreliable.
- **Before a risky step** (an upgrade, a bulk delete), make a backup first.

## Restore

```bash
miquiz.sh restore ~/.miquiz/backups/miquiz-20261211T023000Z
```

It asks first, stops the server, moves the current database aside into
`data/pre-restore-<timestamp>/` (nothing is deleted), copies in the
backup's `miquiz.db` and `secret.key` with the right ownership, and starts
again.

With compose, by hand:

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

```bash
miquiz.sh upgrade                    # to the latest release
miquiz.sh upgrade --version 1.3.0    # to a given one
```

It makes a backup, pulls the new image, takes the control script of the
new release, recreates the container and waits until it is healthy. If the
new version does not start, for example because its database schema is
newer than your database, it **rolls back** to the version you had. Your
data is not changed by a failed upgrade. The installed version changes
only through this command.

With compose: make a backup, set `MIQUIZ_TAG=1.3.0` in `.env`, then
`podman compose pull && podman compose up -d`. If the new version refuses
the database (a schema change, named in the release notes), set the old
tag back.

PyPI package: make a backup, `pipx upgrade edumatcher-miquiz` (or
`pipx install --force edumatcher-miquiz==1.3.0`), and restart the service
([Upgrade](install-package.md#upgrade)). Native install from a checkout:
`git pull` (or check out the new `miquiz-v*` tag),
`poetry install --only main`, and restart the service.

## Stop and restart

`miquiz.sh stop` (or `podman compose stop`, or SIGTERM to a native server)
stops the server cleanly. It finishes open requests, folds the WAL into `miquiz.db` and exits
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

The browser can upload `answers.json.gpg` without creating a decrypted file;
the database and backups still contain the plaintext answer key.

`init` creates the database and key with mode 0600 and `backups/` with
0700, and each backup's files are written 0600.

## Logs and troubleshooting

- **Logs:** `miquiz.sh logs -f` (with compose: `podman compose logs -f miquiz`).
- **`miquiz.sh status`** shows the version, whether it is healthy, and
  the address.
- **The container stops at once**: read the log. With compose it is almost
  always the [ownership](install.md#ownership-of-the-data-directory) step;
  otherwise a `secret.key` without a database.
- **"Time zone is not set" on the dashboard**: save *Settings → General*.
- **A student cannot sign in**: the student's page shows a lockout
  (*Clear the lock*). Failed sign-ins are throttled per account and
  computer. *Reset password* gives a temporary password that must be
  changed at the next sign-in. On the command line:
  `miquiz.sh reset-password student@school.se`.
- **All admins locked out**: `miquiz.sh admin` or
  `miquiz.sh reset-password` on the server.
- **A certificate's authenticity**: *Attempts → Verify a certificate* takes
  the id printed on it.
