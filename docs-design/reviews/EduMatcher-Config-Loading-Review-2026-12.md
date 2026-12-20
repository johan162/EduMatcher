# Config Loading and Deploy Review — 2026-12 (pre-1.0.0)

**Scope:** the shared configuration modules at `2b84dfc08` (v0.92.0):
`config.py` (349 lines: ZeroMQ addresses from environment variables, the data
directory and every data-file path), `config_include.py` (263: the authored
YAML's `include:` list and `credentials_file`), `config_artifact.py` (512:
the compiled artifact `engine_config.json`, its JSON codec, digests, the
staleness check and the start-up report), `config_coerce.py` (87: strict
coercion helpers for the section loaders) and `config_deploy.py` (349:
`pm-config-deploy`). Every process imports `config.py`; about twenty read
the artifact. Read where they decide this component's behaviour, not reviewed
as code of their own: `data_dir.py`, the section loaders `compile_config`
calls, the verifier's layer 1 (`cverifier/layer1_yaml.py:85-125`), the
processes' `main()` functions that call `report_deployment`, and
`api_gateway/config.py:39-184` (what an `ApiCredential` holds).

**Focus:** correctness, edge-case handling, performance, and whether the
comments, `--help`, the operator-setup chapters (`005-the-configuration-file`,
`010-the-configuration-workflow`) and the developer chapters that describe
the artifact say what the code does.

