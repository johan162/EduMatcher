// @vitest-environment jsdom
/**
 * Market Replay mode (AG21, design §9.4.2): the shared cursor, stepping by
 * event, trade, phase, episode or finding, seeking by id, keyboard-only
 * stepping, the book at the cursor with its age, the persistently labelled
 * Recorded, Reproduced and Queue explanation modes, a diverged or failed
 * job never shown as a success, seeking over a cached result, progress and
 * cancel, and labelled idle skips.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { EventT, HeatmapT, JobT } from "@/api/schemas";
import type { EChartProps } from "@/components/market/EChart";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi, type ApiStub } from "./helpers";

vi.mock("@/components/market/EChart", () => ({
  EChart: (props: EChartProps) => <div data-testid="chart" aria-label={props.ariaLabel} />,
}));

const SID = "s-3f1c9a07be52d4e6a810";
const T0 = 1781506800000000000n;
const ns = (s: number) => String(T0 + BigInt(Math.round(s * 1000)) * 1_000_000n);
const iso = (s: number) => new Date(Number((T0 + BigInt(Math.round(s * 1000)) * 1_000_000n) / 1_000_000n)).toISOString().replace("Z", "+00:00");  // prettier-ignore
const ORDER = "a".repeat(32);

/** The window's records: an order at 1 s, a trade at 2 s, an idle span, a cancel at 20 s. */
function events(): EventT[] {
  const base = example<{ events: EventT[] }>("/api/v1/audit/events").events[0]!;
  const ev = (i: number, s: number, topic: string, fields: Record<string, unknown>): EventT => ({
    ...base,
    key: `k${i}`,
    receipt_ns: ns(s),
    receipt_ts: iso(s),
    topic,
    kind: topic,
    symbol: "AAA",
    fields,
  });
  return [
    ev(0, 1, "order.new", { id: ORDER, side: "BUY", quantity: 100 }),
    ev(1, 1.5, "order.ack.TRADER01", { order_id: ORDER, accepted: true }),
    ev(2, 2, "trade.executed", { id: "000001-000000001", price_ticks: 10000, quantity: 10, buy_order_id: ORDER }),
    ev(3, 20, "order.cancelled.TRADER01", { order_id: ORDER }),
  ];
}

function page(list: EventT[]) {
  const body = example<Record<string, unknown>>("/api/v1/audit/events");
  return { ...body, events: list, count: list.length, has_more: false, next_cursor: null };
}

function heatmap(): HeatmapT {
  const h = example<HeatmapT>("/api/v1/audit/market/{symbol}/heatmap");
  return {
    ...h,
    from_ns: ns(0),
    to_ns: ns(30),
    phases: [
      { phase: "OPENING_AUCTION", from_ns: ns(0), to_ns: ns(5) },
      { phase: "CONTINUOUS", from_ns: ns(5), to_ns: ns(30) },
    ],
  };
}

function book(at: string) {
  const b = example<Record<string, unknown>>("/api/v1/audit/market/{symbol}/book");
  return { ...b, at_ns: at };
}

const job = (kind: "rerun" | "queue", state: JobT["state"], extra: Partial<JobT> = {}): JobT => ({
  ...example<JobT>("/api/v1/audit/jobs/{job_id}"),
  job_id: `j-${kind}`,
  kind,
  state,
  result_id: state === "succeeded" ? `j-${kind}` : null,
  ...extra,
});

const rerunContent = (verdict: "agree" | "differ") => ({
  verdict,
  checks: { E1: { count: 0, samples: [] }, E2: { count: verdict === "differ" ? 1 : 0, samples: [] }, E4: { count: 0, samples: [] } },  // prettier-ignore
  commands: 4,
  first_divergence: verdict === "differ" ? { step: 3, ts: iso(10), check: "E2", symbols: ["AAA"], sample: {} } : null,
  diverged_at_end: [],
  book: { checked: true, reason: null },
  versions: { run: "0.84.2", rerun: "0.85.2" },
  restarts: 0,
  note: "",
});

/** A queue answer: resting 3rd with 70 ahead at 1.5 s, 2nd with 40 ahead at 15 s. */
const queueContent = (invalidFrom: number | null) => ({
  target: { order_id: ORDER, symbol: "AAA", side: "BUY", quantity: 100, price_ticks: 9990, gateway: "TRADER01" },
  rows: [
    { step: 2, ts: iso(1.5), text: "rested", position: 3, of: 3, ahead_qty: 70, ahead: [{ order_id: "b".repeat(32), gateway: "TRADER02", qty: 30, better_price: false }, { order_id: "c".repeat(32), gateway: "TRADER03", qty: 40, better_price: false }] },  // prettier-ignore
    ...(invalidFrom === null || invalidFrom > 15
      ? [{ step: 9, ts: iso(15), text: "1 ahead cancelled", position: 2, of: 2, ahead_qty: 40, ahead: [{ order_id: "c".repeat(32), gateway: "TRADER03", qty: 40, better_price: false }] }]  // prettier-ignore
      : []),
  ],
  verdict: invalidFrom === null ? "verdict: owner-cancelled while 2 of 2" : null,
  validity:
    invalidFrom === null
      ? { state: "exact", invalid_from: null, withheld: 0 }
      : { state: "invalidated", invalid_from: { step: 5, ts: iso(invalidFrom), check: "E2", symbols: ["AAA"], sample: {} }, withheld: 3 },  // prettier-ignore
  rerun: rerunContent(invalidFrom === null ? "agree" : "differ"),
});

