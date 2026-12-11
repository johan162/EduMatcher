# Running without a container

miquiz is also published on PyPI as the package `edumatcher-miquiz` (PyPI
did not accept the shorter name). Installing it gives two commands, `miquiz-srv` (the server) and `miquiz-admin` (setup,
admins, bank imports, backups). There is no container, no Poetry and no
source checkout. This suits a teacher's laptop, or a Linux server where
containers are not wanted.

- [Requirements](#requirements)
- [Try it on your own machine](#try-it-on-your-own-machine)
- [Install on a Linux server as a service](#install-on-a-linux-server-as-a-service)
- [Loading the question bank](#loading-the-question-bank)
- [Backup and restore](#backup-and-restore)
- [Upgrade](#upgrade)
- [Uninstall](#uninstall)
- [Without uv](#without-uv)
- [Compared with the container](#compared-with-the-container)

## Requirements

- Linux, macOS or Windows, on x86-64 or ARM.
- **uv**, the Python package manager. It installs miquiz in its own
  environment and, when the machine has no Python 3.14, downloads one just
  for it. The system Python is not touched, and no compiler is needed.
  Install uv once:

  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

  (On Windows: `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`.
  Other ways are in uv's documentation.)

- The data directory must be on a **local filesystem**, not NFS or SMB,
  because SQLite needs working file locks.

## Try it on your own machine

```bash
uv tool install edumatcher-miquiz
export MIQUIZ_DATA_DIR=~/miquiz-data     # where all of miquiz's state lives
miquiz-admin init
miquiz-admin create-admin --email t@school.se --name "Ada Teacher"
miquiz-srv
```

```text
INFO:     Uvicorn running on http://0.0.0.0:8700 (Press CTRL+C to quit)
```

Open <http://localhost:8700>, sign in, and continue with the
[admin guide](admin-guide.md). Other computers on the network reach it on
this machine's address, port 8700. Ctrl+C stops the server cleanly.

- `uv tool install` puts the two commands in `~/.local/bin`. If the shell
  does not find them, run `uv tool update-shell` and open a new terminal.
- **Set `MIQUIZ_DATA_DIR` every time**, for example in your shell profile.
  Without it, and without `--data-dir`, the data directory is
  `./miquiz-data` in whatever directory you started the command from. Started
  from somewhere else, miquiz would find no database.
- `init` creates the database, `secret.key`, a commented `miquiz.toml`,
  `backups/` and `imports/`. It never overwrites a database.
- `create-admin` asks for the password twice without echo. For scripts,
  `--password-stdin` reads one line from standard input.
- `miquiz-srv --bind 127.0.0.1` keeps it to this machine. `--port`
  changes the port. All settings are in
  [Configuration](install.md#configuration).

## Install on a Linux server as a service

This puts the program in `/opt/miquiz`, owned by root, and the data in
`/var/lib/miquiz`, owned by a dedicated `miquiz` account that has no
login. The server can then write only to its data, much like the
container. systemd starts it at boot and restarts it if it fails.

**1. Install the program** as root. The three variables keep everything
uv installs (miquiz, its packages, and a Python 3.14 if needed) under
`/opt/miquiz`, readable but not writable by the service:

```bash
sudo env UV_TOOL_DIR=/opt/miquiz/tools UV_TOOL_BIN_DIR=/opt/miquiz/bin \
    UV_PYTHON_INSTALL_DIR=/opt/miquiz/python \
    "$(command -v uv)" tool install edumatcher-miquiz
```

**2. Create the account and the data directory:**

```bash
sudo useradd --system --home-dir /var/lib/miquiz --create-home \
    --shell /usr/sbin/nologin miquiz
sudo chmod 0700 /var/lib/miquiz
sudo -u miquiz /opt/miquiz/bin/miquiz-admin init --data-dir /var/lib/miquiz
sudo -u miquiz /opt/miquiz/bin/miquiz-admin create-admin --data-dir /var/lib/miquiz \
    --email t@school.se --name "Ada Teacher"
```

**3. Add the service**, as `/etc/systemd/system/miquiz.service`:

```ini
[Unit]
Description=miquiz, the Market Infrastructure Quiz
After=network-online.target
Wants=network-online.target

[Service]
User=miquiz
Group=miquiz
Environment=MIQUIZ_DATA_DIR=/var/lib/miquiz
ExecStart=/opt/miquiz/bin/miquiz-srv
Restart=on-failure
UMask=0077
# Write access only to the data directory.
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=/var/lib/miquiz
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now miquiz
systemctl status miquiz
journalctl -u miquiz -f          # the server log
```

`systemctl stop miquiz` stops it cleanly: open requests finish and the
database is checkpointed. The log then shows "Finished server process",
and systemd counts the exit as clean.

**Admin commands** run as the `miquiz` account, with the data directory:

```bash
sudo -u miquiz /opt/miquiz/bin/miquiz-admin reset-password --data-dir /var/lib/miquiz student@school.se
```

To save typing, an alias such as
`alias miquiz-admin='sudo -u miquiz env MIQUIZ_DATA_DIR=/var/lib/miquiz /opt/miquiz/bin/miquiz-admin'`
works for every command below.

For HTTPS, put a reverse proxy in front, exactly as for the container:
[HTTP on a LAN, or HTTPS behind Caddy](install.md#http-on-a-lan-or-https-behind-caddy).
Then set `cookie_secure = true` in `/var/lib/miquiz/miquiz.toml` and
listen only on localhost (`bind = "127.0.0.1"`).

## Loading the question bank

The simplest way is to upload the bank in the browser: *Admin → Question
bank → Upload*, with *Activate* ticked. The plaintext answer key then never
sits on the server's disk.

From the command line, `miquiz-admin` reads the two files directly:

```bash
miquiz-admin import-bank questions.json answers.json --activate
```

On the server, the `miquiz` account must be able to read them. Copy them
into `/var/lib/miquiz/imports/` (with `sudo install -o miquiz -m 0600`),
import from there, and delete them afterwards. Where the files come from,
and why the answer key is confidential, is in
[Loading the question bank](install.md#loading-the-question-bank).

## Backup and restore

```bash
miquiz-admin backup               # backups/miquiz-<UTC timestamp>/ in the data directory
miquiz-admin backup --keep 14     # and keep only the newest 14
```

A backup is safe while the server runs. It holds a consistent copy of
`miquiz.db`, `secret.key` and `miquiz.toml`, and it is as confidential as the
database ([Backup](operations.md#backup)). Copy `backups/` to another disk.
On the server, a nightly backup in the `miquiz` account's crontab
(`sudo crontab -u miquiz -e`):

```cron
30 2 * * * MIQUIZ_DATA_DIR=/var/lib/miquiz /opt/miquiz/bin/miquiz-admin backup --keep 14 >/dev/null
```

**Restore:**

1. Stop the server (Ctrl+C, or `sudo systemctl stop miquiz`).
2. Move `miquiz.db`, `miquiz.db-wal` and `miquiz.db-shm` out of the data
   directory. Never leave a `-wal` file next to a restored database:
   SQLite would apply it.
3. Copy `miquiz.db` and `secret.key` from the backup into the data
   directory. On the server, keep them owned by `miquiz` with mode 0600:
   `sudo install -o miquiz -g miquiz -m 0600 BACKUP/miquiz.db BACKUP/secret.key /var/lib/miquiz/`.
4. Start the server again.

## Upgrade

Make a backup first, then:

```bash
uv tool upgrade edumatcher-miquiz                   # on your own machine
```

On the server, upgrade with the same three variables as the install, then
restart:

```bash
miquiz-admin backup
sudo env UV_TOOL_DIR=/opt/miquiz/tools UV_TOOL_BIN_DIR=/opt/miquiz/bin \
    UV_PYTHON_INSTALL_DIR=/opt/miquiz/python \
    "$(command -v uv)" tool upgrade edumatcher-miquiz
sudo systemctl restart miquiz
```

- **Choosing the version.** `uv tool install edumatcher-miquiz==1.3.0` installs
  exactly that release (or goes back to it). A release installed that way
  stays put: `uv tool upgrade` keeps to the `==1.3.0` until you install
  another version. For a course, pin the version you tested.
- **Release candidates** (such as `1.4.0rc1`) are installed only when asked
  for by number.
- **A schema change.** A release that changes the database refuses to
  start against an older database and says so; it changes nothing. Install
  the previous version again (`uv tool install edumatcher-miquiz==<old version>`) and
  read the release notes.
- `uv tool list` shows the installed version, and so does
  `miquiz-srv --version`.

## Uninstall

```bash
uv tool uninstall edumatcher-miquiz
```

That removes the program, not the data directory, which you delete
yourself once you no longer need it
([The end of a course](operations.md#the-end-of-a-course)). On the server:

```bash
sudo systemctl disable --now miquiz
sudo rm /etc/systemd/system/miquiz.service
sudo rm -rf /opt/miquiz
sudo userdel miquiz               # /var/lib/miquiz, the data, stays until you remove it
```

## Without uv

Any tool that installs a Python package works, given a Python 3.14 or
newer. With pipx: `pipx install edumatcher-miquiz`. With a plain virtual environment:

```bash
python3.14 -m venv /opt/miquiz
/opt/miquiz/bin/pip install edumatcher-miquiz
/opt/miquiz/bin/miquiz-srv --version
```

The commands are then in that environment's `bin/`. Everything else in this
guide is the same.

## Compared with the container

| | Container | This package |
|---|---|---|
| Install | one command, needs Podman or Docker | `uv tool install edumatcher-miquiz` |
| Isolation | non-root user, read-only file system, no capabilities | what you set up (the service above comes close) |
| Control | `miquiz.sh` (status, backup, upgrade with rollback, ...) | `miquiz-admin`, `uv`, and your service manager |
| Upgrade rollback | automatic | install the previous version by hand |
| Data directory | `~/.miquiz/data` (`/data` inside) | wherever `MIQUIZ_DATA_DIR` points |

The application is the same: the image is built from the same wheel, and
both are released from the same tag.
