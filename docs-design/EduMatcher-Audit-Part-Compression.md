# EduMatcher: Compressing Audit Parts as They Close, Workplan

Today the audit trail is compressed once, after midnight (`EduMatcher-Zstd-Audit.md`).
Under the default 100-trader simulation the day's parts therefore sit
uncompressed on disk all day: about 29 GB at the end of a real-speed trading
day, against about 2.2 GB once compressed. This work package set compresses each
part when it closes, so the audit's daytime footprint is the compressed parts
plus at most one plain part in flight plus the active `audit.log`.

One WP at a time; each WP ends with a holistic test run (black, flake8, mypy,
then pyright, then the full pytest suite with `-n logical`, and `make test-e2e`
for PC3 and later), a review for new insights, and a proposed commit message.
The maintainer commits.

Started: 2026-12-18

## Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit)

| # | WP | Content | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|
| 1 | PC1 | Readers: `audit-D.N.log.zst` is a closed part; discovery, dedupe, follow race, stats helper, tools; writer numbering, snapshot kind (§5) | none | 0.5 d | ☑ | 2026-12-18 |
| 2 | PC2 | `compress_part`: one part to one `.zst`, verified, crash-safe | PC1 | 0.5 d | ☑ | 2026-12-18 |
| 3 | PC3 | Day archive and `pending_days` accept compressed parts; free-space rule; `pm-eod` housekeeping | PC1, PC2 | 0.5 d | ☑ | 2026-12-18 |
| 4 | PC4 | `pm-audit-cli archive`: compress step first, output lines, ratio parsing | PC2, PC3 | 0.5 d | ☑ | 2026-12-18 |
| 5a | PC5a | Audit-GUI snapshots survive a pinned plain part being compressed (Q5, §5 F4) | PC1 | 0.5 d | ☑ | 2026-12-18 |
| 5 | PC5 | `pm-audit` starts the archiver when a part closes; metrics, help | PC4, PC5a | 0.5 d | ☑ | 2026-12-18 |
| 6 | PC6 | Measure level and daytime footprint; docs and book numbers; holistic review (§5) | PC5 | 0.5 d | ☑ | 2026-12-18 |
| 7 | PC7 | Optional: merge a day by joining frames, no recompression | PC6 | 0.5 d | not needed (§5 L5) | |

Total about 3.5 d (4 d with PC7). PC1 comes first for the same reason Z1 did:
every reader must understand a file before anything writes one.

## Per-WP checklist

1. Re-read the WP below; check the named files and functions still exist.
2. Write the failing test first, then the change.
3. Holistic test: black, flake8, mypy, pyright, the full suite with `-n logical`,
   `make test-e2e` (PC3 onward), `tools/verify_audit_trail.sh` (PC3 onward).
4. Review: anything learned goes into the insights log and, if it changes a
   later WP, into that WP.
5. Mark the WP ☑ here, propose a commit message, stop.

## Open decisions

Recommended answers in **bold**. Q1-Q5 decided as recommended (Q1-Q4 and Q5 on 2026-12-18).