interface Options {
  snapshot?: Record<string, unknown>;
  jobs?: Record<string, unknown>;
}

function api({ snapshot = snapshotExample() as unknown as Record<string, unknown>, jobs = {} }: Options = {}): ApiStub {  // prettier-ignore
  const list = events();
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshot,
    "/api/v1/audit/findings": () => {
      const f = example<{ findings: Record<string, unknown>[] }>("/api/v1/audit/findings");
      return { ...f, findings: [{ ...f.findings[0]!, symbol: "AAA", receipt_ts: iso(12), pos: 7 }] };
    },
    "/api/v1/audit/episodes": () => {
      const e = example<{ episodes: Record<string, unknown>[] }>("/api/v1/audit/episodes");
      return { ...e, episodes: [{ ...e.episodes[0]!, opened_ns: ns(8) }], next_cursor: null };
    },
    "/api/v1/audit/market/AAA/heatmap": heatmap(),
    "/api/v1/audit/market/AAA/lifelines": example("/api/v1/audit/market/{symbol}/lifelines"),
    "/api/v1/audit/market/AAA/quality": example("/api/v1/audit/market/{symbol}/quality"),
    "/api/v1/audit/market/AAA/book": (url: URL) => book(url.searchParams.get("at")!),
    "/api/v1/audit/events": (url: URL) => {
      if (url.searchParams.get("order_id")) return page(list.filter((e) => e.fields["order_id"] === url.searchParams.get("order_id") || e.fields["id"] === url.searchParams.get("order_id")));  // prettier-ignore
      if (url.searchParams.get("topic") === "trade.executed") return page(list.filter((e) => e.topic === "trade.executed"));
      return page(list);
    },
    [`/api/v1/audit/stories/order/${ORDER}`]: example("/api/v1/audit/stories/{entity_kind}/{entity_id}"),
    ...jobs,
  });
}

function param(name: string): string | null {
  return new URL(currentPath(), "http://gui.test").searchParams.get(name);
}

async function replay(path = `/market?symbol=AAA&mode=replay&at=${ns(1)}`) {
  renderApp(path);
  return screen.findByRole("toolbar", { name: "Replay transport" });
}

function step(unit: string, direction: "Next" | "Previous" = "Next") {
  fireEvent.change(screen.getByLabelText("Step by"), { target: { value: unit } });
  fireEvent.click(screen.getByRole("button", { name: direction }));
}

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "default", snapshotId: SID });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Replay: the cursor", () => {
  it("steps by event, trade, phase, episode and finding", async () => {
    api();
    await replay();
    await screen.findByRole("table", { name: "Records" });
    step("event");
    await waitFor(() => expect(param("key")).toBe("k1"));
    expect(param("at")).toBe(ns(1.5));
    step("event", "Previous");
    await waitFor(() => expect(param("key")).toBe("k0"));
    step("trade");
    await waitFor(() => expect(param("at")).toBe(ns(2)));
    step("phase");
    await waitFor(() => expect(param("at")).toBe(ns(5)));
    step("episode");
    await waitFor(() => expect(param("at")).toBe(ns(8)));
    step("finding");
    await waitFor(() => expect(param("at")).toBe(ns(12)));
  });

  it("seeks by order id, and opens its story", async () => {
    api();
    await replay(`/market?symbol=AAA&mode=replay&at=${ns(20)}`);
    fireEvent.change(screen.getByLabelText("Seek"), { target: { value: ORDER } });
    fireEvent.click(screen.getByRole("button", { name: "Seek" }));
    await waitFor(() => expect(param("at")).toBe(ns(1)));
    expect(param("key")).toBe("k0");
    expect(param("order")).toBe(ORDER);
  });

  it("seeks by time and says what it cannot read", async () => {
    api();
    await replay();
    fireEvent.change(screen.getByLabelText("Seek"), { target: { value: ns(2) } });
    fireEvent.click(screen.getByRole("button", { name: "Seek" }));
    await waitFor(() => expect(param("at")).toBe(ns(2)));
    fireEvent.change(screen.getByLabelText("Seek"), { target: { value: "nonsense" } });
    fireEvent.click(screen.getByRole("button", { name: "Seek" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/order id, trade id, record key or time/);
  });

  it("steps from the keyboard alone", async () => {
    api();
    const bar = await replay();
    await screen.findByRole("table", { name: "Records" });
    fireEvent.keyDown(bar, { key: "ArrowRight" });
    await waitFor(() => expect(param("key")).toBe("k1"));
    fireEvent.keyDown(bar, { key: "ArrowLeft" });
    await waitFor(() => expect(param("key")).toBe("k0"));
    // The records table moves the same cursor.
    const rows = within(screen.getByRole("table", { name: "Records" })).getAllByRole("row");
    rows[3]!.focus();
    fireEvent.keyDown(rows[3]!, { key: "Enter" });
    await waitFor(() => expect(param("key")).toBe("k2"));
    expect(rows[3]!.getAttribute("aria-selected")).toBe("true");
  });

  it("labels a skipped idle period", async () => {
    api();
    await replay(`/market?symbol=AAA&mode=replay&at=${ns(2)}&key=k2`);
    await screen.findByRole("table", { name: "Records" });
    step("event");
    await waitFor(() => expect(param("key")).toBe("k3"));
    expect(screen.getByRole("status", { name: "Idle skip" }).textContent).toMatch(/18\.0 s idle skipped/);
  });
});

