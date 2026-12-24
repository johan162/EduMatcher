"""The Audit GUI's read routes: ``/api/v1/audit`` (ADMIN only).

Evidence collections are configured on the server and named by id; a client
pins one as a snapshot and reads everything through that snapshot, so pages,
stories and findings never drift onto later evidence (design §7.2). Nothing
here writes to the audit trail or accepts a path.

The work is :mod:`edumatcher.audit.service.session`'s, on a worker thread.
Failures are never empty successes: an unknown id is 404, missing or changed
evidence 503 (``AUDIT_SOURCE_UNAVAILABLE``), and an analysis the evidence
cannot support 409 (``CAPABILITY_UNAVAILABLE``), each with a stable
``reason``.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Annotated, Any, Literal, NoReturn, TypeVar
from pathlib import Path as FsPath
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    status,
)
from fastapi.responses import FileResponse

from edumatcher.api_gateway import openapi_docs as docs
from edumatcher.api_gateway.responses import (
    AuditBehaviour,
    AuditCase,
    AuditCaseItem,
    AuditCaseItemRequest,
    AuditCaseNote,
    AuditCaseNoteRequest,
    AuditCaseRequest,
    AuditCases,
    AuditCaseUpdate,
    AuditDisposition,
    AuditDispositionHistory,
    AuditDispositionRequest,
    AuditDispositions,
    AuditReviewLog,
    AuditAnalysis,
    AuditAnalyzeRequest,
    AuditCollections,
    AuditContext,
    AuditCoverage,
    AuditParticipantDetail,
    AuditParticipants,
    AuditSummary,
    AuditSymbols,
    AuditEpisodeDetail,
    AuditEpisodePage,
    AuditGraph,
    AuditEventPage,
    AuditActivityStrip,
    AuditBookAt,
    AuditFindingCard,
    AuditFlows,
    AuditFrames,
    AuditFindingPage,
    AuditHeatmap,
    AuditJob,
    AuditJobRequest,
    AuditResult,
    AuditLifelines,
    AuditQuality,
    AuditSnapshot,
    AuditSnapshotRequest,
    AuditStory,
)
from edumatcher.api_gateway.routing import ContractRoute
from edumatcher.api_gateway.sessions import Session, auth, require_admin
from edumatcher.audit.service import exports, reproduce
from edumatcher.audit.service.capabilities import Capability, Reason
from edumatcher.audit.service import flows as flows_model
from edumatcher.audit.service import metrics, simcontext
from edumatcher.audit.service.filters import (
    EPISODES,
    EVENTS,
    FINDINGS,
    LIFELINES,
    MAX_TEXT,
    Filter,
    FilterError,
)
from edumatcher.audit.service.filters import parse as parse_filter
from edumatcher.audit.service.findings import BEHAVIOUR, LANES
from edumatcher.audit.service.market import MAX_BINS
from edumatcher.audit.service.session import (
    GRAPH_DEPTH,
    GRAPH_MAX_DEPTH,
    TooManyRecords,
    raw_scope,
)
from edumatcher.audit.service.session import (
    AmbiguousId,
    AmbiguousRun,
    AuditService,
    CapabilityUnavailable,
    EmptyWindow,
    GenerationExpired,
    NotPrepared,
    SnapshotUnavailable,
    UnknownJob,
    UnknownCollection,
    UnknownEntity,
)
from edumatcher.audit.service.review import CaseClosed, UnknownCase, UnknownItem
from edumatcher.audit.service.detectors import registry as detector_registry
from edumatcher.audit.service.detectors.profiles import ProfileError
from edumatcher.audit.service.detectors.profiles import load as load_profile
from edumatcher.audit.service.detectors.sweep import derived as swept_profile
from edumatcher.audit.service.jobs import (
    DEBRIEF,
    EXPORT,
    PREPARE,
    QUEUE,
    SCAN,
    SUCCEEDED,
    THRESHOLD_SWEEP,
    Job,
)
from edumatcher.audit.service.rows import ns_as_strings
from edumatcher.audit.service.snapshot import SnapshotDescriptor

router = APIRouter(prefix="/api/v1/audit", tags=["audit"], route_class=ContractRoute)

_T = TypeVar("_T")

#: Page sizes (design §8.1).
_DEFAULT_LIMIT = 100
_MAX_LIMIT = 1000


def _q_param(target: str) -> Any:
    return Query(
        max_length=MAX_TEXT,
        description="A typed filter (the filter grammar of the REST chapter), "
        f"e.g. {_Q_EXAMPLES[target]}; this route's own filter parameters join it.",
    )


_Q_EXAMPLES = {
    EPISODES: "`kind:order gateway:TRADER02 end:cancel.owner phase:continuous`",
    EVENTS: "`gateway:TRADER01 topic:trade. time>=2026-06-15T07:00:00Z`",
    FINDINGS: "`lane:evidence severity>=warn`",
    LIFELINES: "`gateway:GW3 end:cancel.owner lifetime<500ms phase:continuous`",
}

_SnapshotId = Annotated[
    str,
    Query(
        min_length=1,
        max_length=64,
        description="The snapshot every read is pinned to (`POST /audit/snapshots`).",
    ),
]
_Limit = Annotated[
    int,
    Query(ge=1, le=_MAX_LIMIT, description=f"Rows per page (1-{_MAX_LIMIT})."),
]
_After = Annotated[
    str | None,
    Query(
        max_length=200,
        description="The previous page's `next_cursor`, with the same snapshot "
        "and filters.",
    ),
]
_Symbol = Annotated[
    str | None,
    Query(min_length=1, max_length=64, description="Records of this symbol."),
]
_MarketSymbol = Annotated[
    str, Path(min_length=1, max_length=64, description="The symbol.")
]
_From = Annotated[
    int | None,
    Query(
        alias="from",
        ge=0,
        description="Window start, epoch nanoseconds on the receipt clock "
        "(default: the snapshot's first record).",
    ),
]
_To = Annotated[
    int | None,
    Query(
        ge=0,
        description="Window end, exclusive (default: just after the snapshot's "
        "last record).",
    ),
]


# ---------------------------------------------------------------------------
# Plumbing
# ---------------------------------------------------------------------------


def _service(request: Request) -> AuditService:
    service: AuditService = request.app.state.audit
    return service


def _error(code: int, body: dict[str, Any]) -> HTTPException:
    return HTTPException(status_code=code, detail={"error": body})


def _snapshot_error(exc: SnapshotUnavailable) -> HTTPException:
    if exc.reason is Reason.UNKNOWN_SNAPSHOT:
        return _error(404, {"code": "UNKNOWN_SNAPSHOT", "message": str(exc)})
    return _error(
        503,
        {
            "code": "AUDIT_SOURCE_UNAVAILABLE",
            "message": str(exc),
            "reason": exc.reason.value,
        },
    )


def _capability_error(exc: CapabilityUnavailable) -> HTTPException:
    return _error(
        409,
        {
            "code": "CAPABILITY_UNAVAILABLE",
            "message": str(exc),
            "reason": exc.reason.value,
        },
    )


async def _in_snapshot(work: Callable[[], _T]) -> _T:
    """*work*, which reads a snapshot's read models, on a worker thread: an
    unknown snapshot is 404, missing or changed evidence 503, and as
    :func:`_in_generation`."""
    try:
        return await _in_generation(work)
    except SnapshotUnavailable as exc:
        raise _snapshot_error(exc) from exc


async def _in_generation(work: Callable[[], _T]) -> _T:
    """*work* on a worker thread: read models not yet built are 409
    ``NOT_PREPARED`` (with the job), a removed generation 409
    ``GENERATION_EXPIRED``."""
    try:
        return await asyncio.to_thread(work)
    except NotPrepared as exc:
        raise _error(
            409, {"code": "NOT_PREPARED", "message": str(exc), "job_id": exc.job.job_id}
        ) from exc
    except GenerationExpired as exc:
        raise _error(
            409,
            {
                "code": "GENERATION_EXPIRED",
                "message": str(exc),
                "generation": exc.generation,
            },
        ) from exc


async def _analysing(work: Callable[[], _T]) -> _T:
    """:func:`_in_snapshot`, for an analysis the evidence may not support:
    409 with the capability's reason."""
    try:
        return await _in_snapshot(work)
    except CapabilityUnavailable as exc:
        raise _capability_error(exc) from exc


def _invalid(field: str, message: str) -> NoReturn:
    raise _error(
        status.HTTP_400_BAD_REQUEST,
        {"code": "VALIDATION", "message": message, "field": field},
    )


def _filter(
    target: str, text: str | None, params: list[tuple[str, str, str | None]]
) -> Filter:
    """*text* and the route's own filter parameters as one canonical filter;
    ``400 VALIDATION`` (``field: "q"``, the clause, suggestions) when it does
    not parse."""
    extra = [(field, op, value) for field, op, value in params if value is not None]
    try:
        return parse_filter(target, text, extra)
    except FilterError as exc:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            {
                "code": "VALIDATION",
                "message": str(exc),
                "field": "q",
                "clause": exc.clause,
                "suggestions": exc.suggestions,
                "term": exc.term,
            },
        ) from exc


def _encode_cursor(
    snapshot_id: str, digest: str, position: int, generation: int
) -> str:
    raw = json.dumps([snapshot_id, digest, position, generation]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str, snapshot_id: str, digest: str) -> tuple[int, int]:
    """The position and read-model generation *cursor* continues from (a
    rebuild never moves a listing); ``400`` when it was issued for another
    snapshot or other filters, or is not a cursor at all."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        sid, dig, position, generation = json.loads(raw)
    except binascii.Error, UnicodeDecodeError, ValueError, TypeError:
        _invalid("after", "Invalid cursor; pass back `next_cursor`")
    if (
        sid != snapshot_id
        or dig != digest
        or not isinstance(position, int)
        or not isinstance(generation, int)
    ):
        _invalid("after", "This cursor belongs to another snapshot or other filters")
    if position < 0 or generation < 1:
        _invalid("after", "Invalid cursor; pass back `next_cursor`")
    return position, generation


def _job_body(job: Job) -> dict[str, Any]:
    progress = job.progress
    beat = job.heartbeat_at
    return {
        "job_id": job.job_id,
        "kind": job.kind,
        "snapshot_id": job.snapshot_id,
        "options": job.options,
        "state": job.state,
        "stage": job.stage,
        "progress": {"done": progress[0], "total": progress[1]} if progress else None,
        "heartbeat_at": (
            datetime.fromtimestamp(beat, timezone.utc).isoformat(
                timespec="milliseconds"
            )
            if beat is not None
            else None
        ),
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "reason": job.reason,
        "detail": job.detail,
        "result_id": job.job_id if job.state == SUCCEEDED else None,
    }


def _snapshot_body(
    d: SnapshotDescriptor, generation: int | None, prepare: Job | None
) -> dict[str, Any]:
    return {
        "snapshot_id": d.snapshot_id,
        "generation": generation,
        "prepare": _job_body(prepare) if prepare is not None else None,
        "collection_id": d.collection_id,
        "created_at": d.created_at,
        "entries": d.entries,
        "first_ts": d.first_ts,
        "last_ts": d.last_ts,
        "files": [{**asdict(f), "torn_bytes": f.torn_bytes} for f in d.files],
        "runs": [asdict(r) for r in d.runs],
        "capabilities": {
            cap.value: {
                "available": s.available,
                "reason": s.reason.value if s.reason else None,
                "detail": s.detail,
            }
            for cap, s in d.capabilities.items()
        },
        "manifest": asdict(d.manifest),
        "symbols": [asdict(s) for s in d.symbols],
        "days": [asdict(day) for day in d.days],
        "gaps": [asdict(g) for g in d.gaps],
        "eligibility": {k: asdict(v) for k, v in (d.eligibility or {}).items()},
        "sim_context": ns_as_strings(asdict(d.sim_context)) if d.sim_context else None,
        "forensics": (
            {
                **asdict(d.forensics),
                "inputs_match": d.forensics.inputs_match,
            }
            if d.forensics
            else None
        ),
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get(
    "/collections",
    response_model=AuditCollections,
    summary="Audit evidence collections",
    responses=docs.merge(
        docs.ok(docs.AUDIT_COLLECTIONS, "The configured collections, by id."),
        docs.errors(*docs.TRADING_KEY, "ROLE_DENIED"),
    ),
)
async def audit_collections(
    request: Request, session: Annotated[Session, Depends(auth)]
) -> dict[str, Any]:
    """The evidence collections this gateway is configured to read, by id.

    Paths stay on the server: a client names a collection by its id.
    `available` is false, with `reason`, when its directory cannot be read.
    """
    await require_admin(request, session)
    service = _service(request)

    def work() -> list[dict[str, Any]]:
        rows = []
        for collection in service.collections.values():
            available, reason, files = service.availability(collection)
            rows.append(
                {
                    "id": collection.id,
                    "available": available,
                    "reason": reason.value if reason else None,
                    "files": files,
                }
            )
        return rows

    rows = await asyncio.to_thread(work)
    return {"collections": rows, "count": len(rows)}


@router.post(
    "/snapshots",
    response_model=AuditSnapshot,
    status_code=status.HTTP_201_CREATED,
    summary="Pin a collection as a snapshot",
    responses=docs.merge(
        docs.ok(docs.AUDIT_SNAPSHOT, "The snapshot's descriptor.", 201),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_COLLECTION",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def create_audit_snapshot(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    body: Annotated[AuditSnapshotRequest, Body()],
) -> dict[str, Any]:
    """Pin a collection as it is now: every file's size and hash, the active
    file's complete lines, the runs and what the evidence can support; and
    queue its `prepare` job (`prepare`), which builds the read models every
    other read needs. `generation` is null until that job has published.

    Pinning an unchanged collection again returns the same snapshot. Pinning
    is synchronous: a large trail takes seconds (about 90,000 records/s).
    """
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[SnapshotDescriptor, int | None, Job | None]:
        descriptor, job = service.create(body.collection_id)
        return descriptor, service.generation(descriptor.snapshot_id), job

    try:
        descriptor, generation, prepare = await asyncio.to_thread(work)
    except UnknownCollection as exc:
        raise _error(404, {"code": "UNKNOWN_COLLECTION", "message": str(exc)}) from exc
    except SnapshotUnavailable as exc:
        raise _error(
            503,
            {
                "code": "AUDIT_SOURCE_UNAVAILABLE",
                "message": str(exc),
                "reason": exc.reason.value,
            },
        ) from exc
    return _snapshot_body(descriptor, generation, prepare)


@router.get(
    "/snapshots/{snapshot_id}",
    response_model=AuditSnapshot,
    summary="Snapshot descriptor and capabilities",
    responses=docs.merge(
        docs.ok(docs.AUDIT_SNAPSHOT, "The snapshot's descriptor."),
        docs.errors(*docs.TRADING_KEY, "ROLE_DENIED", "VALIDATION", "UNKNOWN_SNAPSHOT"),
    ),
)
async def audit_snapshot(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: Annotated[
        str, Path(max_length=64, description="The snapshot, as `POST` returned it.")
    ],
) -> dict[str, Any]:
    """What a snapshot pinned (files, sizes, hashes, cutoffs, runs, extent)
    and, per analysis, whether its evidence supports it and why not; its
    published read-model `generation` and its latest `prepare` job."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[SnapshotDescriptor, int | None, Job | None]:
        return (
            service.descriptor(snapshot_id),
            service.generation(snapshot_id),
            service.jobs.latest(PREPARE, snapshot_id),
        )

    try:
        descriptor, generation, prepare = await asyncio.to_thread(work)
    except SnapshotUnavailable as exc:
        raise _error(404, {"code": "UNKNOWN_SNAPSHOT", "message": str(exc)}) from exc
    return _snapshot_body(descriptor, generation, prepare)


