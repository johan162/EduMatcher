// @vitest-environment jsdom
/**
 * Copy as API/CLI (AG25, design §8.1, §9.3): each filtered view copies its
 * `reproduce` block, the API request as curl with the key as a variable
 * (never the key), and the command line when one exists, or says why not.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { EChartProps } from "@/components/market/EChart";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { example, renderApp, signIn, snapshotExample, stubApi } from "./helpers";

vi.mock("@/components/market/EChart", () => ({ EChart: (p: EChartProps) => <div aria-label={p.ariaLabel} /> }));

const SID = "s-3f1c9a07be52d4e6a810";

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "world", snapshotId: SID });
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: vi.fn(async () => {}) } });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function api(findings: Record<string, unknown> = example("/api/v1/audit/findings")) {
  stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": findings,
  });
}

describe("Copy as API/CLI", () => {
  it("copies the request as curl with the key as a variable, never the key", async () => {
    api();
    renderApp("/findings");
    fireEvent.click(await screen.findByRole("button", { name: "Copy as API" }));
    const copied = vi.mocked(navigator.clipboard.writeText).mock.calls[0]![0];
    const url = example<{ reproduce: { api: { url: string } } }>("/api/v1/audit/findings").reproduce.api.url;
    expect(copied).toContain(url);
    expect(copied).toContain("$EDUMATCHER_API_KEY");
    expect(copied).not.toContain("key-OPS01");
    expect(screen.getByText("API command copied.").getAttribute("role")).toBe("status");
  });

  it("the command line when one exists; its reason when none", async () => {
    api();
    renderApp("/findings");
    const none = (await screen.findByRole("button", { name: "Copy as CLI" })) as HTMLButtonElement;
    expect(none.disabled).toBe(true);
    expect(none.title).toContain("pm-sim-forensics");
    cleanup();
    const body = example<Record<string, unknown>>("/api/v1/audit/findings");
    api({ ...body, reproduce: { api: { method: "GET", url: "/x" }, cli: { command: "pm-audit-replay anomalies --format json", collection_id: "world", env: "EDUMATCHER_AUDIT_DIR", note: "the same findings" }, cli_reason: null } });  // prettier-ignore
    renderApp("/findings");
    fireEvent.click(await screen.findByRole("button", { name: "Copy as CLI" }));
    await waitFor(() => expect(vi.mocked(navigator.clipboard.writeText)).toHaveBeenCalledWith("pm-audit-replay anomalies --format json"));  // prettier-ignore
  });
});
