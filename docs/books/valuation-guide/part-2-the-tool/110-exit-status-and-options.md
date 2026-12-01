# Exit Status and Options

## Exit status

| Status | Meaning |
|---|---|
| 0 | Success, including a POSTPONE verdict |
| 1 | Invalid answers in `--no-tui` mode, an unreadable or invalid scenario file, or a failed `--list` (including a postponed IPO) |
| 2 | Usage error, e.g. `--list` without `--no-tui` or `--level` with it |

For example, `--level` only changes the interview and cannot be combined
with `--no-tui`:

![A usage error and exit status 2 when --level is combined with --no-tui.](../../../assets/valuation-guide/usage-error.png)

## Options

| Option | Default | Meaning |
|---|---|---|
| `-h`, `--help` | — | Show usage and options |
| `--version` | — | Show the installed program version |
| `--load FILE` | none | Scenario file to start from |
| `--case NAME` | none | Classroom case to start from (`tornfalk`, `halvard`) |
| `--market M` | the scenario's, else `se` | IPO framework and defaults: `se` (Sweden) or `us` (United States) |
| `--no-tui` | off | Print the report instead of interviewing |
| `--level LEVEL` | `beginner` | Interview detail: `beginner`, `intermediate`, `advanced` or `expert` (see [Levels](080-the-interview.md#levels-how-much-the-interview-asks)). TUI only — combining it with `--no-tui` is a usage error (exit 2), since there is no interview to choose fields for |
| `--mode MODE` | the scenario's, else `both` | `deterministic`, `montecarlo` or `both` |
| `--draws N` | `10000` | Monte Carlo draws |
| `--seed S` | `42` | Monte Carlo seed |
| `--save FILE` | none | Write the scenario |
| `--with-defaults` | off | Requires `--save`: write every value with its source |
| `--export FILE` | none | Write the report as Markdown |
| `--pdf FILE` | none | Write the report as a printable PDF |
| `--paper SIZE` | `a4` | PDF page size: `a4` or `letter` |
| `--presets FILE` | bundled | Alternative sector presets |
| `--list` | off | With `--no-tui`: list the priced IPO with `pm-new-symbol` |
| `--config PATH` | the deployed source | With `--list`: the engine YAML to edit |
| `--discard-saved-state` | off | With `--list`: passed on to `pm-new-symbol`, which removes the ticker's saved engine state instead of refusing |

`--load` and `--case` are alternatives and cannot be combined. `--config`
requires `--list`; `--with-defaults` requires `--save`.

!!! tip "Terminal width"
    The interview is laid out for a terminal at least 120 columns wide; in a
    narrower one the automatic-value hints are cut off first. Reports printed
    with `--no-tui` are always 100 columns wide, so they read the same in a
    terminal, a pipe or a file; a narrower terminal wraps their lines. A
    table wider than 100 columns is split into parts that each repeat its
    first column. `--export` writes every table in one piece.
