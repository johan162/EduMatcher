// @vitest-environment jsdom
/**
 * Review state in the GUI (AG31): the Investigations workspace (cases, their
 * items with each one's disposition, removed items kept and marked, notes,
 * the change log), a finding's disposition on its evidence card, and adding
 * the basket to a case (a finding by its stable reference).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useBasketStore } from "@/store/useBasketStore";
import { useSnapshotStore } from "@/store/useSnapshotStore";
import { example, renderApp, signIn, snapshotExample, stubApi } from "./helpers";

const SID = "s-3f1c9a07be52d4e6a810";
const CASE = example<{ case_id: string; title: string; items: { kind: string; ref: string }[] }>("/api/v1/audit/cases/{case_id}");  // prettier-ignore

beforeEach(() => {
  signIn();
  useSnapshotStore.setState({ collectionId: "world", snapshotId: SID });
  useBasketStore.setState({ items: [], open: false });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function api(extra: Record<string, unknown> = {}) {
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/cases": example("/api/v1/audit/cases"),
    [`/api/v1/audit/cases/${CASE.case_id}`]: CASE,
    "/api/v1/audit/review-log": example("/api/v1/audit/review-log"),
    ...extra,
  });
}

describe("Investigations", () => {
  it("lists the cases and opens one with its items, review states, notes and log", async () => {
    api();
    renderApp(`/investigations?case=${CASE.case_id}`);
    const cases = await screen.findByRole("list", { name: "Cases" });
    expect(within(cases).getByText(CASE.title)).toBeTruthy();
    const items = await screen.findByRole("table", { name: "Case items" });
    expect(within(items).getByText("Explained")).toBeTruthy(); // the finding's disposition, in words
    expect(within(items).getByText("TRADER02")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Notes" }).textContent).toContain("The halt explains");
    await waitFor(() => expect(screen.getByRole("region", { name: "Change log" }).textContent).toContain("set a disposition"));
  });

  it("opens a case, adds a note and removes an item (kept, marked)", async () => {
    const stub = api({
      [`POST /api/v1/audit/cases`]: { ...CASE, case_id: "c-1111111111111111", title: "New", items: [], notes: [] },
      [`POST /api/v1/audit/cases/${CASE.case_id}/notes`]: example(`/api/v1/audit/cases/{case_id}/notes`, "post"),
      [`DELETE /api/v1/audit/cases/${CASE.case_id}/items/i-c4e8a1f07d3b9562`]: CASE,
    });
    renderApp(`/investigations?case=${CASE.case_id}`);
    fireEvent.change(await screen.findByLabelText("Add a note"), { target: { value: "Looked at the halt." } });
    fireEvent.click(screen.getByRole("button", { name: "Add note" }));
    await waitFor(() => expect(stub.calls(`/api/v1/audit/cases/${CASE.case_id}/notes`)[0]?.body).toEqual({ body: "Looked at the halt." }));  // prettier-ignore
    fireEvent.click(screen.getByRole("button", { name: "Remove gateway TRADER02" }));
    await waitFor(() => expect(stub.calls(`/api/v1/audit/cases/${CASE.case_id}/items/i-c4e8a1f07d3b9562`)[0]?.method).toBe("DELETE"));  // prettier-ignore
    const form = screen.getByRole("form", { name: "New case" });
    fireEvent.change(within(form).getByLabelText("Title"), { target: { value: "New" } });
    fireEvent.change(within(form).getByLabelText("Question"), { target: { value: "Why?" } });
    fireEvent.click(within(form).getByRole("button", { name: "Open case" }));
    await waitFor(() => expect(stub.calls("/api/v1/audit/cases").find((r) => r.method === "POST")?.body).toEqual({ title: "New", question: "Why?" }));  // prettier-ignore
    await waitFor(() => expect(screen.getByTestId("location").textContent).toContain("case=c-1111111111111111"));
  });
});

describe("a finding's disposition on its card", () => {
  it("shows the state in words, the history, and sets a new one with its reason", async () => {
    const card = example<{ finding: Record<string, unknown> }>("/api/v1/audit/findings/{pos}");
    const ref = String(card.finding.ref ?? "replay:ESEQ_GAP:audit.log:152");
    card.finding.ref = ref;
    const stub = api({
      "/api/v1/audit/findings": example("/api/v1/audit/findings"),
      "/api/v1/audit/findings/0": card,
      "/api/v1/audit/dispositions": example("/api/v1/audit/dispositions"),
      "POST /api/v1/audit/dispositions": example("/api/v1/audit/dispositions", "post"),
    });
    renderApp("/findings?finding=0");
    const review = await screen.findByRole("region", { name: "Review" });
    await waitFor(() => expect(review.textContent).toContain("State: Explained"));
    expect(within(review).getByRole("list", { name: "Disposition history" }).textContent).toContain("In review");
    const save = within(review).getByRole("button", { name: "Set disposition" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true); // a reason is required
    fireEvent.change(within(review).getByLabelText("New state"), { target: { value: "escalated" } });
    fireEvent.change(within(review).getByLabelText("Reason (required)"), { target: { value: "Recurs." } });
    fireEvent.click(save);
    await waitFor(() => expect(stub.calls("/api/v1/audit/dispositions").find((r) => r.method === "POST")?.body).toEqual({ snapshot_id: SID, subject: { kind: "finding", ref }, state: "escalated", reason: "Recurs." }));  // prettier-ignore
  });
});

describe("the basket to a case", () => {
  it("adds every item, a finding by its stable reference", async () => {
    const card = example<{ finding: Record<string, unknown> }>("/api/v1/audit/findings/{pos}");
    card.finding.ref = "replay:ESEQ_GAP:audit.log:152";
    const stub = api({
      "/api/v1/audit/findings/3": card,
      [`POST /api/v1/audit/cases/${CASE.case_id}/items`]: example("/api/v1/audit/cases/{case_id}/items", "post"),
    });
    useBasketStore.setState({
      open: true,
      items: [
        { kind: "finding", ref: "3", label: "ESEQ_GAP", link: "/findings?finding=3", snapshotId: SID, collectionId: "world", generation: 1 },
        { kind: "gateway", ref: "TRADER02", label: "TRADER02", link: "/participants/TRADER02", snapshotId: SID, collectionId: "world", generation: 1 },
      ],
    });
    renderApp("/overview");
    const panel = await screen.findByRole("region", { name: "Add to case" });
    fireEvent.click(within(panel).getByRole("button", { name: "Add the basket (2)" }));
    await screen.findByText("2 item(s) added to the case.");
    expect(stub.calls(`/api/v1/audit/cases/${CASE.case_id}/items`).map((r) => r.body)).toEqual([
      { snapshot_id: SID, kind: "finding", ref: "replay:ESEQ_GAP:audit.log:152" },
      { snapshot_id: SID, kind: "gateway", ref: "TRADER02" },
    ]);
  });
});