def _coverage_body(c: dict[str, Any]) -> dict[str, Any]:
    integrity, coverage, index = c["integrity"], c["coverage"], c["index"]
    return {
        **c,
        "integrity": {
            **integrity,
            "manifest": asdict(integrity["manifest"]),
            "files": [{**asdict(f), "torn_bytes": f.torn_bytes} for f in integrity["files"]],  # fmt: skip
            "days": [asdict(day) for day in integrity["days"]],
        },
        "coverage": {
            **coverage,
            "runs": [asdict(r) for r in coverage["runs"]],
            "gaps": [asdict(g) for g in coverage["gaps"]],
        },
        "eligibility": {k: asdict(v) for k, v in c["eligibility"].items()},
        "index": {
            **index,
            "prepare": _job_body(index["prepare"]) if index["prepare"] else None,
        },
    }


@router.get(
    "/snapshots/{snapshot_id}/coverage",
    response_model=AuditCoverage,
    summary="Integrity & Coverage",
    responses=docs.merge(
        docs.ok(docs.AUDIT_COVERAGE, "The four kinds of confidence, separately."),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
        ),
    ),
)
async def audit_coverage(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: Annotated[
        str, Path(max_length=64, description="The snapshot, as `POST` returned it.")
    ],
    generation: Annotated[
        int | None,
        Query(
            ge=1,
            description="The read-model generation a view opened on (default: the "
            "current one); a rebuild never moves a view that names its own.",
        ),
    ] = None,
) -> dict[str, Any]:
    """What can be trusted in a snapshot, as four separate kinds of
    confidence (design §2.2) that no single verdict stands in for:

    - `integrity`: the manifest's chain and content, whether its head is
      anchored (it never is yet: `checked_unanchored`, not verified), the
      pinned files, the days, the retained files now (`sources`) and the
      latest `verify` job; `failed` when any of them failed;
    - `coverage`: extent, runs, the gap map (with each gap's scope, unknown
      when a lost message's topic never spoke again), a torn tail, and the
      replay's evidence findings per code;
    - `links`: link confidence, as the replay states it;
    - `behaviour`: R2's, not available.

    Also: clock warnings, re-run and queue eligibility (each prerequisite,
    and the earliest missing), and the read model that answered (`index`:
    what built it, whether it is stale). A changed or missing retained file
    is reported in `integrity.sources`, never raised: this is the view that
    has to show it.
    """
    await require_admin(request, session)
    service = _service(request)

    def work() -> dict[str, Any]:
        return service.coverage(snapshot_id, generation)

    try:
        body = _coverage_body(await _in_generation(work))
    except SnapshotUnavailable as exc:  # only an unknown one: sources are reported
        raise _error(404, {"code": "UNKNOWN_SNAPSHOT", "message": str(exc)}) from exc
    return {
        "snapshot_id": snapshot_id,
        **body,
        "reproduce": reproduce.block(
            request.url.path,
            [("generation", body["generation"])],
            reason=reproduce.NO_COVERAGE_CLI,
        ),
    }


@router.get(
    "/events",
    response_model=AuditEventPage,
    summary="Audit records, canonically ordered",
    responses=docs.merge(
        docs.ok(docs.AUDIT_EVENTS, "One page of records, in canonical order."),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_events(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    topic: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=64,
            description="Topic prefix, e.g. `trade.executed`.",
        ),
    ] = None,
    symbol: _Symbol = None,
    gateway: Annotated[
        str | None,
        Query(min_length=1, max_length=32, description="Records of this gateway."),
    ] = None,
    order_id: Annotated[
        str | None,
        Query(min_length=1, max_length=64, description="Records naming this order."),
    ] = None,
    q: Annotated[str | None, _q_param(EVENTS)] = None,
    limit: _Limit = _DEFAULT_LIMIT,
    after: _After = None,
) -> dict[str, Any]:
    """The snapshot's records in canonical order (engine run, then its
    sequence), each with both clocks' raw values, every price with its
    recorded scale, and the file and line it was read from.

    `topic`, `symbol`, `gateway` and `order_id` are clauses of the same
    filter as `q`; `filter` returns it parsed. `gateway` matches a record's
    actor, gateway id, and a trade's buyer and seller. `total` counts every
    match (`exact`, or `lower_bound` beyond 10,000). Nanosecond times are
    decimal strings. Paging is by `next_cursor`, which is valid only for the
    same snapshot and filter.
    """
    await require_admin(request, session)
    service = _service(request)
    flt = _filter(
        EVENTS,
        q,
        [
            ("topic", ":", topic),
            ("symbol", ":", symbol),
            ("gateway", ":", gateway),
            ("order", ":", order_id),
        ],
    )
    start, generation = (
        _decode_cursor(after, snapshot_id, flt.digest()) if after else (0, None)
    )

    def work() -> tuple[list[dict[str, Any]], int | None, int, dict[str, Any]]:
        view = service.view(snapshot_id, generation)
        rows, resume = view.events(flt, start, limit)
        return rows, resume, view.generation, view.count(flt)

    rows, resume, used, total = await _in_snapshot(work)
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "filter": flt.body(),
        "total": total,
        "events": rows,
        "count": len(rows),
        "has_more": resume is not None,
        "next_cursor": (
            _encode_cursor(snapshot_id, flt.digest(), resume, used)
            if resume is not None
            else None
        ),
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("q", flt.text), ("limit", limit), ("after", after)],  # fmt: skip
            reason=reproduce.NO_EVENTS_CLI,
        ),
    }


