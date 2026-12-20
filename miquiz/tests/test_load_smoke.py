"""Load smoke test: a class of 100 students autosaving (design §14,
workplan MQ14).

A real ``miquiz-srv`` runs in its own process, as in production, and 100
threads in the test act as the students' browsers over HTTP. Each signs in
and starts a practice exam. Two phases follow:

- **Burst.** All 100 save at the same instant. Every save must succeed: no
  ``database is locked`` and no 5xx. (An in-process version of this test,
  with about 100 concurrent writers, found SQLite lock starvation; the
  write gate in ``miquiz.db`` fixes it, and ``test_db`` reproduces it.)
- **Paced class.** Each student saves a few more times with a pause
  between saves, as a class does while reading questions. The latency
  target applies here.

A burst has no latency target: one process serves one save at a time under
the GIL, so the hundredth simultaneous save waits for the 99 before it.
"""

from __future__ import annotations

import os
import random
import re
import signal
import statistics
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from miquiz import profile_store, settings
from miquiz import bank as bank_module
from miquiz.config import Config
from miquiz.db import Connection, transaction
from miquiz.profiles import Profile
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import PASSWORD, make_account
from tests.people_helpers import ACTOR

STUDENTS = 100
PACED_SAVES = 4
THINK_SECONDS = (1.0, 3.0)  # about 50 saves a second from the whole class
# The workplan's target is p95 < 100 ms on the developer machine; the test
# prints the measured value. The suite runs beside other tests under xdist
# and on slower CI runners, so the hard limit has headroom.
P95_LIMIT = 0.3
CSRF = re.compile(r'name="csrf_token" value="([^"]+)"')


@pytest.fixture
def classroom(db: Connection, bank: SyntheticBank) -> list[str]:
    bank_module.import_bank(
        db,
        bank.questions_path.read_bytes(),
        bank.answers_path.read_bytes(),
        now=FROZEN_AT,
        uploaded_by=None,
        activate=True,
    )
    with transaction(db):
        pid = profile_store.create(
            db,
            Profile(name="Load", kind="practice", question_count=PACED_SAVES + 1),
            actor_id=ACTOR,
            now=FROZEN_AT,
        )
        settings.put(db, "default_practice_profile_id", pid)
    emails = [f"s{n:03d}@school.se" for n in range(STUDENTS)]
    for email in emails:
        make_account(db, email)
    return emails


@pytest.fixture
def server(config: Config, classroom: list[str], free_tcp_port: int) -> Iterator[str]:
    base = f"http://127.0.0.1:{free_tcp_port}"
    srv = Path(sys.executable).with_name("miquiz-srv")
    proc = subprocess.Popen(
        [str(srv), "--data-dir", str(config.data_dir), "--bind", "127.0.0.1"]
        + ["--port", str(free_tcp_port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env={k: v for k, v in os.environ.items() if not k.startswith("MIQUIZ_")},
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                if httpx2.get(f"{base}/healthz", trust_env=False).status_code == 200:
                    break
            except httpx2.TransportError:
                pass
            assert proc.poll() is None, proc.stderr.read() if proc.stderr else ""
            assert time.monotonic() < deadline, "miquiz-srv did not come up"
            time.sleep(0.1)
        yield base
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            _, err = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:  # pragma: no cover
            proc.kill()
            _, err = proc.communicate()
        assert b"Traceback" not in err, err.decode()[-3000:]


def _sign_in(client: httpx2.Client, email: str) -> str:
    page = client.get("/login")
    found = CSRF.search(page.text)
    assert found
    response = client.post(
        "/login",
        data={"email": email, "password": PASSWORD, "csrf_token": found[1]},
    )
    assert response.status_code == 303, response.status_code
    home = client.get("/student")
    token = CSRF.search(home.text)
    assert token, home.status_code
    return token[1]


def test_a_class_autosaving(server: str, db: Connection) -> None:
    paced: list[float] = []
    failures: list[str] = []
    lock = threading.Lock()
    burst = threading.Barrier(STUDENTS)

    def save(client: httpx2.Client, token: str, aid: int, pos: int) -> float:
        t0 = time.perf_counter()
        response = client.post(
            f"/student/attempt/{aid}/q/{pos}",
            data={"csrf_token": token, "s": ["A", "C"]},
            headers={"HX-Request": "true"},
        )
        elapsed = time.perf_counter() - t0
        if response.status_code != 200 or "Saved" not in response.text:
            raise AssertionError(f"q{pos}: {response.status_code}")
        return elapsed

    def student(n: int) -> None:
        rng = random.Random(n)
        try:
            with httpx2.Client(
                base_url=server,
                headers={"Origin": server},
                trust_env=False,  # never through a proxy
                timeout=60,
            ) as client:
                token = _sign_in(client, f"s{n:03d}@school.se")
                started = client.post(
                    "/student/start/practice", data={"csrf_token": token}
                )
                assert started.status_code == 303, started.status_code
                aid = int(started.headers["location"].split("/")[3])
                burst.wait(timeout=120)
                save(client, token, aid, 1)
                for pos in range(2, PACED_SAVES + 2):
                    time.sleep(rng.uniform(*THINK_SECONDS))
                    elapsed = save(client, token, aid, pos)
                    with lock:
                        paced.append(elapsed)
        except Exception as exc:  # report every thread's failure, not just one
            with lock:
                failures.append(f"s{n:03d}: {exc!r}"[:300])
            burst.abort()

    threads = [threading.Thread(target=student, args=(n,)) for n in range(STUDENTS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=180)
    assert not any(t.is_alive() for t in threads)

    assert failures == []
    p95 = statistics.quantiles(paced, n=20)[18]
    print(f"\npaced autosave p95 {p95 * 1000:.1f} ms over {len(paced)} saves")
    assert p95 < P95_LIMIT
    saved = db.execute("SELECT COUNT(*) FROM attempt_item WHERE selected = 5")
    assert saved.fetchone()[0] == STUDENTS * (PACED_SAVES + 1)  # A + C everywhere