describe("Replay: the book at the cursor", () => {
  it("shows the last observation, its age and its source", async () => {
    api();
    await replay();
    const pane = await screen.findByRole("region", { name: "Book at the cursor" });
    const b = example<{ observation: { bids: { price: string }[]; age_ns: string } }>("/api/v1/audit/market/{symbol}/book");  // prettier-ignore
    expect(await within(pane).findByText(b.observation.bids[0]!.price)).toBeTruthy();
    expect(within(pane).getByText("Recorded")).toBeTruthy();
    expect(pane.textContent).toMatch(/s before the cursor/);
    expect(pane.textContent).toContain("no queue is implied");
  });

  it("says why no observation is valid, never showing a stale one", async () => {
    api({
      jobs: {
        "/api/v1/audit/market/AAA/book": () => ({
          ...book(ns(6)),
          state: "ended",
          observation: null,
          ended: { at_ns: ns(5), by: "phase_change", last_observed_ns: ns(4) },
        }),
      },
    });
    await replay(`/market?symbol=AAA&mode=replay&at=${ns(6)}`);
    const pane = await screen.findByRole("region", { name: "Book at the cursor" });
    expect(await within(pane).findByText(/ended at .* by a phase change/)).toBeTruthy();
    expect(within(pane).queryByRole("table")).toBeNull();
  });
});