@router.get(
    "/stories/{entity_kind}/{entity_id}",
    response_model=AuditStory,
    summary="An entity's story",
    responses=docs.merge(
        docs.ok(docs.AUDIT_STORY, "The episodes, beats, links and findings."),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "UNKNOWN_ENTITY",
            "AMBIGUOUS_ID",
            "AMBIGUOUS_RUN",
            "CAPABILITY_UNAVAILABLE",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_story(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    entity_kind: Annotated[
        Literal["order", "trade", "quote", "oco", "combo", "command"],
        Path(description="What the id names."),
    ],
    entity_id: Annotated[
        str,
        Path(
            min_length=1,
            max_length=64,
            description="Order, trade, quote, OCO or combo id, or command id; "
            "an unambiguous prefix is accepted.",
        ),
    ],
    snapshot_id: _SnapshotId,
    run_id: Annotated[
        int | None,
        Query(
            ge=0,
            description="The engine run (`run` of `/events`), when the id "
            "appears in several.",
        ),
    ] = None,
    depth: Annotated[
        int, Query(ge=0, le=3, description="Links to follow from the entity (0-3).")
    ] = 2,
) -> dict[str, Any]:
    """pm-audit-replay's story of one order, trade, quote, OCO, combo or
    command: its episodes and those within `depth` links, each fact narrated,
    each link with its confidence (`RECORDED` ... `HEURISTIC`), and the
    findings on them in their lanes.

    A prefix of several ids is `409 AMBIGUOUS_ID` with the ids it matches
    (`matches`, `more`), never the first; `entity_id` is the id in full. A
    story never crosses into another engine run: an id a restart reused is
    `409 AMBIGUOUS_RUN` until `run_id` names one.
    """
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[str, dict[str, list[dict[str, Any]]], str]:
        view = service.view(snapshot_id)
        anchor, story = view.story(entity_kind, entity_id, run_id, depth)
        return anchor, story, view.descriptor.collection_id

    try:
        anchor, story, collection_id = await _analysing(work)
    except UnknownEntity as exc:
        raise _error(404, {"code": "UNKNOWN_ENTITY", "message": str(exc)}) from exc
    except AmbiguousId as exc:
        raise _error(
            409,
            {
                "code": "AMBIGUOUS_ID",
                "message": str(exc),
                "matches": exc.matches,
                "more": exc.more,
            },
        ) from exc
    except AmbiguousRun as exc:
        raise _error(
            409, {"code": "AMBIGUOUS_RUN", "message": str(exc), "runs": exc.runs}
        ) from exc
    cli, reason = reproduce.story_cli(
        collection_id, snapshot_id, entity_kind, anchor, depth, run_id
    )
    return {
        "snapshot_id": snapshot_id,
        "entity_kind": entity_kind,
        "entity_id": anchor,
        "run_id": run_id,
        "depth": depth,
        **story,
        "reproduce": reproduce.block(
            f"{router.prefix}/stories/{entity_kind}/{quote(anchor, safe='')}",
            [("snapshot_id", snapshot_id), ("run_id", run_id), ("depth", depth)],
            cli,
            reason,
        ),
    }


@router.get(
    "/findings",
    response_model=AuditFindingPage,
    summary="Findings by lane",
    responses=docs.merge(
        docs.ok(docs.AUDIT_FINDINGS, "One page of findings, worst first."),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "CAPABILITY_UNAVAILABLE",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_findings(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    lane: Annotated[
        Literal["evidence", "consistency", "operations", "behaviour"] | None,
        Query(description="Only this lane."),
    ] = None,
    severity: Annotated[
        Literal["info", "warn", "error"] | None,
        Query(description="At this severity or worse (`severity>=`)."),
    ] = None,
    code: Annotated[
        str | None, Query(min_length=1, max_length=64, description="Only this code.")
    ] = None,
    q: Annotated[str | None, _q_param(FINDINGS)] = None,
    limit: _Limit = _DEFAULT_LIMIT,
    after: _After = None,
) -> dict[str, Any]:
    """The replay's findings in separate lanes (design §4.1): `evidence`
    (the trail is incomplete here), `consistency` (recorded facts break an
    exchange invariant), `operations` (participants, configuration,
    infrastructure). The `behaviour` lane counts the latest succeeded
    `scan`'s candidate groups (`NO_SCAN` without one, never zero); its
    candidates are read with `GET /behaviour`, and `lane=behaviour` here is
    a 400. Codes and severities are the replay's own;
    window-edge findings keep their `info` severity.

    An attached `pm-sim-forensics` report whose audit inputs match the
    snapshot adds its FAIL (`error`), ERROR (`warn`) and SKIPPED (`info`)
    checks to the consistency lane as `code: SIM_FORENSICS` rows with the
    check, its samples and data scope; PASS and INFO are only counted in
    `forensics.statuses`. A report on other inputs is not merged
    (`forensics.reason: DIFFERENT_INPUTS`).

    `lane`, `severity` and `code` are clauses of the same filter as `q`;
    `lanes` counts every finding whatever the filter, `total` the matches.
    """
    await require_admin(request, session)
    service = _service(request)
    flt = _filter(
        FINDINGS,
        q,
        [("lane", ":", lane), ("severity", ">=", severity), ("code", ":", code)],
    )
    digest = flt.digest()
    start, generation = (
        _decode_cursor(after, snapshot_id, digest) if after else (0, None)
    )
    if any(c.field == "lane" and BEHAVIOUR in c.values for c in flt.clauses):
        _invalid("lane", "Behavioural candidates are a scan's, not the replay's findings: read `GET /behaviour`")  # fmt: skip

    def work() -> tuple[
        list[dict[str, Any]],
        dict[str, dict[str, Any]],
        dict[str, Any],
        int,
        SnapshotDescriptor,
        dict[str, Any],
    ]:
        replay = service.view(snapshot_id, generation)
        everything = replay.findings()
        attached = replay.descriptor.capabilities[Capability.FORENSICS]
        report = replay.descriptor.forensics
        summary = {
            "available": attached.available,
            "reason": attached.reason.value if attached.reason else None,
            "detail": attached.detail,
            "statuses": report.statuses if report else None,
        }
        lanes: dict[str, dict[str, Any]] = {
            name: {"available": True, "reason": None, "count": 0}
            for name in LANES
            if name != BEHAVIOUR
        }
        lanes[BEHAVIOUR] = service.behaviour_lane(snapshot_id)
        chosen = []
        for row in everything:
            lanes[row["lane"]]["count"] += 1
            attrs = {
                "lane": row["lane"],
                "severity": row["severity"],
                "code": row["code"],
                "origin": row["origin"],
                "kind": row.get("episode_kind"),
                "symbol": row.get("symbol"),
                "gateway": row.get("gateway"),
            }
            if flt.test(attrs):
                chosen.append(row)
        return (
            chosen,
            lanes,
            summary,
            replay.generation,
            replay.descriptor,
            replay.rules(),
        )

    chosen, lanes, summary, used, descriptor, rules = await _analysing(work)
    page = chosen[start : start + limit]
    more = start + limit < len(chosen)
    cli, reason = reproduce.findings_cli(
        descriptor.collection_id, flt, bool(summary["available"])
    )
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "filter": flt.body(),
        "total": {"value": len(chosen), "qualifier": "exact"},
        "rules": rules,
        "lanes": lanes,
        "forensics": summary,
        "findings": page,
        "count": len(page),
        "has_more": more,
        "next_cursor": (
            _encode_cursor(snapshot_id, digest, start + limit, used) if more else None
        ),
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("q", flt.text), ("limit", limit), ("after", after)],  # fmt: skip
            cli,
            reason,
        ),
    }


@router.get(
    "/findings/{pos}",
    response_model=AuditFindingCard,
    summary="A finding's evidence card",
    responses=docs.merge(
        docs.ok(docs.AUDIT_FINDING_CARD, "The finding and its evidence card."),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "UNKNOWN_ENTITY",
            "CAPABILITY_UNAVAILABLE",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_finding_card(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    pos: Annotated[int, Path(ge=0, description="The finding (`pos` on `/findings`).")],  # fmt: skip
    snapshot_id: _SnapshotId,
    generation: Annotated[
        int | None,
        Query(ge=1, description="The read-model generation `pos` was read in (default: the current one)."),  # fmt: skip
    ] = None,
) -> dict[str, Any]:
    """One finding (design §9.6) and its evidence card: the claim in plain
    language, what it does not establish, the strongest counter-explanations
    (for a consistency finding on a snapshot with engine-wide gaps, those
    first), the rule (code, lane, severity, what it measured, the detection
    settings and rules version; an imported check's own record), and the
    episode (its summary and weakest link) and source lines behind it.

    `pos` is the finding's place in the snapshot's ordered list, stable
    within a generation; name the generation to keep a link to it."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id, generation)
        return view.finding_card(pos), view.generation

    try:
        body, used = await _analysing(work)
    except UnknownEntity as exc:
        raise _error(404, {"code": "UNKNOWN_ENTITY", "message": str(exc)}) from exc
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        **body,
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("generation", used)],
            reason=reproduce.NO_EXPLORER_CLI,
        ),
    }


def _unknown_symbol(exc: UnknownEntity) -> HTTPException:
    return _error(404, {"code": "UNKNOWN_ENTITY", "message": str(exc)})


@router.get(
    "/market/{symbol}/heatmap",
    response_model=AuditHeatmap,
    summary="Depth heatmap",
    responses=docs.merge(
        docs.ok(docs.AUDIT_HEATMAP, "Displayed depth per price level and time bin."),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "UNKNOWN_ENTITY",
            "CAPABILITY_UNAVAILABLE",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_heatmap(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    symbol: _MarketSymbol,
    snapshot_id: _SnapshotId,
    start: _From = None,
    to: _To = None,
    bins: Annotated[
        int,
        Query(
            ge=1,
            le=MAX_BINS,
            description=f"Time bins wanted (1-{MAX_BINS}); never finer than the "
            "median observation interval.",
        ),
    ] = 300,
) -> dict[str, Any]:
    """Displayed quantity per price level (integer ticks) and time bin, from
    the recorded `book.<symbol>` observations only.

    An observation is valid until the next one, a phase change, an uncross
    of the symbol, lost records or the end of its engine run, and is never
    interpolated. A cell
    weights each observation by the time it covered in the bin. `masks`
    marks lost records (`gap`: no cells) and halts (`halt`: the observed
    book keeps its cells). `cadence` is measured over the whole snapshot.
    `phases` starts from the engine's STARTUP checkpoint. Times are on the
    receipt clock.
    """
    await require_admin(request, session)
    service = _service(request)

    def work() -> dict[str, Any]:
        return service.view(snapshot_id).heatmap(symbol, start, to, bins)

    try:
        body = await _analysing(work)
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
    except EmptyWindow as exc:
        _invalid("to", str(exc))
    return {
        "snapshot_id": snapshot_id,
        "symbol": symbol,
        **body,
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("from", start), ("to", to), ("bins", bins)],
            reason=reproduce.NO_MARKET_CLI,
        ),
    }


@router.get(
    "/market/{symbol}/lifelines",
    response_model=AuditLifelines,
    summary="Order lifelines",
    responses=docs.merge(
        docs.ok(docs.AUDIT_LIFELINES, "Each order's life on the book, in segments."),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "UNKNOWN_ENTITY",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_lifelines(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    symbol: _MarketSymbol,
    snapshot_id: _SnapshotId,
    start: _From = None,
    to: _To = None,
    gateway: Annotated[
        str | None,
        Query(min_length=1, max_length=32, description="Only this gateway's orders."),
    ] = None,
    q: Annotated[str | None, _q_param(LIFELINES)] = None,
) -> dict[str, Any]:
    """Every order and quote leg of the symbol, per engine run, from its
    admission to its end (`filled`, `cancel.owner`, `cancel.system` with
    the engine's reason, `expired`, `open`, or `censored` where the window
    ends first), clipped to the window.

    Each segment is one price, displayed quantity and state; an amendment,
    fill, iceberg refill or stop trigger starts a new one. Over
    `segment_cap` segments the response holds per-level aggregates instead
    (`aggregated: true`). Times are on the receipt clock.

    `gateway` is a clause of the same filter as `q`. A filter tests each
    order as it really was (how it ended, how long it lived, the phase it
    was admitted in), whatever the window cuts; `total` counts the orders
    it passes.
    """
    await require_admin(request, session)
    service = _service(request)
    flt = _filter(LIFELINES, q, [("gateway", ":", gateway)])

    def work() -> dict[str, Any]:
        return service.view(snapshot_id).lifelines(symbol, start, to, flt)

    try:
        body = await _in_snapshot(work)
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
    except EmptyWindow as exc:
        _invalid("to", str(exc))
    return {
        "snapshot_id": snapshot_id,
        "symbol": symbol,
        "filter": flt.body(),
        **body,
        "reproduce": reproduce.block(
            request.url.path,
            [
                ("snapshot_id", snapshot_id),
                ("from", start),
                ("to", to),
                ("q", flt.text),
            ],
            reason=reproduce.NO_MARKET_CLI,
        ),
    }


# ---------------------------------------------------------------------------
# Explorer (design §9.3): episodes, their records, the causal graph, Pivot
# ---------------------------------------------------------------------------

_EPISODE_ERRORS = (
    *docs.TRADING_KEY,
    "ROLE_DENIED",
    "VALIDATION",
    "UNKNOWN_SNAPSHOT",
    "NOT_PREPARED",
    "GENERATION_EXPIRED",
    "AUDIT_SOURCE_UNAVAILABLE",
)


def _window(start: int | None, to: int | None) -> tuple[int | None, int | None]:
    if start is not None and to is not None and start >= to:
        _invalid("to", "`from` must be before `to`")
    return start, to


@router.get(
    "/episodes",
    response_model=AuditEpisodePage,
    summary="Episodes",
    responses=docs.merge(
        docs.ok(docs.AUDIT_EPISODES, "One page of episodes, in opening order."),
        docs.errors(*_EPISODE_ERRORS),
    ),
)
async def audit_episodes(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    q: Annotated[str | None, _q_param(EPISODES)] = None,
    start: _From = None,
    to: _To = None,
    limit: _Limit = _DEFAULT_LIMIT,
    after: _After = None,
) -> dict[str, Any]:
    """The replay's episodes in opening order, in its own kinds (order,
    trade, quote, OCO, combo, command, market phase, session, gateway,
    index, recovery, orphan): each with the replay's summary, outcome, its
    findings (count, worst), its weakest link, what in it the replay could
    not name (`unknown`), and for an order its lifeline's side, type, end,
    lifetime and phase at admission.

    With a window (`from`, `to`) the episodes overlapping it are listed,
    each as it was recorded: one the window cuts is `start_censored` or
    `end_censored` (one still open when the records end is always
    `end_censored`), never a lifecycle violation. `raw` is the
    `/audit/events` filter with the same scope, and the clauses raw
    records cannot have (`dropped`).
    """
    await require_admin(request, session)
    service = _service(request)
    flt = _filter(EPISODES, q, [])
    window = _window(start, to)
    digest = f"{flt.digest()}|{start}|{to}"
    pos, generation = _decode_cursor(after, snapshot_id, digest) if after else (0, None)

    def work() -> tuple[list[dict[str, Any]], int | None, dict[str, Any], int]:
        view = service.view(snapshot_id, generation)
        rows, resume, total = view.episodes(flt, pos, limit, window)
        return rows, resume, total, view.generation

    rows, resume, total, used = await _in_snapshot(work)
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "filter": flt.body(),
        "total": total,
        "window": {"from_ns": None if start is None else str(start), "to_ns": None if to is None else str(to)},  # fmt: skip
        "raw": raw_scope(flt, window),
        "episodes": rows,
        "count": len(rows),
        "has_more": resume is not None,
        "next_cursor": _encode_cursor(snapshot_id, digest, resume, used) if resume is not None else None,  # fmt: skip
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("q", flt.text), ("from", start), ("to", to), ("limit", limit), ("after", after)],  # fmt: skip
            reason=reproduce.NO_EXPLORER_CLI,
        ),
    }


@router.get(
    "/episodes/{episode_id}",
    response_model=AuditEpisodeDetail,
    summary="One episode and its records",
    responses=docs.merge(
        docs.ok(docs.AUDIT_EPISODE, "The episode, its findings and its records."),
        docs.errors(*_EPISODE_ERRORS, "UNKNOWN_ENTITY"),
    ),
)
async def audit_episode(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    episode_id: Annotated[int, Path(ge=0, description="The episode (`id` on `/episodes`).")],  # fmt: skip
    snapshot_id: _SnapshotId,
) -> dict[str, Any]:
    """One episode as `/episodes` lists it, its own findings (each in its
    lane, with its source line) and its records in full, in episode order,
    each with its role in the episode."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.episode(episode_id), view.generation

    try:
        body, used = await _in_snapshot(work)
    except UnknownEntity as exc:
        raise _error(404, {"code": "UNKNOWN_ENTITY", "message": str(exc)}) from exc
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        **body,
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id)],
            reason=reproduce.NO_EXPLORER_CLI,
        ),
    }


