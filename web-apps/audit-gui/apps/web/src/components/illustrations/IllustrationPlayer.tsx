/**
 * The illustration player (design §9.11.1), shared by every illustration:
 *
 * 1. Playback, not simulation: each frame is one recorded event (or, over
 *    the budget, one bucket of them). The cursor is the URL's `frame`
 *    parameter, shared with the event table: play, pause, step, "next
 *    trade" and speed all move it, and paused, the caption names exactly
 *    the event under it.
 * 2. No invented states: easing lasts at most 150 ms; a gap or halt
 *    freezes the last recorded state under a hatched "no data" overlay and
 *    is drawn without easing.
 * 3. The source badge is always shown.
 * 4. Time compression is shown: the speed, the idle time skipped, and the
 *    skipped spans.
 * 5. The static equivalent (the final state and the event table) is the
 *    default for reduced motion and for keyboard-only users.
 *
 * The illustration supplies `build`: the chart option for the state of
 * frame `state` (-1: before any), the frame under the cursor, and whether
 * it may ease.
 */
import { useEffect, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type { EChartsOption } from "echarts";
import type { FramesT } from "@/api/schemas";
import { EChart } from "@/components/market/EChart";
import { clockText, nsToMs } from "@/lib/ns";
import { keyboardOnly, prefersReducedMotion } from "@/lib/motion";
import { delayMs, duration, frameNs, frameText, stateIndex } from "./frames";

export interface BuildOptions {
  /** May the chart ease into this state (at most 150 ms)? */
  animate: boolean;
  /** The frame under the cursor; null in the static view. */
  cursor: number | null;
}

interface PlayerProps {
  title: string;
  frames: FramesT;
  decimals: number | null;
  build: (state: number, options: BuildOptions) => EChartsOption;
  height?: number;
  /** Controls of the illustration itself (a window, say). */
  children?: ReactNode;
  /** A cursor owned elsewhere (Market Replay's): the frame index, and how to move it. */
  cursor?: number;
  onMove?: (index: number) => void;
}

const SPEEDS = [1, 5, 20, 100];
const SOURCE: Record<string, string> = { recorded: "Recorded", reproduced: "Reproduced", illustrative: "Illustrative" };

export function IllustrationPlayer({ title, frames, decimals, build, height = 320, children, cursor: owned, onMove }: PlayerProps) {  // prettier-ignore
  const [params, setParams] = useSearchParams();
  const last = frames.frames.length - 1;
  const raw = params.get("frame");
  const cursor =
    owned !== undefined ? Math.max(0, Math.min(owned, last)) : raw !== null && /^\d+$/.test(raw) ? Math.min(Number(raw), last) : last;  // prettier-ignore
  const [view, setView] = useState<"animated" | "static">(() =>
    prefersReducedMotion() || keyboardOnly() ? "static" : "animated",
  );
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(5);
  const motion = !prefersReducedMotion();

  const move = (i: number) =>
    onMove
      ? onMove(Math.max(0, Math.min(i, last)))
      : setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set("frame", String(Math.max(0, Math.min(i, last))));
        return next;
      },
      { replace: true },
    );

  useEffect(() => {
    if (!playing) return;
    if (cursor >= last) {
      setPlaying(false);
      return;
    }
    const timer = setTimeout(() => move(cursor + 1), delayMs(frames, cursor, speed));
    return () => clearTimeout(timer);
    // `move` changes with the URL, which `cursor` already follows.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, cursor, speed, frames, last]);

  const frame = frames.frames[cursor];
  const frozen = view === "animated" && !!frame?.freeze;
  const option = useMemo(
    () =>
      view === "static"
        ? build(stateIndex(frames, last), { animate: false, cursor: null })
        : build(stateIndex(frames, cursor), { animate: motion && !frozen, cursor }),
    [view, build, frames, last, cursor, motion, frozen],
  );

  const play = () => {
    if (cursor >= last) move(0);
    setPlaying(true);
  };
  const nextTrade = () => {
    const i = frames.frames.findIndex((f, j) => j > cursor && f.event !== "gap" && f.event !== "halt");
    if (i >= 0) move(i);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    if ((e.target as HTMLElement).closest("select, table")) return;
    const keys: Record<string, () => void> = {
      " ": () => (playing ? setPlaying(false) : play()),
      ArrowRight: () => move(cursor + 1),
      ArrowLeft: () => move(cursor - 1),
    };
    if (view === "animated" && keys[e.key]) {
      e.preventDefault();
      keys[e.key]!();
    }
  };

  const at = frame ? frameNs(frame) : null;
  const button = "rounded bg-raised px-2 py-0.5 hover:bg-elevated disabled:opacity-50";
  return (
    <div className="space-y-2 text-xs" onKeyDown={onKeyDown}>
      <div className="flex flex-wrap items-center gap-2">
        <span data-testid="source-badge" className="rounded border border-accent px-1.5 py-0.5 font-semibold text-accent">
          {SOURCE[frames.source] ?? frames.source}
        </span>
        <div role="group" aria-label="View" className="flex gap-1">
          {(["animated", "static"] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} onClick={() => { setPlaying(false); setView(v); }} className={`${button} ${view === v ? "text-fg" : "text-fg-dim"}`}>
              {v === "animated" ? "Animated" : "Static"}
            </button>
          ))}
        </div>
        {children}
      </div>
      {frames.bucketed && (
        <p className="text-halt">
          More than {frames.budget.toLocaleString("en-US")} frames: each frame is a bucket of trades. Narrow the window for
          one frame per trade.
        </p>
      )}

      {view === "animated" && (
        <div className="flex flex-wrap items-center gap-1">
          <button type="button" aria-label="First frame" onClick={() => move(0)} className={button}>⏮</button>
          <button type="button" aria-label="Step back" onClick={() => move(cursor - 1)} disabled={cursor <= 0} className={button}>◀</button>
          {playing ? (
            <button type="button" aria-label="Pause" onClick={() => setPlaying(false)} className={button}>⏸</button>
          ) : (
            <button type="button" aria-label="Play" onClick={play} className={button}>▶</button>
          )}
          <button type="button" aria-label="Step forward" onClick={() => move(cursor + 1)} disabled={cursor >= last} className={button}>▶|</button>
          <button type="button" aria-label="Next trade" onClick={nextTrade} className={button}>Next trade</button>
          <label htmlFor="player-speed" className="ml-2 text-fg-dim">Speed</label>
          <select id="player-speed" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} className="rounded border border-line bg-raised px-1">
            {SPEEDS.map((s) => (
              <option key={s} value={s}>
                ×{s}
              </option>
            ))}
          </select>
          <span className="ml-2 font-mono" aria-label="Clock">
            {at ? `${clockText(nsToMs(at))} UTC` : ""}
          </span>
        </div>
      )}
      <p>
        ×{speed} speed, idle periods skipped ({duration(frames.skipped_ns)})
      </p>
      {frames.skipped.length > 0 && (
        <details>
          <summary className="cursor-pointer text-fg-dim">Skipped spans ({frames.skipped.length})</summary>
          <ul aria-label="Skipped idle spans">
            {frames.skipped.map((s) => (
              <li key={s.from_ns} className="font-mono">
                {clockText(nsToMs(s.from_ns))}–{clockText(nsToMs(s.to_ns))} UTC ({duration(s.duration_ns)})
              </li>
            ))}
          </ul>
        </details>
      )}
      {view === "animated" && frame && (
        <p data-testid="cursor" aria-live="polite">
          Frame {cursor + 1} of {frames.frames.length}: {frameText(frame, decimals)}
        </p>
      )}

      <div className="relative">
        <EChart option={option} height={height} ariaLabel={view === "static" ? `${title}: final state` : `${title} at frame ${cursor + 1}`} />
        {frozen && frame && (
          <div
            role="status"
            aria-label="No data"
            className="absolute inset-0 flex items-center justify-center bg-[repeating-linear-gradient(45deg,rgba(127,127,127,0.25)_0_6px,transparent_6px_12px)]"
          >
            <p className="rounded bg-panel px-2 py-1">{frameText(frame, decimals)}. The last recorded state is held.</p>
          </div>
        )}
      </div>

      <div className="max-h-56 overflow-auto">
        <table aria-label={`${title}: frames`} className="w-full text-left font-mono">
          <thead className="font-sans text-fg-dim">
            <tr>
              <th className="font-normal">#</th>
              <th className="font-normal">Time (UTC)</th>
              <th className="font-normal">Event</th>
            </tr>
          </thead>
          <tbody>
            {frames.frames.map((f, i) => {
              const t = frameNs(f);
              return (
                <tr
                  key={f.seq}
                  aria-selected={i === cursor}
                  tabIndex={0}
                  onClick={() => move(i)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") move(i);
                  }}
                  className={`cursor-pointer border-t border-line ${i === cursor ? "bg-accent/20" : "hover:bg-raised"}`}
                >
                  <td>{f.seq}</td>
                  <td>{t ? clockText(nsToMs(t)) : ""}</td>
                  <td>{frameText(f, decimals)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
