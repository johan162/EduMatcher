# EduMatcher VM deployment: review and workplan (2026-12-20)

Review of `deployment/vm/` (the Multipass runtime VM, the curl bootstrap, the
in-place update and the development node) and of the four book chapters that
describe it. The VM route had not been run for a while. Everything below
is for after 1.0.0, except **VM01**, which the 1.0.0 bump has to fix anyway.

## 1. How it was reviewed

- Every file read: `README.md`, `Makefile`, `mknode.sh`,
  `install_edumatcher.sh`, `curl_setup_vm.sh`, `mkupd.sh`, `mkdevnode.sh`.
- Docs that describe the route: Operator setup
  `part-1-install-and-deploy/010-installation.md` ("VM bootstrap") and
  `020-vm-runtime-image.md`, Training guide `000-installation.md` (Route C),
  Architecture `part-4-developing/050-containers-and-networks.md`.
- Every command and option the docs name was checked against the code:
  `pm-audit --terminal`, `pm-viewer --symbol`, `pm-opctl-cli list
  --no-restart`, `pm-opctl-cli health`, the `default`/`mini`/`micro`
  profiles, `pm-config-show --all`, `scripts/verify_setup.sh --yes`,
  `scripts/print_funcs.inc`, the root `make devnode` target. All exist.
- `mknode.sh`'s API-key extraction was run against a `pm-setup --force` data
  directory: the `- api_key: key-…` lines match its pattern, and the four
  keys come out. The service layer binds `0.0.0.0` in the deployed
  configuration (`host: 0.0.0.0`) and by default (`config.py`
  `DEFAULT_GATEWAY_BIND_HOST`), so the printed `http://<VM IP>:8080/api/v1/…`
  examples reach the VM; `/symbols` and `/status` exist
  (`api_gateway/routers/reference.py`).
- **Live run: not completed.** `mknode.sh --name ems-review --version
  0.93.0` on this host (Multipass 1.17.2, qemu driver, firewalld active):
  `multipass launch lts` timed out after 300 s with the guest in state
  "Unknown" ("Cannot retrieve credentials in unknown state"). That is the
  host's VM networking, not EduMatcher, but it also showed VM07 and VM08.
  The VM was deleted. So Python 3.14 on the 26.04 image, the installer, the
  snapshot and `make restore` are not verified by this review (VM11).

## 2. Findings

| # | Severity | Finding | Evidence |
|---|---|---|---|
| F1 | **High, now** | The rc2 bump turned 7 version strings into `1.0.0rc2rc1` / `1.0.0rc2rc2`: `deployment/vm/README.md:69,181`, Training guide `000-installation.md:370`, Operator setup `010-installation.md:130,676,699`, `020-vm-runtime-image.md:75`, Architecture `050-containers-and-networks.md:505`. Every copy of them fails, and the docs site deployed from `main` shows them. No script writes these lines: it was the manual edit in `f54cc6792` | `git grep 'rc[0-9]rc[0-9]'`; `git show f54cc6792` |
| F2 | Medium | The VM route cannot install a release candidate: `install_edumatcher.sh` installs `edumatcher==X` from PyPI, and rc versions are published to TestPyPI only (`publish-to-pypi.yml`). So the VM examples pinned to `1.0.0rc1`/`rc2` failed even before F1, and will again at every rc | `install_edumatcher.sh:101-107`; TestPyPI has rc1/rc2, PyPI's latest is 0.93.0 |
| F3 | Medium | No guard: nothing tests that a `--version X` in the docs names a version that exists or is even well formed, and no test covers `deployment/vm/` at all | `grep -rl deployment/vm tests/` is empty |
| F4 | Medium | `mkupd.sh` installs a new wheel but neither stops the running exchange nor re-deploys the configuration. A newer release may not accept the older compiled configuration (Quick Start: "different versions may not accept each other's compiled configuration"), and running processes keep the old code. Neither the README nor the chapter says to `pm-opctl-cli stop` before and `pm-setup --force` (or `pm-config-deploy`) after | `mkupd.sh` |
| F5 | Low | `mknode.sh` has no `set -e`, and does not check the install-script transfer and `install` (`:197-200`), `pm-setup --force` (`:227`) or the `.bashrc` line (`:232`). A failed `pm-setup` still ends with "VM is ready" and a snapshot of the broken state | `mknode.sh` |
| F6 | Low | The same in `mkupd.sh` (no `set -e`; the script transfer and `install` unchecked) | `mkupd.sh:33-35` |
| F7 | Low | A failed `multipass launch` leaves the half-created VM behind (no `multipass delete --purge` on that path, unlike the later failures), so the next `make build` stops with "A VM named … already exists" | `mknode.sh:169-177`; seen live: `ems-review` stayed in state Unknown |
| F8 | Low | The launch failure message says the *image* is wrong ("Run 'multipass find' to list valid image names") for every launch failure, including a timeout with a valid image | `mknode.sh:174-175`; seen live with `lts` |
| F9 | Low | `curl_setup_vm.sh` accepts `--dev`, but there is no checkout behind a curl install, so `mknode.sh` looks for `/tmp/…/../../pyproject.toml` and fails with "Local wheel not found: /tmp/dist/edumatcher--py3-none-any.whl" | `curl_setup_vm.sh:42-46`; `mknode.sh:121-128` |
| F10 | Low | `mkdevnode.sh --user <name>` only works for `ubuntu`: Multipass creates only that user, step 2 writes to `/home/ubuntu/.ssh` regardless, and `install -o <name>` fails for a user that does not exist. `multi_launch` is unused | `mkdevnode.sh:55,210,225` |
| F11 | Low | README: "`make status` and `make health` report … (exit 1 and 2)"; both exit 1 | `emo/cli.py:990,1050`; run |
| F12 | Nit | Stale examples: `0.86.2` / `ems-0862` (README, chapter 020, `mknode.sh` usage) and `0.7.1` (`install_edumatcher.sh` usage) | files |
| F13 | Nit | README calls the hand-started arrangement "how the User Guide is written"; the chapter says "the Operator's Guide". There is no User Guide | `README.md:134` |
| F14 | Nit | Chapter 020's provisioning diagram puts "generate an SSH key, install the public half" after the install; `mknode.sh` makes the key on the host before the launch and installs it right after. "transfer dist/*.whl" is one matching wheel | `020-vm-runtime-image.md:106-122` |
| F15 | Nit | The README uses an MkDocs `!!! note` block, which GitHub shows as plain text; the README is not part of the docs site | `README.md:98` |
| F16 | Nit | `mknode.sh` takes the IP with `grep IP` and no `head -1`, so a VM with two addresses prints both in every example line; the Makefile's `ssh` target uses `head -1` | `mknode.sh:248`; `Makefile` `ssh` |

