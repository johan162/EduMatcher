# EduMatcher in one command

```bash
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/main/deployment/curl/install.sh | bash
```

Then open <http://localhost:8090>.

That starts a complete exchange — the matching engine, all the protocol
gateways, the REST API — plus eight web applications, from prebuilt images.
The only requirement is **Podman or Docker**. Nothing is compiled: no Python,
no Node, no checkout of this repository.

| | |
|---|---|
| TapeDeck market display (`pm-terminal-ui`) | <http://localhost:8090> |
| Log Operator Console (`pm-log-ui`) | <http://localhost:8091> |
| Configuration GUI (`pm-config-ui`) | <http://localhost:8092> |
| Trading GUI (`pm-trading-ui`) | <http://localhost:8093> |
| Order Book Viewer (`pm-book-ui`) | <http://localhost:8094> |
| Operator Dashboard (`pm-dash-ui`) | <http://localhost:8095> |
| Clearing GUI (`pm-clearing-ui`) | <http://localhost:8096> |
| Audit GUI (`pm-audit-ui`, ADMIN key) | <http://localhost:8097> |
| REST API docs | <http://localhost:8080/docs> |

## Choosing what the exchange trades

EduMatcher ships ready-made configurations with 1, 3, 10, 30 or 150 order
books, each in a `basic`, `nominal` or `complex` variant. Pick one at install
time:

```bash
curl -fsSL .../install.sh | bash -s -- --config s10-nominal
```

or afterwards:

```bash
cd ~/.edumatcher
./edumatcher.sh config s30-complex
./edumatcher.sh restart
```

The names are `s<N>-<variant>`: `s1`, `s3`, `s10`, `s30` or `s150`, then
`basic` (no timetable: always open for continuous trading), `nominal` (a
trading-day timetable with auctions, and risk controls) or `complex` (also a
fuller set of traders and settings). Add `-nomm` for the
same configuration without market-maker seed quotes, for an empty book:
`s3-basic-nomm`. `./edumatcher.sh config` lists them all if you mistype one.

### Running a configuration of your own

Author one however you like — the configuration builder at
<http://localhost:8092> is the easy path, or start from a bundled example — then
point the exchange at the file:

```bash
./edumatcher.sh config ./my-market.yaml
./edumatcher.sh restart
```

The file, and any files its `include:` list names, is copied into
`~/.edumatcher/config/` and deployed on every start, so
editing it and restarting is the whole edit-test loop. Switching back to a
bundled example is `./edumatcher.sh config s10-basic`.

## Everyday commands

Everything lives in `~/.edumatcher` and is driven by one script:

```bash
cd ~/.edumatcher
./edumatcher.sh status              # containers, plus the exchange process table
./edumatcher.sh logs terminal-gui   # follow one service
./edumatcher.sh shell               # a shell inside the exchange container
./edumatcher.sh shell pm-opctl-cli list   # ...or one command in it
./edumatcher.sh urls                # the table above, with your ports
./edumatcher.sh mounts              # which directory is behind each container path
./edumatcher.sh stop                # stop everything; ./data is kept
./edumatcher.sh start               # bring it back
./edumatcher.sh upgrade             # newest release: asks first if running, replaces the images
./edumatcher.sh update              # pull the newest release and restart, without asking
./edumatcher.sh update 0.20.5       # ...or pin an exact one
./edumatcher.sh uninstall           # remove containers and volumes, keep data
./edumatcher.sh uninstall --data    # remove everything
```

### Running exchange commands

The `pm-*` command line tools live inside the exchange container. `shell` puts
you there, with every command on the PATH and the data directory already set:

```bash
./edumatcher.sh shell
# then, inside:
pm-opctl-cli list          # what is running
pm-config-show             # the deployed configuration
pm-alf-console --id TRADER01
```

Pass a command to run just that one and come straight back:

```bash
./edumatcher.sh shell pm-opctl-cli list
./edumatcher.sh shell pm-log-cli --tail 20
```

The full-screen tools work too — `TERM` is forwarded, and the exit status of
whatever you ran is the exit status of `edumatcher.sh`, so it composes in
scripts.

### Attaching your own tools to the ZeroMQ bus

By default the exchange publishes its gateways and REST API, but not the raw
ZeroMQ bus. Set `EM_ZMQ=1` in `.env` and restart to publish it too:

```bash
cd ~/.edumatcher
sed -i.bak 's/^EM_ZMQ=0/EM_ZMQ=1/' .env    # or just edit the file
./edumatcher.sh restart
```