@router.get(
    "/graph",
    response_model=AuditGraph,
    summary="Causal graph",
    responses=docs.merge(
        docs.ok(docs.AUDIT_GRAPH, "The bounded neighbourhood of one episode."),
        docs.errors(*_EPISODE_ERRORS, "UNKNOWN_ENTITY"),
    ),
)
async def audit_graph(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    root: Annotated[int, Query(ge=0, description="The episode to start from (`id` on `/episodes`).")],  # fmt: skip
    depth: Annotated[
        int,
        Query(ge=1, le=GRAPH_MAX_DEPTH, description=f"Links to follow (1-{GRAPH_MAX_DEPTH})."),  # fmt: skip
    ] = GRAPH_DEPTH,
    recorded_only: Annotated[
        bool,
        Query(description="Follow only links the records state (`RECORDED`), none the replay inferred."),  # fmt: skip
    ] = False,
) -> dict[str, Any]:
    """The episodes within `depth` links of `root`, breadth first and at most
    `node_cap` (200) of them, and the links among them: each with its
    relation, confidence, the evidence for it, and `recorded` (stated by the
    records) or not (inferred by the replay: `CERTAIN`, `STRONG`,
    `HEURISTIC`). Each node says how many neighbours were left out (`more`:
    beyond the depth or the cap); `omitted` counts them all. Expand a node
    by asking for its own graph."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.graph(root, depth, recorded_only), view.generation

    try:
        body, used = await _in_snapshot(work)
    except UnknownEntity as exc:
        raise _error(404, {"code": "UNKNOWN_ENTITY", "message": str(exc)}) from exc
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        **body,
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("root", root), ("depth", depth), ("recorded_only", str(recorded_only).lower())],  # fmt: skip
            reason=reproduce.NO_EXPLORER_CLI,
        ),
    }


@router.post(
    "/analyze",
    response_model=AuditAnalysis,
    summary="Pivot",
    responses=docs.merge(
        docs.ok(docs.AUDIT_ANALYSIS, "The measure per cell, each with its drill filter."),  # fmt: skip
        docs.errors(*_EPISODE_ERRORS),
    ),
)
async def audit_analyze(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    body: Annotated[AuditAnalyzeRequest, Body()],
) -> dict[str, Any]:
    """A bounded pivot (design §9.3): one enumerated measure over the
    admitted orders that pass `q` (the episodes grammar) in the window,
    grouped by up to two enumerated dimensions. Measures: `orders`,
    `owner_cancel_rate`, `median_lifetime`; dimensions: `gateway`, `symbol`,
    `phase` (at admission), `type`, `side`, `end`, `run`. Each cell carries
    `drill.q`: the `/audit/episodes` filter whose rows it was computed over
    (null when a key is unknown). The population is orders: `q` cannot name
    a kind, nor a field a dimension groups by."""
    await require_admin(request, session)
    service = _service(request)
    measure = metrics.MEASURES.get(body.measure)
    if measure is None:
        _invalid("measure", f"Measures are {', '.join(metrics.MEASURES)}")
    if len(body.dimensions) > metrics.MAX_DIMENSIONS or len(set(body.dimensions)) != len(body.dimensions):  # fmt: skip
        _invalid("dimensions", f"At most {metrics.MAX_DIMENSIONS} different dimensions")
    for i, name in enumerate(body.dimensions):
        if name not in metrics.DIMENSIONS:
            _invalid(
                f"dimensions.{i}", f"Dimensions are {', '.join(metrics.DIMENSIONS)}"
            )
    flt = _filter(EPISODES, body.q, [])
    if any(c.field == "kind" for c in flt.clauses):
        _invalid("q", "The pivot's population is admitted orders: leave out `kind`")
    if any(c.field in body.dimensions and c.op == ":" for c in flt.clauses):
        _invalid("dimensions", "A dimension cannot also be filtered with `:`")
    window = _window(*(None if v is None else int(v) for v in (body.from_ns, body.to_ns)))  # fmt: skip

    def work() -> tuple[list[dict[str, Any]], int]:
        view = service.view(body.snapshot_id)
        return view.orders(flt, window), view.generation

    rows, used = await _in_snapshot(work)
    dims = [metrics.DIMENSIONS[d] for d in body.dimensions]
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(tuple(r[d.column] for d in dims), []).append(r)
    cells = []
    for key in sorted(
        groups, key=lambda k: tuple("" if v is None else str(v) for v in k)
    ):
        cell = measure.compute(groups[key])
        drill = None
        if all(v is not None for v in key):
            extra = [("kind", ":", "order")] + [(d.id, ":", str(v)) for d, v in zip(dims, key, strict=True)]  # fmt: skip
            drill = {"q": parse_filter(EPISODES, flt.text, extra).text, "from_ns": body.from_ns, "to_ns": body.to_ns}  # fmt: skip
        cells.append(
            {
                "keys": {d.id: v for d, v in zip(dims, key, strict=True)},
                "value": cell.value,
                "numerator": cell.numerator,
                "denominator": cell.denominator,
                "n": cell.n,
                "drill": drill,
            }
        )
    return {
        "snapshot_id": body.snapshot_id,
        "generation": used,
        "measure": {
            "id": measure.id,
            "label": measure.label,
            "unit": measure.unit,
            "definition": measure.definition,
            "population": metrics.POPULATION,
        },
        "dimensions": [{"id": d.id, "label": d.label} for d in dims],
        "filter": flt.body(),
        "total": {"value": len(rows), "qualifier": "exact"},
        "cells": cells,
        "reproduce": {
            "api": {
                "method": "POST",
                "url": request.url.path,
                "body": body.model_dump(),
            },
            "cli": None,
            "cli_reason": reproduce.NO_EXPLORER_CLI,
        },
    }


# ---------------------------------------------------------------------------
# Descriptive aggregates (design §3.1-§3.2): built once per generation
# ---------------------------------------------------------------------------

_AGGREGATE_ERRORS = (
    *docs.TRADING_KEY,
    "ROLE_DENIED",
    "VALIDATION",
    "UNKNOWN_SNAPSHOT",
    "CAPABILITY_UNAVAILABLE",
    "NOT_PREPARED",
    "GENERATION_EXPIRED",
    "AUDIT_SOURCE_UNAVAILABLE",
)
_PARTICIPANT_METRICS = (
    "commands",
    "executions",
    "orders_admitted",
    "quote_legs",
    "owner_cancels",
    "system_cancels",
    "cancelled_order_rate",
    "message_to_trade",
    "lifetime",
    "outcomes",
)
_SYMBOL_METRICS = (
    "executions",
    "volume",
    "value",
    "price_range",
    "orders_admitted",
    "quote_legs",
    "owner_cancels",
    "system_cancels",
)


def _metadata(*ids: str) -> dict[str, Any]:
    return {"metrics_version": metrics.VERSION, "metrics": metrics.definitions(*ids)}


def _no_cli(request: Request, params: list[tuple[str, str | int | None]]) -> dict[str, Any]:  # fmt: skip
    return reproduce.block(request.url.path, params, reason=reproduce.NO_AGGREGATE_CLI)


@router.get(
    "/summary",
    response_model=AuditSummary,
    summary="Snapshot summary",
    responses=docs.merge(
        docs.ok(docs.AUDIT_SUMMARY, "Scope, activity, findings per lane and evidence health."),  # fmt: skip
        docs.errors(*_AGGREGATE_ERRORS),
    ),
)
async def audit_summary(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
) -> dict[str, Any]:
    """The snapshot at a glance (design §3.2 counting rules): its scope
    (records, runs, extent, the gateways and symbols active), activity
    (executions once per trade, duplicates reported, admitted orders, quote
    legs, owner and system cancellations by reason, commands per family),
    findings per lane (the behavioural lane is the latest scan's), and evidence health
    (gaps, the manifest, what the evidence cannot support). Every metric's
    definition is in `metrics`."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], dict[str, Any], SnapshotDescriptor, int]:
        view = service.view(snapshot_id)
        lanes = {**view.lanes(), BEHAVIOUR: service.behaviour_lane(snapshot_id)}
        return view.aggregates(), lanes, view.descriptor, view.generation

    agg, lanes, d, used = await _analysing(work)
    gateways = agg["gateways"].values()
    system: dict[str, int] = {}
    commands: dict[str, int] = {}
    for g in gateways:
        for reason, n in g["system_cancels"].items():
            system[reason] = system.get(reason, 0) + n
        for kind, n in g["commands"].items():
            commands[kind] = commands.get(kind, 0) + n
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "scope": {
            "records": d.entries,
            "runs": len(d.runs),
            "first_ts": d.first_ts,
            "last_ts": d.last_ts,
            "gateways": sorted(agg["gateways"]),
            "symbols": sorted(agg["symbols"]),
        },
        "activity": {
            "executions": agg["executions"],
            "duplicate_trades": agg["duplicate_trades"],
            "orders_admitted": sum(g["orders_admitted"] for g in gateways),
            "quote_legs": sum(g["quote_legs"] for g in gateways),
            "owner_cancels": sum(g["owner_cancels"] for g in gateways),
            "system_cancels": dict(sorted(system.items())),
            "commands": dict(sorted(commands.items())),
        },
        "findings": lanes,
        "evidence": {
            "gaps": sum(g.kind == "gap" for g in d.gaps),
            "manifest": d.manifest.state,
            "unavailable": {
                cap.value: state.reason.value
                for cap, state in d.capabilities.items()
                if state.reason is not None
            },
        },
        **_metadata("executions", "orders_admitted", "quote_legs", "owner_cancels", "system_cancels", "commands"),  # fmt: skip
        "reproduce": _no_cli(request, [("snapshot_id", snapshot_id)]),
    }


@router.get(
    "/participants",
    response_model=AuditParticipants,
    summary="Participants",
    responses=docs.merge(
        docs.ok(docs.AUDIT_PARTICIPANTS, "One row per gateway."),
        docs.errors(*_AGGREGATE_ERRORS),
    ),
)
async def audit_participants(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
) -> dict[str, Any]:
    """One row per gateway that submitted a command, traded or had an order
    admitted: commands per family, executions, admitted orders and quote
    legs, owner and system cancellations (by reason), orders still open,
    the cancelled-order rate (entry cohort, censored shown), the
    message-to-trade ratio (null without an execution) and the lifetime
    (right-censored). No quantity is summed across symbols: per-symbol
    shares are on `/participants/{gateway}`."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.aggregates(), view.generation

    agg, used = await _analysing(work)
    rows = [metrics.participant(name, g) for name, g in agg["gateways"].items()]
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "participants": rows,
        "count": len(rows),
        **_metadata(*_PARTICIPANT_METRICS),
        "reproduce": _no_cli(request, [("snapshot_id", snapshot_id)]),
    }


@router.get(
    "/participants/{gateway}",
    response_model=AuditParticipantDetail,
    summary="One participant",
    responses=docs.merge(
        docs.ok(docs.AUDIT_PARTICIPANT, "The gateway's row and its activity per symbol."),  # fmt: skip
        docs.errors(*_AGGREGATE_ERRORS, "UNKNOWN_ENTITY"),
    ),
)
async def audit_participant(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    gateway: Annotated[str, Path(min_length=1, max_length=32, description="The gateway.")],  # fmt: skip
    snapshot_id: _SnapshotId,
) -> dict[str, Any]:
    """A gateway's row and its activity per symbol, in that symbol's shares
    and ticks: bought and sold shares and value, admitted and executed
    shares and the fill ratio under the amendment policy."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.aggregates(), view.generation

    agg, used = await _analysing(work)
    g = agg["gateways"].get(gateway)
    if g is None:
        raise _error(404, {"code": "UNKNOWN_ENTITY", "message": f"no activity of gateway {gateway!r} in this snapshot"})  # fmt: skip
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "participant": metrics.participant(gateway, g),
        "symbols": metrics.participant_symbols(g, agg["scales"]),
        **_metadata(*_PARTICIPANT_METRICS, "volume", "value", "fill_ratio"),
        "reproduce": _no_cli(request, [("snapshot_id", snapshot_id)]),
    }


