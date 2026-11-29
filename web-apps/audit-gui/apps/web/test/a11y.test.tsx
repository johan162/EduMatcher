// @vitest-environment jsdom
/**
 * Accessibility (AG25, design §9.9): axe-core on every workspace with its
 * data shown, and the behaviours axe cannot see: the Replay cursor and the
 * local tabs from the keyboard alone, and every state in words, never only
 * in colour (design §11.2 scenario 7's "no empty success" included).
 *
 * `color-contrast` is off: jsdom does not paint, so axe cannot measure it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import type { EChartProps } from "@/components/market/EChart";
import { useAuthStore } from "@/store/useAuthStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi } from "./helpers";

vi.mock("@/components/market/EChart", () => ({
  EChart: (props: EChartProps) => <div role="img" aria-label={props.ariaLabel} />,
}));

const SID = "s-3f1c9a07be52d4e6a810";

function api(extra: Record<string, unknown> = {}) {
  const ep = example<{ episodes: { id: number }[] }>("/api/v1/audit/episodes").episodes[0]!;
  return stubApi({
    "/api/v1/status": example("/api/v1/status"),
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    [`/api/v1/audit/snapshots/${SID}/coverage`]: example("/api/v1/audit/snapshots/{snapshot_id}/coverage"),
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    "/api/v1/audit/findings/0": example("/api/v1/audit/findings/{pos}"),
    "/api/v1/audit/summary": example("/api/v1/audit/summary"),
    "/api/v1/audit/symbols": example("/api/v1/audit/symbols"),
    "/api/v1/audit/activity": example("/api/v1/audit/activity"),
    "/api/v1/audit/participants": example("/api/v1/audit/participants"),
    "/api/v1/audit/participants/TRADER02": example("/api/v1/audit/participants/{gateway}"),
    "/api/v1/audit/flows": example("/api/v1/audit/flows"),
    "/api/v1/audit/frames": example("/api/v1/audit/frames"),
    "/api/v1/audit/episodes": example("/api/v1/audit/episodes"),
    [`/api/v1/audit/episodes/${ep.id}`]: example("/api/v1/audit/episodes/{episode_id}"),
    "/api/v1/audit/graph": example("/api/v1/audit/graph"),
    "/api/v1/audit/events": example("/api/v1/audit/events"),
    "/api/v1/audit/market/AAA/heatmap": example("/api/v1/audit/market/{symbol}/heatmap"),
    "/api/v1/audit/market/AAA/lifelines": example("/api/v1/audit/market/{symbol}/lifelines"),
    "/api/v1/audit/market/AAA/quality": example("/api/v1/audit/market/{symbol}/quality"),
    "/api/v1/audit/market/AAA/book": example("/api/v1/audit/market/{symbol}/book"),
    "/api/v1/audit/dispositions": example("/api/v1/audit/dispositions"),
    "/api/v1/audit/cases": example("/api/v1/audit/cases"),
    "/api/v1/audit/cases/c-6b3f1d9e2a7c0485": example("/api/v1/audit/cases/{case_id}"),
    "/api/v1/audit/review-log": example("/api/v1/audit/review-log"),
    "/api/v1/audit/behaviour": example("/api/v1/audit/behaviour"),
    ...extra,
  });
}

async function violations(): Promise<string[]> {
  const result = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  return result.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`);  // prettier-ignore
}

beforeEach(() => {
  useSnapshotStore.setState({ collectionId: "world", snapshotId: SID });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  useAuthStore.getState().logout();
});

const ep = () => example<{ episodes: { id: number }[] }>("/api/v1/audit/episodes").episodes[0]!.id;

/** Each workspace and what shows it has loaded. */
const SCREENS: [string, () => string, { role: string; name: string | RegExp }][] = [
  ["login", () => "/login", { role: "button", name: "Connect" }],
  ["overview", () => "/overview", { role: "region", name: "Debrief" }],
  ["findings", () => "/findings?finding=0", { role: "table", name: "Findings" }],
  ["market analyse", () => "/market?symbol=AAA", { role: "tablist", name: "Analyse" }],
  ["market replay", () => "/market?symbol=AAA&mode=replay&ill=momentum&igw=TRADER02", { role: "toolbar", name: "Replay transport" }],  // prettier-ignore
  ["participants", () => "/participants", { role: "table", name: "Participants" }],
  ["participant profile", () => "/participants/TRADER02?tab=counterparties&symbol=BBB", { role: "tablist", name: "Profile" }],  // prettier-ignore
  ["compare", () => "/participants?compare=OPS01,TRADER02", { role: "region", name: "Coverage differences" }],
  ["explorer", () => `/explorer?episode=${ep()}`, { role: "table", name: "Episodes" }],
  ["integrity", () => "/integrity", { role: "region", name: "Integrity" }],
  ["behaviour lane", () => "/findings?lane=behaviour&candidate=layering:5a9d2c41e0b7f386", { role: "dialog", name: "Candidate card" }],  // prettier-ignore
  ["patterns", () => "/market?symbol=AAA&analyse=patterns", { role: "region", name: "Patterns" }],
  ["investigations", () => "/investigations?case=c-6b3f1d9e2a7c0485", { role: "table", name: "Case items" }],
];

describe.each(SCREENS)("%s", (_name, path, ready) => {
  it("has no axe violations once its data is shown", async () => {
    if (!path().startsWith("/login")) signIn();
    api();
    renderApp(path());
    await screen.findByRole(ready.role as "region", { name: ready.name });
    await waitFor(() => expect(document.querySelector("[aria-busy=true]")).toBeNull());
    expect(await violations()).toEqual([]);
  });
});

describe("keyboard and words", () => {
  it("the Replay cursor and the Analyse tabs move from the keyboard", async () => {
    signIn();
    api();
    renderApp("/market?symbol=AAA&mode=replay");
    const bar = await screen.findByRole("toolbar", { name: "Replay transport" });
    await screen.findByRole("table", { name: "Records" });
    bar.focus();
    const before = currentPath();
    fireEvent.keyDown(bar, { key: "ArrowRight" });
    await waitFor(() => expect(currentPath()).not.toBe(before));
    cleanup();
    api();
    renderApp("/market?symbol=AAA");
    const tabs = await screen.findByRole("tablist", { name: "Analyse" });
    const first = within(tabs).getAllByRole("tab")[0]!;
    first.focus();
    fireEvent.keyDown(tabs, { key: "ArrowRight" });
    await waitFor(() => expect(within(tabs).getAllByRole("tab")[1]!.getAttribute("aria-selected")).toBe("true"));
    expect(document.activeElement).toBe(within(tabs).getAllByRole("tab")[1]);
  });

  it("the behaviour lane says it is unavailable, in words, never an empty success", async () => {
    signIn();
    api({ "/api/v1/audit/behaviour": { snapshot_id: SID, symbol: null, scan: null, result: null, detectors: [] } });
    renderApp("/findings?lane=behaviour");
    await screen.findByRole("table", { name: "Findings" }).catch(() => undefined);
    await waitFor(() => expect(document.body.textContent).toContain('there are no candidates to show, which is not "none found"'));
    expect(document.body.textContent).not.toMatch(/no suspicious/i);
  });
});
