# EduMatcher v1.0.0 — clean-history reset and release model (2026-11-24)

Goal: v1.0.0 starts from a repository with **no pre-1.0 history and no
pre-1.0 GitHub releases**, and from 1.0.0 onwards `main` and `develop` are
**identical after every release** (GitHub shows "0 ahead / 0 behind").

Decisions taken:

| # | Decision |
|---|----------|
| D1 | Rewrite the existing GitHub repo in place (force-push). No new repo. |
| D2 | Delete all pre-1.0 git tags, GitHub releases, workflow runs and the `gh-pages` history. |
| D3 | Change the release merge from *squash + merge-back* to *`--no-ff` merge + fast-forward back*. |
| D4 | Keep `vX.Y.Z` / `vX.Y.ZrcN` annotated tags; add tag and branch rulesets after the reset. |
| D5 | One coverage threshold, **85**, in `ci.yml`, `Makefile`, `mkbld.sh` and `mkrelease.sh` |
| D6 | The `miquiz-v*` tags (11 on 2026-12-19) are deleted with the rest; miquiz **0.4.2** is released normally after the reset . |
| D7 | `CHANGELOG.md` keeps its 0.x entries as history text  |
| D8 | The reset comes **first**; `1.0.0rc2` is the first release of the new history, and 1.0.0 follows the rc gate. (Changed 2026-12-19, release workplan R-D9: `1.0.0rc1` is released on the old history first, to try the release process before anything is deleted.) |

Reviewed and re-rehearsed 2026-12-16 against the repository as it is now;
§3–§5 are the corrected versions and §7 records what the review found.
Rehearsed again on 2026-12-19 with WP-REL09's `mkrelease.sh`; §8 records
the result, §4.1 the rollback. The same day, R-D9 moved the first
new-history release from rc1 to rc2: §4 and §5 say rc2, §8 records the
rehearsal as run, with rc1.

---

## 1. Why not a new repo (option C), and why A == B

Options A (squash `develop`, recreate `main` from it) and B (squash `main`,
recreate `develop` from it) end in exactly the same state: two branches
pointing at one fresh root commit. The only real choice is *in place* vs
*new repo*.

A new repo buys nothing a clone would ever see, and costs:

- `PYPI_API_TOKEN` / `TEST_PYPI_API_TOKEN` secrets must be re-created.
- Every GHCR package (`ghcr.io/johan162/edumatcher*`) is linked to the old
  repository; `publish-images.yml` pushes with `GITHUB_TOKEN`, so each package
  must be re-linked / granted Actions access to the new repo.
- GitHub Pages settings, repo description/topics and the 3 stars are lost.
- The old repo name must be freed first (delete or rename).

In place, force-push instead of delete:

- `develop` is the default branch, and GitHub refuses to delete the default
  branch.
- Deleting a branch closes PRs that target it.
- No branch protection or rulesets exist today, so force-push is allowed.

The only thing in-place cannot remove is GitHub's own `refs/pull/*` refs
(3 exist). They keep old objects on GitHub's servers but are **not** fetched
by `git clone`, so no clone ever sees them.

---

## 2. Is the current release process best practice?

Mostly yes: release from a clean, up-to-date `develop`; required changelog
entry; artifacts built and checked before tagging; annotated `v`-prefixed
SemVer tags; atomic push of branch + tag; wait for CI before creating the
GitHub release; publishing (PyPI, GHCR) driven by the GitHub *release* event;
`rcN` tags routed to TestPyPI and kept off `:latest`. That is a sound
git-flow-lite process.

The one design choice that is *not* best practice is the **squash merge into
`main` followed by a merge back into `develop`**. That is the cause of the
permanent "develop is N commits ahead of main" message.

### 2.1 Why squash causes the ahead/behind message

GitHub's ahead/behind count is a **commit-graph** comparison, not a content
comparison. A squash commit on `main` has the same *tree* as `develop`, but
none of `develop`'s commits are ancestors of `main`. After the merge back:

```
main:     S1 ─────────── S2              (squash commits)
             \             \
develop:  a─b─c─M1─d─e─f───M2            (M = "sync develop with main")
```

`develop` contains every `main` commit (behind = 0), but `main` contains none
of `a…f` (ahead = all of them, growing forever). Between `mkrelease.sh`
pushing `main` and pushing `develop` it is also "1 behind". This can't be
fixed while `main` is squashed; it is how squash merges work.

### 2.2 Alternatives

| Model | `main` after release | Ahead/behind | Release-only view of `main` |
|-------|----------------------|--------------|-----------------------------|
| Squash + merge back (current) | 1 squash commit per release | Always "N ahead" | `git log main`, GitHub commit list |
| **`--no-ff` merge, then fast-forward `develop` (recommended)** | 1 merge commit per release, full history beneath | **0 / 0** | `git log --first-parent main`, Releases page |
| `--ff-only` (no merge commit) | `main` simply moves to `develop`'s tip | 0 / 0 | Tags / Releases page only |
| Trunk only (drop `main`, release = tag) | — | n/a | Tags / Releases page only |