@router.get(
    "/symbols",
    response_model=AuditSymbols,
    summary="Symbols",
    responses=docs.merge(
        docs.ok(docs.AUDIT_SYMBOLS, "One row per symbol."),
        docs.errors(*_AGGREGATE_ERRORS),
    ),
)
async def audit_symbols(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
) -> dict[str, Any]:
    """One row per symbol, in its own shares and price scale: executions,
    volume, value and the price range in integer ticks and in money at the
    recorded `tick_decimals` (null, `NO_TICK_SCALE`, without one: never a
    guessed price), admitted orders and legs, cancellations, and the
    gateways active in it."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.aggregates(), view.generation

    agg, used = await _analysing(work)
    rows = [metrics.symbol(name, s) for name, s in agg["symbols"].items()]
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "symbols": rows,
        "count": len(rows),
        **_metadata(*_SYMBOL_METRICS),
        "reproduce": _no_cli(request, [("snapshot_id", snapshot_id)]),
    }


#: The enumerated horizons of the forward-looking quality measures.
_HORIZONS = {"100ms": 100_000_000, "1s": 1_000_000_000, "5s": 5_000_000_000, "30s": 30_000_000_000, "60s": 60_000_000_000}  # fmt: skip
_QUALITY_METRICS = ("quoted_spread", "depth", "presence", "effective_spread", "price_impact", "realized_spread")  # fmt: skip


@router.get(
    "/market/{symbol}/quality",
    response_model=AuditQuality,
    summary="Market quality",
    responses=docs.merge(
        docs.ok(docs.AUDIT_QUALITY, "Time-weighted quotes and trade benchmarks, with coverage."),  # fmt: skip
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "UNKNOWN_ENTITY",
            "CAPABILITY_UNAVAILABLE",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_quality(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    symbol: _MarketSymbol,
    snapshot_id: _SnapshotId,
    start: _From = None,
    to: _To = None,
    horizons: Annotated[
        str,
        Query(max_length=64, description=f"Comma list of {', '.join(_HORIZONS)}."),
    ] = "1s,5s",
    depth: Annotated[
        int, Query(ge=1, le=20, description="Depth within this many ticks of the best (1-20).")  # fmt: skip
    ] = 5,
) -> dict[str, Any]:
    """The symbol's market quality in the window (design §3.1-§3.3), from
    the recorded book observations, each valid until the next one, a phase
    change, an uncross, lost records or the end of its run.

    `coverage` cuts the window once into eligible time (continuous trading,
    two-sided, outside gaps and halts) and excluded time (`gap_ns`,
    `halt_ns`, `unobserved_ns`, `other_phase_ns`, `one_sided_ns`); they add
    up to the window. The quoted spread and depth are weighted by eligible
    time, never per event; `phases` gives each phase's own observed time and
    spread. Trades are benchmarked from the taker's side against `mid(t-)`,
    the last eligible observation that began strictly before them:
    effective spread, and per horizon price impact and realized spread, each
    share- and trade-weighted, per share, in ticks and money. Auction prints
    are counted and not benchmarked; a trade with no eligible mid, or a
    horizon past the evidence, is excluded and counted."""
    await require_admin(request, session)
    service = _service(request)
    names = [h for h in horizons.split(",") if h]
    for i, name in enumerate(names):
        if name not in _HORIZONS:
            _invalid("horizons", f"Horizon {name!r} at {i}: horizons are {', '.join(_HORIZONS)}")  # fmt: skip
    if len(set(names)) != len(names):
        _invalid("horizons", "A horizon is listed twice")
    chosen = tuple(_HORIZONS[n] for n in names)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.quality(symbol, start, to, chosen, depth), view.generation

    try:
        body, used = await _analysing(work)
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
    except EmptyWindow as exc:
        _invalid("to", str(exc))
    for name, h in zip(names, body["horizons"], strict=True):
        h["horizon"] = name
    return {
        "snapshot_id": snapshot_id,
        "symbol": symbol,
        "generation": used,
        **body,
        **_metadata(*_QUALITY_METRICS),
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("from", start), ("to", to), ("horizons", ",".join(names)), ("depth", depth)],  # fmt: skip
            reason=reproduce.NO_MARKET_CLI,
        ),
    }


@router.get(
    "/market/{symbol}/book",
    response_model=AuditBookAt,
    summary="Book at the cursor",
    responses=docs.merge(
        docs.ok(docs.AUDIT_BOOK_AT, "The recorded book valid at the cursor, or why none is."),  # fmt: skip
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "UNKNOWN_ENTITY",
            "CAPABILITY_UNAVAILABLE",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_book_at(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    symbol: _MarketSymbol,
    snapshot_id: _SnapshotId,
    at: Annotated[int, Query(ge=0, description="The cursor, epoch ns on the receipt clock.")],  # fmt: skip
) -> dict[str, Any]:
    """The book at the Replay cursor (design §9.4.2, Recorded mode): the
    recorded observation valid at `at`, best price first on each side, with
    its age; an observation is valid until the next one, a phase change,
    an uncross, lost records or the end of its engine run, and is never
    carried past that. When none is valid, `ended` names the last one and
    what ended it (`gap`, `phase_change`, `run_end`, `uncross`); before the
    first, `state` is `none`. `masks` are the gap or halt at `at` (a halt
    keeps the observed book). The displayed quantity per level only: no
    queue is implied."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.book(symbol, at), view.generation

    try:
        body, used = await _analysing(work)
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
    return {
        "snapshot_id": snapshot_id,
        "symbol": symbol,
        "generation": used,
        **body,
        "reproduce": reproduce.block(
            request.url.path, [("snapshot_id", snapshot_id), ("at", at)], reason=reproduce.NO_MARKET_CLI  # fmt: skip
        ),
    }


_WINDOWS = {"1s": 1_000_000_000, "5s": 5_000_000_000, "30s": 30_000_000_000, "60s": 60_000_000_000}  # fmt: skip


@router.get(
    "/context",
    response_model=AuditContext,
    summary="Simulator context",
    responses=docs.merge(
        docs.ok(docs.AUDIT_CONTEXT, "Attached context with its provenance and clock offset."),  # fmt: skip
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_SNAPSHOT",
            "CAPABILITY_UNAVAILABLE",
            "NOT_PREPARED",
            "GENERATION_EXPIRED",
            "AUDIT_SOURCE_UNAVAILABLE",
        ),
    ),
)
async def audit_context(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    kind: Annotated[
        Literal["news", "value", "preset", "scenario_label"],
        Query(description="`news`, `value` (true-value jumps), `preset` or `scenario_label`."),  # fmt: skip
    ],
    symbol: _Symbol = None,
    start: Annotated[int | None, Query(alias="from", ge=0, description="From, epoch ns on the simulator's clock.")] = None,  # fmt: skip
    to: Annotated[int | None, Query(ge=0, description="To, exclusive, on the simulator's clock.")] = None,  # fmt: skip
    window: Annotated[
        str,
        Query(max_length=8, description=f"Pre-publication window: one of {', '.join(_WINDOWS)}."),  # fmt: skip
    ] = "5s",
) -> dict[str, Any]:
    """Context attached to the snapshot that is not audit evidence (design
    §6): the simulator's news history and its true-value jumps, pinned from
    `market_sim_news.db` beside the trail, with their provenance (source,
    hash, the simulator's clock) and the clock offset to the engine.

    The offset can only be measured from events both clocks observed; none
    is recorded today, so it is `measured: false`, no engine-clock time is
    given for a news event (`engine_ts_ns: null`), and the pre-publication
    analysis of each event is disabled (`CLOCK_OFFSET_UNKNOWN`). Without the
    database the route answers `409 CAPABILITY_UNAVAILABLE` (`NOT_ATTACHED`);
    a preset mapping (`NO_PRESET_MAPPING`) and scenario labels
    (`NOT_IN_RELEASE`) are not available. ADMIN only: the true value is
    ground truth."""
    await require_admin(request, session)
    service = _service(request)
    if window not in _WINDOWS:
        _invalid("window", f"Windows are {', '.join(_WINDOWS)}")
    window_ns = _WINDOWS[window]

    def work() -> tuple[list[dict[str, Any]], SnapshotDescriptor, int]:
        view = service.view(snapshot_id)
        return view.context(kind, symbol, start, to), view.descriptor, view.generation

    rows, d, used = await _analysing(work)
    pin = d.sim_context
    assert pin is not None  # the capability said so
    body: dict[str, Any] = {
        "snapshot_id": snapshot_id,
        "generation": used,
        "kind": kind,
        "provenance": {
            "source": pin.source,
            "sha256": pin.sha256,
            "clock": pin.clock,
            "evidence": pin.evidence,
            "offset": ns_as_strings(asdict(pin.offset)),
        },
        "window": window,
        "news": [],
        "value_jumps": [],
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("kind", kind), ("symbol", symbol), ("from", start), ("to", to), ("window", window)],  # fmt: skip
            reason=reproduce.NO_MARKET_CLI,
        ),
    }
    if kind == "news":
        body["news"] = [
            {
                **e,
                "ts_ns": str(e["ts_ns"]),
                "engine_ts_ns": (None if (t := simcontext.engine_time(pin, e["ts_ns"])) is None else str(t)),  # fmt: skip
                "pre_publication": simcontext.pre_publication(pin, window_ns),
            }
            for e in rows
        ]
    else:
        body["value_jumps"] = [{**j, "ts_ns": str(j["ts_ns"])} for j in rows]
    return body


#: Bins of the activity strip.
_MIN_ACTIVITY_BINS, _MAX_ACTIVITY_BINS = 10, 600


@router.get(
    "/activity",
    response_model=AuditActivityStrip,
    summary="Activity strip",
    responses=docs.merge(
        docs.ok(docs.AUDIT_ACTIVITY, "Orders, executions, cancellations and refused entries per time bin."),  # fmt: skip
        docs.errors(*_AGGREGATE_ERRORS, "UNKNOWN_ENTITY"),
    ),
)
async def audit_activity(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    symbol: _Symbol = None,
    start: _From = None,
    to: _To = None,
    bins: Annotated[
        int,
        Query(
            ge=_MIN_ACTIVITY_BINS,
            le=_MAX_ACTIVITY_BINS,
            description=f"Time bins ({_MIN_ACTIVITY_BINS}-{_MAX_ACTIVITY_BINS}).",
        ),
    ] = 120,
) -> dict[str, Any]:
    """The Overview's activity strip (design §9.2): per time bin of the
    window on the receipt clock, orders and quote legs admitted (at
    admission), executions (once per trade), owner and system cancellations
    (at the order's end) and order entries the engine refused, for one
    symbol or every symbol; the phases; the gaps, and with a symbol its
    halts. `news` says whether simulator news can be marked on it: only
    with a measured clock offset (`CLOCK_OFFSET_UNKNOWN` otherwise)."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.activity(symbol, start, to, bins), view.generation

    try:
        body, used = await _analysing(work)
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
    except EmptyWindow as exc:
        _invalid("to", str(exc))
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "symbol": symbol,
        **body,
        **_metadata("activity"),
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("symbol", symbol), ("from", start), ("to", to), ("bins", bins)],  # fmt: skip
            reason=reproduce.NO_MARKET_CLI,
        ),
    }


#: Flow buckets (design §8 `/flows`).
_BUCKETS = {"1s": 1_000_000_000, "10s": 10_000_000_000, "1m": 60_000_000_000, "5m": 300_000_000_000, "15m": 900_000_000_000, "1h": 3_600_000_000_000}  # fmt: skip
#: At most this many buckets per symbol and window.
_MAX_BUCKETS = 2000


@router.get(
    "/flows",
    response_model=AuditFlows,
    summary="Counterparty flows",
    responses=docs.merge(
        docs.ok(docs.AUDIT_FLOWS, "Seller -> buyer per gateway pair and symbol."),
        docs.errors(*_AGGREGATE_ERRORS, "UNKNOWN_ENTITY"),
    ),
)
async def audit_flows(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    symbol: _Symbol = None,
    start: _From = None,
    to: _To = None,
    bucket: Annotated[
        str | None,
        Query(max_length=8, description=f"Per bucket: one of {', '.join(_BUCKETS)}."),
    ] = None,
) -> dict[str, Any]:
    """Directed flows, seller -> buyer, per gateway pair and symbol (design
    §8): trades, volume and value in the symbol's own shares and ticks, and
    the pair's share of all its seller sold and all its buyer bought there.
    Each execution counts once (a self-trade once, from a gateway to
    itself), as in the flow ring and the Sankey frames. With `bucket`, the
    non-empty buckets of the window carry each pair's trades and volume."""
    await require_admin(request, session)
    service = _service(request)
    bucket_ns = None
    if bucket is not None:
        if bucket not in _BUCKETS:
            _invalid("bucket", f"Buckets are {', '.join(_BUCKETS)}")
        bucket_ns = _BUCKETS[bucket]

    def work() -> tuple[dict[str, Any], int]:
        view = service.view(snapshot_id)
        return view.flows(symbol, start, to, bucket_ns), view.generation

    try:
        body, used = await _analysing(work)
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
    except EmptyWindow as exc:
        _invalid("to", str(exc))
    if bucket_ns is not None and flows_model.bucket_count(body["from_ns"], body["to_ns"], bucket_ns) > _MAX_BUCKETS:  # fmt: skip
        _invalid("bucket", f"More than {_MAX_BUCKETS} buckets: choose a longer bucket or a narrower window")  # fmt: skip
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "symbol": symbol,
        "bucket": bucket,
        **ns_as_strings(body),
        **_metadata("flow_volume", "flow_share", "roles"),
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("symbol", symbol), ("from", start), ("to", to), ("bucket", bucket)],  # fmt: skip
            reason=reproduce.NO_MARKET_CLI,
        ),
    }


