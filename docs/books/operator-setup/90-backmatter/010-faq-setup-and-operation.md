# FAQ: Setup and Operation

Questions about running an exchange beyond the first start: seed quotes,
the scheduler, watching the message bus, participant allowlists, and where the
configuration and data files live. The first-day questions are in the Quick
Start Guide's [FAQ & Common Mistakes](../../quick-start/90-backmatter/010-faq.md);
questions about orders and positions are in the Participant Guide's
[FAQ: Orders, Sessions and Positions](../../participant-guide/90-backmatter/010-faq-orders-and-positions.md).

## Starting the exchange

### Why did the seed MM quote disappear after the second day?

By default, `market_maker_quotes` entries have `seed_once: true`. This means the
seed is skipped whenever that market maker already has a live quote on the symbol
that was restored from the previous run. A quote that was traded away or that
expired is not restored, so its seed fires again; otherwise the real market maker
is expected to keep submitting its own quotes.

To inject the seed on every startup (e.g. for a repeatable classroom demo):

```yaml
market_maker_quotes:
  - gateway_id: MM01
    bid_price: 149.00
    ask_price: 151.00
    bid_qty: 500
    ask_qty: 500
    tif: DAY
    seed_once: false    # inject on every startup
```

To force a re-injection without changing the config, remove the restored
quote. The seed check looks at the quotes restored from `gtc_orders.json`, so
stop the engine and delete that file: note that this discards **every**
participant's resting orders, not just the market maker's quote:

```bash
rm "$EDUMATCHER_DATA_DIR/gtc_orders.json"    # with the engine stopped
```


### Why did `pm-scheduler` exit immediately?

Because no configuration is deployed. The scheduler exits with a fatal error
rather than falling back to its built-in default times: running a timetable
the engine has never seen is worse than not starting at all.

```bash
pm-config-deploy engine_config.yaml
```


---

## Seeing what is happening

### How do I see what messages are flowing between processes?

Run `pm-audit --terminal` in a separate window. It subscribes to **all**
ZeroMQ messages and prints them to stdout, giving a full real-time trace of
every event in the system.


---

## Participants

### Why is my login refused with "Gateway not configured"?

Your gateway ID is not in the engine's allowlist (the full reply is
`Gateway not configured: GW01`). Gateway IDs must be
pre-configured in `engine_config.yaml` under `participants`:

```yaml
participants:
    - id: GW01
      role: TRADER
      description: My first trader
```

Deploy the configuration (`pm-config-deploy`) and restart the engine after
editing it.


---

## Configuration and data files

### The engine says it cannot find its configuration. Where should the file be?

In exactly one place, always:

```
<EDUMATCHER_DATA_DIR>/ref_data/engine_config.json
```

| Mode | Data directory |
|---|---|
| **pipx installed** | `~/.local/share/edumatcher` |
| **Source checkout** | `<repo>/src/data/` |
| **Either** | `EDUMATCHER_DATA_DIR`, if set |

The message means nothing has been deployed there yet. Install a configuration
and the error goes away:

```bash
pm-config-deploy ~/my-session/engine_config.yaml
pm-config-deploy --show        # print the path it deployed to
```

There is no `--config` flag and no `EDUMATCHER_CONFIG` variable. Both used to
exist, and the reason they no longer do is that they let one process be
started against a configuration the rest of the exchange had never seen: the
resulting symptom (a gateway reporting no instruments while the engine happily
traded ten) gave no hint of the cause.


### Where are my data files stored?

Data files (`gtc_orders.json`, `stats.db`, `audit.log`, etc.) go to the
directory selected for the process:

| Mode | Data directory |
|---|---|
| **One-command container installation** | `~/.edumatcher/data` on the host; `/data` inside the container |
| **Native pipx installation** | `~/.local/share/edumatcher` |
| **Poetry/source checkout** | `<repo>/src/data/` |
| **Any mode with `EDUMATCHER_DATA_DIR` set** | The path in that variable; it takes priority over the defaults |

The source-checkout default is based on where Python imports EduMatcher from:
when its package is under the checkout's `src/` directory, the data directory
is `<repo>/src/data/`. It is **not** selected just because the current working
directory happens to be the repository. So `poetry run pm-engine` uses
`src/data/`, while an installed `pipx` command uses
`~/.local/share/edumatcher` even if you launch it from inside a checkout.

The repository's pytest suite is separate: its test harness creates a
temporary data directory before importing EduMatcher. A clean clone does not
need `src/data/` or a deployed local configuration to run the tests.

There is one fallback, for the defaults only: if the default directory does
not exist but a `data/` directory exists in the process's current working directory, EduMatcher uses
that `./data` and prints a warning. This can also lead to `<repo>/src/data/`
when a process is run from `<repo>/src` and its preferred directory is
missing. A directory set with `EDUMATCHER_DATA_DIR` is never replaced. Check the actual choice with `pm-opctl-cli show`.

To keep sessions separate, set an explicit directory for each one:

```bash
export EDUMATCHER_DATA_DIR=~/sessions/morning
pm-engine
```