**Recommendation: `--no-ff` merge + fast-forward back.**

- `main` gets one merge commit per release, titled `release: X.Y.Z`, so
  `git log --first-parent --oneline main` is exactly the release list.
- `develop` is then fast-forwarded to that merge commit. Both branches point
  at the **same commit**, so GitHub shows 0 ahead / 0 behind and
  `git diff main develop` is empty by construction, not by convention.
- No extra "sync develop with main" commits.
- The tag sits on a commit that is on both branches.

The trade-off: GitHub's web commit list for `main` shows all individual
commits (GitHub does not render first-parent). The **Releases page** is the
per-release view, and `CHANGELOG.md` is the human-readable one. If a
one-commit-per-release GitHub commit list on `main` is a hard requirement,
squash is the only way, and the ahead/behind message comes with it.

Trunk-only would also be best practice for a single maintainer, but
`ci.yml` and the docs deploy both key on pushes to `main`. Dropping `main`
means rewiring CI and publishing docs on the release event. That is more
change than 1.0 needs.

### 2.3 Tagging — anything else needed?

No new tagging scheme is needed. Keep:

- Annotated tags `vX.Y.Z` (production → PyPI + `:latest`) and `vX.Y.ZrcN`
  (TestPyPI, no `:latest`). This already matches what the two publish
  workflows expect.
- Tags created only by `mkrelease.sh`, on the release merge commit.
- No moving git tags (`latest`, `stable`). The GitHub "Latest release" badge
  and the image `:latest` tag already cover that.

Recommended additions (after the reset, §4 step 10):

- **Tag ruleset** on `v*`: block deletion and update (no re-pointing a
  published tag; PyPI cannot re-upload a version anyway).
- **Branch ruleset** on `main` (and optionally `develop`): block force-push
  and deletion. This is the last force-push `main` should ever see.
- Optional: signed tags (`git tag -s`) so GitHub shows "Verified". Needs a
  GPG/SSH signing key configured for git; drop-in change in `mkrelease.sh`.

### 2.4 Smaller issues found in the release scripts

- The tag message and squash commit message are boilerplate from another
  project: "All example networks validated", "CLI and REPL functionality
  verified". Replace with the `CHANGELOG.md` section for the version, or a
  short accurate list.
- Coverage numbers disagree: `mkrelease.sh` help says ">90%" and
  `COVERAGE="80"`, `mkbld.sh` enforces 90, and `ci.yml` and the `Makefile`
  enforce 80. Only the Copilot instructions say 85. (The first version of
  this plan said CI used 85; it uses 80.) D5 makes it 85 everywhere.
