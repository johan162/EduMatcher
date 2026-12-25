/**
 * Session & Halt Status Board (design §13).
 *
 * Three panels: the exchange's current session phase within its timetable,
 * every symbol currently halted with its circuit-breaker detail, and the
 * auctions that have uncrossed since this tab opened.
 *
 * Mounting this view declares the halt board open to the bridge, which is the
 * second of `CB`'s two subscription triggers (§13.2). `CB` refuses `SYM=*`, so
 * the bridge cannot simply hold it for everything: it watches `STATE` for
 * halts and subscribes per symbol on this board's behalf for as long as it is
 * open. Unmounting releases all of them.
 */

import { useQuery } from "@tanstack/react-query";
import type { AuctionReason, AuctionResultFrame, GapFrame } from "@edumatcher/terminal-types";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { SessionBadge } from "../components/Badge.js";
import { EmptyState, Panel } from "../components/Panel.js";
import { SessionTimetable } from "../components/SessionTimetable.js";
import { InfoTip } from "../components/shared/InfoTip.js";
import { api } from "../lib/api.js";
import { auctionHelp, haltHelp } from "../lib/help.js";
import { ABSENT, clockInTimezone, elapsed, price, qty, resumeAt } from "../lib/format.js";
import { useTickDecimals } from "../lib/precision.js";
import { clampPage, pageCount, pageSlice } from "../lib/paging.js";
import { useNow } from "../lib/staleness.js";
import { sendControl } from "../lib/useTerminalStream.js";
import { sortHalted, useLiveStore } from "../store/useLiveStore.js";
import type { HaltedSymbol } from "../store/useLiveStore.js";
import { DENSITY_ROW_CLASS, usePrefsStore } from "../store/usePrefsStore.js";

export function SessionView() {
  const sessionPhase = useLiveStore((s) => s.sessionPhase);
  const sessionPrev = useLiveStore((s) => s.sessionPrev);
  const sessionSince = useLiveStore((s) => s.sessionSince);
  // Select the stable record, then derive. Selecting a freshly-built array
  // would fail Zustand's identity check on every render and loop forever.
  const haltedBySymbol = useLiveStore((s) => s.halted);
  const halted = useMemo(() => sortHalted(haltedBySymbol), [haltedBySymbol]);
  const auctions = useLiveStore((s) => s.auctions);
  const auctionGaps = useLiveStore((s) => s.auctionGaps);
  const rowClass = DENSITY_ROW_CLASS[usePrefsStore((s) => s.density)];
  // Both boards list several instruments at once, each with its own tick size.
  const tickDecimals = useTickDecimals();
  const sessionTimezone = useLiveStore((s) => s.sessionTimezone);
  // The timetable changes only on a config reload; the poll picks one up.
  const schedule = useQuery({
    queryKey: ["reference", "schedule"],
    queryFn: api.schedule,
    staleTime: 5 * 60_000,
    refetchInterval: 10 * 60_000,
  });
  const now = useNow(10_000);

  useEffect(() => {
    sendControl({ t: "halt_board", open: true });
    return () => sendControl({ t: "halt_board", open: false });
  }, []);

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4">
      <Panel title="Session status">
        <div className="flex items-baseline gap-3">
          <span className="text-2xl font-semibold tracking-tight">{sessionPhase ?? "AWAITING SESSION"}</span>
          <SessionBadge phase={sessionPhase} />
          <span className="text-sm text-fg-subtle">
            {sessionSince ? `since ${clockInTimezone(sessionSince, sessionTimezone)}` : "no transition observed yet"}
            {sessionPrev ? ` · prev ${sessionPrev}` : ""}
          </span>
        </div>
        <SessionTimetable
          info={schedule.data}
          failed={schedule.isError}
          phase={sessionPhase}
          prev={sessionPrev ?? null}
          timeZone={sessionTimezone}
          now={now}
        />
      </Panel>

      <Panel
        title="Active halts"
        right={
          halted.length > 0 ? (
            <span className="text-xs font-semibold text-halt">{halted.length}</span>
          ) : undefined
        }
      >
        {halted.length === 0 ? (
          <EmptyState>No symbols currently halted</EmptyState>
        ) : (
          <table className="w-full text-left">
            <thead>
              <tr className="border-b border-border text-[10px] uppercase tracking-widest text-fg-faint">
                <th className="py-1 font-medium">
                  Symbol <InfoTip label="Symbol" help={haltHelp("Symbol")!} />
                </th>
                <th className="py-1 font-medium">
                  Level <InfoTip label="Level" help={haltHelp("Level")!} />
                </th>
                <th className="py-1 text-right font-medium">
                  Trigger <InfoTip label="Trigger" help={haltHelp("Trigger")!} />
                </th>
                <th className="py-1 text-right font-medium">
                  Reference <InfoTip label="Reference" help={haltHelp("Reference")!} />
                </th>
                <th className="py-1 font-medium">
                  Resumes <InfoTip label="Resumes" help={haltHelp("Resumes")!} />
                </th>
                <th className="py-1 font-medium">
                  Since <InfoTip label="Since" help={haltHelp("Since")!} />
                </th>
              </tr>
            </thead>
            <tbody>
              {halted.map((entry) => (
                <HaltRow
                  decimals={tickDecimals(entry.sym)}
                  key={entry.sym}
                  entry={entry}
                  rowClass={rowClass}
                  timeZone={sessionTimezone}
                />
              ))}
            </tbody>
          </table>
        )}
      </Panel>

      <AuctionResults
        auctions={auctions}
        gaps={auctionGaps}
        rowClass={rowClass}
        tickDecimals={tickDecimals}
        timeZone={sessionTimezone}
      />
    </div>
  );
}

