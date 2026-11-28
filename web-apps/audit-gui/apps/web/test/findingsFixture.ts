/** The Findings workspace's API, from the contract's examples (AG13 tests). */
import type { FindingCardT, FindingPageT } from "@/api/schemas";
import { example, snapshotExample, stubApi, type ApiStub } from "./helpers";

const SID = "s-3f1c9a07be52d4e6a810";

export function page(): FindingPageT {
  return example<FindingPageT>("/api/v1/audit/findings");
}

export function card(): FindingCardT {
  return example<FindingCardT>("/api/v1/audit/findings/{pos}");
}

export function findingsApi(extra: Record<string, unknown> = {}): ApiStub {
  const c = card();
  const p = page();
  return stubApi({
    "/api/v1/audit/collections": example("/api/v1/audit/collections"),
    [`/api/v1/audit/snapshots/${SID}`]: snapshotExample(),
    "/api/v1/audit/findings": p,
    ...Object.fromEntries(
      p.findings.map((f) => [`/api/v1/audit/findings/${f.pos}`, { ...c, finding: f, episode: f.episode === null ? null : c.episode }]),
    ),
    [`/api/v1/audit/episodes/${c.episode!.id}`]: {
      ...example<Record<string, unknown>>("/api/v1/audit/episodes/{episode_id}"),
      episode: c.episode,
    },
    ...extra,
  });
}

