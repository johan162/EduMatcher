# What a soak leaves, and what each piece is for

`$root` is the run directory `run.sh --root` created; `300` is the trader
count (`--traders`). Times are UTC in the stores. The status file and the
process lists use local time (CET).

## Files run.sh writes

| File | What it holds | Use it for |
|---|---|---|
| `status` | Timeline: image + commit, PLANNED KILL, START, KILL, AFTER, FORENSICS, FORENSICS_EXIT, COMPLETE/FAILED | When things happened; whether the run completed |
| `300-start-health.txt`, `300-end-health.txt` | `pm-opctl-cli health` near the start and at the end | Every process healthy at both ends |
| `300-start-processes.txt`, `300-end-processes.txt` | `pm-opctl-cli list` | PIDs and uptimes: which processes restarted |
| `300-after-<label>-kill.txt` | Process list 2 minutes after a kill | Whether the killed process came back |
| `300-resources.csv` | Per minute: summed CPU %, RSS, process count | Overall load; memory growth |
| `300-disk.csv` | Data directory size every 5 minutes | Growth per day |
| `300-threads.csv` | Cumulative CPU ticks of every thread, every 10 s | Which thread was hot (`analyze.py` turns it into per-thread CPU %) |
| `300-container.log` | The container's stdout: every process's own log, INFO included | pm-engine's INFO lines, which log.db does not hold |
| `300-forensics.log`, `300-forensics/report.md`, `findings.json` | The forensics run | The verdict per check; samples of each violation |

## The data directory `$root/300`

| Store | Holds | Clock | Use it for |
|---|---|---|---|
| `audit/audit-<date>.<n>.log` (or `.log.zst` once compressed), `audit.log` (and the day archives `audit-<date>.log.zst`) | **Every message the engine published**, inbound commands included, in order. Line: `[write ts] [topic] [seq= eseq= msg=ULID cause=ULID chain=ULID] {json}` | Line time: pm-audit's write. `msg`/`cause` ULIDs: when the sender minted them. Payload `ts_ns`: the engine's | The ground truth. Following one order (grep its id). Restart events: `system.startup`, `system.startup_recovery`, `system.recovery_item`, `system.gateway_auth.<gw>`, `session.state`. Causality via `cause`/`chain`. Read it with `edumatcher.audit.rawlines.lines(files, topics)` |
| `stats.db` | `trade_log`, `order_events` (one row per order event: ACK, REJECT, FILL, CANCEL, EXPIRE… with `reason`, `reject_code`, `msg_id`), `daily_stats`, `price_snapshots`, `feed_gaps` | `order_events.ts` = **pm-stats' storage time** (lags at bursts). `msg_id` = the engine's ULID | Counting rejects or cancels by reason or code, per gateway. Feed gaps. Note: a REJECT row carries no `order_type`; join to the audit's `order.new` for it |
| `clearing.db` | `trade_events` (each trade; `price` **in ticks**; `ts_ns` the engine's, `ingest_ts_ns` clearing's), positions, daily summaries, `session_events` | Engine time on trades | Prices over time per symbol (in ticks); what a participant held; trade timing |
| `metrics.db` | `v_samples_raw` (unlabelled series only, every 10 s), `v_samples_1m` (every series per minute; a **labelled** series, e.g. `swarm.feed_lag_ms` per worker, is only here), `counter_last`, `daily_totals`, `events` (HALT, CONNECT, PROCESS_STATUS…) | Beacon time; `counter_last.ts` = pm-monitor's flush | Latency and lag gauges (`engine.handle_us_p99`, `engine.queue_ms_p99`, `stats`/`audit`/`clearing`/`swarm.feed_lag_ms`, `gwy.order_ack_ms_p99`), CPU per process, counters per day |
| `log.db` | `log_events`: WARNING and above from every process (pm-engine: **only** WARNING+), INFO from the others; `tpl` is a template hash | Client and server time | New or changed warnings (group by `tpl`); per-process timelines around an event; the AI swarm's per-trader stop summaries (`[AIxxx] stopped preset=… rejected=N (CODE=n, …) types=…`) and its per-worker status lines |
| `eod.db`, `eod/`, `backup/`, `settlement/` | pm-eod's end-of-day results | — | Whether each day closed (`pm-eod` exit 3 = warnings) |
| `market_sim_news.db`, `market_sim_state.json` | The value model's news and state | — | Explaining a price jump (H2, H4) |
| `ai_swarm/` | Daily per-worker summaries (JSONL) | — | Per-preset P&L and behaviour |
| `gtc_orders.json`, `gtc_combos.json`, `book_stats.json`, `schedule_day.json`, `engine_run_seq.json` | The engine's persisted state at its last checkpoint | — | What a restart restored from; run_seq = number of engine starts |

## Which question, which source

| Question | Look at |
|---|---|
| Did it run to the end, and did the kills happen? | `status`, the process lists |
| What did forensics say? | `verdict.py` section 1, `report.md` |
| How did the restart go? | H6 (`verdict.py` section 3); the `engine start (run N)` WARNING and the gateways' "… are back in … s" lines in log.db; `system.startup_recovery` in the audit |
| Were sessions locked out? | `AUTH_FAILED` lines in log.db; `system.gateway_auth.<gw>` with `accepted: false` in the audit |
| Why was an order refused? | `stats.order_events` (`reject_code`, `reason`); the audit's `order.new` → `order.ack.<gw>` pair for its type and price |
| How far behind were the recorders or the AI? | `stats`/`audit`/`clearing`/`swarm.feed_lag_ms` in metrics.db |
| What did participants wait for? | `gwy.order_ack_ms_p99`/`_max`; `engine.queue_ms_p99`; `acklat.py` over the audit |
| Was the engine slow? | `engine.handle_us_p99`, H3, "Slow dispatch" WARNINGs (with their on-CPU time: little CPU means the thread was waiting) |
| What did the AI traders do? | Their stop summaries in log.db (`verdict.py` section 6), `ai_swarm/` |
| Circuit breakers and reopens? | `halts.py`; D12 |
| Was the host busy? | `300-resources.csv`, `300-threads.csv` (via `analyze.py`), and what else ran on the host at the time |