@router.get(
    "/frames",
    response_model=AuditFrames,
    summary="Illustration frames",
    responses=docs.merge(
        docs.ok(docs.AUDIT_FRAMES, "One frame per recorded event, or per bucket over the budget."),  # fmt: skip
        docs.errors(*_AGGREGATE_ERRORS, "UNKNOWN_ENTITY", "UNKNOWN_JOB", "JOB_NOT_SUCCEEDED"),  # fmt: skip
    ),
)
async def audit_frames(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    kind: Annotated[
        Literal["flow_ring", "sankey", "news_absorption", "queue_ladder", "layering", "domino", "momentum", "corridor", "auction", "smp", "swimlane"],  # fmt: skip
        Query(description="The illustration (design §9.11.2)."),
    ],
    symbol: Annotated[str | None, Query(min_length=1, max_length=64, description="The symbol (every kind but `swimlane`).")] = None,  # fmt: skip
    start: _From = None,
    to: _To = None,
    gateway: Annotated[str | None, Query(min_length=1, max_length=64, description="`layering`, `momentum`: the gateway whose orders are followed.")] = None,  # fmt: skip
    order: Annotated[str | None, Query(pattern="^[0-9a-f]{32}$", description="`swimlane`: the order (its full id).")] = None,  # fmt: skip
    job: Annotated[str | None, Query(min_length=1, max_length=40, description="`queue_ladder`: a succeeded `queue` job of the symbol's whole book, for per-order blocks.")] = None,  # fmt: skip
) -> dict[str, Any]:
    """Playback frames for one illustration (design §9.11): one frame per
    recorded execution in canonical order (`key` as `/audit/events` names
    it), each with the state it leaves (`pairs`: the cumulative pair flows;
    `flow_ring` adds `net`, each gateway's net traded in the window), a freeze frame
    for every gap and halt in the window (never tweened across), and the
    idle spans a player skips (`skipped`, `skipped_ns`). `source` is
    `recorded`. Over `budget` (2,000) frames the window is cut into equal
    buckets, one frame each, and `bucketed` is true. `news_absorption`
    needs news on the engine's clock: unavailable while the simulator's
    clock offset is not measured (`CLOCK_OFFSET_UNKNOWN`), and its frames are
    not built in this release (`NOT_IN_RELEASE`) when it is.

    The replay illustrations (AG22) put each frame's own state in `state`
    and the kind's facts in `context`: `queue_ladder` (recorded level bars
    and `context.blocks: false`, the queue order not determinable; with
    `job`, a `queue` job of the whole book, a block per order in priority
    order, `source: reproduced`), `layering` and `momentum` (one
    `gateway`'s live orders against the recorded book, and the trades with
    their aggressors), `domino` (stop triggers linked to their trade,
    `RECORDED` or `HEURISTIC`), `corridor` (the engine's halts with its
    own reference and corridor; thresholds from the recorded configuration
    only), `auction` (the call's recorded book, the indicatives, the
    uncross; the indicative alone without a book), `smp` (the resting
    orders, the incoming order, the cancel and the policies) and `swimlane`
    (one `order`'s records between lanes, each with its own clocks; a
    delta only between stamps of one clock; a finding on the order is a
    `missing` frame)."""
    await require_admin(request, session)
    service = _service(request)
    if kind == "swimlane":
        if order is None:
            _invalid("order", "A swimlane follows one `order`")
    elif symbol is None:
        _invalid("symbol", f"`{kind}` needs a `symbol`")
    if kind in ("layering", "momentum") and gateway is None:
        _invalid("gateway", f"`{kind}` follows one `gateway`'s orders")
    if job is not None and kind != "queue_ladder":
        _invalid("job", "`job` applies to `queue_ladder` only")

    def work() -> tuple[dict[str, Any], int]:
        ladder = None
        if job is not None:
            done = service.job(job)
            if done.state != SUCCEEDED or done.result is None:
                raise _error(409, {"code": "JOB_NOT_SUCCEEDED", "message": f"job {job} is {done.state}"})  # fmt: skip
            target = done.result.get("target", {})
            if done.kind != QUEUE or done.snapshot_id != snapshot_id or not target.get("ladder") or target.get("symbol") != symbol:  # fmt: skip
                _invalid("job", f"Job {job} is not a queue job of {symbol}'s whole book in this snapshot")  # fmt: skip
            ladder = done.result
        view = service.view(snapshot_id)
        return view.frames(kind, symbol, start, to, gateway=gateway, order=order, ladder=ladder), view.generation  # fmt: skip

    try:
        body, used = await _analysing(work)
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
    except UnknownJob as exc:
        raise _unknown_job(exc) from exc
    except EmptyWindow as exc:
        _invalid("to", str(exc))
    except TooManyRecords as exc:
        _invalid("to", str(exc))
    return {
        "snapshot_id": snapshot_id,
        "generation": used,
        "kind": kind,
        "symbol": symbol if symbol is not None else body["context"].get("symbol"),
        **body,
        "reproduce": reproduce.block(
            request.url.path,
            [("snapshot_id", snapshot_id), ("kind", kind), ("symbol", symbol), ("from", start), ("to", to), ("gateway", gateway), ("order", order), ("job", job)],  # fmt: skip
            reason=reproduce.NO_MARKET_CLI,
        ),
    }


# ---------------------------------------------------------------------------
# Jobs (design §7.3, §8): derivative work, run by the worker process
# ---------------------------------------------------------------------------

_JobId = Annotated[
    str,
    Path(
        min_length=1, max_length=40, description="The job, as `POST /jobs` returned it."
    ),
]


def _unknown_job(exc: UnknownJob) -> HTTPException:
    return _error(404, {"code": "UNKNOWN_JOB", "message": str(exc)})


@router.post(
    "/jobs",
    response_model=AuditJob,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue a derivative job",
    responses=docs.merge(
        docs.ok(
            docs.AUDIT_JOB, "The job (an identical active one when it exists).", 202
        ),
        docs.errors(*docs.TRADING_KEY, "ROLE_DENIED", "VALIDATION", "UNKNOWN_SNAPSHOT", "UNKNOWN_ENTITY"),  # fmt: skip
    ),
)
async def create_audit_job(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    body: Annotated[AuditJobRequest, Body()],
) -> dict[str, Any]:
    """Queue `prepare` (build the snapshot's read models as a new
    generation; `options.force` rebuilds a prepared snapshot), `verify`
    (check the pinned files and the manifest against the sources now) or
    `forensics_import` (check the `pm-sim-forensics` report now beside the
    collection against the snapshot), `rerun` (re-execute the snapshot's
    commands through a fresh engine and compare its outputs with the
    recorded ones) or `queue` (over that re-run: `options.order`, one
    order's place in its level after every change; or `options.symbol` and
    `price_ticks`, optionally `side`, one level's orders in priority order;
    `anonymise` relabels the other gateways), or `scan` (run
    `options.profile`'s behavioural detectors, every parameter given,
    over the snapshot or `symbol`/`from_ns`/`to_ns`: `layering`, `churn`,
    `paired_round_trips`, `circular_ring`, `self_trade_smp`,
    `price_run_reversal`, `momentum_ignition`, `stop_hunting`,
    `iceberg_pinging`, `breaker_gaming`, `auction_steering`,
    `close_window`, `liquidity_withdrawal`, `counterparty_concentration`,
    `adverse_selection`, `pre_publication` (unsupported without a measured
    simulator clock offset) and `lead_lag`), or `threshold_sweep` (the
    threshold workbench: re-run `options.detector` of the base `profile`
    with each of `values` of its `parameter`, each a new profile version
    `<version>+<parameter>=<value>`, over this snapshot and `snapshots`;
    candidate counts beside the hit/miss counts of labelled scenario
    snapshots. It rewrites no result and adds nothing to the baseline
    store).

    A snapshot the re-run cannot reproduce makes a `rerun` or `queue` job
    `unavailable` with the earliest missing prerequisite's reason
    (`NO_ENGINE_START`, `NO_RECORDED_CONFIG`, `SEQUENCE_GAP`, ...); an
    order the trail does not hold, `UNKNOWN_ENTITY`.

    An identical request while one is active returns that job. A `prepare`
    of a prepared snapshot without `force` returns the job that prepared it.
    The work runs in the worker process, never in the API: poll
    `GET /jobs/{job_id}`.
    """
    await require_admin(request, session)
    if body.kind != PREPARE and body.options.force:
        _invalid(
            "options.force", f"`force` applies to `prepare` only, not `{body.kind}`"
        )
    service = _service(request)
    options = _job_options(body)

    def work() -> Job:
        for other in options.get("snapshots", []):
            if other == body.snapshot_id:
                raise _error(400, {"code": "VALIDATION", "field": "options.snapshots", "message": "The job's own snapshot is always swept: list the others"})  # fmt: skip
            service.descriptor(other)
        if "symbol" in options:
            known = {s.symbol for s in service.descriptor(body.snapshot_id).symbols}
            if options["symbol"] not in known:
                raise UnknownEntity(f"no record of symbol {options['symbol']!r} in this snapshot")  # fmt: skip
        job, _ = service.submit(body.kind, body.snapshot_id, options)
        return job

    try:
        job = await asyncio.to_thread(work)
    except SnapshotUnavailable as exc:
        raise _error(404, {"code": "UNKNOWN_SNAPSHOT", "message": str(exc)}) from exc
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
    return _job_body(job)


def _export_options(o: Any) -> dict[str, Any]:
    """An export's options: a bundle of items, or a scope's tables."""
    if o.format is None:
        _invalid("options.format", "An export names its `format`: `bundle`, `csv` or `parquet`")  # fmt: skip
    for name in ("order", "price_ticks", "side", "force", "anonymise"):
        if getattr(o, name):
            _invalid(f"options.{name}", f"`{name}` does not apply to `export`")
    if o.format == "bundle":
        if not o.items:
            _invalid("options.items", "A bundle needs the basket's `items`")
        if o.symbol or o.from_ns or o.to_ns:
            _invalid("options.symbol", "A bundle takes items, not a scope")
        options: dict[str, Any] = {"format": "bundle", "items": [i.model_dump() for i in o.items]}  # fmt: skip
        if o.question:
            options["question"] = o.question
    else:
        if o.items:
            _invalid("options.items", f"A `{o.format}` export takes a scope (`symbol`, `from_ns`, `to_ns`), not items")  # fmt: skip
        options = {"format": o.format, **{k: v for k, v in (("symbol", o.symbol), ("from_ns", o.from_ns), ("to_ns", o.to_ns)) if v is not None}}  # fmt: skip
    if o.generation is not None:
        options["generation"] = o.generation
    return options


def _scan_options(o: Any) -> dict[str, Any]:
    """A scan's options: its profile (required, checked against the
    registered detectors) and an optional scope."""
    if o.profile is None:
        _invalid("options.profile", "A scan names its detector `profile`: there is no default")  # fmt: skip
    others = {"order": o.order, "price_ticks": o.price_ticks, "side": o.side, "format": o.format, "items": o.items, "generation": o.generation, "question": o.question, "gateway": o.gateway}  # fmt: skip
    for name, value in others.items():
        if value is not None:
            _invalid(f"options.{name}", f"`{name}` does not apply to `scan`")
    for name in ("anonymise", "true_value", "clips"):
        if getattr(o, name):
            _invalid(f"options.{name}", f"`{name}` does not apply to `scan`")
    for name in _SWEEP_FIELDS:
        if getattr(o, name) is not None:
            _invalid(f"options.{name}", f"`{name}` applies to `threshold_sweep` only, not `scan`")  # fmt: skip
    profile = o.profile.model_dump()
    try:
        load_profile(profile, detector_registry.REGISTRY, field="options.profile")
    except ProfileError as exc:
        _invalid(exc.field, str(exc))
    _window(*(None if v is None else int(v) for v in (o.from_ns, o.to_ns)))
    scope = {k: v for k, v in (("symbol", o.symbol), ("from_ns", o.from_ns), ("to_ns", o.to_ns)) if v is not None}  # fmt: skip
    return {"profile": profile, **scope}


_SWEEP_FIELDS = ("detector", "parameter", "values", "snapshots")