| Port | Process | Socket | Carries |
|---:|---|---|---|
| 5555 | `pm-engine` | ZMQ PULL | Order intake |
| 5556 | `pm-engine` | ZMQ PUB | Event and book feed |
| 5557 | `pm-engine` | ZMQ PUB | Drop-copy feed |
| 5558 | `pm-index` | ZMQ PUB | Index values |
| 5559 | `pm-index` | ZMQ PULL | Index commands |
| 5601 | `pm-log-srv` | ZMQ PUB | LALF-PS broadcast |
| 5602 | `pm-log-srv` | ZMQ PULL | LALF-PS control |

Tools installed on your machine can then attach directly:

```bash
pm-dc-spy --host 127.0.0.1 --port 5557
```

This does more than open ports: the engine and `pm-index` bind loopback
*inside* the container by default, so the overlay also tells them to bind the
container's interface. Publishing alone would not be enough.

!!! warning
    These sockets have no authentication of any kind — anything that can reach
    5555 can inject orders as though it were a gateway. `BIND_ADDR` decides how
    far that reaches; leave it at `127.0.0.1` unless you mean otherwise. Turn
    the bus back off with `EM_ZMQ=0` and a restart.

### When a GUI shows something unexpected

The health pages report *container* paths — the log viewer says its database is
`/backend-data/log.db`, which tells you nothing about whose data that is.
`./edumatcher.sh mounts` answers both halves of that question:

```console
$ ./edumatcher.sh mounts
This install: /home/you/.edumatcher

edumatcher               ghcr.io/johan162/edumatcher:0.26.2  [running]
    /home/you/.edumatcher/data -> /data
    /home/you/.edumatcher/config -> /config

edumatcher-log-gui       ghcr.io/johan162/edumatcher-log-gui:0.26.2  [running]
    /home/you/.edumatcher/data -> /backend-data
    /var/lib/containers/volumes/edumatcher_log-gui-acks/_data -> /app/ack-data
```

A data mount that does not point into this directory is flagged `NOT this
install`, and the image name tells you where a container came from:
`ghcr.io/…` is a released install, `localhost/…` one built from a source
checkout. That combination is what identifies a container belonging to a
different EduMatcher install — `start` refuses to run alongside one, but a
stack started before that check existed can still be there.

## Installer options

```
--sim             Install the AI-trader simulation instead of the exchange
--num-tradersN    --sim only: choose 100 (default), 150, 200, 250 or 300 AI traders (supported releases only)
--version X.Y.Z   Release to install (default: the latest)
--config NAME     Bundled example, or a path to your own engine_config.yaml
--speed N         --sim only: run the trading calendar N times faster
--start TS        --sim only: where an accelerated calendar starts
--dir PATH        Where to install (default: ~/.edumatcher, ~/.edumatcher-sim with --sim)
--guis            Install only the web GUIs, for an exchange run with pipx (into ~/.edumatcher-guis)
--no-start        Fetch, configure and download the images, but do not start
```

Pass them through the pipe with `bash -s --`:

```bash
curl -fsSL .../install.sh | bash -s -- --version 0.20.5 --dir ~/exchange
```

## The AI-trader simulation

The same installer, with `--sim`, brings up a market that trades itself: 300
symbols, a hundred AI traders, a market maker and a news feed, on real trading
hours.

```bash
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/main/deployment/curl/install.sh | bash -s -- --sim
cd ~/.edumatcher-sim
```

The default is 100 AI traders. Select another supported size in steps of 50
with `--num-tradersN`, for example `--num-traders300`. After installation,
`./edumatcher.sh traders 300` changes the size and restarts the simulation.
Shrinking an existing installation is refused unless its data is wiped.
Full-week capacity and retention validation is still in progress.

It installs into `~/.edumatcher-sim` and is driven by the same
`./edumatcher.sh` — `start`, `stop`, `status`, `logs`, `shell`, `urls`,
`mounts`, `update`, `uninstall` all behave as above, against the
`edumatcher-sim` containers. Two differences:

```bash
./edumatcher.sh speed 10 2026-11-02T08:58   # a trading day in ~42 minutes
./edumatcher.sh restart
./edumatcher.sh speed 1                     # back to real trading hours
./edumatcher.sh restart
```

and `config` takes only a path to a configuration of your own — there is no
bundled example to switch to besides `s300-sim`, which it starts with. There
is no configuration GUI in this stack; the other seven are on the usual ports.

!!! warning
    The two installs use the same host ports (5560–5600, 8080–8082,
    8090–8097), so only one of them can run at a time. `start` refuses if the
    other one's containers are up.

What the simulation *is* — the hidden true value, the traders, the news — is
the "AI Traders and Market Simulation" book.

