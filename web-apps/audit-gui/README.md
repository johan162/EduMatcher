# EduMatcher Audit GUI (`pm-audit-ui`)

A read-only, ADMIN-only web client for reviewing retained audit evidence:
it pins an evidence collection as a snapshot and reads everything through
pm-api-gwy's `/api/v1/audit` routes (design:
`docs-design/EduMatcher-Audit-GUI.md`; plan:
`docs-design/EduMatcher-Audit-GUI-Workplan.md`).

The browser talks only to its own origin. The static server (`apps/serve`)
serves the SPA and forwards `/api/*` to pm-api-gwy, which reads the audit
trail itself (its `audit_collections`). The browser never sees a path,
database or another service's address.

## What this release has

- Login with an **ADMIN** key (kept in memory for the tab only). TRADER,
  MARKET_MAKER and read-only keys are refused with a message.
- The collection picker: choosing a collection pins it as a snapshot, and
  the top bar labels the view **historical snapshot** with its id and how
  far its records reach.
- The evidence banner above every workspace: extent (receipt clock, UTC),
  records and engine runs, recorder gaps (the replay's `ESEQ_GAP` findings),
  manifest state (`checked, unanchored` / `failed` / `no manifest`), the
  attached `pm-sim-forensics` result, a torn active file, and what the
  evidence cannot support. It cannot be folded while a check has failed.
- Seven workspaces in four groups (Triage, Investigate, Trust, Conclude):
  - **Overview**: tiles, the activity strip, the debrief;
  - **Findings**: evidence cards, and the behavioural lane (a detector
    scan's candidates, their cards and dispositions, Run a scan, and the
    threshold workbench);
  - **Market**: Analyse tabs (Patterns: each rule's candidates for the
    symbol), and Replay with its illustrations (the flow ring lights a
    completed `circular_ring` scan's cycles);
  - **Participants**: compare mode;
  - **Explorer**: the Pivot, and an order's swimlane;
  - **Integrity & Coverage**: re-runs;
  - **Investigations**: review cases, their items, notes and change log.
- The evidence basket, with exports (an evidence bundle; CSV or Parquet
  tables), saved views, and Add the basket to a case. It holds behavioural
  candidates too.
- Review state (dispositions, cases) is the GUI's own, in
  `data/audit-gui/review.db`; it never changes the evidence or a result.

## What the gateway needs

- Its `audit_collections` (operator guide, "Audit GUI"). Derivative state
  (snapshots, read-model generations, jobs, exports) lives in
  `data/audit-gui/` beside the gateway's data.
- The worker: pm-api-gwy starts one worker process for preparation,
  verification, re-runs, queues, exports, debriefs, behavioural scans and
  threshold sweeps. Nothing heavy runs in a request.
- A detector profile to scan with: there is no default. The example is
  `docs/examples/detector-profiles/classroom-r2.json`; what it finds is in
  the operator guide's "Behavioural detectors: what they find".
- Parquet exports need `pyarrow`, the optional `audit` extra
  (`pip install 'edumatcher[audit]'`). The shipped image does not install
  it, so a Parquet export there is unavailable, with its reason.

## Run it

```bash
make install          # npm workspace
make dev              # Vite on http://localhost:8197, /api -> localhost:8080
make build test typecheck
make serve            # production build on :8097 (set API_PROXY_TARGET)
make up               # container on :8097 (podman or docker)
```

`API_PROXY_TARGET` is pm-api-gwy's HTTP address as the container sees it
(`.env.example`). Unset, `/api/*` answers 503 with an explanation.

## Tests

Vitest and Testing Library. `apps/web/test/contract.test.ts` holds the Zod
schemas (`apps/web/src/api/schemas.ts`) to `spec/rest/openapi.json`:
every route the GUI reads must parse the contract's example and declare
exactly its fields.
`apps/web/test/a11y.test.tsx` runs axe-core on every workspace.
`tests/test_audit_gui_e2e.py` (`pytest -m e2e`) drives the production
build in Chrome against a real gateway and worker through the reviewer
journeys.

The reference benchmark (design §11.1) is
`tools/audit_gui_bench.py COLLECTION STORE`. Its results are in
`docs-design/EduMatcher-Audit-GUI-Benchmark.md`.