Checked and fine: the Makefile's targets, `.vm-name` handling and
`restore`; `install_edumatcher.sh`'s Python 3.14 probe and `pm-*` link
discovery; the API-key extraction; the bind host and API paths; the
command names and options in all four chapters.

## 3. Work packages

Test-first where there is code. VM01 belongs to the 1.0.0 bump; the rest
are 1.x.

| WP | Findings | What | Done when |
|---|---|---|---|
| **VM01** (1.0.0 bump) | F1 | Set the 7 strings to `1.0.0` in the 1.0.0 bump commit (the release routine updates them anyway; the point is to replace `1.0.0rc2rc1`/`rc2rc2`, not `1.0.0rc2`) | `git grep 'rc[0-9]rc[0-9]'` empty; the docs site after 1.0.0 shows `--version 1.0.0` |
| VM02 | F1, F3 | A test that every `--version <v>` / `EM_VERSION=<v>` in `docs/books/**` and `deployment/**/README.md` is a valid PEP 440 version and is either the current `pyproject.toml` version or a final release (no rc on routes that install from PyPI; see VM03) | the test fails on today's tree and passes after VM01 |
| VM03 | F2 | D1: the VM and pip examples always name the last *final* release; an rc bump does not touch them, and the release process chapter says so. No `--testpypi` option | an rc bump leaves them unchanged; VM02's test enforces it |
| VM04 | F4 | `mkupd.sh`: `pm-opctl-cli stop` before the install when a profile is running, `pm-setup --force` (or `pm-config-deploy` of the deployed source) after it, and start again if it was running; README and chapter 020 say what happens to data | a VM updated across a compiled-config change starts cleanly (VM11) |
| VM05 | F5, F6, F7, F8, F16 | `mknode.sh`/`mkupd.sh`: `set -euo pipefail` with explicit handling where a failure is expected; delete the VM on a launch failure; say "launch failed (timed out or image not found)" with `multipass info` output; `head -1` for the IP; stop before the snapshot if `pm-setup` failed | shellcheck clean; a forced `pm-setup` failure ends non-zero with no snapshot |
| VM06 | F9 | `curl_setup_vm.sh` refuses `--dev` with "needs a checkout: run deployment/vm/mknode.sh --dev from the repository" | curl path with `--dev` exits 2 with that message |
| VM07 | F10 | `mkdevnode.sh`: drop `--user` (Multipass has one user) or create the user; remove `multi_launch` | usage and code agree |
| VM08 | F11–F15 | Doc fixes: exit codes, current examples, "Operator's Guide", the diagram order, the README note block | `prose-review` clean on the changed text |
| VM09 | F3 | `shellcheck` over `deployment/vm/*.sh` in `make _check` (or CI) | runs in CI |
| VM10 | — | D2: no GUIs on the VM route in 1.x; the container route is the GUI route. Nothing to build; the docs keep "backend only" | closed |
| VM11 | F2, F4, F5 | A live run on a host where Multipass networking works: `make build VERSION=<final>`, `pm-opctl-cli start`, the printed `curl` against the API from the host, `make status`/`health`, `mkupd.sh` across versions, `make restore`, `make clean`; and the curl bootstrap from `main`. D3: on a second machine, or here after fixing the qemu guest network (firewalld and the Multipass bridge); about 20 minutes, never during a soak | every step's output recorded in a new §5 |

## 4. Decisions (Johan, 2026-12-20: all three as recommended)

| # | Question | Decision |
|---|---|---|
| D1 | rc versions on the VM route (VM03) | Keep VM and pip examples on the last final release; do not add `--testpypi`. Release candidates are tested with the container images and the soak, which already cover them |
| D2 | GUIs on the VM route (VM10) | Not for 1.x unless a class asks for it; the container route is the GUI route |
| D3 | Where VM11 runs | On a second machine, or here after fixing firewalld for `mpqemubr0`; it needs about 20 minutes and must not overlap a soak |
