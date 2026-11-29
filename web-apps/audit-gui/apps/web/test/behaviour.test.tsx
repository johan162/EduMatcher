// @vitest-environment jsdom
/**
 * The behavioural lane UI (AG32, design §4.3, §4.4, §9.6, §9.11.2):
 *
 * - Findings › Behaviour shows the scan's state, the rule and profile
 *   versions and per-rule strength apart from severity; a candidate's card
 *   has its rule, thresholds, baseline, counter-explanations and disposition;
 * - the threshold workbench queues a `threshold_sweep` and shows candidate
 *   counts beside the labelled hit/miss counts; a version scans as a whole
 *   new profile version;
 * - Market › Patterns shows the candidates rule by rule;
 * - the flow ring lights cycles only from a completed detector result, and
 *   only once their last leg has traded.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { BehaviourT, FramesT, SweepResultT } from "@/api/schemas";
import { ringCycles } from "@/components/illustrations/FlowIllustrations";
import { ringOption } from "@/components/illustrations/options";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { example, renderApp, signIn, snapshotExample, stubApi } from "./helpers";

const SID = "s-3f1c9a07be52d4e6a810";
const LAYERING = "layering:5a9d2c41e0b7f386";
const lane = () => example<BehaviourT>("/api/v1/audit/behaviour");

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "world", snapshotId: SID });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function api(extra: Record<string, unknown> = {}) {
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    "/api/v1/audit/behaviour": lane(),
    "/api/v1/audit/dispositions": { snapshot_id: SID, subject: { kind: "candidate", ref: LAYERING }, state: "unreviewed", history: [] },  // prettier-ignore
    ...extra,
  });
}

describe("the behavioural lane", () => {
  it("shows the scan, the rule and profile versions, and per-rule strength apart from severity", async () => {
    api();
    renderApp("/findings?lane=behaviour");
    const region = await screen.findByRole("region", { name: "Behaviour lane" });
    expect(region.textContent).toContain("Scan j-4c1e9a7f0b3d2865: succeeded");
    expect(region.textContent).toContain("Profile classroom-r2 1");
    expect(region.textContent).toContain("severity is the replay's and does not apply");
    const rows = within(region).getByRole("table", { name: "Detectors" });
    expect(rows.textContent).toContain("layering v1");
    expect(rows.textContent).toContain("circular_ring v1");
    const candidate = within(rows).getByRole("button", { name: /Candidate TRADER02\|AAA 07:00:30/ });
    expect(candidate.textContent).toMatch(/strength 4\.50.*escalated.*Escalated/);
    expect(rows.textContent).not.toMatch(/error|warn|info/);
  });

  it("opens a candidate's card with its rule, thresholds, baseline and counter-explanations, and sets its disposition", async () => {
    const stub = api({ "POST /api/v1/audit/dispositions": example("/api/v1/audit/dispositions", "post") });
    renderApp(`/findings?lane=behaviour&candidate=${LAYERING}`);
    const card = await screen.findByRole("dialog", { name: "Candidate card" });
    expect(card.textContent).toContain("cancels most of that size shortly after");
    expect(within(card).getByRole("region", { name: "Does not establish" }).textContent).toContain("not a probability");  // prettier-ignore
    expect(within(card).getByRole("region", { name: "Rule and thresholds" }).textContent).toContain("min_levels=3");
    expect(within(card).getByRole("region", { name: "Baseline and comparisons" }).textContent).toContain("238 comparison(s)");  // prettier-ignore
    expect(within(card).getByRole("region", { name: "Counter-explanations" }).textContent).toContain("halt-driven");
    expect(within(card).getByRole("link", { name: /Open in Market Replay/ }).getAttribute("href")).toBe(
      "/market?symbol=AAA&mode=replay&from=1781506800000000000&to=1781506890000000000",
    );
    const review = within(card).getByRole("region", { name: "Review" });
    fireEvent.change(within(review).getByLabelText("New state"), { target: { value: "explained" } });
    fireEvent.change(within(review).getByLabelText("Reason (required)"), { target: { value: "MM repricing." } });
    fireEvent.click(within(review).getByRole("button", { name: "Set disposition" }));
    await waitFor(() =>
      expect(stub.calls("/api/v1/audit/dispositions").find((r) => r.method === "POST")?.body).toEqual({
        snapshot_id: SID,
        subject: { kind: "candidate", ref: LAYERING },
        state: "explained",
        reason: "MM repricing.",
      }),
    );
  });

  it("runs a scan with the profile the last one ran, every threshold given", async () => {
    const stub = api({ "POST /api/v1/audit/jobs": example("/api/v1/audit/jobs/{job_id}") });
    renderApp("/findings?lane=behaviour");
    const region = await screen.findByRole("region", { name: "Behaviour lane" });
    fireEvent.click(within(region).getByText("Run a scan"));
    fireEvent.click(within(region).getByRole("button", { name: "Scan" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/jobs").length).toBe(1));
    const body = stub.calls("/api/v1/audit/jobs")[0]!.body as { kind: string; options: { profile: { id: string; version: string; detectors: Record<string, unknown> } } };  // prettier-ignore
    expect(body.kind).toBe("scan");
    expect(body.options.profile.version).toBe("1");
    expect(Object.keys(body.options.profile.detectors).sort()).toEqual(["circular_ring", "layering"]);
  });

  it("scenario 7: a scan whose rules could not run never reads as nothing suspicious", async () => {
    const l = lane();
    for (const d of l.detectors) Object.assign(d, { state: "unsupported", reason: "MISSING_EVENTS", candidates: [], groups: 0, escalated: 0, no_candidates: false });  // prettier-ignore
    api({ "/api/v1/audit/behaviour": l });
    renderApp("/findings?lane=behaviour");
    const region = await screen.findByRole("region", { name: "Behaviour lane" });
    expect(within(region).getByTestId("tested-rules").textContent).toBe(
      'No rule completed, so nothing was tested: this is not "no candidates". Not tested: layering (unsupported, MISSING_EVENTS), circular_ring (unsupported, MISSING_EVENTS).',  // prettier-ignore
    );
    const rows = within(region).getByRole("table", { name: "Detectors" });
    expect(rows.textContent).not.toMatch(/none|no suspicious/i);
  });

  it("scenario 7: a completed scan names the rules it tested, their scope and exclusions", async () => {
    api();
    renderApp("/findings?lane=behaviour");
    const region = await screen.findByRole("region", { name: "Behaviour lane" });
    expect(within(region).getByTestId("tested-rules").textContent).toBe("Tested 2 of 2 rule(s): layering, circular_ring.");
    const row = within(region).getByRole("table", { name: "Detectors" }).querySelector("tbody [data-testid=scope]")!;
    expect(row.textContent).toContain("Scope: every symbol, 07:00:00.000–08:00:00.000; 119 of 120 window(s) eligible, 240 measured, 16 too sparse; excluded: 1 gap");  // prettier-ignore
  });

  it("without a scan says so, never none found", async () => {
    api({ "/api/v1/audit/behaviour": { snapshot_id: SID, symbol: null, scan: null, result: null, detectors: [] } });
    renderApp("/findings?lane=behaviour");
    const region = await screen.findByRole("region", { name: "Behaviour lane" });
    expect(region.textContent).toContain('which is not "none found"');
    expect(within(region).queryByRole("region", { name: "Threshold workbench" })).toBeNull();
  });
});

describe("the threshold workbench", () => {
  const JOB = "j-5b2d8e1f0a9c3746";
  const version = (v: number) => ({
    value: v,
    profile: { id: "classroom-r2", version: `1+min_levels=${v}`, detectors: { layering: { min_levels: v } } },
    totals: { comparisons: 238, groups: 5 - v, escalated: 1, labels: 2, found: v === 5 ? 1 : 2, missed: v === 5 ? 1 : 0, true_groups: 1, false_groups: Math.max(4 - v, 0), sessions_not_completed: 0 },  // prettier-ignore
    snapshots: [
      { snapshot_id: SID, scenario: null, state: "completed", reason: null, detail: "", comparisons: 120, groups: 1, escalated: 1, labels: null, found: null, missed: null, true_groups: null, false_groups: null },  // prettier-ignore
      { snapshot_id: "s-0a1b2c3d4e5f60718293", scenario: "layering", state: "completed", reason: null, detail: "", comparisons: 118, groups: Math.max(4 - v, 0), escalated: 0, labels: 2, found: 1, missed: 1, true_groups: 1, false_groups: Math.max(3 - v, 0) },  // prettier-ignore
    ],
  });
  const sweep: SweepResultT = { detector: { id: "layering", version: "1" }, parameter: "min_levels", base: { id: "classroom-r2", version: "1", value: 3 }, values: [version(3), version(4), version(5)] };  // prettier-ignore

  it("sweeps one parameter and shows candidates beside labelled hits and misses, each a new version", async () => {
    const job = { ...example<Record<string, unknown>>("/api/v1/audit/jobs/{job_id}"), job_id: JOB, kind: "threshold_sweep" };  // prettier-ignore
    const stub = api({
      "POST /api/v1/audit/jobs": (_url: URL, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body)) as { kind: string };
        return body.kind === "threshold_sweep" ? job : { ...job, job_id: "j-6c3e9f2a1b0d4857", kind: "scan" };
      },
      [`/api/v1/audit/jobs/${JOB}`]: { ...job, state: "succeeded", finished_at: "2026-11-29T10:05:00Z", result_id: JOB },
      [`/api/v1/audit/results/${JOB}`]: { job_id: JOB, kind: "threshold_sweep", snapshot_id: SID, finished_at: "2026-11-29T10:05:00Z", content: sweep },  // prettier-ignore
    });
    renderApp("/findings?lane=behaviour");
    const bench = await screen.findByRole("region", { name: "Threshold workbench" });
    fireEvent.change(within(bench).getByLabelText("Detector"), { target: { value: "layering" } });
    fireEvent.change(within(bench).getByLabelText("Parameter"), { target: { value: "min_levels" } });
    fireEvent.change(within(bench).getByLabelText(/^Values/), { target: { value: "3, 4, 5" } });
    fireEvent.change(within(bench).getByLabelText("Other snapshots (ids)"), { target: { value: "s-0a1b2c3d4e5f60718293" } });  // prettier-ignore
    fireEvent.click(within(bench).getByRole("button", { name: "Sweep" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/jobs").length).toBe(1));
    const sent = stub.calls("/api/v1/audit/jobs")[0]!.body as { kind: string; options: Record<string, unknown> };
    expect(sent.kind).toBe("threshold_sweep");
    expect(sent.options).toMatchObject({ detector: "layering", parameter: "min_levels", values: [3, 4, 5], snapshots: ["s-0a1b2c3d4e5f60718293"] });  // prettier-ignore
    const table = await within(bench).findByRole("table", { name: "Sweep" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.map((r) => [...r.querySelectorAll("td")].slice(0, 7).map((c) => c.textContent))).toEqual([
      ["3 (base)", "1+min_levels=3", "2", "1", "2 of 2", "0", "1"],
      ["4", "1+min_levels=4", "1", "1", "2 of 2", "0", "0"],
      ["5", "1+min_levels=5", "0", "1", "1 of 2", "1", "0"],
    ]);
    expect(table.textContent).toContain("labelled scenario layering");
    // A version scans as the whole profile, at that value, under the new version.
    fireEvent.click(within(rows[1]!).getByRole("button", { name: "Scan with this version" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/jobs").length).toBe(2));
    const scan = stub.calls("/api/v1/audit/jobs")[1]!.body as { kind: string; options: { profile: { version: string; detectors: Record<string, Record<string, unknown>> } } };  // prettier-ignore
    expect(scan.kind).toBe("scan");
    expect(scan.options.profile.version).toBe("1+min_levels=4");
    expect(scan.options.profile.detectors["layering"]).toEqual({ min_levels: 4 });
    expect(Object.keys(scan.options.profile.detectors).sort()).toEqual(["circular_ring", "layering"]);
  });
});

describe("Market › Patterns", () => {
  it("shows each rule's candidates for the symbol on one time axis", async () => {
    const stub = api({
      "/api/v1/audit/market/AAA/heatmap": example("/api/v1/audit/market/{symbol}/heatmap"),
      "/api/v1/audit/market/AAA/lifelines": example("/api/v1/audit/market/{symbol}/lifelines"),
      "/api/v1/audit/symbols": example("/api/v1/audit/symbols"),
    });
    renderApp("/market?symbol=AAA&analyse=patterns");
    const panel = await screen.findByRole("region", { name: "Patterns" });
    expect(stub.calls("/api/v1/audit/behaviour").some((r) => r.url.includes("symbol=AAA"))).toBe(true);
    expect(panel.textContent).toContain('no single "manipulation probability"');
    const layering = within(panel).getByRole("list", { name: "layering timeline" });
    const marks = within(layering).getAllByRole("link");
    expect(marks.map((m) => m.getAttribute("aria-label"))).toEqual([
      "layering TRADER02|AAA 07:00:30.000–07:01:00.000, strength 4.50, escalated, Escalated",
      "layering TRADER02|AAA 07:10:30.000–07:11:00.000, strength 3.10, escalated, Unreviewed",
    ]);
    expect(marks[0]!.getAttribute("href")).toBe(`/findings?lane=behaviour&candidate=${encodeURIComponent(LAYERING)}`);
    expect(panel.textContent).toContain("238 comparison(s)");
  });
});

describe("the flow ring's cycles", () => {
  const frames = (): FramesT => ({
    snapshot_id: SID,
    generation: 1,
    kind: "flow_ring",
    symbol: "AAA",
    source: "recorded",
    from_ns: "1781506800000000000",
    to_ns: "1781510400000000000",
    budget: 2000,
    bucketed: false,
    frames: [
      { seq: 0, event: "trade", t_ns: "1781506920000000000", seller: "TRADER01", buyer: "TRADER02", qty: 200, pairs: [], net: {} },  // prettier-ignore
      { seq: 1, event: "trade", t_ns: "1781506934000000000", seller: "MM01", buyer: "TRADER01", qty: 190, pairs: [{ seller: "TRADER01", buyer: "TRADER02", volume: 200, trades: 1 }, { seller: "TRADER02", buyer: "MM01", volume: 200, trades: 1 }, { seller: "MM01", buyer: "TRADER01", volume: 190, trades: 1 }], net: {} },  // prettier-ignore
    ],
  }) as unknown as FramesT;

  it("come only from a completed circular_ring result, with its window and tolerance", () => {
    expect(ringCycles(undefined).cycles).toEqual([]);
    const l = lane();
    const done = ringCycles(l);
    expect(done.cycles.map((c) => c.path)).toEqual([["TRADER01", "TRADER02", "MM01", "TRADER01"]]);
    expect(done.note).toContain("within 60 s, quantities within 20% of the first leg");
    const ring = l.detectors.find((d) => d.detector["id"] === "circular_ring")!;
    ring.state = "unsupported";
    ring.reason = "MISSING_EVENTS";
    expect(ringCycles(l)).toEqual({ cycles: [], note: expect.stringContaining("it is unsupported (MISSING_EVENTS)") });
    expect(ringCycles({ ...lane(), result: null, detectors: [] }).cycles).toEqual([]);
  });

  it("light up once the cycle's last leg has traded", () => {
    const { cycles } = ringCycles(lane());
    const lit = (state: number) =>
      ((ringOption(frames(), state, null, false, cycles).series as { id?: string; data?: unknown[] }[]).find((s) => s.id === "cycles")!.data ?? []).length;  // prettier-ignore
    expect(lit(-1)).toBe(0);
    expect(lit(0)).toBe(0); // 07:02:00: the cycle ends at 07:02:14
    expect(lit(1)).toBe(3); // three legs, one edge each
  });
});