describe("Replay: Recorded, Reproduced and Queue explanation", () => {
  it("each mode keeps its label", async () => {
    api();
    await replay();
    const modes = screen.getByRole("tablist", { name: "Replay mode" });
    expect(within(modes).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Recorded", "Reproduced", "Queue explanation"]);  // prettier-ignore
    fireEvent.click(within(modes).getByRole("tab", { name: "Reproduced" }));
    expect(within(screen.getByRole("tabpanel", { name: "Reproduced" })).getByTestId("mode-label").textContent).toBe("Reproduced");  // prettier-ignore
    fireEvent.click(within(modes).getByRole("tab", { name: "Queue explanation" }));
    expect(within(screen.getByRole("tabpanel", { name: "Queue explanation" })).getByTestId("mode-label").textContent).toBe("Reproduced · queue");  // prettier-ignore
    await waitFor(() => expect(param("rmode")).toBe("queue"));
  });

  it("a re-run that diverged shows a banner, never an agreement", async () => {
    api({
      jobs: {
        "POST /api/v1/audit/jobs": job("rerun", "queued"),
        "/api/v1/audit/jobs/j-rerun": job("rerun", "succeeded"),
        "/api/v1/audit/results/j-rerun": { job_id: "j-rerun", kind: "rerun", snapshot_id: SID, finished_at: null, content: rerunContent("differ") },  // prettier-ignore
      },
    });
    await replay(`/market?symbol=AAA&mode=replay&rmode=reproduced&at=${ns(12)}`);
    fireEvent.click(await screen.findByRole("button", { name: "Re-run" }));
    const banner = await screen.findByRole("alert");
    expect(banner.textContent).toMatch(/Diverged at .* on AAA/);
    expect(banner.textContent).toMatch(/after the first divergence/);
    expect(screen.queryByText(/agreed with every recorded output/)).toBeNull();
  });

  it("the queue at the cursor, and a reverse seek over the cached result", async () => {
    const stub = api({
      jobs: {
        "POST /api/v1/audit/jobs": job("queue", "queued"),
        "/api/v1/audit/jobs/j-queue": job("queue", "succeeded"),
        "/api/v1/audit/results/j-queue": { job_id: "j-queue", kind: "queue", snapshot_id: SID, finished_at: null, content: queueContent(null) },  // prettier-ignore
      },
    });
    await replay(`/market?symbol=AAA&mode=replay&rmode=queue&at=${ns(16)}&key=k3`);
    fireEvent.click(await screen.findByRole("button", { name: /Explain the queue of aaaaaaaa/ }));
    const reading = await screen.findByTestId("queue-at-cursor");
    expect(reading.textContent).toContain("2 of 2 in its level");
    expect(reading.textContent).toContain("40 shares ahead");
    expect(reading.textContent).toContain("TRADER03");
    // Back to 1.6 s: the earlier reading, from the same result.
    fireEvent.change(screen.getByLabelText("Seek"), { target: { value: ns(1.6) } });
    fireEvent.click(screen.getByRole("button", { name: "Seek" }));
    await waitFor(() => expect(screen.getByTestId("queue-at-cursor").textContent).toContain("3 of 3 in its level"));
    expect(stub.calls("/api/v1/audit/jobs").filter((r) => r.method === "POST")).toHaveLength(1);
    expect(screen.getByText(/displayed shares/)).toBeTruthy();
  });

  it("past the first divergence the queue is not determinable", async () => {
    api({
      jobs: {
        "POST /api/v1/audit/jobs": job("queue", "queued"),
        "/api/v1/audit/jobs/j-queue": job("queue", "succeeded"),
        "/api/v1/audit/results/j-queue": { job_id: "j-queue", kind: "queue", snapshot_id: SID, finished_at: null, content: queueContent(10) },  // prettier-ignore
      },
    });
    await replay(`/market?symbol=AAA&mode=replay&rmode=queue&at=${ns(16)}&key=k3`);
    fireEvent.click(await screen.findByRole("button", { name: /Explain the queue/ }));
    const banner = await screen.findByRole("alert");
    expect(banner.textContent).toMatch(/Queue not determinable from .*: the re-run diverged on AAA/);
    // No reading at the cursor and no verdict: only what stood before it.
    expect(screen.queryByTestId("queue-at-cursor")).toBeNull();
    expect(screen.queryByText(/^verdict:/)).toBeNull();
    expect(screen.getByRole("list", { name: "Readings before the divergence" })).toBeTruthy();
  });

  it("a failed queue job shows its reason and no reading", async () => {
    api({
      jobs: {
        "POST /api/v1/audit/jobs": job("queue", "queued"),
        "/api/v1/audit/jobs/j-queue": job("queue", "failed", { reason: "JOB_ERROR", detail: "RuntimeError: boom" }),
      },
    });
    await replay(`/market?symbol=AAA&mode=replay&rmode=queue&at=${ns(16)}&key=k3`);
    fireEvent.click(await screen.findByRole("button", { name: /Explain the queue/ }));
    const banner = await screen.findByRole("alert");
    expect(banner.textContent).toContain("JOB_ERROR");
    expect(screen.queryByTestId("queue-at-cursor")).toBeNull();
  });

  it("a running job shows its progress and can be cancelled", async () => {
    const stub = api({
      jobs: {
        "POST /api/v1/audit/jobs": job("rerun", "queued"),
        "/api/v1/audit/jobs/j-rerun": job("rerun", "running", { stage: "re-running" }),
        "POST /api/v1/audit/jobs/j-rerun/cancel": job("rerun", "cancelled", { reason: "CANCELLED" }),
      },
    });
    await replay(`/market?symbol=AAA&mode=replay&rmode=reproduced&at=${ns(1)}`);
    fireEvent.click(await screen.findByRole("button", { name: "Re-run" }));
    expect(await screen.findByText(/re-running/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/jobs/j-rerun/cancel")).toHaveLength(1));
  });

  it("without a reproducible trail the queue is not determinable, and says why", async () => {
    const snapshot = snapshotExample() as unknown as { capabilities: Record<string, unknown> };
    snapshot.capabilities["queue"] = { available: false, reason: "SEQUENCE_GAP", detail: "engine-wide sequence 165 -> 168" };  // prettier-ignore
    api({ snapshot: snapshot as unknown as Record<string, unknown> });
    await replay(`/market?symbol=AAA&mode=replay&rmode=queue&at=${ns(16)}&key=k3`);
    const button = (await screen.findByRole("button", { name: /Explain the queue/ })) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    const panel = screen.getByRole("tabpanel", { name: "Queue explanation" });
    expect(panel.textContent).toContain("Queue not determinable");
    expect(panel.textContent).toContain("SEQUENCE_GAP");
    expect(panel.textContent).toContain("engine-wide sequence 165 -> 168");
  });
});