def _sweep_options(o: Any) -> dict[str, Any]:
    """A threshold sweep's options: the base profile, one of its detectors,
    one of that detector's parameters and its values (each a valid profile
    version), other snapshots, and the scan's scope."""
    for name in ("profile", "detector", "parameter", "values"):
        if getattr(o, name) is None:
            _invalid(f"options.{name}", f"A threshold sweep names its `{name}`")
    others = {"order": o.order, "price_ticks": o.price_ticks, "side": o.side, "format": o.format, "items": o.items, "generation": o.generation, "question": o.question, "gateway": o.gateway}  # fmt: skip
    for name, value in others.items():
        if value is not None:
            _invalid(f"options.{name}", f"`{name}` does not apply to `threshold_sweep`")
    for name in ("anonymise", "true_value", "clips"):
        if getattr(o, name):
            _invalid(f"options.{name}", f"`{name}` does not apply to `threshold_sweep`")  # fmt: skip
    profile = o.profile.model_dump()
    try:
        load_profile(profile, detector_registry.REGISTRY, field="options.profile")
    except ProfileError as exc:
        _invalid(exc.field, str(exc))
    if o.detector not in profile["detectors"]:
        _invalid("options.detector", f"The profile has no detector {o.detector!r} (it has {', '.join(sorted(profile['detectors']))})")  # fmt: skip
    declared = [p.name for p in detector_registry.REGISTRY[o.detector].spec.all_parameters]  # fmt: skip
    if o.parameter not in declared:
        _invalid("options.parameter", f"{o.detector} has no parameter {o.parameter!r} (it has {', '.join(declared)})")  # fmt: skip
    if len({json.dumps(v) for v in o.values}) != len(o.values):
        _invalid("options.values", "The values are distinct")
    for i, value in enumerate(o.values):
        try:
            load_profile(swept_profile(profile, o.detector, o.parameter, value), detector_registry.REGISTRY, field=f"options.values[{i}]")  # fmt: skip
        except ProfileError as exc:
            _invalid(f"options.values[{i}]", str(exc))
    snapshots = list(o.snapshots or [])
    if len(set(snapshots)) != len(snapshots):
        _invalid("options.snapshots", "The snapshots are distinct")
    _window(*(None if v is None else int(v) for v in (o.from_ns, o.to_ns)))
    scope = {k: v for k, v in (("symbol", o.symbol), ("from_ns", o.from_ns), ("to_ns", o.to_ns)) if v is not None}  # fmt: skip
    return {"profile": profile, "detector": o.detector, "parameter": o.parameter, "values": list(o.values), "snapshots": snapshots, **scope}  # fmt: skip


def _job_options(body: AuditJobRequest) -> dict[str, Any]:
    """The options a job of *body*'s kind keeps; 400 for any other."""
    o = body.options
    if body.kind == SCAN:
        return _scan_options(o)
    if body.kind == THRESHOLD_SWEEP:
        return _sweep_options(o)
    if o.profile is not None:
        _invalid("options.profile", f"`profile` applies to `scan` and `threshold_sweep` only, not `{body.kind}`")  # fmt: skip
    for name in _SWEEP_FIELDS:
        if getattr(o, name) is not None:
            _invalid(f"options.{name}", f"`{name}` applies to `threshold_sweep` only, not `{body.kind}`")  # fmt: skip
    export = {"format": o.format, "items": o.items, "from_ns": o.from_ns, "to_ns": o.to_ns, "generation": o.generation, "question": o.question}  # fmt: skip
    debriefing = {"gateway": o.gateway, "true_value": o.true_value or None, "clips": o.clips or None}  # fmt: skip
    if body.kind == DEBRIEF:
        others = {"order": o.order, "symbol": o.symbol, "price_ticks": o.price_ticks, "side": o.side, **{k: v for k, v in export.items() if v is not None}}  # fmt: skip
        for name, value in others.items():
            if value is not None or (name == "force" and o.force):
                _invalid(f"options.{name}", f"`{name}` does not apply to `debrief`")
        if o.force or o.anonymise:
            _invalid("options.force" if o.force else "options.anonymise", "Not a `debrief` option")  # fmt: skip
        return {k: v for k, v in debriefing.items() if v is not None}
    if any(v is not None for v in debriefing.values()):
        name = next(k for k, v in debriefing.items() if v is not None)
        _invalid(f"options.{name}", f"`{name}` applies to `debrief` only, not `{body.kind}`")  # fmt: skip
    if body.kind == EXPORT:
        return _export_options(o)
    if any(v is not None for v in export.values()):
        name = next(k for k, v in export.items() if v is not None)
        _invalid(f"options.{name}", f"`{name}` applies to `export` only, not `{body.kind}`")  # fmt: skip
    level = {"symbol": o.symbol, "price_ticks": o.price_ticks, "side": o.side}
    given = [k for k, v in {"order": o.order, **level}.items() if v is not None]
    if body.kind != QUEUE:
        if given or o.anonymise:
            name = given[0] if given else "anonymise"
            _invalid(f"options.{name}", f"`{name}` applies to `queue` only, not `{body.kind}`")  # fmt: skip
        return {"force": True} if o.force else {}
    if o.order is not None:
        if len(given) > 1:
            _invalid(f"options.{given[1]}", "A queue asks about one order or one level, not both")  # fmt: skip
        options: dict[str, Any] = {"order": o.order}
    elif o.symbol is not None and (o.price_ticks is not None or o.side is None):
        # A symbol alone: the whole book's ladder (AG22).
        options = {k: v for k, v in level.items() if v is not None}
    else:
        _invalid("options", "A queue names `order`, a level's `symbol` and `price_ticks`, or a `symbol` for its whole book")  # fmt: skip
    if o.anonymise:
        options["anonymise"] = True
    return options


@router.get(
    "/jobs/{job_id}",
    response_model=AuditJob,
    summary="A job's state and progress",
    responses=docs.merge(
        docs.ok(docs.AUDIT_JOB, "The job."),
        docs.errors(*docs.TRADING_KEY, "ROLE_DENIED", "VALIDATION", "UNKNOWN_JOB"),
    ),
)
async def audit_job(
    request: Request, session: Annotated[Session, Depends(auth)], job_id: _JobId
) -> dict[str, Any]:
    """State (`queued`, `running`, `succeeded`, `failed`, `cancelled`,
    `unavailable`), stage, `progress` (`{done, total}` once the total is
    known, else null), the worker's last heartbeat, and `reason` when it
    ended other than by succeeding (`WORKER_LOST`, `TIMEOUT`, `CANCELLED`,
    `JOB_ERROR`, `DISK_LOW`, ...)."""
    await require_admin(request, session)
    service = _service(request)
    try:
        job = await asyncio.to_thread(service.job, job_id)
    except UnknownJob as exc:
        raise _unknown_job(exc) from exc
    return _job_body(job)


@router.post(
    "/jobs/{job_id}/cancel",
    response_model=AuditJob,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Cancel a job",
    responses=docs.merge(
        docs.ok(docs.AUDIT_JOB, "The job: cancelled, or asked to stop.", 202),
        docs.errors(*docs.TRADING_KEY, "ROLE_DENIED", "VALIDATION", "UNKNOWN_JOB"),
    ),
)
async def cancel_audit_job(
    request: Request, session: Annotated[Session, Depends(auth)], job_id: _JobId
) -> dict[str, Any]:
    """Cancel derivative work, never an exchange order. A queued job ends
    now; a running one stops at its next progress report, publishes nothing
    and removes its scratch. An ended job is returned unchanged."""
    await require_admin(request, session)
    service = _service(request)
    try:
        job = await asyncio.to_thread(service.cancel, job_id)
    except UnknownJob as exc:
        raise _unknown_job(exc) from exc
    return _job_body(job)