const AUCTION_ROWS_PER_PAGE = 15;

/** Short labels for the uncross paths, in the order the filter offers them. */
const REASON_LABEL: Record<AuctionReason, string> = {
  SCHEDULED: "Scheduled",
  REOPEN: "Reopen",
  BACKSTOP: "Backstop",
  ADMIN_MANUAL: "Manual",
  RECOVERY: "Recovery",
};

/**
 * The session's auction results, newest first, filtered and paged.
 *
 * A circuit-breaker day produces hundreds of reopening auctions, and a
 * reopening is often a no-cross because nobody added interest during the
 * halt. Without the reason column and filter those rows read as failed
 * scheduled auctions and bury the open and close.
 *
 * A gap is a result the bridge missed and could not replay. It is shown where
 * it happened, whatever the reason filter says: its reason is not known.
 *
 * New results arrive at the top, so a viewer on a later page sees its rows
 * shift down; the page index is held, not the rows.
 */
function AuctionResults({
  auctions,
  gaps,
  rowClass,
  tickDecimals,
  timeZone,
}: {
  auctions: AuctionResultFrame[];
  gaps: GapFrame[];
  rowClass: string;
  tickDecimals: (sym: string) => number;
  timeZone: string;
}) {
  const [query, setQuery] = useState("");
  const [reason, setReason] = useState<AuctionReason | "ALL">("ALL");
  const [crossedOnly, setCrossedOnly] = useState(false);
  // Reset to the first page whenever the filter changes, so a narrowed list
  // starts from its newest result.
  const [page, setPage] = useState(0);

  const shown = useMemo(() => {
    const needle = query.trim().toUpperCase();
    return auctions.filter(
      (a) =>
        a.sym.toUpperCase().includes(needle) &&
        (reason === "ALL" || a.reason === reason) &&
        (!crossedOnly || a.eqPrice !== undefined),
    );
  }, [auctions, query, reason, crossedOnly]);

  const rows = useMemo(() => {
    const needle = query.trim().toUpperCase();
    const missed = gaps.filter((g) => g.sym.toUpperCase().includes(needle));
    if (missed.length === 0) return shown;
    return [...shown, ...missed].sort((a, b) => (a.ts === b.ts ? 0 : a.ts < b.ts ? 1 : -1));
  }, [shown, gaps, query]);

  const pages = pageCount(rows.length, AUCTION_ROWS_PER_PAGE);
  const current = clampPage(page, rows.length, AUCTION_ROWS_PER_PAGE);
  const visible = pageSlice(rows, current, AUCTION_ROWS_PER_PAGE);

  return (
    <Panel
      title="Recent auction results"
      right={
        auctions.length + gaps.length > 0 ? (
          <div className="flex items-center gap-2 text-xs">
            <input
              type="search"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setPage(0);
              }}
              placeholder="Find symbol"
              aria-label="Find symbol"
              className="w-28 rounded border border-border bg-bg-inset px-2 py-0.5 text-xs placeholder:text-fg-faint"
            />
            <select
              value={reason}
              onChange={(event) => {
                setReason(event.target.value as AuctionReason | "ALL");
                setPage(0);
              }}
              aria-label="Auction reason"
              className="rounded border border-border bg-bg-inset px-1 py-0.5 text-xs"
            >
              <option value="ALL">All reasons</option>
              {Object.entries(REASON_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <label className="flex items-center gap-1 text-fg-subtle">
              <input
                type="checkbox"
                checked={crossedOnly}
                onChange={(event) => {
                  setCrossedOnly(event.target.checked);
                  setPage(0);
                }}
              />
              Crossed only
            </label>
            <span className="tabular text-fg-subtle">
              {shown.length === auctions.length ? shown.length : `${shown.length} of ${auctions.length}`}
            </span>
            <span className="tabular text-fg-subtle">
              Page {current + 1}/{pages}
            </span>
            <button
              type="button"
              onClick={() => setPage(current - 1)}
              disabled={current === 0}
              aria-label="Previous page"
              className="rounded p-1 text-fg-subtle hover:bg-bg-inset hover:text-fg disabled:opacity-30"
            >
              <ChevronLeft size={14} />
            </button>
            <button
              type="button"
              onClick={() => setPage(current + 1)}
              disabled={current >= pages - 1}
              aria-label="Next page"
              className="rounded p-1 text-fg-subtle hover:bg-bg-inset hover:text-fg disabled:opacity-30"
            >
              <ChevronRight size={14} />
            </button>
          </div>
        ) : undefined
      }
    >
      {auctions.length + gaps.length === 0 ? (
        <EmptyState>No auctions completed yet this session</EmptyState>
      ) : rows.length === 0 ? (
        <EmptyState>No auction results match the filter</EmptyState>
      ) : (
        <table className="w-full text-left">
          <thead>
            <tr className="border-b border-border text-[10px] uppercase tracking-widest text-fg-faint">
              <th className="py-1 font-medium">
                Symbol <InfoTip label="Symbol" help={auctionHelp("Symbol")!} />
              </th>
              <th className="py-1 font-medium">
                Reason <InfoTip label="Reason" help={auctionHelp("Reason")!} />
              </th>
              <th className="py-1 text-right font-medium">
                Eq. price <InfoTip label="Eq. price" help={auctionHelp("Eq. price")!} />
              </th>
              <th className="py-1 text-right font-medium">
                Qty <InfoTip label="Qty" help={auctionHelp("Qty")!} />
              </th>
              <th className="py-1 text-right font-medium">
                Trades <InfoTip label="Trades" help={auctionHelp("Trades")!} />
              </th>
              <th className="py-1 font-medium">
                Imbalance <InfoTip label="Imbalance" help={auctionHelp("Imbalance")!} />
              </th>
              <th className="py-1 font-medium">
                Time <InfoTip label="Time" help={auctionHelp("Time")!} />
              </th>
            </tr>
          </thead>
          <tbody>
            {visible.map((auction) =>
              auction.type === "gap" ? (
                <tr key={`gap-${auction.sym}-${auction.ts}`} className={`border-b border-border-subtle bg-halt-bg ${rowClass}`}>
                  <td className="font-semibold text-warning">{auction.sym}</td>
                  <td colSpan={5} className="text-warning">
                    gap in the record: one or more auction results for {auction.sym} were missed
                  </td>
                  <td className="tabular text-warning">{clockInTimezone(auction.ts, timeZone)}</td>
                </tr>
              ) : (
                <tr
                  key={`${auction.sym}-${auction.seq}-${auction.ts}`}
                  className={`border-b border-border-subtle ${rowClass}`}
                >
                  <td className="font-semibold">{auction.sym}</td>
                  <td className="text-fg-subtle">{auction.reason ? REASON_LABEL[auction.reason] : ABSENT}</td>
                  {/*
                   * An omitted EQPX means the auction found no crossable
                   * interest at all — meaningfully different from crossing at
                   * a price, so it is labelled rather than shown as a dash.
                   */}
                  <td className="text-right tabular">
                    {auction.eqPrice === undefined ? (
                      <span className="text-fg-faint">(no cross)</span>
                    ) : (
                      price(auction.eqPrice, tickDecimals(auction.sym))
                    )}
                  </td>
                  <td className="text-right tabular">{qty(auction.eqQty)}</td>
                  <td className="text-right tabular">{qty(auction.tradesCount)}</td>
                  <td>
                    {auction.imbalanceSide ? (
                      <span className={auction.imbalanceSide === "BUY" ? "text-up" : "text-down"}>
                        {auction.imbalanceSide} {qty(auction.imbalanceQty)}
                      </span>
                    ) : (
                      <span className="text-fg-faint">{ABSENT}</span>
                    )}
                  </td>
                  <td className="tabular text-fg-subtle">{clockInTimezone(auction.ts, timeZone)}</td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

/**
 * One halted symbol.
 *
 * Every circuit-breaker field is optional on the wire and each absence means
 * something specific: an operator-initiated (`ADMIN_*`) halt carries no
 * trigger or reference price, and a manual or rest-of-day halt carries no
 * resume time because it ends only when someone says so.
 *
 * `haltSource` and `resumeAt` are independent axes and are shown as such —
 * who halted the symbol, and whether it comes back by itself.
 */
function HaltRow({
  entry,
  rowClass,
  decimals,
  timeZone,
}: {
  entry: HaltedSymbol;
  rowClass: string;
  decimals: number;
  timeZone: string;
}) {
  const cb = entry.context;
  const source = cb?.haltSource;

  return (
    <tr className={`border-b border-border-subtle ${rowClass}`}>
      <td className="font-semibold">{entry.sym}</td>
      <td>
        {cb?.level ? (
          <span className="rounded bg-halt-bg px-1.5 py-0.5 text-[10px] font-bold text-halt">{cb.level}</span>
        ) : (
          <span className="text-fg-faint">{ABSENT}</span>
        )}
      </td>
      <td className="text-right tabular">{price(cb?.triggerPrice, decimals)}</td>
      <td className="text-right tabular">{price(cb?.referencePrice, decimals)}</td>
      <td className="tabular">
        <span>
          {source ? <span className="mr-1 text-fg-subtle">{source}</span> : null}
          {cb?.resumeAt ? resumeAt(cb.resumeAt, timeZone) : "Manual"}
        </span>
      </td>
      <td className="tabular text-fg-subtle">
        {clockInTimezone(entry.since, timeZone)}
        <span className="ml-2 text-fg-faint">{elapsed(entry.since)}</span>
      </td>
    </tr>
  );
}
