// @vitest-environment jsdom
/**
 * Exports from the basket rail (AG23, design §9.8): the evidence bundle of
 * the basket's items, the snapshot's tables as CSV or Parquet, the job
 * followed, its redactions and truncations shown, and the archive fetched
 * with the key in a header, never in a URL.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { JobT } from "@/api/schemas";
import { useBasketStore, type BasketItem } from "@/store/useBasketStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { example, renderApp, signIn, snapshotExample, stubApi } from "./helpers";

const SID = "s-3f1c9a07be52d4e6a810";
const ORDER = "a".repeat(32);

const item = (kind: BasketItem["kind"], ref: string, snapshotId = SID): BasketItem => ({
  kind,
  ref,
  label: `${kind} ${ref}`,
  snapshotId,
  collectionId: "world",
  generation: 1,
  link: "/market",
});

const job = (state: JobT["state"], extra: Partial<JobT> = {}): JobT => ({
  ...example<JobT>("/api/v1/audit/jobs/{job_id}"),
  job_id: "j-export",
  kind: "export",
  state,
  result_id: state === "succeeded" ? "j-export" : null,
  ...extra,
});

const content = {
  snapshot_id: SID,
  generation: 1,
  format: "bundle",
  created_at: "2026-11-28T10:00:00.000+00:00",
  archive: { name: "export.zip", bytes: 2048, sha256: "f".repeat(64) },
  members: [
    { name: "descriptor.json", sha256: "a".repeat(64), bytes: 900 },
    { name: "items/order-x.json", sha256: "b".repeat(64), bytes: 1100 },
  ],
  redactions: [
    { rule: "configuration_text", count: 1 },
    { rule: "host_path", count: 2 },
  ],
  truncations: [{ what: `records of order ${ORDER}`, kept: 1000, total: 1500 }],
};

function api(final: JobT, extra: Record<string, unknown> = {}) {
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "POST /api/v1/audit/jobs": job("queued"),
    "/api/v1/audit/jobs/j-export": final,
    "/api/v1/audit/results/j-export": { job_id: "j-export", kind: "export", snapshot_id: SID, finished_at: null, content },  // prettier-ignore
    "/api/v1/audit/exports/j-export": () => new Response(new Blob(["PK"]), { status: 200, headers: { "Content-Type": "application/zip" } }),  // prettier-ignore
    ...extra,
  });
}

async function rail() {
  renderApp("/overview");
  fireEvent.click(await screen.findByRole("button", { name: /^Basket/ }));
  return screen.findByRole("complementary", { name: "Evidence basket" });
}

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "world", snapshotId: SID });
  useBasketStore.setState({
    items: [item("order", `${ORDER}:0`), item("finding", "3"), item("gateway", "TRADER02"), item("episode", "9", "s-other")],
    current: null,
    open: false,
  });
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:export"), revokeObjectURL: vi.fn() }));
  // jsdom cannot navigate to a blob: the save is the anchor's click.
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("exports", () => {
  it("the basket's items of this snapshot become an evidence bundle", async () => {
    const stub = api(job("succeeded"));
    const panel = within(await rail()).getByRole("region", { name: "Export" });
    fireEvent.click(within(panel).getByRole("button", { name: "Evidence bundle" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/jobs")).toHaveLength(1));
    expect(stub.calls("/api/v1/audit/jobs")[0]!.body).toEqual({
      kind: "export",
      snapshot_id: SID,
      options: {
        format: "bundle",
        items: [
          { kind: "order", ref: `${ORDER}:0` },
          { kind: "finding", ref: "3" },
          { kind: "gateway", ref: "TRADER02" },
        ],
        generation: 1,
      },
    });
    // The other snapshot's item is left out, and said so.
    expect(panel.textContent).toContain("1 item of another snapshot is not exported");
  });

  it("shows the redactions and truncations, and downloads with the key in a header only", async () => {
    const stub = api(job("succeeded"));
    const panel = within(await rail()).getByRole("region", { name: "Export" });
    fireEvent.click(within(panel).getByRole("button", { name: "Evidence bundle" }));
    const done = await within(panel).findByTestId("export-done");
    expect(done.textContent).toContain("configuration_text 1");
    expect(done.textContent).toContain("host_path 2");
    expect(done.textContent).toContain("1000 of 1500");
    expect(done.textContent).toContain("ffffffffffff");
    fireEvent.click(within(done).getByRole("button", { name: "Download" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/exports/j-export")).toHaveLength(1));
    const fetched = vi.mocked(fetch).mock.calls.find(([u]) => String(u).includes("/exports/j-export"))!;
    expect(String(fetched[0])).not.toContain("key-");
    expect((fetched[1]!.headers as Record<string, string>)["Authorization"]).toBe("Bearer key-OPS01");
    await waitFor(() => expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled());
    expect(URL.createObjectURL).toHaveBeenCalled();
  });

  it("the snapshot's tables as CSV or Parquet", async () => {
    const stub = api(job("succeeded"));
    const panel = within(await rail()).getByRole("region", { name: "Export" });
    fireEvent.click(within(panel).getByRole("button", { name: "Tables (CSV)" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/jobs")).toHaveLength(1));
    expect(stub.calls("/api/v1/audit/jobs")[0]!.body).toEqual({ kind: "export", snapshot_id: SID, options: { format: "csv" } });  // prettier-ignore
  });

  it("without pyarrow, Parquet is unavailable with its reason, and nothing to download", async () => {
    api(job("unavailable", { reason: "PARQUET_UNAVAILABLE", detail: "pyarrow is not installed: install the `audit` extra" }));  // prettier-ignore
    const panel = within(await rail()).getByRole("region", { name: "Export" });
    fireEvent.click(within(panel).getByRole("button", { name: "Notebook (Parquet)" }));
    expect((await within(panel).findByText(/PARQUET_UNAVAILABLE/)).textContent).toContain("audit");
    expect(within(panel).queryByRole("button", { name: "Download" })).toBeNull();
  });
});