| # | Question | Options | Affects |
|---|---|---|---|
| Q1 | How is a compressed part named? | **`audit-D.N.log.zst`** (the part's name plus `.zst`, no new directory) · a subdirectory `audit/compressed/` | PC1, PC2 |
| Q2 | What is the day's final archive built from? | **The existing path: decompress the day's parts and recompress them into one frame** (PC3; costs the same CPU as today, but at nice 10 and with a 1/13 sized input) · join the parts' frames without recompression (PC7) | PC3, PC7 |
| Q3 | Compression level for a part | **The archive level (9) unless PC6 measures it too slow on a part at the open's CPU load, then 3** · always 3 | PC2, PC6 |
| Q4 | Who compresses the part? | **The existing archiver child (`pm-audit-cli archive --pending`, nice 10), started when a part closes** · a thread in pm-audit (competes for the GIL with the receive loop) | PC5 |
| Q5 | A snapshot pinned a plain part that is then compressed: what does it read? | **It reads the compressed form and checks its decompressed content against the pinned SHA-256 (PC5a)** · it becomes `SOURCE_MISSING`, as at midnight today, now within minutes of the pin | PC5a |

## 1. Current state (2026-12-18)

Measured on the `data/bench` collection (release 0.77.3 files, 268 MB parts,
about 100 per real-speed day):

- `AuditFile` (`audit/writer.py`) rolls `audit.log` into
  `audit/audit-D.N.log` at `--max-file-mb` (256 in the ai-sim profile) or at the
  date change. Only the date change calls `on_day_closed`; a size roll calls
  nothing.
- `pm-audit` (`audit/main.py`, `_want_archive`, `_service_archiver`,
  `_start_archiver`) starts `nice -n 10 python -m edumatcher.audit.cli archive
  --pending --keep-days N` as a child when a day closes and once at start-up.
- `archive_day` (`audit/archive.py`) refuses a day that is not before `today`,
  reads the day's plain parts as one stream, writes one zstd frame to
  `audit-D.log.zst.part`, verifies the digest, renames, records the manifest
  entry, deletes the parts. `_chunks` and `_open_source` already read `.zst`
  sources, which PC3 relies on.
- Readers (`audit/query.py`): `_PART_RE` matches only `audit-D.N.log`;
  `discover_log_files` returns the plain parts not covered by an archive, then
  `audit.log`; `--follow` re-discovers on every poll. `rawlines.audit_files`
  returns archives, then `discover_log_files`.
- Other users of the file names: `audit/cli.py` `_collect_log_stats` (globs
  `audit-*.log.zst`), `apply_retention` (globs `audit-*.log.zst` but filters on
  `_ARCHIVE_RE`), `pending_days` (globs `audit-*.log`), `eod/housekeeping.py`
  `archive_audit`, `tools/verify_audit_trail.sh`, `tools/soak/halts.py`, and the
  completion script.

Sizes at the default load (100 traders): about 75 MB a minute, so a 256 MB part
closes about every 3.4 minutes; zstd runs about 13:1 on this JSON, so a closed
part compresses to about 20 MB. The compressor needs a few seconds of one nice-10
core per part, far below the 100-trader swarm's budget but not zero at the open.

## 2. Design

### 2.1 File layout

```
<data>/audit.log                          active file
<data>/audit/audit-D.N.log                a closed part not yet compressed
<data>/audit/audit-D.N.log.zst            the same part, compressed and verified
<data>/audit/audit-D.log.zst              the day's archive (after midnight)
```

A part exists in one of two forms. Both may exist for a moment, after the
compressed copy was renamed into place and before the plain one was deleted. The
number `N` keeps its meaning: write order, never reused. The archive regex
`^audit-D\.log\.zst$` does not match `audit-D.N.log.zst`, so nothing mistakes a
compressed part for a day archive.

### 2.2 `compress_part`

Under the archive lock, for one plain part `audit-D.N.log`:

1. If `audit-D.N.log.zst` exists, digest both. Equal content: delete the plain
   part and stop. Different or unreadable: raise `ArchiveError` and keep both
   (§5 F1: the `.zst` name appears only after verification, so a differing pair
   is a numbering collision, and deleting either form destroys evidence). The
   plain part is deleted only after a digest match, never on trust.
2. Stream the part into `audit-D.N.log.zst.part` with the pledged size (the
   part's `st_size`: a closed part never grows), computing SHA-256 and line
   count as it goes, so the part is read once; `fsync`.
3. Decompress the `.part` and compare. On mismatch delete it and raise
   `ArchiveError`; the plain part stays.
4. Rename to `audit-D.N.log.zst`, `fsync` the directory, delete the plain part.

Every crash leaves the plain part, or both forms (re-run, step 1 finishes), or
the compressed part alone. Never neither. A leftover `.part` is deleted and
redone, as in `archive_day`.

Free space: the temporary file is about a 13th of the part; the existing
requirement of 25 % of the input stays.

### 2.3 Readers

- `_PART_RE` becomes `^audit-(D)\.(N)\.log(\.zst)?$`. Discovery orders by
  (day, number) and, when both forms of one number exist, keeps the plain one
  (it is the complete source; the compressed one may be in the middle of being
  verified). `discover_day_files` and `is_explicit_file` follow.
- A day that has an archive is still read from the archive only, as today; this
  hides compressed parts left behind by a crash after the archive's rename.
- Discovery race: a plain part can disappear between discovery and open, because
  the compressor just replaced it. This hits every reader (query, index, replay,
  `rawlines`, forensics, snapshots), not only `--follow`, and `iter_entries`
  skipped a vanished file silently. As built in PC1: `open_log_file` falls back
  to `<part>.zst` when a plain part is gone, and `iter_entries` skips a file only
  when neither form exists. No re-discovery is needed.
- `_collect_log_stats` counts day archives with `audit-????-??-??.log.zst` and
  compressed parts separately, so `archives` keeps its meaning.

### 2.4 The day archive (Q2)

`_parts_of` returns both forms of every part, one per number (plain wins).
`archive_day` then works as today: `_digest` and `_chunks` already decompress
`.zst` sources, so the day archive is the concatenated content of all parts as one
frame, and the manifest entry (SHA-256 of the day's uncompressed content, line
count, size) is the same bytes as before. The free-space check changes to the
real need: 25 % of the plain parts' size plus the compressed parts' size. The
cost at midnight is the same CPU as today's archive step (decompress about 29 GB,
hash it twice, compress it), under `nice 10`; the disk is never at the old peak.

`archive_content_size` reads the first frame's header, which stays correct
because the day archive is still one frame. PC7 would break that (see there).

### 2.5 Triggering (Q4)

`pm-audit` already starts at most one archiver child and reaps it from the receive
loop. The same child, same command, now also runs after a size roll: the writer
gets an `on_part_closed` callback beside `on_day_closed`, and `pm-audit` sets the
same `_archive_wanted` flag in both. `archive --pending` does the compress step
for every plain part of a day not merged in this run (from the first day not
closed on), then the day merge for every closed day, then retention (PC4, §5 J1). No
new flag on `pm-audit`. A part that closes while a child runs is picked up by the
next child (the flag is set again, as for a day today), at most 3.4 minutes later.

### 2.6 What does not change

The manifest (entries appear only at the day merge), `verify`, the day archive's
name and content, `--keep-days`, the readers' view of a finished day.

## 3. Work packages

### PC1: Readers know compressed parts

- `audit/query.py`: `_PART_RE`, `discover_log_files`, `discover_day_files`,
  `is_explicit_file` per §2.3; plain wins over compressed for one number; a day
  with an archive reads from the archive only.
- The `--follow` re-discover on `FileNotFoundError`.
- `audit/cli.py` `_collect_log_stats`: separate `parts` (plain), `compressed_parts`
  and `archives`.
- `tools/verify_audit_trail.sh`, `tools/soak/halts.py`: accept the new name where
  they glob parts.
- Tests: a trail of plain parts, a compressed part and `audit.log` reads in order
  and line for line like the all-plain trail; both forms of one number are read
  once; a day with an archive and leftover compressed parts is read from the
  archive; `--follow` survives a part replaced between discover and open;
  `rawlines.audit_files` and `iter_entries` give the same events over a mixed set.

**Done when:** a hand-made `audit-D.N.log.zst` replays and queries exactly as the
same lines in the plain part.

### PC2: `compress_part`

- `audit/archive.py`: `compress_part(audit_dir, part, *, level, on_step)` per §2.2,
  returning an `ArchiveResult`-like record (part name, bytes in, bytes out).
  `on_step` names: "compressed", "verified", "renamed", "deleted".
- Tests (all through `on_step` raising, as `test_audit_archive.py` does): round
  trip is byte for byte; a crash after each step ends, after one re-run, with the
  compressed part only; both forms present and equal: the plain one is deleted;
  both present and different: `ArchiveError`, both kept (§5 F1); a torn `.part` is redone;
  verification mismatch keeps the plain part; low free space refuses and keeps it.

**Done when:** every crash point recovers on re-run and the plain part is never
deleted before a digest match.

### PC3: The day archive accepts compressed parts

- `_parts_of` and `pending_days` per §2.4 (a day with only compressed parts is
  pending); the free-space rule; `_delete` removes whichever forms exist.
- `eod/housekeeping.py` `archive_audit`: no code change expected, tests prove it.
- Tests: a day of three compressed parts and one plain part merges into one
  archive whose manifest hash equals the all-plain day's; a day holding only
  compressed parts is archived, not skipped (§5 G3); the crash points of
  `archive_day` still recover with compressed parts; `pending_days` lists a day
  holding only compressed parts; the "day reopened after archiving" path appends
  compressed parts to the existing archive.

**Done when:** the day archive and manifest entry are the same for a day built
from plain parts and for the same day built from compressed parts.

### PC4: `pm-audit-cli archive` compresses parts first

- `_handle_archive`: with `--pending`, call `compress_part` for every plain part
  of the days not merged in this run (`open_parts(audit_dir, closed_before)`)
  before the day merge; a closed day's plain parts go into its archive directly
  (§5 J1). `--date D` merges that day only, as before.
- One output line per compressed part, `audit-2026-12-18.7.log: 256.0MB ->
  20.0MB (12.8:1)` (`format_part_result`). `parse_ratio` does **not** accept it:
  pm-audit counts every line it accepts as a day archive (§5 J2). Exit code and
  the busy-lock line as today.
- Tests in `test_audit_cli.py`: `--pending` leaves no plain part of a closed day,
  and leaves today's closed parts compressed; a failing part is reported as an
  ERROR and does not stop the others; the lock-held path prints the busy line.

**Done when:** one `archive --pending` run turns every closed plain part into a
verified compressed part and every closed day into an archive.

### PC5a: Snapshots follow a compressed part (Q5)

Found in PC1 (§5 F4). Today a snapshot pins each closed part by name, size and
SHA-256 of its bytes, and a pinned file that is gone makes the snapshot
`SOURCE_MISSING`. With PC5 a plain part is compressed about 3.4 minutes after it
closes, so every snapshot of a live trail would break within minutes.

- `audit/service/snapshot.py`: `Snapshot.paths()`, `check_sources`, `entries`
  and `verify_snapshot`: a pinned plain part that is gone is read from
  `<part>.zst`, and is retained when the `.zst`'s decompressed content has the
  pinned size and SHA-256 (cached by the `.zst`'s size and mtime, as today).
  The pin's id and descriptor do not change.
- Tests in `test_audit_service_snapshot.py`: a part compressed after the pin
  reads the same entries; a `.zst` with other content is `SOURCE_CHANGED`; the
  verify job reports `ok` for it.

**Done when:** a snapshot taken before a part is compressed still opens and
reads the same records after.

### PC5: `pm-audit` starts the archiver when a part closes

- `audit/writer.py`: `on_part_closed` callback, called after a size roll succeeds
  (the day roll keeps calling `on_day_closed`, which may also call it).
- `audit/main.py`: set `_archive_wanted` from it. Metrics: `audit.parts_compressed`
  (counter) beside `audit.archives`, read from the child's part lines with a
  parser of its own (`parse_ratio` reads day lines only, §5 J2);
  `audit.archive_errors` counts both kinds. The child exits 1 when a part failed,
  which already counts one error per run.
- `pm_help/registry.py`, module docstring and the `--max-file-mb` help: say that a
  part is compressed as soon as it closes.
- Tests in `test_audit_archiver.py`: a size roll starts the archiver; two rolls
  while one child runs start one more child, not two; a busy lock retries after
  `_ARCHIVE_RETRY_SEC`; start-up compresses parts left plain by a stopped
  pm-audit.

**Done when:** a pm-audit run with a small `--max-file-mb` leaves only compressed
parts and the active file, apart from the part in flight.

### PC6: Measure, then document

- Measure on a 256 MB part from a real-speed run: compress time at levels 3 and 9
  with the swarm running, so the open's CPU load is in the figure; decompress and
  hash time of a whole day at the midnight merge. Fix Q3 and record both in the
  insights log. Choose level 3 for parts only if level 9 takes more than 10 s of
  one core per part under load.
- Run the stack for two real-speed hours (or a `--max-file-mb 16` run) and record
  `du` of `data/audit` against time: the footprint must stay below the compressed
  parts plus two plain parts.
- Docs: `EduMatcher-Zstd-Audit.md` §3.1 and §3.3 (layout, "compressed as they
  close"), the audit chapters of the operator books, the file-format reference,
  and `docs/books/ai-traders/part-4-watch-and-teach/150-running-it-for-weeks.md`:
  the audit row in the "What grows" table, the 29 GB per day figure, and the
  morning and evening totals (expected evening peak about 30 GB lower). Run the
  prose review on the changed texts.

**Done when:** the measured daytime audit footprint is in the book and matches the
design's bound.

### PC7: Optional, join the frames at midnight

Only if PC6 shows the midnight merge costs too much CPU or time. A zstd stream
may be several frames; `ZstdFile` reads them as one. The merge would write the
compressed parts' bytes one after another into `audit-D.log.zst.part` and only
digest the decompressed content, with no recompression. Two consequences to
design before starting:

- `archive_content_size` reads the first frame's header and would report the
  first part's size; it has to sum the frame headers, or the ratio in
  `pm-audit-cli status` has to be computed another way.
- A day reopened after archiving would append its new parts as frames the same
  way, which is simpler than today's decompress-and-recompress path.

Estimate 0.5 d, tests as PC3 plus a multi-frame size test.

## 4. Risks

| Risk | Handling |
|---|---|
| CPU at the open: the child competes with the engine and gateways | nice 10; PC6 measures with the swarm running; level 3 fallback (Q3) |
| A reader opens a plain part the compressor just deleted | PC1: `open_log_file` reads `<part>.zst` instead; plain parts are deleted only after the verified compressed copy exists |
| A part number is reused while its compressed form exists | PC1: the writer counts `.log.zst` parts when numbering; PC2 refuses a differing pair instead of deleting one |
| A snapshot pinned a part that is then compressed | PC5a (Q5) |
| A crash leaves both forms | Dedupe in discovery (plain wins); the next archiver run finishes the job (PC2 step 1) |
| Compressing fails (disk full, I/O error) | The plain part stays readable in the live trail; ERROR through LALF, `audit.archive_errors`, retried at the next part close |
| Manifest or `verify` drift | Entries still come only from the day merge, over the same uncompressed content; PC3's test compares hashes |
| Stack stopped mid-day | Start-up sets `_archive_wanted`, and `--pending` compresses every plain part it finds |

## 5. Insights log

PC6 records the measured levels, speeds and footprints here (§ PC6 below).

### PC1 (2026-12-18)

Built as §2.3, with these deviations and findings. F1-F3 and F5-F7 are fixed in
PC1; F4 is PC5a; F8-F10 are notes.

- **F1, data loss, not in the plan.** `AuditFile._next_part_number` globbed
  `audit-D.*.log` only. Once every closed part of a day is compressed (the
  normal state after PC5), the next roll would be numbered 1 again, beside
  `audit-D.1.log.zst`. Readers take the plain form of a number, so the old
  part 1 would vanish from the trail, and PC2's step 1 as first written
  ("different: delete the `.zst`") would delete it. Fixed: the writer counts
  `.log.zst` parts. PC2 step 1 changed to refuse a differing pair.
- **F2.** The race is not only `--follow`'s: `iter_entries` skipped a file that
  vanished after discovery without a word, so every reader of a live trail
  could lose a part. Fixed with the `open_log_file` fallback (§2.3). The
  midnight merge still deletes parts under a running reader; that case was
  already there and is unchanged (the reader misses the lines, now as before).
- **F3.** `snapshot._pin` called every `.zst` an archive, so a compressed part
  would have shown in the audit GUI's day inventory as the day's archive
  ("unmanifested"). Fixed: only `audit-D.log.zst` is an archive.
- **F4, open (Q5, PC5a).** Snapshots pin parts by name: once PC5 compresses
  parts within minutes, snapshots of a live trail turn `SOURCE_MISSING` within
  minutes instead of at midnight. PC5a must land before PC5.
- **F5.** `tools/soak/halts.py` matched neither compressed parts nor skipped
  leftover parts of an archived day; it silently dropped `.log.zst` parts.
  Fixed. `tools/soak/README.md` (acklat recipe, now `zstdgrep`) and the soak
  skill's data-sources table updated.
- **F6.** `tools/verify_audit_trail.sh` now also clears compressed parts
  (`audit-*.*.log.zst`, which a day archive does not match) and counts lines
  through `discover_log_files` + `open_log_file`.
- **F7.** `_collect_log_stats` globbed `audit-*.log.zst` for archives, which
  matches compressed parts. Now `audit-????-??-??.log.zst`; new fields
  `compressed_parts` and `compressed_parts_bytes`, one more output line, and
  the operator book's example updated.
- **F8 (PC3).** `audit/archive.py` has its own `_PART_RE` and `pending_days`
  glob; both stay plain-only until PC3.
- **F9 (note).** `pm-audit-cli events --follow`'s `_trail_end` reads the last
  line of the newest plain file and skips `.zst` files. With the newest part
  compressed and `audit.log` just rolled, the end comes from an older file. It
  is only a lower bound for the resume point, so output stays right; a poll
  scans a little more. No change.
- **F10 (note).** The replay episode index's fingerprint is per path, so
  compressing a part marks a live-trail index stale. A live trail's index is
  already stale as `audit.log` grows, so nothing new.

### PC2 (2026-12-18)

`compress_part(audit_dir, part, *, level, on_step) -> PartResult | None` and
`PartResult(name, bytes_in, bytes_out, ratio)` in `audit/archive.py`, built as
§2.2 with step 1 as changed in PC1 (a differing or unreadable pair raises
`ArchiveError` and keeps both). 17 tests in `test_audit_archive.py`
(`TestCompressPart`); the function is fully covered.

- **G1.** One read of the plain part instead of `archive_day`'s two: SHA-256 and
  line count are computed while compressing, and the pledged size is the
  part's `st_size`. Verification still decompresses the `.part` in full. Per
  part: one read plus one compress plus one decompress, which is what PC6
  should time.
- **G2.** Returns None when the plain part is gone (already done, or another
  run finished it). A name that is not `audit-D.N.log` (the active file, a
  compressed part, a day archive) raises `ArchiveError`, so PC4 cannot hand it
  the wrong file.
- **G3, ordering trap for PC3/PC4.** Until PC3, `archive_day` and
  `pending_days` see plain parts only. If a compressed part existed for a
  closed day, `archive_day` would archive the plain parts alone and delete
  them, and readers would then hide the compressed parts behind the archive
  (PC1: a day with an archive reads from the archive only). Those lines would
  be in no reader's view. Nothing calls `compress_part` yet, so there is no
  live risk, but PC3 must land before PC4 wires it into `archive --pending`.
  Added to PC3's tests.

### PC3 (2026-12-18)

`_parts_of`, `pending_days`, the free-space rule and `_delete` in
`audit/archive.py` per §2.4; `eod/housekeeping.archive_audit` needed no change
(one new test proves it). 15 new tests in `test_audit_archive.py`
(`TestArchiveDayFromCompressedParts`), including G3 (a day of compressed parts
only is pending and archived) and every `archive_day` crash point with a mixed
day. The archive and the manifest entry of a mixed day equal the all-plain
day's. `make test-e2e` (50 passed) and `tools/verify_audit_trail.sh` (48186
lines, no findings) pass.

- **H1, not in the plan.** A compressed part that does not decompress
  (truncated or damaged on disk) raised a bare `EOFError` or `ZstdError` from
  `archive_day`. `pm-audit-cli archive` catches `ZstdError` but not `EOFError`,
  and `pm-eod`'s `archive_audit` catches neither, so one damaged part would
  have ended pm-eod's housekeeping with a traceback. Before PC3 only an
  existing archive was compressed input, and that path wrapped the error
  itself. Fixed in `_chunks`: any source that does not decompress raises
  `ArchiveError` naming the file, which every caller handles as "left for an
  operator", and nothing is deleted. The archive-only wrapper became dead and
  was removed (its message changes from "... and the parts of D are left" to
  "<file> is unreadable (...); it is left for an operator").
- **H2.** `_delete` removes, for each part number, `<part>.zst.part`, then
  `<part>.zst`, then the plain part, all `missing_ok`. Plain last: a crash
  midway leaves the plain part (what readers take) or nothing of that number,
  and the parts left are still a tail of the archive, so the existing
  "crash while deleting" recovery holds. A stray `.zst.part` from a crashed
  `compress_part` goes with its day instead of staying forever.
- **H3.** The free-space need is now `0.25 × plain bytes + compressed bytes on
  disk`, the existing archive (a reopened day) counted at its size on disk too.
  For a reopened day this is less strict than before (the old rule took 25 % of
  the archive's decompressed size, about 3× its size on disk).
- **H4 (note, unchanged).** `apply_retention` globs `audit-*.log.zst` but filters
  on the archive regex, so it never takes a compressed part (test added).

### PC4 (2026-12-18)

`open_parts` and `format_part_result` in `audit/archive.py`; the compress step
in `cli._handle_archive`; help of `archive` and `--pending`, `pm_help`, the
reference manual's subcommand row, the operator book's command comment and the
zsh completion. 4 new CLI tests, 3 changed (today's closed part is now
compressed by `--pending`; `--date` on an unclosed day compresses nothing; the
busy path compresses nothing). Full suite, `make test-e2e` and
`tools/verify_audit_trail.sh` pass; one `make test-e2e` run failed and its output
was not kept, so which test failed is unknown; the rerun passed 50/50 and the
two audit e2e files passed 3/3 alone.

- **J1, deviation.** The plan compressed every plain part, closed days
  included, before the day merge. That compresses a closed day's bytes twice
  (each part, then the merge's decompress and recompress), which matters after
  an outage or at the first start after upgrading, when a whole day of plain
  parts waits. `--pending` compresses only the parts of days from
  `closed_before` (today, or the day `audit.log` still holds) and lets the merge
  read a closed day's plain parts directly. The disk peak is unchanged: the
  merge needs 25 % of the plain parts, as before PC1.
- **J2, deviation (plan mistake).** The plan had `parse_ratio` accept part
  lines. pm-audit's `_service_archiver` counts every line `parse_ratio`
  accepts as one day archive (`audit.archives` += 1, `audit.archive_ratio`
  set), so every compressed part would have counted as an archive. The part
  line starts with the file name, which the day-line regex does not match, and
  a test pins that. PC5 counts parts with its own parser.
- **J3.** `--date D` stays a pure day merge: on a day not yet closed it refuses
  without compressing that day's parts on the side.
- **J4 (PC6).** The operator book's "Day parts and archives" section still
  describes parts as staying plain until midnight and the 25 % free-space rule
  as before PC3; PC6 rewrites it with the measured numbers.

### PC5a (2026-12-18)

`audit/service/snapshot.py`: `Snapshot.paths()` resolves a pinned plain part
that is gone to its `.zst` (`_retained`); `_check_retained` and the verify job
hash a compressed form's decompressed content against the pin (`_content`),
and `check_sources` caches it by the `.zst`'s size and mtime as before. A part
pinned when it was already compressed is still checked by its own bytes. 6 new
tests in `test_audit_service_snapshot.py`.

- **K1, not in the plan.** `rerunjob._data_dir` symlinks every pinned file
  into a private data dir under its pinned name. With the `.zst` behind it the
  link would be named `audit-D.N.log` and hold zstd bytes, and readers choose
  the decoder by suffix. The link now takes the `.zst` name. Tested by reading
  the data dir with `rawlines` against the collection itself.
- **K2.** A compressed form that does not decompress, or holds other content,
  makes the snapshot `SOURCE_CHANGED` (the verify job: `changed`), not a crash.
- **K3 (unchanged).** The midnight day merge still deletes the parts and so
  still ends a snapshot of that day's live trail (`SOURCE_MISSING`), as before
  this plan.

### PC5 (2026-12-18)

`AuditFile(on_part_closed=...)`, called after a size roll succeeds (a day roll
keeps calling `on_day_closed`; pm-audit sets the same flag from both).
`archive.is_part_result` reads the child's part lines; `audit.parts_compressed`
counts them, `audit.archives` and `audit.archive_ratio` still come from day
lines only. Help: module docstring, `--max-file-mb`, `pm_help`, the zsh
completion, and the `--max-file-mb` rows of the operator book, the reference
manual and the ai-traders setup table. 7 new tests (writer 2, archiver 5,
one of them with the real child at start-up).

- **K4, live check.** `tools/verify_audit_trail.sh` with pm-audit at the default
  10 MB: both parts closed during the run were compressed while it ran
  (10.5 MB -> about 740 KB each, about 14:1), `audit.log` stayed plain, and the
  replay over the mixed trail found nothing (48170 lines, 27547 episodes).
  The script's trail is in `src/data/` (the `DATA_DIR` of a checkout), not
  `data/`.
- **K5.** A part line is logged at DEBUG, a day line at INFO as before: at the
  default load a part closes every few minutes, about 400 lines a day.
- **K6 (PC6).** pm-monitor watches only `audit.archive_errors`. A failed part
  makes the child exit 1, which counts one error per run, the same as a failed
  day. `audit.parts_compressed` is not shown anywhere yet; the "What grows"
  numbers in PC6 can use it.

### PC6 (2026-12-18)

A real-speed run of the soak image `0.92.1-pc6` (commit 7f8ee9d75, PC1-PC5),
100 traders, `EM_START` 08:55: pre-open at 17:43, continuous trading from
18:13 to the stop at 20:15, two full hours (run.sh was paused with SIGSTOP to
stretch its `--hours 2` from container start to two hours of trading). The
ai-sim profile runs `pm-audit --max-file-mb 256`. Run root
`~/soaks/pc6-runs`; a 1 s watcher of `audit/` and `audit.log` wrote
`pc6-audit-*.csv` and `pc6b-audit-*.csv` there. Host: Xeon W-2295, 36
threads, load about 5 during the open.

- **L1, level (Q3 fixed: level 9).** `compress_part` on part 1 (268 MB) at
  nice 10 with the swarm running, twice per level: level 9 4.8-5.1 s of one
  core (read, hash and compress 3.8 s, verify 1.0-1.2 s), 13.8:1; level 3
  2.6-2.8 s, 10.1:1. Level 9 is half the 10 s limit and its parts are 37 %
  smaller, so `DEFAULT_LEVEL` stays 9 for parts.
- **L2, live.** 29 parts closed; pm-audit's own child compressed each one
  5-7 s after it appeared (median 6 s, child start-up included). There was
  never more than one plain part. `audit.parts_compressed` ended at 29,
  `audit.archives` and `audit.archive_errors` at 0.
- **L3, footprint (done-when met).** The audit's disk use peaked at 883 MB
  (28 compressed parts, 615 MB, plus a full `audit.log`) against 7.8 GB had
  the parts stayed plain; the bound "compressed parts + active + two plain
  parts" held in all 316 samples (30 s apart). Over the run the audit wrote
  7.9 GB; parts averaged 12.2:1.
- **L4, rate.** About 1.5 MB a minute in pre-open and the opening auction,
  then a part every 87-109 s (about 160 MB a minute) for the first 15
  minutes of trading, slowing steadily to one every 468 s (35 MB a minute)
  at the end; 65 MB a minute on average over the two hours, close to the
  book's 75 MB a minute from a 16-minute run. The 29 GB a day in the
  ai-traders book extrapolates that early rate and is likely high; the book
  now says so, and a whole real-speed day is still unmeasured.
- **L5, midnight merge (PC7 not needed).** `archive_day` on a copy of the 29
  compressed parts, nice 10, after the stack stopped: 142 s of one core for
  7.8 GB (two passes: digest, then decompress and compress; verify 27 s). The
  same parts plain: 134 s. Compressed input costs 6 % more and gives a
  byte-identical archive (636,779,480 bytes both times). A 29 GB day would
  take about 9 minutes, at midnight with no trading. PC7 is not worth doing.
- **L6, K5 corrected.** At 256 MB parts a day has about 30-110 parts, not
  400; K5's DEBUG choice still holds.
- **L7, incidental (not this plan).** At container start `api-desk-gwy` died
  once with `sqlite3.OperationalError: database is locked` in
  `audit/service/jobs.py:136` (`PRAGMA journal_mode=WAL`): the three api-gwy
  instances create the audit-GUI `jobs.db` at the same moment, and switching
  a new database to WAL does not wait out the connection's busy timeout.
  EM_RESTART_DEAD restarted it within a minute. Placed as L048 in
  `EduMatcher-For-Later-ToDo.md` (2026-12-19).

Docs: the operator book's "Day parts and archives" (rewritten: compressed
parts, measured figures, the free-space rule after PC3, the new refusals,
`--show-source` naming), "Which files are read", the persistence chapter's
two audit rows, the closing-the-day `audit` step, the file-formats chapter,
`EduMatcher-Zstd-Audit.md` §3.1 and §3.3 (pointers to this plan), and the
ai-traders "What grows" (audit row, evening total 60 -> 35 GB, free disk 80 ->
50 GB, the real-speed audit paragraph).

### Holistic review of PC1-PC6 (2026-12-18)

Read the whole diff `c5d90f75a~1..HEAD` plus PC6; looked for every reader of
`audit/` outside the discovery helpers (index, replay fingerprint, entry file
names, snapshots, retention, health, stats, pm-eod, emo).

- **M1, fixed (test first).** `create_snapshot` lists the trail, then hashes
  each file oldest first, so the newest part, the only plain one, is hashed
  last, after possibly hundreds of compressed parts. If the archiver finished
  it meanwhile, `_pin` raised `FileNotFoundError` and the snapshot failed.
  `_pin` now opens the file first (its mtime from `fstat` of the open file)
  and pins the compressed form when a plain part is gone.
  `test_a_part_compressed_between_listing_and_pinning_is_pinned_compressed`.
- **M2, left (nit).** `health --extended -v` and `stats` stat a discovered
  part after listing it; a part compressed in that microsecond window raises
  in `health` and is skipped from the size in `stats`. Readers proper go
  through `open_log_file`'s fallback; not worth code.
- **M3, by design.** `AuditEntry.file`, and so `--show-source` and the
  replay index's `episode_events.file`, keep the name the trail was listed
  under, also when the line was read from the `.zst`. Nothing reopens a file
  by that name; the book says where the line is after compression.
- **M4, no change.** The replay index's source fingerprint changes when a part
  is compressed, which marks an index over the live trail stale; the active
  file's growth did that anyway. The SQLite index (`pm-audit-cli index`)
  resumes by timestamp, not by file, and is unaffected.
- **M5, checked.** `apply_retention` deletes only `audit-D.log.zst` (regex),
  pinned by a PC3 test; the writer closes `audit.log` before the rename, so a
  part is complete before the child can see it; a part that keeps failing
  logs an ERROR and counts an error at every part close, which is the right
  noise for a real fault.
- **M6, nit fixed.** The `archive.py` module docstring's first paragraph was
  left unwrapped by PC1.

### wp27 soak (2026-12-19)

The 7 h regression soak at 300 traders and speed 24 (Midnight workplan §29)
confirms PC1-PC5 under full load, across midnight and two restarts: 53 PASS
+ 6 INFO; 55 parts closed, 54 compressed 4-8 s after the close, the 55th
merged plain into the day archive at midnight (99 s); `parts_compressed`
54, `archive_errors` 0, `pm-audit-cli verify` OK; peak 1.37 GB on disk
against 14.8 GB written; no latency cost against wp26, also in the merge
minutes.
