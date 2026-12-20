"""*Admin → Question bank*: versions, upload, activation, deletion and a read-only
browser (design §4.1, §6.1, §10.1; workplan MQ8).

Upload validates the pair and lists every problem by rule and question id;
nothing is stored unless the whole pair is valid. Activation first asks
which profiles in use the new version could not satisfy, and needs a second
confirmation when there are any. Only a version that is not active and that
no exam was drawn from can be deleted. The browser shows the key and the
explanations: it is for admins checking content, never for students.
"""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import Response
from markupsafe import Markup
from starlette.concurrency import run_in_threadpool

from miquiz import bank, profile_store, timefmt
from miquiz.auth import AdminUser
from miquiz.clock import Clock
from miquiz.db import Connection
from miquiz.deps import get_clock, get_db
from miquiz.flash import Message
from miquiz.paging import paginate
from miquiz.profiles import DIFFICULTIES, SOURCES
from miquiz.render import render_inline, render_markdown
from miquiz.routes.common import (
    existing_id,
    page_links,
    parse_page,
    redirect_with_flash,
)
from miquiz.templating import render

router = APIRouter()

Db = Annotated[Connection, Depends(get_db)]
Now = Annotated[Clock, Depends(get_clock)]


def version_id(vid: int) -> int:
    return existing_id(vid)


VersionId = Annotated[int, Depends(version_id)]
BROWSE_PAGE = 25
LETTERS = "ABCDE"
log = logging.getLogger("miquiz")


