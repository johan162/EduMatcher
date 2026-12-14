# Installing miquiz

miquiz runs as one server process with all of its state in one **data
directory**. There are four ways to run it:

- **One command** that installs and starts the published container image
  and leaves a small control script behind. This is the recommended way for
  a school.
- **Compose or a plain container command**, for those who manage
  containers themselves.
- **The PyPI package**, `pipx install edumatcher-miquiz`, with no container. It
  has its own guide: [Running without a container](install-package.md).
- **Natively** with Python 3.14 and Poetry, from a checkout (for
  development).

Either way the server listens on port **8700** and the first admin is
created on the command line. Everything after that happens in the browser.

- [Requirements](#requirements)
- [Install with one command](#install-with-one-command)
- [The control script](#the-control-script)
- [Compose or a plain container (advanced)](#compose-or-a-plain-container-advanced)
- [Ownership of the data directory](#ownership-of-the-data-directory)
- [Native install](#native-install)
- [Loading the question bank](#loading-the-question-bank)
- [The data directory](#the-data-directory)
- [Configuration](#configuration)
- [HTTP on a LAN, or HTTPS behind Caddy](#http-on-a-lan-or-https-behind-caddy)
- [Rules and limits](#rules-and-limits)

Day-to-day running (backup, restore, upgrade, the end of a course) is in
[Running miquiz](operations.md).

## Requirements

- A machine on the classroom network: a small Linux server, a NAS that
  runs containers, or a teacher's laptop. A class of 30 needs very little
  CPU or memory. A load test with 100 students autosaving had a p95
  response time of about 25 ms.
- **For the container:** Podman or Docker, on Linux, macOS or Windows
  (WSL). Nothing else: no compose, no Python. Both amd64 and arm64 hosts
  work.
- **For the PyPI package:** Python 3.14 and pipx
  ([Running without a container](install-package.md)).
- **For a native install from a checkout:** Python 3.14 and Poetry 2.
- The data directory must be on a **local filesystem**, not NFS or SMB,
  because SQLite needs working file locks.
- No internet access is needed once the image has been pulled or the
  packages installed. All styles, scripts and fonts are bundled.

## Install with one command

```bash
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh | bash
```

```text
miquiz installer
  ✓ podman 5.8.9 found
  ✓ latest release: 1.2.0
  ✓ installed into /home/teacher/.miquiz
  ✓ image ghcr.io/johan162/miquiz:1.2.0
  ✓ data directory /home/teacher/.miquiz/data, owned by UID 10001 inside the container
  ✓ started ghcr.io/johan162/miquiz:1.2.0; healthy after 2 s

Create an admin account
  E-mail: t@school.se
  Name:   Ada Teacher
Password:
Repeat password:
created admin t@school.se

miquiz is running:  http://192.168.1.40:8700   (this machine: http://localhost:8700)
Manage it with:     /home/teacher/.miquiz/miquiz.sh   (status, logs, backup, upgrade, ...)
```

Open the address, sign in, and continue with the
[admin guide](admin-guide.md).

What the command does:

- It uses Podman if it is installed, else Docker.
- It looks up the **latest release** (the newest `miquiz-vX.Y.Z` tag; release
  candidates are skipped) and **pins** it in `~/.miquiz/miquiz.env`. Restarts
  never change the version in the middle of a course. Only
  `miquiz.sh upgrade` does.
- It downloads the control script `miquiz.sh` from that same release, so
  script and image always match.
- It gives the data directory to the server's user inside the container,
  whatever the runtime. No `sudo` and no ownership table are needed.
- It starts the container with the same hardening as `compose.yaml`
  (read-only root, no capabilities, `no-new-privileges`), waits until it is
  healthy, and asks for the first admin. The questions go to your
  terminal, even though the script arrives through a pipe.

Options go after `bash -s --`:

```bash
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh | bash -s -- --port 80 --dir /srv/miquiz
```

| Option | Meaning |
|---|---|
| `--version X.Y.Z` | install this release instead of the latest (also a release candidate such as `1.3.0-rc1`) |
| `--port N` | the host port (default 8700) |
| `--dir PATH` | the install location (default `~/.miquiz`) |
| `--engine podman\|docker` | choose the runtime when both are installed |
| `--admin-email ADDR`, `--admin-name NAME` | answer those questions in advance |
| `--no-admin` | create the first admin later with `miquiz.sh admin` |
| `--no-start` | download and prepare only |

To read the script before running it:

```bash
curl -fsSLO https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/deploy/install.sh
less install.sh
bash install.sh
```

## The control script

Everything lives in one directory, by default `~/.miquiz`:

```text
~/.miquiz/
  miquiz.sh    the control script
  miquiz.env   the pinned version, port and runtime
  data/        the server's data directory (/data in the container)
  backups/     backups copied out of the container, owned by you
```

| Command | Does |
|---|---|
| `miquiz.sh status` | version, state and address |
| `miquiz.sh start`, `stop`, `restart` | the container |
| `miquiz.sh logs [-f]` | the server log |
| `miquiz.sh url` | the addresses to open |
| `miquiz.sh admin` | create another admin account |
| `miquiz.sh reset-password EMAIL` | a temporary password for any account |
| `miquiz.sh import-bank Q.json A.json` | import and activate a question bank |
| `miquiz.sh backup [--keep N]` | a backup while running, copied to `backups/` |
| `miquiz.sh restore DIR` | restore one of those backups |
| `miquiz.sh upgrade [--version X.Y.Z]` | back up, then move to the latest (or given) release; rolls back if it does not start |
| `miquiz.sh autostart` | start miquiz when the machine boots |
| `miquiz.sh uninstall [--keep-data]` | remove the container and, unless kept, all data |

**Starting at boot.** Docker restarts miquiz by itself once the Docker
service starts at boot. Rootless Podman needs a user service:
`miquiz.sh autostart` enables `podman-restart.service` and lingering for your
account, so miquiz starts even when nobody logs in.

## Compose or a plain container (advanced)

The image is `ghcr.io/johan162/miquiz`, public, with a tag per release plus
`X.Y` and `latest`. `compose.yaml` runs it with the same hardening as the
control script:

```bash
mkdir miquiz && cd miquiz
curl -fsSLO https://raw.githubusercontent.com/johan162/EduMatcher/HEAD/miquiz/compose.yaml
echo "MIQUIZ_TAG=1.2.0" > .env                 # pin a release for the course
mkdir miquiz-data && podman unshare chown 10001:10001 miquiz-data   # see the table below
podman compose up -d                           # or: docker compose up -d
podman compose exec miquiz miquiz-admin create-admin --email t@school.se --name "Teacher"
```

Without `.env`, `MIQUIZ_TAG` is `latest`, and a `pull` in the middle of an
exam period would change the app. `MIQUIZ_DATA=/srv/miquiz` and
`MIQUIZ_PORT=80` in `.env` move the data directory and the host port.

Without compose, one command does the same (Podman shown; Docker takes the
same flags):

```bash
podman run -d --name miquiz -p 8700:8700 \
  -v ./miquiz-data:/data:Z --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges \
  --restart unless-stopped ghcr.io/johan162/miquiz:1.2.0
podman exec -it miquiz miquiz-admin create-admin --email t@school.se --name "Teacher"
```

On the first start with an empty `/data`, the container initialises it
(database, `secret.key`, `miquiz.toml`, `backups/`, `imports/`) and says so
in its log. Later starts just run. The health check is
`python -m miquiz.healthcheck`. To run an image built from a checkout, see
[The container image](development.md#the-container-image).

## Ownership of the data directory

The one-command install does this for you. With compose or a plain `run`,
the bind-mounted directory must be writable by UID/GID **10001**, the
server's user inside the container:

| Runtime | One-time preparation |
|---|---|
| Docker (rootful, Linux) | `mkdir miquiz-data && sudo chown 10001:10001 miquiz-data` |
| Podman rootless (Linux) | `mkdir miquiz-data && podman unshare chown 10001:10001 miquiz-data` (the host then shows a subordinate UID such as 534288 as owner) |
| Podman rootless, files owned by you on the host | `podman run --userns=keep-id:uid=10001,gid=10001 ...` instead of the chown |
| Podman or Docker Desktop on macOS | nothing: the VM maps the files to you. The directory must be under `/Users`. |
| Named volume (either runtime) | nothing: the volume takes `/data`'s ownership from the image |

If this step is skipped, the container stops at once with a message that
names the UID it runs as:

```text
miquiz-srv: error: data directory /data is not writable by UID 10001 (GID 10001): Permission denied. ...
```

The container also refuses to start when `/data` holds a `secret.key` but no
`miquiz.db`. That looks like a lost or half-finished restore, and starting
with an empty database would hide it. Restore `miquiz.db`
([Restore](operations.md#restore)), or move `secret.key` away to
really start afresh.

## Native install

From a checkout, for development. To run miquiz without a container, the
[PyPI package](install-package.md) is simpler.

```bash
git clone https://github.com/johan162/EduMatcher.git && cd EduMatcher/miquiz
poetry install --only main
poetry run miquiz-admin init --data-dir /srv/miquiz
poetry run miquiz-admin create-admin --data-dir /srv/miquiz --email t@school.se --name "Teacher"
poetry run miquiz-srv --data-dir /srv/miquiz        # 0.0.0.0:8700
```

- `init` creates the layout and refuses to overwrite an existing database.
- `create-admin` and `reset-password` prompt for the password twice without
  echo. For scripts, `--password-stdin` reads one line from standard
  input. A password is never accepted as an argument, because it would end
  up in the shell history and the process list.
- Run the server under your service manager (a systemd unit with
  `User=miquiz` and `Restart=on-failure`, for example). It stops cleanly on
  SIGTERM.
- `--data-dir` can be replaced by `MIQUIZ_DATA_DIR`. Without either, the
  data directory is `./miquiz-data`.

## Loading the question bank

The bank is two files from *How a Financial Exchange Works*:
`questions.json` and the answer key `answers.json`. In the repository the
answer key is kept encrypted (`answers.json.gpg`).

**Preferred: upload in the browser.** *Admin → Question bank → Upload*, tick
*Activate*. Select `answers.json.gpg` and enter its passphrase, or upload an
already decrypted `answers.json`. Decryption uses GnuPG on the server and
writes no plaintext temporary file; the database and backups contain the
answers. Use HTTPS for the upload. The container includes GnuPG; native
installations need `gpg` and `gpgconf` on the server's PATH.

**Scripted, from the command line:**

The command-line import requires a decrypted `answers.json`; delete that copy
after use.

```bash
# one-command install: streams both files in, imports, activates, cleans up
~/.miquiz/miquiz.sh import-bank questions.json answers.json

# compose: copy into the mounted imports/ folder, import, then delete
cp questions.json answers.json miquiz-data/imports/
podman compose exec miquiz miquiz-admin import-bank \
    /data/imports/questions.json /data/imports/answers.json --activate
rm miquiz-data/imports/questions.json miquiz-data/imports/answers.json

# native
poetry run miquiz-admin import-bank --data-dir /srv/miquiz questions.json answers.json --activate
```

Both files are validated (size, schemas, cross-checks) before anything is
stored. An identical pair is reported and not stored twice. The image
itself can never contain an `answers.json`: the build context is a
whitelist, and the smoke test searches the image for one.

**Handling the answer key.** After the import, the answer key lives only
inside `miquiz.db`. That makes the database and every backup confidential
([Confidential files](operations.md#confidential-files)). Never commit a
plaintext `answers.json`, and do not leave it in `imports/`.

## The data directory

```text
miquiz-data/
  miquiz.toml   server settings (written commented-out by init; optional)
  miquiz.db     the database (plus miquiz.db-wal and -shm while running), 0600
  secret.key    32 random bytes: sessions, certificate ids, claim codes, 0600
  backups/      default target of `miquiz-admin backup`, 0700
  imports/      drop folder for command-line bank imports, 0700
```

`secret.key` matters as much as the database. Certificate ids are signed
with it, so a database restored without its key invalidates every printed
certificate and signs everyone out. Backups include it.

## Configuration

Server settings come from, in order of precedence: a `miquiz-srv` flag, a
`MIQUIZ_*` environment variable, `miquiz.toml`, and the built-in default.

| Setting | Flag | Environment | Default |
|---|---|---|---|
| Data directory | `--data-dir` | `MIQUIZ_DATA_DIR` | `./miquiz-data` (container: `/data`) |
| Listen address | `--bind` | `MIQUIZ_BIND` | `0.0.0.0` |
| Port | `--port` | `MIQUIZ_PORT` | `8700` |
| Secure cookies | `--cookie-secure` | `MIQUIZ_COOKIE_SECURE` | `false` |
| Trusted proxies | `--forwarded-allow-ips` | `MIQUIZ_FORWARDED_ALLOW_IPS` | `127.0.0.1` |

Everything else is set in the browser on *Admin → Settings*, including the
**school time zone**. Set it first; see
[The time zone](operations.md#the-time-zone).

## HTTP on a LAN, or HTTPS behind Caddy

miquiz speaks plain HTTP. On a trusted classroom LAN that is acceptable,
but **passwords then cross the network in clear text**. Anyone on the same
network who captures traffic can read them. For anything beyond a closed
classroom network, put an HTTPS reverse proxy in front.

A Caddy example with an automatic certificate (`Caddyfile`):

```caddyfile
quiz.school.example {
    reverse_proxy 127.0.0.1:8700
}
```

Then tell miquiz that a proxy is in front: set `MIQUIZ_COOKIE_SECURE: "true"`
and `MIQUIZ_FORWARDED_ALLOW_IPS: "127.0.0.1"` (the proxy's address) in
`compose.yaml`, or `cookie_secure = true` and `forwarded_allow_ips` in
`miquiz.toml`. Publish miquiz only on localhost (`ports: ["127.0.0.1:8700:8700"]`),
so nobody bypasses the proxy. In a container setup, Caddy can be a second
service in the same compose file: use `reverse_proxy miquiz:8700`, and set
`forwarded_allow_ips` to the compose network's range.

## Rules and limits

- **One server per data directory.** The app is a single process (its
  background sweeper grades expired exams), and two servers or containers
  on one SQLite file are not supported.
- **Client addresses under rootless Podman** may all look like one internal
  address. Login throttling is built so that this does not lock a class
  out, but its per-address limits then count the whole class as one
  computer.
  Rootful Podman, Docker, or a reverse proxy with `forwarded_allow_ips`
  gives real client addresses.
- **Upgrades across a schema change** refuse to start against an old
  database. Keep the old image for it
  ([Upgrade](operations.md#upgrade)).