- Phase 5 summary text ("GitHub will show develop as 'ahead' of main - this is
  expected!") and the help "WORKFLOW" section describe squash and must be
  updated with D3.
- The `RELEASE_TYPE` argument only feeds the tag message; the version comes
  from `pyproject.toml`. Harmless, but `mkrelease.sh major` for 1.0.0 is
  cosmetic.

---

## 3. `mkrelease.sh` and related changes (WP-REL09)

Make all of this on `develop` **before** the reset, so the new root commit
already contains it. R1–R3 are D3. The rest came out of the 2026-12-16
review (§7); each "tested" claim was run in the rehearsal.

| # | Where | Change | Why |
|---|-------|--------|-----|
| R1 | `mkrelease.sh` 2.2 | Replace `git merge --squash develop` + `git commit` with `git merge --no-ff develop -m "release: $VERSION` / blank line / `See CHANGELOG.md for detailed changes."` | D3 |
| R2 | `mkrelease.sh` 2.2 | After `git fetch origin` and the `origin/main` check, before the merge: `check_condition '[[ -n $(git rev-list origin/main..develop) ]]' "Nothing to release: develop has no commits that main lacks"` | It must follow the fetch, or it reads a stale `origin/main`. Without it, `--no-ff` prints "Already up to date" and the old commit gets the new tag. Tested |
| R3 | `mkrelease.sh` 3.2 | Replace `git merge --no-ff -m "chore: sync develop with main…" main` and its `$?` block with `git merge --ff-only main` | D3: no sync commit. The `$?` test is dead code, since `set -e` exits first |
| R4 | `mkrelease.sh` 2.3 | Tag message: `Release Type:` and `Release Date:` lines, then the version's `CHANGELOG.md` section, written to a temp file and tagged with `git tag -a "v$VERSION" --cleanup=verbatim -F "$file"`. Extract with `awk` that prints from `## [v$VERSION]` and stops *before* the next `## [` | The default cleanup removes every line starting with `#`, which is every `##`/`###` heading. Tested. `-F` avoids quoting problems with backticks and `$` in the changelog |
| R5 | `mkrelease.sh` 1.6 | `! git rev-parse -q --verify "refs/tags/v$VERSION" >/dev/null` replaces `! git tag \| grep -q "v${VERSION}\$"` | The grep also matches `miquiz-v1.0.0` and would refuse EduMatcher 1.0.0 once miquiz reaches 1.0.0. Tested |
| R6 | coverage | `COVERAGE="85"` in `mkrelease.sh` (80) and `mkbld.sh` (90), `COVERAGE := 85` in `Makefile` (80), `--cov-fail-under=85` in `ci.yml` (80); `mkrelease.sh` help ">85%" | D5. Coverage is 93% today |
| R7 | `mkrelease.sh` help and Phase 5 | QUALITY GATES lists only what `mkrelease.sh` checks: `mkbld.sh` runs the tests, and nothing validates "example networks". WORKFLOW describes merge → tag → atomic push → fast-forward `develop`. The success summary says `main` and `develop` are the same commit, checked with `git rev-parse main develop`. The dry-run "To execute for real" prints `$0 $RELEASE_TYPE`, not `$0 $VERSION $RELEASE_TYPE`. The `docs/developer_guide.md` pointer names a file that does not exist; point to `part-5-releasing/010-release-process.md` | §2.4 |
| R8 | `mkghrelease.sh` 3.1 | `git describe --tags --abbrev=0 --match 'v[0-9]*' main` | Under D3, `main` contains develop's commits, and `miquiz/scripts/mkrelease.sh` tags develop's HEAD. Right after a release, that HEAD *is* the release commit. Tested: unfiltered `describe` then returns `miquiz-v0.4.3`, and 3.2 aborts with "Invalid tag format". Today `git describe --tags --abbrev=0 develop` already returns `miquiz-v0.4.1` |
| R9 | `tests/test_mkrelease.py` | Its harness cuts the script at the comment `# Squash merge develop`; move that marker. Add tests: two release cycles in temp repos leave `main == develop` and `0 0`; "nothing to release" fails before any push; the tag message keeps `###` headings; a `miquiz-v1.0.0` tag does not block `v1.0.0` | WP-REL09 exit |
| R10 | docs | `architecture-and-development/part-5-releasing/010-release-process.md` (lines 185 and 230–232 describe squash + merge back) | |

Rule that comes with this model: **never commit directly to `main`**. The
first version of this plan gave the wrong reason. `--ff-only` back cannot
fail, because `develop` is always a parent of the release merge; this was
tested with a commit only on `main`. The real costs:

- such a commit is released without ever having been on `develop` or
  through `mkbld.sh`;
- if it touches what `develop` changed, Phase 2.2 stops in a merge conflict
  on `main`, before anything is pushed.

Not changed: `RELEASE_TYPE` stays cosmetic (§2.4).

---

## 4. Reset procedure

Run manually (WP-REL11). Each step says what it changes and how to check it.

**Preconditions**

- WP-REL09 is merged and pushed to `develop`, and `mkbld.sh` is green.
- 1.0.0rc1 is released on the old history (WP-REL10b, R-D9), so `main` and
  `develop` are the same commit and its tree is the root's tree. TestPyPI
  1.0.0rc1 and the GHCR `1.0.0rc1` images stay; only its tag and GitHub
  release go in steps 3–4.
- Nothing else touches the repo while this runs:
  - close Claude Code / Copilot agent sessions, which create
    `refs/agents/*` (299 on 2026-12-19);
  - turn VS Code's `git.autofetch` off;
  - no soak is running.
- The stash `stash@{0}` ("On develop: Before pulling origin") has been read
  with `git stash show -p` and anything worth keeping saved elsewhere.
  Step 11 deletes it.
- `GITHUB_USER`, `gh auth status`, `TIRNEX_ADITUS_FTP_*` and `expect` are
  ready; `mkrelease.sh` and `mkghrelease.sh` check them.
- `feature/system-test`, `msg-gen`, `operator-dashboard` and `trader-gui`
  hold 4, 41, 46 and 35 commits that `develop` lacks. They are already
  deleted on GitHub (2026-12-19: GitHub has only `develop`, `gh-pages` and
  `main`) and live on only as the stale remote-tracking refs `origin/*` in
  this clone. Any `git fetch --prune`, including VS Code autofetch with
  prune, deletes them, so do not fetch with prune before step 0. After
  step 0 the bundle is their only copy, so step 0 is **required**. Copy the
  bundle off the machine, and keep it well past 1.0.0.

`mkrelease.sh` needs `develop` to have commits that `main` lacks (R2). So
the root commit carries the current version (1.0.0rc1 after WP-REL10b), and
`develop` is that root plus the `1.0.0rc2` bump (D8).

```bash
cd ~/Devel/EduMatcher
git checkout develop && git pull --ff-only
git status --porcelain                   # must print nothing

# 0. Safety net (required). 'bundle verify' must run inside a git repo.
#    The two lists record what §4.1 restores: the old SHAs of every remote
#    ref, and the releases that step 3 deletes.
git bundle create ~/edumatcher-pre-1.0.bundle --all
git bundle verify ~/edumatcher-pre-1.0.bundle
git ls-remote origin > ~/edumatcher-pre-1.0-remote-refs.txt
gh release list --limit 500 --json tagName,name,isPrerelease,publishedAt \
  > ~/edumatcher-pre-1.0-releases.json
#    Prove the bundle restores: the clone must hold the develop, main and
#    gh-pages SHAs of the refs file and every tag. Then copy the bundle and
#    both lists off the machine.
git clone -q --mirror ~/edumatcher-pre-1.0.bundle /tmp/restore-test
for b in develop main gh-pages; do
  want=$(awk -v r="refs/heads/$b" '$2 == r { print $1 }' ~/edumatcher-pre-1.0-remote-refs.txt)
  [ "$(git -C /tmp/restore-test rev-parse refs/remotes/origin/$b)" = "$want" ] \
    && echo "$b ok" || echo "$b MISSING"
done
git -C /tmp/restore-test tag | wc -l     # 204 on 2026-12-19
rm -rf /tmp/restore-test

# 1. One root commit with develop's current tree (version 1.0.0rc1).
git checkout --orphan new-root develop
git commit -m "chore: initial import of EduMatcher"
git branch -f main new-root
git branch -M new-root develop           # replaces the old develop

# 2. Release prep for 1.0.0rc2 (D8). mkbld.sh edits tracked files
#    (README.md version and badge, eight web-apps/*/version.json), so it
#    runs BEFORE the commit. Otherwise mkrelease.sh 1.3 ("working directory
#    must be clean") fails.
poetry version 1.0.0rc2
#    - CHANGELOG.md: add '## [v1.0.0rc2] - YYYY-MM-DD' above the rc1 and
#      0.x entries (D7); the release notes draft has a proposed text
#    - version strings mkbld.sh does not write, as in earlier bump commits:
#      docs/books/training-guide/000-installation.md, deployment/vm/README.md
./scripts/mkbld.sh
git add -u && git commit -m "chore(bump): version 1.0.0rc2"
git status --porcelain                   # must print nothing; do NOT push (step 7)

# 3. Delete all GitHub releases together with their tags
#    (172 on 2026-12-16, plus the releases since and v1.0.0rc1; none are
#    drafts or immutable; no miquiz releases exist).
#    Release deletion fires no workflow (release triggers are 'published').
gh release list --limit 500 --json tagName -q '.[].tagName' \
  | xargs -r -n1 gh release delete -y --cleanup-tag

# 4. Delete remaining remote tags and all local tags (204 on 2026-12-19
#    before v1.0.0rc1, including 11 miquiz-v*). GitHub should start no push workflow for a ref
#    deletion; check 'gh run list --limit 5' afterwards. Even if one ran,
#    its checkout of the deleted tag would fail and publish nothing. From here
#    until step 13 the miquiz installer and 'miquiz.sh' upgrade find no
#    miquiz-v* tag and fail.
git ls-remote --tags --refs origin | awk '{print $2}' \
  | xargs -r git push origin --delete
git tag -l | xargs -r git tag -d
git ls-remote --tags origin | wc -l      # 0

# 5. Delete every other local branch. GitHub already has only develop,
#    gh-pages and main (2026-12-19), so there is no remote branch to delete;
#    the stale origin/* refs go in step 11. Every local branch other than
#    develop and main must go: one left behind keeps the whole old history
#    in this clone after step 11 (feat/compressed-audit did in the
#    2026-12-19 rehearsal: 2 735 old commits, 230 MiB).
git ls-remote --heads origin             # develop, gh-pages, main only
git for-each-ref --format='%(refname:short)' refs/heads \
  | grep -vxE 'develop|main' | xargs -r git branch -D
git branch                               # develop, main only

# 6. Delete old workflow runs (869 today)
./scripts/mkdelghactions.sh --delete --keep 0 --limit 1000

# 7. Publish the new branches. --force-with-lease refuses if GitHub moved
#    since the last fetch. -u also sets both upstreams (mkrelease.sh 1.4).
#    Triggers ci.yml and miquiz-ci.yml on main, and docs.yml (the old-main →
#    root diff touches docs/**).
git push --force-with-lease -u origin main develop

# 8. Release 1.0.0rc2 (mkrelease.sh ends on develop; mkghrelease.sh needs main).
#    The rc tag makes it a pre-release: TestPyPI, images without :latest.
./scripts/mkrelease.sh major --dry-run
./scripts/mkrelease.sh major
git checkout main
./scripts/mkghrelease.sh                 # ends with 'git checkout develop'

# 9. Flatten gh-pages to one commit. docs.yml runs 'mkdocs gh-deploy --force'
#    on a full-history checkout: it commits on top of the gh-pages it fetched
#    and force-pushes. A deploy that fetched before the flatten and pushes
#    after it puts all 190 old commits back. So wait until NO docs.yml run is
#    queued or in progress. Don't wait for "the run for the release push":
#    a push that changes no docs/** starts none. The lease refuses if a
#    deploy still lands between fetch and push (tested).
gh run list --workflow docs.yml --limit 5      # none queued / in_progress
git fetch origin gh-pages
OLD=$(git rev-parse origin/gh-pages)
NEW=$(git commit-tree -m "Deploy documentation for v1.0.0rc2" "$OLD^{tree}")
git push --force-with-lease="gh-pages:$OLD" origin "$NEW:refs/heads/gh-pages"
git ls-remote origin gh-pages                  # == $NEW

# 10. Lock it down (GitHub → Settings → Rules → Rulesets). No bypass list is
#     needed: mkrelease.sh pushes main and develop as fast-forwards. Do NOT
#     add "require a pull request"; mkrelease.sh pushes main directly.
#    - branch ruleset main (optionally develop): block force pushes,
#      restrict deletions
#    - tag ruleset v*: restrict updates, restrict deletions. Leave miquiz-v*
#      out; miquiz's mkrelease.sh recovery advice deletes a failed tag.

# 11. Local cleanup. Refs outside heads/tags/remotes keep the old history
#     alive and must go first: refs/agents/* (299 on 2026-12-19), refs/stash,
#     a stale worktree record. 'git worktree list' must show only this
#     clone; 'worktree prune' does not remove a worktree whose directory
#     still exists (use 'git worktree remove --force <dir>').
git worktree list                        # this clone only
git worktree prune
git stash clear
git for-each-ref --format='%(refname)' refs/agents | xargs -r -n1 git update-ref -d
git fetch --prune origin
git for-each-ref --format='%(refname)' | grep -vE '^refs/(heads|tags|remotes)/'   # must print nothing
git for-each-ref --format='%(refname)' \
  | grep -vxE 'refs/heads/(develop|main)|refs/remotes/origin/(HEAD|develop|main|gh-pages)|refs/tags/v1\.0\.0rc2'   # must print nothing
git reflog expire --expire=now --all && git gc --prune=now
git count-objects -vH                    # size-pack ≈ 157 MiB
git rev-list --all | wc -l               # 4: root, bump, release merge, gh-pages

# 12. Run the §5 checks (rc2 column).

# 13. miquiz 0.4.2 (D6). After step 12: the bump commit leaves develop one
#     commit ahead of main until the 1.0.0 release, which is expected.
#     The tag push runs publish-miquiz-image.yml (0.4.2, 0.4, latest) and
#     miquiz-docs.yml; the miquiz installer works again.
miquiz/scripts/mkbump.sh 0.4.2           # sets the version, commits, pushes develop
miquiz/scripts/mkrelease.sh              # tags miquiz-v0.4.2 on develop and pushes it
```

After step 13, WP-REL12 runs the rc gate on `1.0.0rc2` (the soak image is
built from the rc2 commit, on the new history). Then 1.0.0 follows the
normal routine: `poetry version 1.0.0`, a `## [v1.0.0]` entry, the version
strings, `mkbld.sh`, commit, push `develop`, `mkrelease.sh major`,
`mkghrelease.sh`.

Notes:

- **CHANGELOG.md.** The 0.x entries stay (D7). That matters for more than
  history: `mkghrelease.sh` 5.1 extracts the notes with
  `sed -n '/^## \[vX\]/,/^## \[/p' | sed '$d'`. When the version is the
  *last* entry in the file, that drops its last line (tested). With older
  entries below it, it is never the last.
- **gh-pages.** It is flattened in place (step 9) instead of deleted, so the
  docs site never goes offline. `commit-tree` builds the commit from the
  published tree without touching the working directory. Every later deploy
  adds one commit on top. Step 9 can be repeated after 1.0.0 if wanted.
- **Step 11 alternative.** Clone the repo fresh and copy over the untracked
  local files you need (`.venv` can be rebuilt). Either way,
  `git log --oneline --all` afterwards shows only the new commits plus the
  `gh-pages` commit.
- **Other clones and worktrees** (other machines, containers) must be
  deleted and re-cloned. A `git pull` in an old clone merges the entire old
  history back, and the next push re-publishes it. `git worktree list`
  shows none today.
- **What GitHub keeps.** The `refs/pull/*` refs (not fetched by
  `git clone`) and old commit URLs by SHA keep working until GitHub's own
  garbage collection. There are no forks (0 today), which would keep the
  whole old history.
- **PyPI, TestPyPI and GHCR keep their 0.x versions.** They are not GitHub
  releases. Old GHCR image versions can be deleted under the package
  settings if wanted. Deleting PyPI releases is possible but discouraged
  (versions can never be reused, and anyone pinning them breaks); yanking is
  the gentler option.
- **Recovery.** Until step 7, nothing on GitHub except releases, tags and
  runs has changed. Releases and runs cannot be restored; tags and branches
  can, from the bundle: `git clone --mirror ~/edumatcher-pre-1.0.bundle`,
  then push the needed refs.

### 4.1 Rollback

Everything in git can be put back from the step 0 bundle and the refs file
up to and including step 9. Two things cannot: GitHub release objects
(notes and uploaded assets) and workflow runs. Restore commands work from
a mirror clone of the bundle:

```bash
git clone -q --mirror ~/edumatcher-pre-1.0.bundle /tmp/restore && cd /tmp/restore
git remote add gh https://github.com/johan162/EduMatcher.git
# old SHAs: grep refs/heads/<branch> ~/edumatcher-pre-1.0-remote-refs.txt
```

| Failed at | State | Rollback |
|-----------|-------|----------|
| Steps 1–2 (local only) | GitHub untouched | `git branch -f develop origin/develop && git branch -f main origin/main && git checkout develop` in the working clone |
| Steps 3–4 (releases, tags deleted) | Branches on GitHub still old | Tags: `git push gh 'refs/tags/*:refs/tags/*'`. Releases: see below |
| Step 5 (local branches deleted) | Bundle has them | `git fetch ~/edumatcher-pre-1.0.bundle 'refs/heads/*:refs/heads/*'` in the working clone (not onto the checked-out branch) |
| Step 6 (runs deleted) | Not restorable | History only; nothing depends on it |
| Step 7 (force push) | New history on GitHub | `git push --force gh <old-develop-sha>:refs/heads/develop <old-main-sha>:refs/heads/main`, then the tags as above |
| Step 8 (rc2 released) | TestPyPI 1.0.0rc2, GHCR images, GitHub release | `gh release delete v1.0.0rc2 -y --cleanup-tag`; delete the GHCR `1.0.0rc2` versions in the package settings. TestPyPI never accepts 1.0.0rc2 again: the retry is **rc3** (new bump and CHANGELOG entry) |
| Step 9 (gh-pages flattened) | Site still up | `git push --force gh <old-gh-pages-sha>:refs/heads/gh-pages` |
| Step 10 (rulesets on) | Force pushes refused | Disable the ruleset under Settings → Rules first, then the rows above |
| Step 11 (local gc done) | Old objects gone locally | Clone the bundle fresh; this is why a copy must be off the machine |

Releases deleted in step 3 are restored with `gh release create`, which
publishes the release and so starts the publish workflows. PyPI refuses the
existing versions, but the image workflow would rebuild and push, and could
move `:latest` to an old version. Recreate them with `--draft`, or disable
the `publish-*.yml` workflows while doing it. Old assets (wheels, intro zip,
PDFs) must be uploaded again from local builds or PyPI. With 172 releases,
fixing forward is usually cheaper than restoring them.

Old commit URLs and `refs/pull/*` keep working on GitHub until its garbage
collection runs. That is a fallback, not a plan.

**`mkrelease.sh` failing mid-run (D3 model).**

| Where | Left behind | Recover |
|-------|-------------|---------|
| Phase 1 checks | Nothing | Fix the cause, rerun |
| R2 "Nothing to release" | `main` checked out, nothing changed | `git checkout develop` |
| Merge conflict on `main` | Local `main` mid-merge, nothing pushed | `git merge --abort && git checkout develop`; caused by a commit made directly on `main` |
| Tag created, atomic push refused | Local merge and tag only | `git tag -d vX && git checkout main && git reset --hard origin/main && git checkout develop`, rerun |
| Push done, `develop` fast-forward or push failed | `main` and tag public, `develop` behind | `git checkout develop && git merge --ff-only main && git push origin develop` (cannot conflict) |
| CI on `main` fails | Tag public | Do not run `mkghrelease.sh`. Fix on `develop` and release the next rc or patch; never move a published tag |

---

## 5. Expected end state and checks

After step 11 (rc2), and again after the 1.0.0 release:

```
rc2:    main:    R ──────────── M1  (v1.0.0rc2)        develop == main == M1
                  \            /
        develop:   └─ bump rc2 ┘

1.0.0:  main:    R ── M1 ───────────────────── M2  (v1.0.0)   develop == main == M2
                       \                      /
        develop:        └─ miquiz 0.4.2 ─ … ─ bump 1.0.0 ┘
```

| Check | After rc2 (step 12) | After 1.0.0 |
|-------|---------------------|-------------|
| `git rev-parse main develop origin/main origin/develop \| sort -u \| wc -l` | 1 | 1 |
| `git rev-list --left-right --count origin/main...origin/develop` | `0 0` | `0 0` |
| `git log --oneline main` | 3: release merge, bump, root | all new commits |
| `git log --first-parent --oneline main` | 2: `release: 1.0.0rc2`, root | 3: `release: 1.0.0`, `release: 1.0.0rc2`, root |
| `git tag -l` | `v1.0.0rc2` | `miquiz-v0.4.2`, `v1.0.0`, `v1.0.0rc2` |
| `gh release list` | `v1.0.0rc2` (Pre-release) | `v1.0.0` (Latest), `v1.0.0rc2` |
| `git ls-remote --heads origin` | `develop`, `gh-pages`, `main` | same |
| `git rev-list --count origin/gh-pages` | 1 (step 9) | 1 + later deploys |
| GitHub branches page | develop: 0 ahead / 0 behind | same |
| `du -sh .git` in a fresh clone | ≈ 158 MB (rehearsal), not ~490 MB | ≈ same |
| PyPI / TestPyPI / GHCR | TestPyPI `1.0.0rc1` and `1.0.0rc2`; images `1.0.0rc1` and `1.0.0rc2`, `:latest` unchanged | PyPI `1.0.0`; images `1.0.0` + `latest` |
| docs site | up | up |

After every later release (1.0.1 / 1.1.0), `main` and `develop` must again
be the same SHA.

---

## 6. Verification record (2026-11-24)

Every git command in §3 and §4 was run in a throwaway copy: a bare clone of
this repo (all 9 remote branches, 174 tags) acting as GitHub, and a clone of
it acting as the working copy.

| Command(s) | Result |
|------------|--------|
| Step 1 orphan + `branch -f` + `branch -M` | Root commit has no parent, tree identical to old `develop`, `develop` upstream config kept, `@{u}` check in `mkrelease.sh` passes |
| Step 4 tag deletion | 174 remote and local tags removed, `xargs -r` safe when empty |
| Step 5 branch deletion | Remote branches removed; `branch -D` of a missing branch only prints an error |
| Step 7 `--force-with-lease -u` | Pushes the rewrite; refuses ("stale info") if the remote moved |
| §3 `--no-ff` merge + `--ff-only` back, two release cycles | Branches identical after each release, `0 0` ahead/behind, `git describe --tags --abbrev=0 main` (used by `mkghrelease.sh`) returns the new tag |
| Step 9 `commit-tree` flatten | `gh-pages` 174 → 1 commit, same tree, working directory untouched |
| Step 11 cleanup | `reflog expire` + `gc` alone does **not** drop old history while `refs/agents/*` or `refs/stash` exist; after removing them it does |
| Step 0 bundle | `bundle verify` OK (inside a repo); `git clone <bundle>` restores |

The `gh` commands were not run, since they would change GitHub. Their flags
were checked against the installed `gh` 2.97.0 (`release list --json tagName`,
`release delete --cleanup-tag -y`), and `gh release list` was run read-only:
159 releases, none draft or immutable. `mkdelghactions.sh` accepts
`--keep 0` and `--limit 1000`.

---

## 7. Review and re-rehearsal (2026-12-16)

The plan was re-read step by step against the repository and GitHub as
they are on 2026-12-16. Every git step was then run again in a throwaway
copy: a local bare repo seeded with all 8 remote branches and 201 tags as
"GitHub", and a clone as the working copy. The clone was given extra
`refs/agents/*` refs and a stash so step 11 had real work to do.

### 7.1 What the first version got wrong or missed

| # | Finding | Fixed in |
|---|---------|----------|
| F1 | 29 `miquiz-v*` tags were not considered. miquiz's `install.sh` and `miquiz.sh` find the newest one through the GitHub API, so deleting them breaks miquiz installs until a new miquiz tag exists. Keeping them would keep the old history in every clone | D6, §4 step 4 and 13 |
| F2 | Under D3, `mkghrelease.sh`'s unfiltered `git describe --tags` can return a miquiz tag; see R8 | §3 R8 |
| F3 | A new branch, `feat-num-sim-traders` (remote and local), was missing from step 5. The literal step 5 left it on GitHub, so every clone would have fetched the old history | §4 step 5 |
| F4 | Step 2 ran `mkbld.sh` *after* the commit. `mkbld.sh` rewrites `README.md` and eight `version.json` files, so `mkrelease.sh` would stop on a dirty tree | §4 step 2 |
| F5 | The release workplan said "bump to 1.0.0, then reset". A root that already contains the release version leaves `main == develop` and nothing to release | D8, §4 step 1–2, workplan WP-REL11/12 |
| F6 | Step 9 waited for "the docs.yml deploy for the release push". `docs.yml` has a `paths: docs/**` filter, so that run may never start. Worse, a deploy that overlaps the flatten silently restores the 190 old commits (`gh-deploy --force` builds on what it fetched). Now: wait until none is running, and push with a lease | §4 step 9 |
| F7 | The rationale for "never commit to main" was wrong; `--ff-only` back cannot fail | §3 |
| F8 | A CHANGELOG-based tag message would lose every heading to git's default cleanup | §3 R4 |
| F9 | `mkrelease.sh` 1.6 `grep "v${VERSION}$"` matches `miquiz-vX.Y.Z` | §3 R5 |
| F10 | CI enforces coverage 80, not 85 as stated | §2.4, D5, §3 R6 |
| F11 | `test_mkrelease.py` cuts the script at the `# Squash merge develop` comment and breaks with R1 | §3 R9 |
| F12 | The bundle was "optional", although 4 branches (126 commits) exist nowhere else after step 5 | §4 preconditions, step 0 |
| F13 | Out-of-date counts: releases 159 → 172, runs 925 → 869, `refs/agents` ~200 → 295, pack ≈135 → ≈157 MiB | §4, §5 |
| F14 | Nothing said to stop agents, which create `refs/agents/*` mid-procedure, or VS Code autofetch | §4 preconditions |

### 7.2 Rehearsal results

| Step | Result |
|------|--------|
| 0 bundle | `bundle verify` OK |
| 1 orphan + `branch -f` + `branch -M` | root has no parent, tree identical to old `develop`, upstreams of `develop` and `main` kept, `@{u}` check passes |
| 4 tags | 201 remote and local tags removed, including miquiz |
| 5 as first written | `feat-num-sim-traders` survived (F3); with the corrected list, heads are `develop`, `gh-pages`, `main` |
| 7 | `--force-with-lease -u` pushes both; `mkrelease.sh` 1.4 passes |
| 8 git part (R1–R3 commands) | `main == develop`, `0 0`, log 3 / first-parent 2, `describe` = `v1.0.0`; a second run with nothing new stops at R2 and moves nothing |
| second cycle | with a miquiz tag in between: still `0 0`; a miquiz tag then placed on the release commit makes unfiltered `describe` return it (F2), `--match 'v[0-9]*'` returns the release tag |
| main-only commit | `--no-ff` merge and `--ff-only` back both succeed (F7) |
| tag message | default cleanup drops the `##`/`###` lines; `--cleanup=verbatim` keeps them (F8) |
| 9 flatten | gh-pages 190 → 1 commit, same tree as today's site; with a deploy pushed from a second clone after the fetch, the leased push is refused |
| 11 cleanup | 0 leftover refs; `size-pack` 157 MiB, 7 commits in `--all`; a fresh clone of the gc'd "GitHub" is 158 MB |

Read-only GitHub checks: 172 releases, none draft or immutable, none
for miquiz; 869 workflow runs; no rulesets or branch protection; 0 forks;
no open PRs; Pages builds from `gh-pages` (legacy build). Not run, because they
change GitHub or need its servers: the `gh` steps 3, 6, 10, and the real
`mkrelease.sh` / `mkghrelease.sh`. The WP-REL09 exit runs the modified
`mkrelease.sh` itself against a throwaway remote, with `gh` stubbed.

---

## 8. Rehearsal with WP-REL09 (2026-12-19)

WP-REL09's `mkrelease.sh` was run for real in a throwaway copy: a local
bare repo seeded with what `git ls-remote origin` showed (`develop`,
`gh-pages`, `main`, 204 tags) as "GitHub", and a clone carrying this
clone's local state (the six stale `origin/*` refs, the four extra local
branches, the stash, 20 `refs/agents`). `gh` was a stub on `PATH`, `.venv`
a symlink, `dist/` built with `poetry build` (`mkbld.sh` not run). Steps
0–2, 4, 5, 7–9, 11, the git part of 13, and a 1.0.0 release by the normal
routine.