def _decrypt_answers(encrypted: bytes, passphrase: str) -> bytes:
    def reject(message: str) -> bank.BankRejected:
        return bank.BankRejected([bank.Error("decrypt", None, message)])

    if not passphrase:
        raise reject("Enter the passphrase for the encrypted answers file.")
    if len(passphrase) > 1024 or any(c in passphrase for c in "\r\n\0"):
        raise reject("The passphrase must be at most 1024 characters on one line.")
    if len(encrypted) > bank.MAX_FILE_BYTES + 64 * 1024:
        raise reject("The encrypted answers file is too large.")

    with tempfile.TemporaryDirectory(prefix="miquiz-gpg-") as home:
        try:
            result = subprocess.run(
                [
                    "gpg",
                    "--no-options",
                    "--homedir",
                    home,
                    "--batch",
                    "--no-symkey-cache",
                    "--pinentry-mode",
                    "loopback",
                    "--passphrase-fd",
                    "0",
                    "--max-output",
                    str(bank.MAX_FILE_BYTES),
                    "--output",
                    "-",
                    "--decrypt",
                ],
                input=passphrase.encode("utf-8") + b"\n" + encrypted,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
                check=False,
            )
        except FileNotFoundError as exc:
            raise reject("GnuPG is not installed on the server.") from exc
        except subprocess.TimeoutExpired as exc:
            raise reject("Decryption timed out; the bank was not stored.") from exc
        except OSError as exc:
            log.exception("Could not start GnuPG")
            raise reject(
                "The server could not start GnuPG; check the server logs."
            ) from exc
        finally:
            try:
                subprocess.run(
                    ["gpgconf", "--homedir", home, "--kill", "gpg-agent"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    check=True,
                )
            except OSError, subprocess.SubprocessError:
                log.warning("Could not stop the temporary GnuPG agent", exc_info=True)
    if result.returncode:
        raise reject(
            "Could not decrypt the answers. Check the passphrase and file; "
            "the decrypted file must not exceed 5 MB."
        )
    return result.stdout


def _list_page(
    request: Request, conn: Connection, *, errors: list[bank.Error] | None = None
) -> Response:
    zone = timefmt.get_zone(conn)
    versions = [(timefmt.fmt(v.uploaded_at, zone), v) for v in bank.list_versions(conn)]
    return render(
        request,
        "bank.html",
        {"versions": versions, "zone": str(zone), "errors": errors or []},
        status=400 if errors else 200,
    )


@router.get("/admin/bank")
def bank_page(request: Request, user: AdminUser, conn: Db) -> Response:
    return _list_page(request, conn)


def _activate(
    request: Request,
    conn: Connection,
    version_id: int,
    actor: int,
    clock: Clock,
    confirmed: bool,
) -> Response:
    """Activate, or ask first when it would break profiles in use."""
    broken = profile_store.broken_by(conn, version_id)
    if broken and not confirmed:
        version = bank.get_version(conn, version_id)
        return render(
            request, "bank_activate.html", {"version": version, "broken": broken}
        )
    changed = bank.activate(conn, version_id, now=clock(), actor_id=actor)
    if not changed:
        return redirect_with_flash(
            request,
            "/admin/bank",
            Message("info", f"Version {version_id} was already active."),
        )
    messages = [
        Message("ok", f"Version {version_id} is activated: new exams draw from it.")
    ]
    if broken:
        names = ", ".join(p.name for p in broken)
        messages.append(
            Message(
                "warn", f"These profiles cannot be drawn until they are fixed: {names}."
            )
        )
    return redirect_with_flash(request, "/admin/bank", *messages)


@router.post("/admin/bank/upload")
async def upload(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    questions: Annotated[UploadFile, File()],
    answers: Annotated[UploadFile, File()],
    activate: Annotated[str, Form()] = "",
    answers_passphrase: Annotated[str, Form()] = "",
) -> Response:
    q_bytes = await questions.read()
    a_bytes = await answers.read()

    def work() -> Response:
        try:
            if (answers.filename or "").lower().endswith(".gpg"):
                decrypted = _decrypt_answers(a_bytes, answers_passphrase)
            else:
                decrypted = a_bytes
            result = bank.import_bank(
                conn, q_bytes, decrypted, now=clock(), uploaded_by=user.id
            )
        except bank.BankRejected as exc:
            return _list_page(request, conn, errors=exc.errors)
        if activate == "on":
            return _activate(request, conn, result.version_id, user.id, clock, False)
        text = (
            f"Stored as version {result.version_id} ({result.n_questions} questions). Activate it when you are ready."
            if result.created
            else f"That bank is already present as version {result.version_id}; nothing was added."
        )
        return redirect_with_flash(request, "/admin/bank", Message("ok", text))

    return await run_in_threadpool(work)


@router.post("/admin/bank/{vid:int}/activate")
def activate_version(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    vid: VersionId,
    confirm: Annotated[str, Form()] = "",
) -> Response:
    if bank.get_version(conn, vid) is None:
        raise HTTPException(status_code=404)
    return _activate(request, conn, vid, user.id, clock, confirm == "yes")


def _version_row(conn: Connection, vid: int) -> bank.VersionRow:
    for row in bank.list_versions(conn):
        if row.id == vid:
            return row
    raise HTTPException(status_code=404)


@router.get("/admin/bank/{vid:int}/delete")
def delete_page(
    request: Request, user: AdminUser, conn: Db, vid: VersionId
) -> Response:
    version = _version_row(conn, vid)
    reason = bank.why_kept(active=version.active, attempts=version.attempts)
    return render(request, "bank_delete.html", {"version": version, "reason": reason})


@router.post("/admin/bank/{vid:int}/delete")
def delete_version(
    request: Request,
    user: AdminUser,
    conn: Db,
    clock: Now,
    vid: VersionId,
    confirm: Annotated[str, Form()] = "",
) -> Response:
    if confirm != "yes":
        raise HTTPException(status_code=400, detail="Confirm the deletion first.")
    try:
        bank.delete(conn, vid, now=clock(), actor_id=user.id)
    except bank.UnknownBankVersion:
        raise HTTPException(status_code=404) from None
    except bank.BankInUse as exc:
        message = Message("bad", f"Version {vid} was not deleted. {exc}")
    else:
        message = Message("ok", f"Version {vid} is deleted.")
    return redirect_with_flash(request, "/admin/bank", message)


# --- the browser ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Statement:
    letter: str
    text: Markup
    correct: bool
    explanation: Markup | None


@dataclass(frozen=True)
class QuestionView:
    id: str
    title: Markup
    area: str
    difficulty: str
    source: str
    numerical: bool
    scenario: Markup | None
    conventions: Markup | None
    statements: list[Statement]
    note: Markup | None
    max_points: int
    book_refs: list[str]


def _view(
    q: dict[str, Any], a: dict[str, Any], areas: dict[str, str], boxes: dict[str, str]
) -> QuestionView:
    letters = {s["id"]: LETTERS[i] for i, s in enumerate(q["statements"])}
    keyed = {s["statement_id"]: s for s in a["statements"]}
    statements = [
        Statement(
            letters[s["id"]],
            render_inline(s["text"], letters),
            bool(keyed[s["id"]]["correct"]),
            (
                render_markdown(keyed[s["id"]]["explanation"], letters)
                if keyed[s["id"]].get("explanation")
                else None
            ),
        )
        for s in q["statements"]
    ]
    box = q.get("conventions")
    return QuestionView(
        id=q["id"],
        title=render_inline(q["title"]),
        area=str(areas.get(q["area"], q["area"])),
        difficulty=q["difficulty"],
        source=q["source"],
        numerical=bool(q["numerical"]),
        scenario=render_markdown(q["scenario"], letters) if q.get("scenario") else None,
        conventions=render_markdown(boxes[box]) if box and box in boxes else None,
        statements=statements,
        note=render_markdown(a["note"], letters) if a.get("note") else None,
        max_points=int(a["max_points"]),
        book_refs=list(q.get("book_refs") or []),
    )


@router.get("/admin/bank/{vid:int}")
def browse(
    request: Request,
    user: AdminUser,
    conn: Db,
    vid: VersionId,
    area: Annotated[str, Query(max_length=100)] = "",
    difficulty: Annotated[str, Query(max_length=20)] = "",
    source: Annotated[str, Query(max_length=30)] = "",
    page: Annotated[str, Query(max_length=10)] = "1",
) -> Response:
    version = bank.get_version(conn, vid)
    if version is None:
        raise HTTPException(status_code=404)
    qdoc = json.loads(version.questions_json)
    adoc = json.loads(version.answers_json)
    areas = {a["id"]: a["name"] for a in qdoc["areas"]}
    area = area if area in areas else ""
    difficulty = difficulty if difficulty in DIFFICULTIES else ""
    source = source if source in SOURCES else ""
    keys = {a["question_id"]: a for a in adoc["answers"]}
    order = {a: i for i, a in enumerate(areas)}
    chosen = sorted(
        (
            q
            for q in qdoc["questions"]
            if (not area or q["area"] == area)
            and (not difficulty or q["difficulty"] == difficulty)
            and (not source or q["source"] == source)
        ),
        key=lambda q: (order.get(q["area"], len(order)), q["id"]),
    )
    paging = paginate(len(chosen), parse_page(page), BROWSE_PAGE)
    shown = chosen[paging.offset : paging.offset + paging.limit]
    boxes = dict(qdoc.get("conventions") or {})
    params = [
        (k, v)
        for k, v in (("area", area), ("difficulty", difficulty), ("source", source))
        if v
    ]
    return render(
        request,
        "bank_browse.html",
        {
            "version": version,
            "questions": [_view(q, keys[q["id"]], areas, boxes) for q in shown],
            "areas": areas,
            "difficulties": DIFFICULTIES,
            "sources": SOURCES,
            "f": {"area": area, "difficulty": difficulty, "source": source},
            "paging": paging,
            "links": page_links(f"/admin/bank/{vid}", params, paging),
        },
    )