@router.get(
    "/exports/{job_id}",
    response_class=FileResponse,
    summary="Download an export",
    responses=docs.merge(
        {200: {"description": "The export's zip archive.", "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}},  # fmt: skip
        docs.errors(*docs.TRADING_KEY, "ROLE_DENIED", "VALIDATION", "UNKNOWN_JOB", "JOB_NOT_SUCCEEDED"),  # fmt: skip
    ),
)
async def audit_export_download(
    request: Request, session: Annotated[Session, Depends(auth)], job_id: _JobId
) -> FileResponse:
    """A succeeded `export` or `debrief` job's archive (`application/zip`): its members,
    and `inventory.json` with each member's SHA-256, the redactions and the
    truncations. The archive's own SHA-256 is in the job's result. ADMIN
    only, like every audit route; the key is a header, never in the URL."""
    await require_admin(request, session)
    service = _service(request)
    try:
        job = await asyncio.to_thread(service.job, job_id)
    except UnknownJob as exc:
        raise _unknown_job(exc) from exc
    path = exports.archive_path(FsPath(service.store), job_id)
    if (
        job.kind not in (EXPORT, DEBRIEF)
        or job.state != SUCCEEDED
        or not path.is_file()
    ):
        raise _error(409, {"code": "JOB_NOT_SUCCEEDED", "message": f"job {job_id} has no export to download ({job.kind}, {job.state})"})  # fmt: skip
    name = f"{job.snapshot_id}-{job_id}-{job.options.get('format')}.zip"
    return FileResponse(path, media_type="application/zip", filename=name)


@router.get(
    "/results/{job_id}",
    response_model=AuditResult,
    summary="A job's result",
    responses=docs.merge(
        docs.ok(docs.AUDIT_RESULT, "The succeeded job's typed result."),
        docs.errors(
            *docs.TRADING_KEY,
            "ROLE_DENIED",
            "VALIDATION",
            "UNKNOWN_JOB",
            "JOB_NOT_SUCCEEDED",
        ),
    ),
)
async def audit_result(
    request: Request, session: Annotated[Session, Depends(auth)], job_id: _JobId
) -> dict[str, Any]:
    """A succeeded job's result: for `prepare` the published `generation`
    (and whether an existing one was reused); for `verify` each pinned
    file's state and the manifest now; for `forensics_import` the report's
    match against the snapshot; for `rerun` the verdict (`agree` or
    `differ`), each check's count and samples (E1 hidden inputs, E2
    outputs, E4 the final book), the first divergence, the versions and
    whether the persisted book was compared; for `queue` the readings
    (`rows`: position, orders and shares ahead, or the level's orders in
    priority order) and the verdict, with `validity`: from the first
    divergence on the question's symbol every reading and the verdict are
    withheld (`invalidated`, `invalid_from`, `withheld`); for `scan` each
    detector's declaration, thresholds, state (`completed`,
    `insufficient_data`, `unsupported`, `failed`), windows (with the
    excluded ones and why), comparisons, baseline sources and grouped
    candidates, `no_candidates` true only for a completed scan.
    `409 JOB_NOT_SUCCEEDED` otherwise."""
    await require_admin(request, session)
    service = _service(request)
    try:
        job = await asyncio.to_thread(service.job, job_id)
    except UnknownJob as exc:
        raise _unknown_job(exc) from exc
    if job.state != SUCCEEDED or job.result is None:
        raise _error(
            409,
            {
                "code": "JOB_NOT_SUCCEEDED",
                "message": f"Job {job.job_id} is {job.state}",
                "state": job.state,
                "reason": job.reason,
            },
        )
    return {
        "job_id": job.job_id,
        "kind": job.kind,
        "snapshot_id": job.snapshot_id,
        "finished_at": job.finished_at,
        "content": job.result,
    }


# --- review state (AG31): dispositions, cases, notes, the change log ---------------

_CaseId = Annotated[str, Path(min_length=1, max_length=40, description="The case, as `POST /cases` returned it.")]  # fmt: skip
_ItemId = Annotated[str, Path(min_length=1, max_length=40, description="The case item, as `POST /cases/{case_id}/items` returned it.")]  # fmt: skip
_REVIEW_KEY = (*docs.TRADING_KEY, "ROLE_DENIED", "VALIDATION")
_SUBJECT_ERRORS = (*_EPISODE_ERRORS, "UNKNOWN_ENTITY")


def _unknown_case(exc: UnknownCase) -> HTTPException:
    return _error(404, {"code": "UNKNOWN_CASE", "message": f"No case {exc.args[0]!r}"})


def _case_closed(exc: CaseClosed) -> HTTPException:
    return _error(
        409, {"code": "CASE_CLOSED", "message": f"Case {exc.args[0]} is closed"}
    )


def _require_subject(service: Any, snapshot_id: str, kind: str, ref: str) -> None:
    if not service.subject_exists(snapshot_id, kind, ref):
        raise UnknownEntity(f"no {kind} {ref!r} in snapshot {snapshot_id}")


@router.post(
    "/dispositions",
    response_model=AuditDisposition,
    status_code=status.HTTP_201_CREATED,
    summary="Set a review disposition",
    responses=docs.merge(docs.ok(docs.AUDIT_DISPOSITION, "The new disposition; the previous one is kept, superseded.", 201), docs.errors(*_SUBJECT_ERRORS)),  # fmt: skip
)
async def set_audit_disposition(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    body: Annotated[AuditDispositionRequest, Body()],
) -> dict[str, Any]:
    """A reviewer's disposition of a finding or a behavioural candidate:
    `unreviewed`, `in_review`, `explained`, `needs_follow_up` or
    `escalated`, with a reason. It supersedes the subject's current one,
    which is kept; nothing is deleted, and `explained` changes no detector
    threshold, profile or result. The reviewer is the calling ADMIN
    gateway. `404 UNKNOWN_ENTITY` for a subject the snapshot does not hold
    (a candidate must be in a succeeded `scan` of it)."""
    reviewer = await require_admin(request, session)
    service = _service(request)
    s = body.subject

    def work() -> dict[str, Any]:
        _require_subject(service, body.snapshot_id, s.kind, s.ref)
        return dict(service.review.set_disposition(body.snapshot_id, s.kind, s.ref, body.state, body.reason, reviewer))  # fmt: skip

    try:
        return await _in_snapshot(work)
    except UnknownEntity as exc:
        raise _error(404, {"code": "UNKNOWN_ENTITY", "message": str(exc)}) from exc


@router.get(
    "/dispositions",
    response_model=AuditDispositionHistory | AuditDispositions,
    summary="Review dispositions",
    responses=docs.merge(docs.ok_named({"subject": ("One subject's state and history", docs.AUDIT_DISPOSITION_HISTORY), "snapshot": ("Every reviewed subject of a snapshot", docs.AUDIT_DISPOSITIONS)}), docs.errors(*_REVIEW_KEY, "UNKNOWN_SNAPSHOT", "AUDIT_SOURCE_UNAVAILABLE")),  # fmt: skip
)
async def audit_dispositions(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    kind: Annotated[Literal["finding", "candidate"] | None, Query(description="With `ref`: one subject's state and history.")] = None,  # fmt: skip
    ref: Annotated[str | None, Query(min_length=1, max_length=160, description="With `kind`: the finding's `ref` or the candidate's `<detector>:<group id>`.")] = None,  # fmt: skip
) -> dict[str, Any]:
    """With `kind` and `ref`: the subject's current state (`unreviewed`
    without a disposition) and every disposition, newest first. Without:
    each reviewed subject's current disposition in the snapshot."""
    await require_admin(request, session)
    service = _service(request)
    if (kind is None) != (ref is None):
        _invalid("ref" if ref is None else "kind", "`kind` and `ref` go together")

    def work() -> dict[str, Any]:
        service.descriptor(snapshot_id)
        if kind is not None and ref is not None:
            history = service.review.history(snapshot_id, kind, ref)
            return {"snapshot_id": snapshot_id, "subject": {"kind": kind, "ref": ref}, "state": history[0]["state"] if history else "unreviewed", "history": history}  # fmt: skip
        return {"snapshot_id": snapshot_id, "subjects": service.review.current(snapshot_id)}  # fmt: skip

    try:
        return await asyncio.to_thread(work)
    except SnapshotUnavailable as exc:
        raise _snapshot_error(exc) from exc


@router.post(
    "/cases",
    response_model=AuditCase,
    status_code=status.HTTP_201_CREATED,
    summary="Open a review case",
    responses=docs.merge(docs.ok(docs.AUDIT_CASE, "The case, empty.", 201), docs.errors(*_REVIEW_KEY)),  # fmt: skip
)
async def create_audit_case(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    body: Annotated[AuditCaseRequest, Body()],
) -> dict[str, Any]:
    """A case with its title and investigation question; the calling ADMIN
    gateway owns it. Preserving its evidence needs a retention policy: a
    case is not a legal hold (design §9.8)."""
    owner = await require_admin(request, session)
    service = _service(request)

    def work() -> dict[str, Any]:
        return service.review.case(service.review.create_case(body.title, body.question, owner))  # fmt: skip

    return await asyncio.to_thread(work)


@router.get(
    "/cases",
    response_model=AuditCases,
    summary="Review cases",
    responses=docs.merge(docs.ok(docs.AUDIT_CASES, "Every case, newest first."), docs.errors(*docs.TRADING_KEY, "ROLE_DENIED")),  # fmt: skip
)
async def audit_cases(request: Request, session: Annotated[Session, Depends(auth)]) -> dict[str, Any]:  # fmt: skip
    """Every case: title, question, owner, status and its item count."""
    await require_admin(request, session)
    service = _service(request)
    return {"cases": await asyncio.to_thread(service.review.cases)}


@router.get(
    "/cases/{case_id}",
    response_model=AuditCase,
    summary="A review case",
    responses=docs.merge(docs.ok(docs.AUDIT_CASE, "The case."), docs.errors(*_REVIEW_KEY, "UNKNOWN_CASE")),  # fmt: skip
)
async def audit_case(request: Request, session: Annotated[Session, Depends(auth)], case_id: _CaseId) -> dict[str, Any]:  # fmt: skip
    """The case: its items (removed ones kept and marked), each finding's or
    candidate's current disposition, the snapshots its items come from, and
    its notes."""
    await require_admin(request, session)
    service = _service(request)
    try:
        return await asyncio.to_thread(service.review.case, case_id)
    except UnknownCase as exc:
        raise _unknown_case(exc) from exc


@router.patch(
    "/cases/{case_id}",
    response_model=AuditCase,
    summary="Change a review case",
    responses=docs.merge(docs.ok(docs.AUDIT_CASE, "The case."), docs.errors(*_REVIEW_KEY, "UNKNOWN_CASE")),  # fmt: skip
)
async def update_audit_case(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    case_id: _CaseId,
    body: Annotated[AuditCaseUpdate, Body()],
) -> dict[str, Any]:
    """Its `title`, `question` or `status` (`open`, `closed`: a closed case
    takes no new items or notes until reopened)."""
    actor = await require_admin(request, session)
    service = _service(request)
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    if not changes:
        _invalid("body", "Give `title`, `question` or `status`")

    def work() -> dict[str, Any]:
        service.review.update_case(case_id, actor, **changes)
        return service.review.case(case_id)

    try:
        return await asyncio.to_thread(work)
    except UnknownCase as exc:
        raise _unknown_case(exc) from exc


@router.post(
    "/cases/{case_id}/items",
    response_model=AuditCaseItem,
    status_code=status.HTTP_201_CREATED,
    summary="Add an item to a case",
    responses=docs.merge(docs.ok(docs.AUDIT_CASE_ITEM, "The item; its snapshot is now linked to the case.", 201), docs.errors(*_SUBJECT_ERRORS, "UNKNOWN_CASE", "CASE_CLOSED")),  # fmt: skip
)
async def add_audit_case_item(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    case_id: _CaseId,
    body: Annotated[AuditCaseItemRequest, Body()],
) -> dict[str, Any]:
    """A basket item (`order`, `episode`, `finding`, `gap`, `gateway`) or a
    behavioural `candidate`, with the snapshot it comes from. A finding or
    candidate must exist in the snapshot (`404 UNKNOWN_ENTITY`); the other
    kinds are references, as the basket holds them."""
    actor = await require_admin(request, session)
    service = _service(request)

    def work() -> dict[str, Any]:
        service.descriptor(body.snapshot_id)
        if body.kind in ("finding", "candidate"):
            _require_subject(service, body.snapshot_id, body.kind, body.ref)
        item_id = service.review.add_item(case_id, body.snapshot_id, body.kind, body.ref, actor)  # fmt: skip
        item: dict[str, Any] = next(i for i in service.review.case(case_id)["items"] if i["item_id"] == item_id)  # fmt: skip
        return item

    try:
        return await _in_snapshot(work)
    except UnknownEntity as exc:
        raise _error(404, {"code": "UNKNOWN_ENTITY", "message": str(exc)}) from exc
    except UnknownCase as exc:
        raise _unknown_case(exc) from exc
    except CaseClosed as exc:
        raise _case_closed(exc) from exc


@router.delete(
    "/cases/{case_id}/items/{item_id}",
    response_model=AuditCase,
    summary="Remove an item from a case",
    responses=docs.merge(docs.ok(docs.AUDIT_CASE, "The case; the item is kept, marked removed."), docs.errors(*_REVIEW_KEY, "UNKNOWN_CASE", "UNKNOWN_ITEM", "CASE_CLOSED")),  # fmt: skip
)
async def remove_audit_case_item(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    case_id: _CaseId,
    item_id: _ItemId,
) -> dict[str, Any]:
    """Mark the item removed, by whom and when: nothing is deleted."""
    actor = await require_admin(request, session)
    service = _service(request)

    def work() -> dict[str, Any]:
        service.review.remove_item(case_id, item_id, actor)
        return service.review.case(case_id)

    try:
        return await asyncio.to_thread(work)
    except UnknownCase as exc:
        raise _unknown_case(exc) from exc
    except UnknownItem as exc:
        raise _error(404, {"code": "UNKNOWN_ITEM", "message": f"Case {case_id} has no item {exc.args[0]!r}"}) from exc  # fmt: skip
    except CaseClosed as exc:
        raise _case_closed(exc) from exc


@router.post(
    "/cases/{case_id}/notes",
    response_model=AuditCaseNote,
    status_code=status.HTTP_201_CREATED,
    summary="Add a note to a case",
    responses=docs.merge(docs.ok(docs.AUDIT_CASE_NOTE, "The note.", 201), docs.errors(*_REVIEW_KEY, "UNKNOWN_CASE", "CASE_CLOSED")),  # fmt: skip
)
async def add_audit_case_note(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    case_id: _CaseId,
    body: Annotated[AuditCaseNoteRequest, Body()],
) -> dict[str, Any]:
    """A reviewer's note; the calling ADMIN gateway is its author."""
    author = await require_admin(request, session)
    service = _service(request)
    try:
        return await asyncio.to_thread(service.review.add_note, case_id, body.body, author)  # fmt: skip
    except UnknownCase as exc:
        raise _unknown_case(exc) from exc
    except CaseClosed as exc:
        raise _case_closed(exc) from exc


@router.get(
    "/review-log",
    response_model=AuditReviewLog,
    summary="The review change log",
    responses=docs.merge(docs.ok(docs.AUDIT_REVIEW_LOG, "Changes, newest first."), docs.errors(*_REVIEW_KEY)),  # fmt: skip
)
async def audit_review_log(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    case_id: Annotated[str | None, Query(min_length=1, max_length=40, description="One case's changes.")] = None,  # fmt: skip
    snapshot_id: Annotated[str | None, Query(min_length=1, max_length=64, description="One snapshot's changes.")] = None,  # fmt: skip
    limit: _Limit = _DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Every review change: who, when, what (`disposition.set`,
    `case.create`, `case.update`, `case.item_add`, `case.item_remove`,
    `case.note`), and the state before and after."""
    await require_admin(request, session)
    service = _service(request)
    return {"entries": await asyncio.to_thread(service.review.log, case_id, snapshot_id, limit)}  # fmt: skip


@router.get(
    "/behaviour",
    response_model=AuditBehaviour,
    summary="The behavioural lane",
    responses=docs.merge(docs.ok(docs.AUDIT_BEHAVIOUR, "The latest scan and its detectors' candidates."), docs.errors(*_REVIEW_KEY, "UNKNOWN_SNAPSHOT", "UNKNOWN_ENTITY", "AUDIT_SOURCE_UNAVAILABLE")),  # fmt: skip
)
async def audit_behaviour(
    request: Request,
    session: Annotated[Session, Depends(auth)],
    snapshot_id: _SnapshotId,
    symbol: Annotated[str | None, Query(min_length=1, max_length=64, description="Only candidates whose key names this symbol (the Patterns tab).")] = None,  # fmt: skip
) -> dict[str, Any]:
    """The behavioural lane (design §4.3, §9.6): the latest `scan` job of
    the snapshot, in any state, and the latest succeeded one's detectors.
    Each detector has its state and reason, its rule's and the profile's
    versions, every threshold, its windows, comparisons and baseline, and
    its candidate groups, newest scan only: per-rule `strength` and
    `escalated` (review priority), never a severity, and each group's
    current disposition. Without a succeeded scan, `result` is null and
    `detectors` empty: not "no candidates". The full result, with every
    component, is `GET /results/{job_id}`."""
    await require_admin(request, session)
    service = _service(request)

    def work() -> dict[str, Any]:
        if symbol is not None and symbol not in {s.symbol for s in service.descriptor(snapshot_id).symbols}:  # fmt: skip
            raise UnknownEntity(f"no record of symbol {symbol!r} in this snapshot")
        return service.behaviour(snapshot_id, symbol)

    try:
        return await asyncio.to_thread(work)
    except SnapshotUnavailable as exc:
        raise _snapshot_error(exc) from exc
    except UnknownEntity as exc:
        raise _unknown_symbol(exc) from exc