| Step | Result |
|------|--------|
| 0 | bundle verifies and holds the four unmerged branches as `refs/remotes/origin/*` |
| 1 | root has no parent, tree identical to old `develop`, both upstreams kept; version 0.93.0 |
| 5 as then written | `push --delete` exits 1, "remote ref does not exist" for all five (G1) |
| 7 | `--force-with-lease -u` pushes both |
| 8 | dry run and real run exit 0; one SHA for `main`, `develop` and both remotes; `0 0`; log 3, first-parent 2; tag message is the CHANGELOG section with its `###` headings |
| 8 again | stops at "Tag v1.0.0rc1 already exists" (1.6), before R2; nothing moved. R2 itself is covered by `test_nothing_to_release_stops_before_any_push` |
| 9 | gh-pages 193 → 1 commit, same tree |
| 11 as then written | no leftover refs outside heads/tags/remotes, but local `feat/compressed-audit` survived step 5 and kept 2 735 old commits, `size-pack` 230.86 MiB (G2) |
| 13 (git part) | `0 1` after the miquiz bump, as expected |
| 1.0.0 | exit 0; one SHA, `0 0`; first-parent `release: 1.0.0`, `release: 1.0.0rc1`, root; tags `miquiz-v0.4.2`, `v1.0.0`, `v1.0.0rc1` |
| fresh clone | `git clone --no-local` of "GitHub": 158 MB, 7 commits |

Findings, fixed in §4 the same day:

| # | Finding | Fixed in |
|---|---------|----------|
| G1 | The five branches of step 5 are already gone from GitHub; their unmerged commits survive only as stale local `origin/*` refs, which any `fetch --prune` drops | §4 preconditions, step 5 |
| G2 | Step 5 deleted named local branches only; a new one (`feat/compressed-audit`) kept the old history alive, and step 11's check (refs outside heads/tags/remotes) did not see it | step 5 deletes every local branch but `develop`/`main`; step 11 checks the complete ref list and the commit count |
| G3 | No record of the old remote SHAs and no restore test, so a rollback had to guess | step 0, §4.1 |
| G4 | Counts: version 0.93.0, tags 204 (11 miquiz), `refs/agents` 299 | §4 |