### Upgrading

`./edumatcher.sh upgrade` (also spelled `--upgrade`) moves an install to the
newest release. The new images are pulled first, so a failed download leaves a
running system untouched. If the containers are running it warns that it is
about to stop them and asks before it does (`-y` skips the question); it then
stops them, replaces the images, removes the old release's images and starts
again. If they are not running, it only replaces the images. Only the images and
the pinned `EM_VERSION` move; to refresh `compose.yaml` and the script as well,
re-run the installer into the same directory. `update [version]` is the
unconditional variant: it pins whatever version you name and restarts without
asking.

## The web GUIs for a pipx exchange

If you run the exchange itself with `pipx` (a plain exchange, or the simulation
started by hand), `--guis` installs only the eight web GUIs, as containers
pointed at the exchange on your own machine:

```bash
pipx install --python 3.14 --fetch-python missing edumatcher && pm-setup
EDUMATCHER_GATEWAY_BIND_HOST=0.0.0.0 pm-opctl-cli start   # 0.0.0.0: pm-monitor, for the dashboard
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/main/deployment/curl/install.sh | bash -s -- --guis
```

It installs into `~/.edumatcher-guis` (`compose.guis.yaml`, `edumatcher.sh`,
`.env`) and is driven by the same `./edumatcher.sh`. Differences: `start`
reads the read-only API key from the deployed configuration under
`$EDUMATCHER_DATA_DIR` (default `~/.local/share/edumatcher`) and mounts that
directory read-only into log-gui and dash-gui; `status` also runs
`pm-opctl-cli list` on your machine; `stop` leaves the exchange alone; `shell`,
`config` and `speed` are refused. The containers reach the exchange as
`host.docker.internal` (`EM_HOST` in `.env`), so its service listeners must be
on a non-loopback address — the default, except `pm-monitor`, which needs
`EDUMATCHER_GATEWAY_BIND_HOST=0.0.0.0` (the dashboard's feed). The full explanation and the
troubleshooting steps are in the Operator's Guide chapter *Installation*,
section "Web applications with a pipx exchange". It uses the same host ports as
the full container install, so only one of them can run at a time.

## Testing this installer before a release carries it

`install.sh` fetches `compose.yaml` and `edumatcher.sh` from the release tag it
is installing, so the files and the images always come from one commit. To try
it out before such a release exists, point the fetch at a branch:

```bash
REPO_REF=main ./deployment/curl/install.sh --version 0.20.5 --dir /tmp/em-test
```

The images still come from GHCR at the version you name, so that version's
images have to be published first.

## How it fits together

All nine containers share one compose project, so they share its network and
the GUIs reach the exchange at the hostname `edumatcher`. The ports published
on your machine are for *you* — `curl`, Swagger, the protocol example clients —
and are not involved in GUI-to-backend traffic.

`BIND_ADDR` in `.env` decides how far that reaches. It is `127.0.0.1`, this
machine only. **The protocol gateways have no authentication**, so anyone who
can open the socket can trade; think before setting it to `0.0.0.0` on a
network you do not control.

For a classroom, `./edumatcher.sh share on [host-ip]` sets `BIND_ADDR=0.0.0.0`
and points the dashboard's `LOG_GUI_URL` / `BOOK_GUI_URL` at the host address
(auto-detected unless given); `share off` restores the private defaults. Run
`./edumatcher.sh restart` afterwards, and open 8090-8097/tcp in the host
firewall if students still cannot connect.

Inside the container the gateways themselves bind `0.0.0.0` — that is what
makes them reachable from the sibling GUI containers, and it exposes nothing on
its own, because the only route in is a port `BIND_ADDR` published.
`EDUMATCHER_GATEWAY_BIND_HOST` in `.env` overrides it if you need one specific
interface; it wins over any `bind_address:` in the deployed configuration. The
engine and `pm-index` are the exception and stay on loopback unless `EM_ZMQ=1`.

Two things are resolved for you at startup, because neither can be a fixed
default: the read-only API key the trading terminal and the order book viewer
use is generated per configuration, and lives on a different gateway instance
than the trading one, so `./edumatcher.sh start` reads it out of the deployed
configuration and hands it to both. Everything else is plain compose — read `compose.yaml`.

## Data

Everything the exchange produces — trades, order books, audit log, the
databases — is in `~/.edumatcher/data`, on your disk, not inside a container.
It survives stop, start and update. `uninstall --data` is what deletes it.

## Building from source instead

If you want to change the code rather than run it, use
[`../docker/`](../docker/), which builds the same images from your
checkout with `make up-all`.
