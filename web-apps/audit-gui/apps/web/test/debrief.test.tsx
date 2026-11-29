// @vitest-environment jsdom
/**
 * The session debrief on the Overview (AG24, design §9.8; journey 10.5)
 * and saved views (design §9.1): the debrief job requested for the whole
 * session or one gateway's page, its archive downloaded; views saved by
 * name, listed with the journeys' starter views, reopened and deleted.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { JobT } from "@/api/schemas";
import { STARTER_VIEWS, readStoredViews, useSavedViewsStore } from "@/store/useSavedViewsStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { currentPath, example, renderApp, signIn, snapshotExample, stubApi } from "./helpers";

vi.mock("@/components/market/EChart", () => ({ EChart: () => <div data-testid="chart" /> }));

const SID = "s-3f1c9a07be52d4e6a810";

const job = (state: JobT["state"], extra: Partial<JobT> = {}): JobT => ({
  ...example<JobT>("/api/v1/audit/jobs/{job_id}"),
  job_id: "j-debrief",
  kind: "debrief",
  state,
  result_id: state === "succeeded" ? "j-debrief" : null,
  ...extra,
});

const content = {
  snapshot_id: SID,
  generation: 1,
  format: "debrief",
  created_at: "2026-11-28T10:00:00.000+00:00",
  archive: { name: "export.zip", bytes: 4096, sha256: "e".repeat(64) },
  members: [{ name: "gateway-TRADER02.md", sha256: "a".repeat(64), bytes: 900 }],
  redactions: [],
  truncations: [],
};

function api(snapshot: unknown = snapshotExample()) {
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshot,
    "/api/v1/audit/findings": example("/api/v1/audit/findings"),
    "/api/v1/audit/summary": example("/api/v1/audit/summary"),
    "/api/v1/audit/symbols": example("/api/v1/audit/symbols"),
    "/api/v1/audit/activity": example("/api/v1/audit/activity"),
    "/api/v1/audit/participants": example("/api/v1/audit/participants"),
    "POST /api/v1/audit/jobs": job("queued"),
    "/api/v1/audit/jobs/j-debrief": job("succeeded"),
    "/api/v1/audit/results/j-debrief": { job_id: "j-debrief", kind: "debrief", snapshot_id: SID, finished_at: null, content },  // prettier-ignore
    "/api/v1/audit/exports/j-debrief": () => new Response(new Blob(["PK"]), { status: 200, headers: { "Content-Type": "application/zip" } }),  // prettier-ignore
  });
}

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "world", snapshotId: SID });
  useSavedViewsStore.setState({ views: [] });
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("the debrief", () => {
  it("one gateway's page, with clips, is requested and downloaded", async () => {
    const stub = api();
    renderApp("/overview");
    const panel = await screen.findByRole("region", { name: "Debrief" });
    fireEvent.change(await within(panel).findByLabelText("For"), { target: { value: "TRADER02" } });
    fireEvent.click(within(panel).getByLabelText("Teaching clips"));
    fireEvent.click(within(panel).getByRole("button", { name: "Run the debrief" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/jobs")).toHaveLength(1));
    expect(stub.calls("/api/v1/audit/jobs")[0]!.body).toEqual({
      kind: "debrief",
      snapshot_id: SID,
      options: { gateway: "TRADER02", clips: true },
    });
    expect(panel.textContent).toContain("every other gateway under an alias");
    const done = await within(panel).findByTestId("export-done");
    fireEvent.click(within(done).getByRole("button", { name: "Download" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/exports/j-debrief")).toHaveLength(1));
  });

  it("the true value is offered only with simulator context", async () => {
    api({ ...snapshotExample(), sim_context: null });
    renderApp("/overview");
    const panel = await screen.findByRole("region", { name: "Debrief" });
    const box = (await within(panel).findByLabelText(/simulator's true value/)) as HTMLInputElement;
    expect(box.disabled).toBe(true);
    expect(panel.textContent).toContain("no simulator context");
  });
});

describe("saved views", () => {
  it("save, list with the starters, reopen, survive a reload, delete", async () => {
    api();
    renderApp("/participants?rank=owner_cancels");
    fireEvent.click(await screen.findByRole("button", { name: "Views" }));
    const menu = screen.getByRole("dialog", { name: "Saved views" });
    for (const s of STARTER_VIEWS) expect(within(menu).getByRole("link", { name: s.name })).toBeTruthy();
    fireEvent.change(within(menu).getByLabelText("Name"), { target: { value: "cancel ranking" } });
    fireEvent.click(within(menu).getByRole("button", { name: "Save this view" }));
    // Round trip: the stored list reads back the same view.
    expect(readStoredViews()).toEqual([expect.objectContaining({ name: "cancel ranking", path: "/participants?rank=owner_cancels" })]);  // prettier-ignore
    fireEvent.click(within(menu).getByRole("link", { name: STARTER_VIEWS[0]!.name }));
    // Market then adds its default symbol to the address.
    await waitFor(() => expect(currentPath().startsWith(STARTER_VIEWS[0]!.path)).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Views" }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Saved views" })).getByRole("link", { name: "cancel ranking" }));  // prettier-ignore
    await waitFor(() => expect(currentPath()).toBe("/participants?rank=owner_cancels"));
    fireEvent.click(screen.getByRole("button", { name: "Views" }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Saved views" })).getByRole("button", { name: "Delete cancel ranking" }));  // prettier-ignore
    expect(readStoredViews()).toEqual([]);
  });

  it("a stored view that is not ours is ignored, not trusted", () => {
    localStorage.setItem("audit-gui.views", JSON.stringify([{ name: "x", path: "https://evil.example/" }, { nope: 1 }]));
    expect(readStoredViews()).toEqual([]);
  });
});
