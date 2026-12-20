/**
 * News absorption (design §9.11.2): the simulator's true value stepping at
 * a news event, with trade price and mid catching up. It needs news placed
 * on the engine's clock, so it is offered only with simulator context and
 * says why it cannot be drawn while the clock offset is not measured.
 */
import { useFrames } from "@/api/queries";
import { ApiError } from "@/api/errors";

const WHY: Record<string, string> = {
  CLOCK_OFFSET_UNKNOWN:
    "News carries the simulator's clock, and its clock offset to the engine is not measured, so no news event can be placed among the trades. Nothing is drawn on a guessed alignment.",
  NOT_ATTACHED: "No simulator context is attached to this snapshot.",
  NOT_IN_RELEASE:
    "The simulator's clock offset is measured, but the news absorption frames are not built in this release.",
};

export function NewsAbsorption({ snapshotId, symbol }: { snapshotId: string; symbol: string }) {
  const frames = useFrames(snapshotId, "news_absorption", symbol);
  const title = `News absorption, ${symbol}`;
  const reason = frames.error instanceof ApiError ? frames.error.reason : null;
  return (
    <section aria-label={title} className="space-y-1 rounded border border-line p-2 text-xs">
      <h3 className="font-semibold">{title}</h3>
      {frames.isPending ? (
        <p className="text-fg-dim">Asking for the frames…</p>
      ) : frames.isError ? (
        <>
          <p>
            Unavailable{reason ? " " : ""}
            {reason && <code>({reason})</code>}.
          </p>
          <p className="text-fg-dim">{(reason && WHY[reason]) ?? (frames.error instanceof Error ? frames.error.message : "")}</p>
        </>
      ) : (
        <p className="text-fg-dim">The frames are available, but this release draws no news absorption.</p>
      )}
    </section>
  );
}