**Previous work:** the Config Include workplan (`include:`, `--split`,
review fixes 2026-11-05) and the Config Tools review 2026-11 (pm-cverifier and
pm-config-gen; it saw `compile_config` only as the verifier's consumer).
Their fixes are in place and are not repeated here: relative include paths
without `..`, reserved names beside the artifact, one include level,
no-override merging, `credentials_file` relative to the file naming it,
include files hashed into `source_sha256`, the "intact but different schema"
message, `exit_on_config_error`, atomic writes with `mode_of` for include and
credentials files.

**Method:** every line of the five files was read. Findings marked *(repro)*
were reproduced with scratch scripts against the tree at `2b84dfc08`, driving
the real `pm-config-gen`, `deploy()`, `compile_config()`,
`load_compiled_config()`, `staleness()` and `report_deployment()`, and the
installed `pm-config-deploy` and `pm-cverifier`. *(measured)* means timed on
this host against `docs/examples/ref_data/s300-sim-setup/engine_config.yaml`
(a 150 KB base plus two 50-participant include files: 300 participants,
the soak's configuration; the artifact is 597 KB). The other findings are by
inspection, with line numbers given.

Status: **Done, uncommitted (2026-12-16).** Q1 and Q2 taken as recommended
(Johan, 2026-12-16). All six WPs done in one go; full suite 17 744 passed,
2 skipped; `make _check` and `mkdocs build` clean. Beyond the plan: a
`PartialDeployError` so a failure after the artifact is installed never
prints "Nothing was deployed" (WP-CFL02), and For-Later L046 (key digests,
1.x).

---

## Delivery rule: test first

Every WP follows true TDD:

1. Add one or more tests that express the externally observable behaviour
   the WP must deliver (file modes, the exit code and the one-line message,
   the log lines a starting process writes, the number of artifact reads).
2. Run the focused test command and record the expected failure. The test
   must fail because the behaviour is absent, not because of an import,
   fixture or assertion mistake.
3. Implement the smallest production change that makes those tests pass.
4. Add the boundary and regression cases discovered on the way.
5. Run the WP's focused tests, then `tests/test_config_*.py`,
   `tests/test_cverifier*.py` and `tests/test_new_symbol*.py` with
   `-n logical`, then black/flake8/mypy/pyright. Do not start the next WP
   with a known failing test.

Tests are not backfilled after an implementation. A defect found while
working a WP becomes a failing regression test before its fix is written.

Tests use `tmp_path` sources written by the tests themselves (or
`pm-config-gen`'s builder), `deploy(source, dest=tmp_path / ...)`, and
`load_compiled_config(path)`; process start-up is tested through each
`main()` with the artifact path monkeypatched, as `tests/test_config_deploy.py`
already does.

## Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit) · ⚠ blocked

| # | WP | Content | Findings | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|---|
| 1 | WP-CFL01 | API keys stay as private as the files they were authored in | H1 | Q1 | 0.5 d | ☑ | 2026-12-16 |
| 2 | WP-CFL02 | An unreadable source or artifact is a one-line error, never a traceback | C1, C2, C5 | — | 0.5 d | ☑ | 2026-12-16 |
| 3 | WP-CFL03 | Only a compiled artifact loads; a bad port variable is named | C3, C6 | — | 0.25 d | ☑ | 2026-12-16 |
| 4 | WP-CFL04 | Every process that reads the artifact says which one, and whether it is stale | C4, D2 | Q2 | 0.25 d | ☑ | 2026-12-16 |
| 5 | WP-CFL05 | A process start reads the artifact once, in tens of milliseconds | P1, P2 | — | 0.5 d | ☑ | 2026-12-16 |
| 6 | WP-CFL06 | The developer chapters quote the error the code prints | D1 | WP-CFL02 | 0.1 d | ☑ | 2026-12-16 |

Suggested order: **WP-CFL01 → 02 → 03 → 04 → 05 → 06**. WP-CFL01 first: it
is the only finding that exposes something. WP-CFL02 before WP-CFL04 and
WP-CFL01's mode change, because a private artifact read by another user
must fail with a message, not a traceback. WP-CFL05 after WP-CFL04, which
adds artifact reads to seven processes. The text-only WP last.

Estimated sequential effort: about 2 days, excluding review time and
findings discovered on the way.

---

## 1. Overall assessment

The compile-and-deploy design is sound: one artifact, one place where a
default is decided, a schema version and a payload digest that tell a schema
change from an edit, atomic writes, and include files whose layout and
digests travel with the artifact. The include merger refuses every override;
the strict coercion helpers reject `int(5565.9)`, NaN and `bool("false")`.
Nothing in the scope loses a configured value silently.

The defects are in four places:

- **Secrets (H1).** `pm-config-gen --api-keys-for` writes `api_keys.yaml`
  with mode `0600`, and the guide says so. `pm-config-deploy` then copies
  every key in plaintext into `engine_config.json`, which it writes with the
  umask's `0644`, and copies an inline-credentials source with the same
  default mode.
- **Failure handling (C1, C2, C5).** A file that cannot be read or is not
  UTF-8 escapes as a Python traceback in four places. The worst one: an
  authored YAML saved in Latin-1 *after* a good deploy stops pm-engine and
  eight other processes from starting, although the artifact they run is
  intact.
- **Integrity and reporting (C3, C4, C6).** Blanking `content_sha256` turns
  the modification check off; seven of the processes that read the artifact
  never say which configuration they run or that it is stale; a mistyped
  port variable stops every command with a traceback, and an out-of-range
  one is accepted.
- **Start-up cost (P1, P2).** Each read of the soak's artifact takes 260 ms,
  three quarters of it in `typing.get_type_hints`, and pm-engine reads it
  five times before it trades. `pm-config-deploy` parses the 150 KB YAML
  twelve times (2.7 s).

Severity key: **High**: a secret or money exposed or lost without a warning.
**Med**: a process that will not start, or a check that silently does not
run. **Low**: hardening, clarity, cost.

---

## 2. Summary of findings

| ID | Sev | Area | Finding | WP |
|----|-----|------|---------|----|
| H1 | High | Secrets | A `0600` `api_keys.yaml` deploys into a `0644` `engine_config.json` holding the same plaintext keys *(repro)* | CFL01 |
| C1 | Med | Artifact read | A directory, unreadable or non-UTF-8 artifact, or a hand-edited enum value, raises a traceback instead of `ArtifactError` (exit 1 with one line) *(repro)* | CFL02 |
| C2 | Med | Staleness | A non-UTF-8 authored YAML or include stops pm-engine and eight more processes at start; pm-config-deploy crashes on it *(repro)* | CFL02 |
| C3 | Low | Integrity | An edit plus `content_sha256: ""` loads silently *(repro)* | CFL03 |
| C4 | Low | Reporting | pm-stats, pm-clearing, pm-scheduler, pm-mm-bot, pm-market-sim, pm-api-gwy and pm-audit never call `report_deployment` | CFL04 |
| C5 | Low | Deploy | `pm-config-deploy` into a directory it cannot write ends in a traceback | CFL02 |
| C6 | Low | Ports | `EDUMATCHER_*_PORT=5561x` stops every command with a traceback; `99999` is accepted *(repro)* | CFL03 |
| P1 | Low | Start-up | 260 ms per artifact read, 5 reads before pm-engine starts (1.3 s) *(measured)* | CFL05 |
| P2 | Low | Deploy | 12 parses of the source per deploy, 2.7 s at 300 participants *(measured)* | CFL05 |
| D1–D2 | — | Texts | See §5 | CFL06, CFL04 |

---

## 3. Correctness findings

### H1. Deploying copies private API keys into a world-readable artifact *(repro)* — High

`config_deploy.py:160-172` `_write_atomically`, `:193`, `:220`.

`ApiCredential` holds the key itself (`api_gateway/config.py:39-42`), and
`to_jsonable` writes it into the artifact like any other field. The artifact
is written by `_write_atomically(dest, encode(config))` with no `mode_of`
(`config_deploy.py:220`), so it gets the umask's mode. The installed copy of
the main YAML is written the same way (`:193`), so a source that carries
`credentials:` inline loses its mode too. Only the include and credentials
files keep theirs (`:197`), which is what the docstring at `:164-165`
promises: "so a private credentials file stays private".

Repro: `pm-config-gen --api-keys-for TRADER01 TRADER02 --seed 7`, umask 022,
then `deploy()`:

```
0o600 api_keys.yaml        contains key
0o644 engine_config.json   contains key
0o644 engine_config.yaml
```

The operator guide tells the reader that `api_keys.yaml` is written `0600`
(`010-the-configuration-workflow.md:616`), so they reasonably believe the
keys are private. Any local account on the exchange host (a classroom VM
with student logins, a shared lab server) can read every participant's REST
key from `<DATA_DIR>/ref_data/engine_config.json` and trade as them.

**Fix.** See Q1.

### C1. An unusable artifact escapes as a traceback *(repro)* — Med

`config_artifact.py:258-272` `load_compiled_text`, `:433-455` `decode`.

`load_compiled_config` promises that corruption "raises" an `ArtifactError`
(`:250-252`), which `exit_on_config_error` turns into one line and exit 1.
Only a JSON syntax error, a wrong schema version and a digest mismatch do.
`target.read_text` runs outside the `try` (`:264`), and `from_jsonable`
runs before the digest check (`:454` against `:470`):

| Artifact | Today |
|---|---|
| a directory | `IsADirectoryError` traceback |
| `chmod 0` (e.g. root's `0600` file read by another user) | `PermissionError` traceback |
| not UTF-8 | `UnicodeDecodeError` traceback |
| a hand-edited `role: SUPERUSER` | `ValueError: 'SUPERUSER' is not a valid ParticipantRole` traceback, never reaching the "modified since it was compiled" message |

The permission case becomes the normal one if Q1 makes the artifact private
and a host-side display tool runs as another user.

**Fix.** Read inside the `try`, and map `OSError`, `UnicodeDecodeError` and
any exception from `from_jsonable` to `ArtifactError`; check the payload
digest of the text *before* decoding it, so a hand edit is reported as an
edit whatever field it broke.

### C2. A non-UTF-8 source stops the exchange from starting *(repro)* — Med

`config_include.py:86-99` `_read_mapping`, `:187-200` `_read_credentials`;
`config_artifact.py:291-303` `staleness`; `config_deploy.py:322-332`.

Both readers catch `OSError` and `yaml.YAMLError` but not
`UnicodeDecodeError` (lessons-learned A4). `staleness` catches `OSError` and
`ConfigIncludeError`, so the decode error leaves `report_deployment`, which
nine processes call at start. pm-engine catches only `ArtifactError` there
(`engine/main.py:9130-9133`).

Repro: deploy a good configuration, then add one Latin-1 byte (`# é`) to the
authored YAML, or to its `api_keys.yaml`:

| Call | Today |
|---|---|
| `staleness()` (every process start) | `UnicodeDecodeError` traceback |
| `pm-config-deploy --check` with the bad `api_keys.yaml` | traceback |
| `pm-cverifier` on the same file | `[ERROR] pm-cverifier cannot verify …: UnicodeDecodeError …` (its catch-all) |

The consequence is out of proportion: an edit the operator has not deployed
yet makes pm-engine, the gateways, pm-index, pm-log-srv and pm-monitor
refuse to start on the next restart, with a traceback that names neither the
file nor the fix, while the artifact they would run is intact. `staleness`
documents the opposite intent: an unreachable source "is not evidence of
staleness" (`:287-289`).

**Fix.** `_read_mapping` and `_read_credentials` raise `ConfigIncludeError`
("not UTF-8 text") for `UnicodeDecodeError`; then `staleness` already turns it
into a warning, and `pm-config-deploy` into its `[ERROR]` line via the
verifier's Y005.

### C3. A blanked digest disables the modification check *(repro)* — Low

`config_artifact.py:470-471`: `if recorded:` skips the check when
`content_sha256` is empty. `compile_config` always stamps it
(`config_deploy.py:155-157`), and the field's default `""` exists only for
construction. Repro: change a symbol's `tick_decimals` from 2 to 4 in the
artifact: "has been modified since it was compiled". Change it and set
`content_sha256` to `""`: it loads, `tick_decimals = 4`.

The docstring at `:105-108` says the digest "detects modification, not
malice". Blanking a field is the edit someone makes when the error tells them
the digest does not match, so it is ordinary modification, not malice.

**Fix.** An empty or missing `content_sha256` is an `ArtifactError`
("not a compiled artifact").

### C4. Seven processes never report their configuration — Low

`config_artifact.py:314-322` says `report_deployment` is "called by every
process that reads the exchange configuration", so that "which config is this
running?" is answerable from the log. It is called by pm-engine, the five
line gateways, pm-index, pm-log-srv and pm-monitor. pm-stats, pm-clearing,
pm-scheduler, pm-mm-bot, pm-market-sim, pm-api-gwy and pm-audit read the
artifact (each `main()` is wrapped in `exit_on_config_error`) but never log
which one, and never warn that it is out of date. After an edit without a
deploy, the log shows the staleness warning for some processes only. Of
those seven, only pm-api-gwy reads credentials.

**Fix.** See Q2.

### C5. pm-config-deploy turns an OS error into a traceback — Low

`config_deploy.py:322-332` catches only `CompileError`. Repro: `deploy()`
into a read-only directory: `PermissionError: … engine_config.json.tmp`
traceback. A disk-full error or an unwritable `ref_data/` does the same.
Nothing has been installed in that case, because the artifact is the first
write, but the operator gets a traceback instead of "[ERROR] … Nothing was
deployed".

**Fix.** Catch `OSError` around `deploy`/`compile_config` in `main()` and
print it in the `[ERROR]` form with exit 1. If the artifact was already
written when a later write failed, say so instead of "Nothing was deployed".

### C6. Port variables are parsed with bare `int()` *(repro)* — Low

`config.py:66-67, 101-102, 118, 129, 138-140, 152`.
`EDUMATCHER_STATS_HEALTH_PORT=5561x pm-opctl-cli list` ends in
`ValueError: invalid literal for int() with base 10: '5561x'`, raised while
importing `edumatcher.config`, so every pm-* command fails the same way.
`=99999` is accepted (`tcp://127.0.0.1:99999`), and fails later as a ZeroMQ
bind or connect error far from the cause.

**Fix.** One helper that requires an integer in 1–65535 and raises a
`ValueError` naming the variable and the value.

---

## 4. Performance findings

None of this matters for correctness. It costs start-up time at the soak's
size, where the engine's restart time is measured (wp24: 65 s down).

### P1. Each artifact read costs 260 ms, five of them before the engine starts *(measured)* — Low

`config_artifact.py:222-229`: `from_jsonable` calls `get_type_hints(tp)` for
every dataclass *instance*, 3 172 calls per decode of the s300 artifact.

| s300 artifact (597 KB) | Time |
|---|---|
| `decode()` | 260 ms (profile: 0.42 s of 0.60 s in `get_type_hints`) |
| `decode()` with `get_type_hints` cached per class | 47 ms |
| `staleness()` (one pure-Python YAML parse of the source) | 210 ms |

pm-engine's start reads the artifact for the log client, the log server,
`report_deployment`, the health reporter and the monitor section: 5 decodes,
1.34 s *(measured, by counting `decode` calls along those calls)*, plus the
staleness parse. About twenty processes start with every container start.

**Fix.** Cache `get_type_hints` per class; memoise the decoded artifact per
process, keyed by the file's `(st_ino, st_mtime_ns, st_size)`, so a redeploy
is still seen; parse YAML with `yaml.CSafeLoader` when PyYAML has it
(19 ms against 208 ms for the 150 KB base file).

### P2. pm-config-deploy parses the source twelve times *(measured)* — Low

`config_deploy.py:115-140`: the verifier parses the source and its includes
once; `config_digest(load_config_mapping(source).files)` and the ten section
loaders each parse everything again. On s300: `engine_base.yaml` read 12
times, `compile_config` 2.68 s against `validate` 0.23 s. The CSafeLoader
change in P1 takes most of it; passing one loaded mapping to the ten
loaders would change their signatures, which are shared with
`new_symbol/` (not in scope).

**Fix.** With P1.

---

## 5. Comments and docstrings

| ID | Where | Problem |
|----|-------|---------|
| D1 | `docs/books/architecture-and-development/part-4-developing/010-development-practice.md:300-306`, `020-development-workflow.md:394`, `part-5-releasing/010-release-process.md:261` | Say that an artifact compiled by older code fails with "compiled config has been modified since it was compiled". Since the intact-schema check (`config_artifact.py:474-486`), that case prints "compiled config is intact but was compiled against a different configuration schema … Nothing has been edited". The quoted message now means a real edit. |
| D2 | `config_artifact.py:317` | "Called by every process that reads the exchange configuration": nine of sixteen (C4). |

---

## 6. Verified as correct

- **Include merging.** Lists concatenate, mappings merge one level deep with
  a clash refused, scalars refused; the origin map follows dotted names
  (`BRK.B`) by longest match. `main_raw` passed by the verifier is mutated by
  `_resolve_credentials_files` (`block.pop`), and the verifier never reads it
  again (`layer1_yaml.py:108-123`).
- **Reserved names and paths.** `..` and absolute paths are refused before
  any file is opened; a credentials file inside an included file resolves
  relative to that file.
- **Atomic replacement and stale includes.** Each file is staged and
  `os.replace`d; includes a previous deploy installed and the source no
  longer lists are removed, and an in-place deploy removes nothing.
- **Schema drift versus edit.** `decode` hashes the payload as it sits on
  disk when the re-serialised digest differs, and tells the two apart
  exactly (`:457-492`).
- **Strict coercion.** `as_int` parses integer strings exactly before
  `float` (no rounding past 2**53); `as_float` checks finiteness before
  positivity; `as_bool`/`as_str` refuse other types.
- **Data directory.** The tiers in `config.py:10-16` match
  `data_dir.data_dir_preference`; the `./data` fallback warns on stderr.

---

## 7. Decisions

Answered 2026-12-16 by Johan: Q1 (a) and Q2 (a), as recommended. Q1 (c)
is filed as For-Later L046 (1.x).

| # | Question | Recommendation |
|---|---|---|
| Q1 | How do API keys stay private once deployed (H1)? (a) The artifact and the installed main YAML get the most restrictive mode of the source files that went into them (the bitwise AND of their modes), so a `0600` `api_keys.yaml` gives a `0600` artifact. (b) The artifact is always `0600`. (c) The artifact holds only a SHA-256 of each key, and pm-api-gwy compares digests (schema version 6). | **(a).** It keeps the keys exactly as private as the operator made them, and changes nothing for a configuration without private files. (b) breaks host-side display tools run by another user in every deployment, including the ones with no keys. (c) is the most robust, but changes pm-api-gwy's lookup, its read-only id and rate-limit keys, and pm-config-show's `--reveal`, which is too much surface for a pre-1.0 fix; it is worth a 1.x For-Later entry. |
| Q2 | The seven processes that never report (C4): (a) call `report_deployment()` at start like the other nine; (b) correct the docstring only. | **(a).** One call each, inside the existing `exit_on_config_error`. The staleness warning is the only signal that an edit was not deployed, and it should not depend on which process the operator looks at. WP-CFL05 keeps the extra read cheap. |

---

## 8. Work packages

### WP-CFL01 — API keys stay as private as the files they were authored in (H1; after Q1)

**Tests first** (`tests/test_config_deploy.py`):

1. A source with `credentials_file: api_keys.yaml` at `0600`, deployed with
   umask 022: `engine_config.json` is `0600`. (Fails today: `0644`.)
2. A `0600` source with inline `credentials:`: the installed
   `engine_config.yaml` and the artifact are `0600`. (Fails today.)
3. A source whose files are all `0644`: the artifact is `0644`, unchanged.
4. With umask 077 and `0644` sources, the artifact stays `0600`: the
   sources only ever narrow the umask's mode, never widen it. Unchanged.

**Change.** `_write_atomically` takes the mode to apply; `deploy` computes
the AND of the modes of `load_config_mapping(source).files` and applies it,
ANDed with the mode the umask gave the staged file, to the artifact and the
installed main YAML. The guide's `api_keys.yaml` passage
says the artifact follows.

**Exit criteria.** Tests 1–4 pass; `tests/test_config_*.py` green.

**Outcome (2026-12-16).** `deploy` ANDs the modes of every file
`load_config_mapping(source).files` lists (`_source_mode`) and narrows the
umask's mode of the artifact and the installed main YAML to it
(`_write_atomically(..., narrow_to=)`); include and credentials files keep
`mode_of`. Tests 1–2 failed first (`0o644`, expected `0o600`); 3–4 passed
before and after. Repro re-run: `api_keys.yaml` `0600` → `engine_config.json`
`0600`. The configuration-workflow chapter now says the deployed files follow
the most private source, and that every reader must then run as the
deploying user; inline keys in a `0644` YAML stay readable and the chapter
says to use a `credentials_file`. pm-new-symbol deploys through `deploy` and
inherits it.

### WP-CFL02 — An unreadable source or artifact is a one-line error, never a traceback (C1, C2, C5)

**Tests first** (`tests/test_config_artifact.py`, `tests/test_config_include.py`,
`tests/test_config_deploy.py`):

1. `load_compiled_config` on a directory, a `chmod 0` file and a non-UTF-8
   file raises `ArtifactError` naming the path. (Fails today.)
2. A compiled artifact with one enum value edited raises `ArtifactError`
   "modified since it was compiled". (Fails today: `ValueError`.)
3. `load_config_mapping` on a non-UTF-8 main file, include and credentials
   file raises `ConfigIncludeError` naming the file. (Fails today.)
4. `staleness()` with a non-UTF-8 source returns the "no longer loads"
   warning; `report_deployment()` logs it and returns. (Fails today.)
5. `pm-config-deploy --check` on a source with a non-UTF-8 `api_keys.yaml`
   exits 1 with `[ERROR]`, no traceback. (Fails today.)
6. `pm-config-deploy` into an unwritable directory exits 1 with an `[ERROR]`
   line naming the path. (Fails today.)

**Change.** As in C1, C2 and C5.

**Exit criteria.** Tests 1–6 pass; `tests/test_config_*.py` and
`tests/test_cverifier*.py` green.

**Outcome (2026-12-16).** `load_compiled_text` reads and decodes inside
the `try` and raises `ArtifactError` naming the file for `OSError` and
`UnicodeDecodeError`. `decode` now checks the on-disk payload digest *before*
`from_jsonable`, so an edit is reported as an edit whatever it broke, and a
decoder exception on an intact file becomes "cannot be decoded by this build
… run pm-config-deploy". `_read_mapping`/`_read_credentials` raise
`ConfigIncludeError` "not UTF-8 text (byte N: …)", which `staleness` turns
into its "no longer loads" warning and the verifier into Y005.
`pm-config-deploy` prints `[ERROR]` and exits 1 for an `OSError`; a failure
after the artifact was written raises the new `PartialDeployError` and says
"<artifact> was installed, but the files beside it were not" instead of
"Nothing was deployed" (beyond the plan, with its own test). 11 tests failed
first, each for the reason in C1/C2/C5 (`IsADirectoryError`,
`PermissionError`, `UnicodeDecodeError`, `ValueError: 'SUPERUSER'…`,
`AttributeError` on a list section, the CLI tracebacks).

### WP-CFL03 — Only a compiled artifact loads; a bad port variable is named (C3, C6)

**Tests first** (`tests/test_config_artifact.py`, `tests/test_config_env.py`):

1. An artifact with `content_sha256: ""` raises `ArtifactError`. (Fails
   today.)
2. The port helper rejects `"5561x"`, `"0"`, `"65536"` with a message naming
   the variable, and accepts `"5561"`. (Fails today: no helper.)

**Change.** As in C3 and C6. Tests that build an artifact by hand get their
digest from `content_digest`.

**Exit criteria.** Tests pass; full suite green (many tests import
`edumatcher.config`).

**Outcome (2026-12-16).** `decode` refuses an empty or missing
`content_sha256` ("carries no content digest … not written by
pm-config-deploy"). `config.env_port(name, default)` reads every `_PORT`
variable and raises "`NAME` must be a TCP port 1-65535, got '…'"; the eight
`int(os.getenv(...))` calls use it. Both tests failed first (no
`ArtifactError`; `env_port` absent: the test module failed to import, the one
case where the first failure is an import). Ten existing tests assumed an
unstamped artifact decodes: the `_config()` fixture now stamps its digest as
`compile_config` does, and `test_an_artifact_with_no_digest_is_still_readable`
was removed (it asserted C3's defect). The reference manual's network
variables section states the port rule.

### WP-CFL04 — Every process that reads the artifact says which one, and whether it is stale (C4, D2; after Q2)

**Tests first** (`tests/test_config_deploy.py` or one parametrised test):

1. For each of the seven `main()`s, with a stale artifact deployed, the
   start-up logs "the running configuration is out of date". (Fails today.)

**Change.** One `report_deployment()` call after logging is configured in
each `main()`; D2's docstring then holds.

**Exit criteria.** Test passes; each process's own suite green.

**Outcome (2026-12-16).** `report_deployment()` is called after logging is
configured in pm-stats, pm-clearing, pm-scheduler, pm-mm-bot, pm-market-sim,
pm-api-gwy and pm-audit; D2's docstring now holds. The test
(`tests/test_config_report_every_process.py`) makes `report_deployment` raise
a sentinel and checks that each `main()` reaches it. The production lines
were written before the test (a process slip); to check the test, it was run
against the seven files restored from `HEAD`: it did not pass, but the
`main()`s went on to start their real servers and the run hung until its
300 s timeout, so it never produced a clean failure line. With the calls, 7
passed.

### WP-CFL05 — A process start reads the artifact once, in tens of milliseconds (P1, P2)

**Tests first** (`tests/test_config_artifact.py`):

1. Two `load_compiled_config()` calls on an unchanged file decode once
   (count `decode` calls). (Fails today.)
2. Rewriting the file between the calls (new mtime and size) decodes again.
3. Decoded configurations are equal to the uncached decode.

**Change.** As in P1. The cached `CompiledConfig` is frozen; its nested
`dict`s are shared between callers, which none of them mutates (to be
checked per reader and stated in the docstring).

**Exit criteria.** Tests pass; on the s300 artifact, five reads take under
100 ms in total and `compile_config` under 1 s (both targets are guesses
from the P1/P2 measurements, to be measured).

**Outcome (2026-12-16).** `load_compiled_text` keeps the last decode per
path keyed by `(st_dev, st_ino, st_mtime_ns, st_size)` from `fstat` on the
handle it reads, so a redeploy (a rename, a new inode) is decoded again;
`from_jsonable` takes hints from a per-class `functools.cache` of
`get_type_hints`; `config_include` parses with `yaml.CSafeLoader` when
PyYAML has it. Test 1 failed first (2 decodes); 2 and 3 passed. Measured on
s300:

| | Before | After |
|---|---|---|
| decodes along pm-engine's start (5 readers) | 5, 1.34 s | 1, 51 ms |
| `staleness()` | 210 ms | 23 ms |
| `compile_config` | 2.68 s | 0.35 s |

Both targets met (under 100 ms, under 1 s). `test_cverifier_performance`
counted parses through `yaml.safe_load` only; its counter now counts
`yaml.load` too (the parse counts it asserts are unchanged). No reader
mutates the shared configuration (searched for item assignment and
`pop`/`update`/`setdefault`/`append` on config collections).

### WP-CFL06 — The developer chapters quote the error the code prints (D1)

Text only. The three passages in D1 quote the "intact but … different
configuration schema" message for the code-update case, and keep "modified
since it was compiled" for an edit.

**Exit criteria.** `mkdocs build` clean.

**Outcome (2026-12-16).** The three passages quote the "intact but was
compiled against a different configuration schema" message for the
code-update case; the development-practice chapter adds that "modified
since it was compiled" now means a real edit. The release-process passage no
longer says pytest reads `src/data/`. `mkdocs build` clean.

---

## 9. Out of scope, noted

- **A deploy is not atomic as a set.** `deploy` writes the artifact, then the
  YAML and includes, then `market_sim.yaml` (`config_deploy.py:219-228`). A
  process that starts in between can read a new artifact with the previous
  `market_sim.yaml`. The command already says "Restart any running processes
  to pick it up", and a deploy during a running exchange is not a supported
  flow; a directory swap would close it. Not filed.
- **Key digests in the artifact** (Q1 (c)): a 1.x hardening, filed as
  For-Later L046.
