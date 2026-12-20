from __future__ import annotations

import itertools
import os
import shutil
import socket
import tempfile
import time
from collections.abc import Generator
from typing import Any, Protocol, TypeVar
from pathlib import Path

import pytest

pytest_plugins = ["tests.support.actors"]

#: A data directory of the suite's own, so that what the suite reads and
#: writes does not depend on what happens to be deployed on the machine
#: running it. A leftover ``ref_data/engine_config.json`` from an older schema
#: made 104 tests fail with "compiled config has schema version 3"; tests that
#: persist GTC orders left ``gtc_orders.json`` behind in ``src/data``. Neither
#: is a property of the code under test.
#:
#: This has to run before the first ``edumatcher`` import below, and cannot be
#: a fixture: ``config.py`` reads ``EDUMATCHER_DATA_DIR`` once at import time
#: and freezes ``DATA_DIR`` -- and every path derived from it -- as module
#: constants. By the time any fixture runs they are already bound.
_DATA_DIR = tempfile.mkdtemp(prefix="edumatcher-tests-")
os.environ["EDUMATCHER_DATA_DIR"] = _DATA_DIR

from edumatcher.config import DATA_DIR  # noqa: E402
from edumatcher.logclient import discovery as log_discovery  # noqa: E402
from edumatcher.models.order import Order, OrderType, Side, TIF  # noqa: E402
from edumatcher.models.trade import (  # noqa: E402
    Trade,
    reset_trade_ids_for_tests,
    set_run_seq,
)

# An import added above the block that sets the variable would silently put
# the suite back on the machine's data directory, which is precisely the
# failure this is here to prevent -- and its symptom is 104 unrelated tests
# failing, not an obvious one. Fail at collection instead.
assert DATA_DIR == Path(_DATA_DIR).resolve(), (
    f"the test suite resolved DATA_DIR to {DATA_DIR}, not its own "
    f"{_DATA_DIR} -- something imported edumatcher.config before "
    f"tests/conftest.py set EDUMATCHER_DATA_DIR"
)


def _raise_fd_soft_limit(target: int = 8192) -> None:
    """Give every test process room for the sockets the suite opens.

    macOS starts GUI-launched shells (Terminal, iTerm, IDEs) with a soft
    ``RLIMIT_NOFILE`` of 256; Linux usually gives 1024 or more. An xdist
    worker runs hundreds of gateway tests, each binding and connecting
    several ZeroMQ and TCP sockets, and ZeroMQ closes its sockets
    asynchronously -- so a worker can sit above 256 descriptors for a while.
    Once it does, libzmq's I/O thread fails ``socket()``/``accept()`` with
    EMFILE *silently* and keeps retrying: SUBs never receive ("engine SUB
    never connected", "console listener did not catch up") and PUSHes with
    ZMQ_IMMEDIATE refuse to send (ALF ``ENGINE_UNAVAILABLE``). None of those
    symptoms mentions descriptors, which made this look like a timing bug.

    Runs at conftest import, i.e. once in the controller and once in every
    xdist worker; child processes the tests spawn inherit it. 8192 stays
    below macOS's ``OPEN_MAX`` (10240), above which ``setrlimit`` can fail
    even when the hard limit reads as unlimited.
    """
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft == resource.RLIM_INFINITY or soft >= target:
        return
    new_soft = target if hard == resource.RLIM_INFINITY else min(target, hard)
    if new_soft <= soft:
        return
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (new_soft, hard))
    except ValueError, OSError:
        pass  # keep the default; the descriptor-heavy tests will say so


_raise_fd_soft_limit()


def pytest_sessionfinish() -> None:
    shutil.rmtree(_DATA_DIR, ignore_errors=True)


def free_ports(count: int) -> list[int]:
    """*count* distinct free TCP ports, allocated **simultaneously**.

    The obvious helper -- bind to port 0, read the number, close, repeat --
    cannot promise distinct ports. Once the socket is closed the kernel may
    hand the same ephemeral port to the very next call, and measured on a
    Linux dev box that happens about once in three thousand four-port
    allocations. macOS allocates differently and effectively never does,
    which is why this was a Linux-only failure.

    When it does happen the symptom is baffling rather than obvious: two
    services in one fixture are handed the same port, the first to bind wins,
    the second dies with EADDRINUSE *despite* SO_REUSEADDR -- the port is
    actively listening, not in TIME_WAIT -- and a client connecting to it
    reaches the wrong service and hangs waiting for a reply that will never
    come.

    Holding every socket open until all *count* have been bound makes a
    duplicate impossible within one call.

    The ports are also taken from *below* the kernel's ephemeral range
    (32768-60999 on Linux, 49152+ on macOS), never via ``bind(port 0)``.
    An ephemeral port is free only until the caller binds it, and in that
    window any outgoing ``connect()`` -- another xdist worker's ZMQ or HTTP
    client -- may be handed the same number as its source port. On a slow CI
    runner that window is wide enough to lose: the service then dies with
    EADDRINUSE. The kernel never picks a source port outside the ephemeral
    range, and each xdist worker scans its own block of it, so neither the
    machine nor a sibling worker can take a port between the probe here and
    the caller's bind.
    """
    picked: list[socket.socket] = []
    try:
        for _ in range(_PORT_BLOCK_SIZE):
            if len(picked) == count:
                break
            port = _PORT_BLOCK_START + next(_port_cursor) % _PORT_BLOCK_SIZE
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                sock.close()
                continue
            picked.append(sock)
        if len(picked) < count:
            raise RuntimeError(f"no {count} free ports in this worker's block")
        return [int(sock.getsockname()[1]) for sock in picked]
    finally:
        for sock in picked:
            sock.close()


def _port_block() -> tuple[int, int]:
    """(start, size) of this xdist worker's share of ports 20000-32767."""
    low, high = 20000, 32768
    workers = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1"))
    index = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw"))
    size = (high - low) // max(workers, 1)
    return low + index * size, size


_PORT_BLOCK_START, _PORT_BLOCK_SIZE = _port_block()
#: Advances on every probe, so a port just handed out is not offered again
#: until the whole block has been cycled through.
_port_cursor = itertools.count()


def free_port() -> int:
    """One free TCP port. Safe on its own; use :func:`free_ports` for several."""
    return free_ports(1)[0]


#: The replay fixtures, anchored to this file rather than to the working
#: directory. A ``Path("tests/fixtures/replay")`` resolves against the cwd, so
#: running pytest from anywhere but the repo root made every glob over it
#: return nothing -- and a parametrize over an empty list is zero test cases,
#: which pytest reports as success. Sixteen tests silently ceased to exist.
REPLAY_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "replay"


def replay_logs() -> list[Path]:
    """Every replay fixture log, and never an empty list.

    The assertion is the point. Returning nothing is the failure mode that
    hides itself, so it is turned into a loud one here rather than left to be
    noticed by whoever wonders why the suite got faster.
    """
    logs = sorted(REPLAY_FIXTURES.glob("*.log"))
    assert logs, f"no replay fixtures under {REPLAY_FIXTURES}"
    return logs


def wait_for_listener(host: str, port: int, timeout: float = 5.0) -> None:
    """Block until *port* actually accepts a connection.

    The only true readiness signal for a server started on a thread. Two
    weaker ones are in use around the suite and both fail the same way on a
    loaded machine:

    * a fixed ``time.sleep(0.15)``, which is a guess about how long a thread
      takes to schedule;
    * polling a gateway's ``_server`` attribute, which every gateway assigns
      *before* it calls ``bind()`` and ``listen()`` -- so the wait ends while
      the port is still refusing connections.

    Both pass on an idle Mac and fail on a busy Linux box, which is exactly
    the class of flake that gets written off as infrastructure.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.02)
    raise AssertionError(f"nothing started listening on {host}:{port} in {timeout}s")


class _Closeable(Protocol):
    def close(self) -> object: ...


_C = TypeVar("_C", bound=_Closeable)

_OPENED: list[_Closeable] = []


def opened(resource: _C) -> _C:
    """Register a resource to be closed when the test ends.

    A test that opens an index and reads from it across several statements
    reads better without a ``with`` around the whole body, but a connection
    nobody closes is still a leak -- and since Python 3.14 sqlite3 says so,
    with a ``ResourceWarning`` attributed to whichever unrelated line the
    collector happened to be running. Wrapping the open at the call site
    keeps the closing explicit and deterministic. Sockets, files and event
    loops warn the same way, so anything with a ``close()`` can be passed.
    """
    _OPENED.append(resource)
    return resource


@pytest.fixture(autouse=True)
def _close_registered_resources() -> Generator[None, None, None]:
    yield
    while _OPENED:
        _OPENED.pop().close()


@pytest.fixture
def descriptors_above_1023() -> Generator[None, None, None]:
    """Hold enough descriptors open that the next socket lands above 1023.

    That is the range ``select()`` cannot watch. The soft limit is raised
    for the duration of the test: macOS gives GUI-launched shells 256, where
    opening 1100 descriptors fails halfway and -- before this fixture --
    leaked the ones already opened, so every later test in the run failed
    with EMFILE too.
    """
    import resource

    held_count = 1100
    needed = held_count + 256
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft != resource.RLIM_INFINITY and soft < needed:
        if hard != resource.RLIM_INFINITY and hard < needed:
            pytest.skip(f"needs {needed} file descriptors, hard limit is {hard}")
        resource.setrlimit(resource.RLIMIT_NOFILE, (needed, hard))
    held: list[int] = []
    try:
        for _ in range(held_count):
            held.append(os.open(os.devnull, os.O_RDONLY))
        yield
    finally:
        for fd in held:
            os.close(fd)
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-goldens",
        action="store_true",
        default=False,
        help=(
            "Rewrite tests/fixtures/replay/*.expected.*.txt from current output. "
            "Read the diff before committing it."
        ),
    )


@pytest.fixture
def update_goldens(request: pytest.FixtureRequest) -> bool:
    """True when the run was asked to regenerate golden files."""
    return bool(request.config.getoption("--update-goldens"))


@pytest.fixture(autouse=True)
def _no_log_server_probe_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """Don't make every test that configures logging wait for a log server."""
    monkeypatch.setattr(log_discovery, "PROBE_WAIT_SEC", 0.0)


@pytest.fixture(autouse=True)
def _configure_trade_id_run() -> Generator[None, None, None]:
    reset_trade_ids_for_tests()
    set_run_seq(0)
    yield
    reset_trade_ids_for_tests()


@pytest.fixture(autouse=True)
def _no_live_log_server_detection(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep the suite off whatever ``pm-log-srv`` happens to be running.

    Every ``pm-*`` process probes ``localhost:5600`` at startup and attaches
    its logging to any server it finds. On a developer machine with the
    simulator up, that silently pointed the test suite at a live production
    log database -- one run added 218 connection rows to it. Tests must not
    write to a real system just because one is running.

    Tests that are *about* discovery opt back in with
    ``@pytest.mark.real_log_discovery``; they stand up their own server on
    a free port.
    """
    if "real_log_discovery" in request.keywords:
        return
    from edumatcher.logclient import discovery

    monkeypatch.setattr(discovery, "_probe_server", lambda *args, **kwargs: False)


@pytest.fixture(autouse=True)
def _engine_reject_count_invariant(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Generator[None, None, None]:
    """Every Engine built in any test must count exactly the rejects it sends.

    engine.metrics.rejects is fed by four funnel methods; this checks the
    total against the order-flow acks with accepted=False actually published
    (tests/engine_invariants.py). Suite-wide, so a reject site that bypasses
    the funnel fails whichever existing test exercises it.
    """
    if "perf" in request.keywords:
        # A benchmark measures the engine; a Python proxy on every publish
        # (and a JSON decode per ack) would measure this harness instead.
        yield
        return
    from edumatcher.engine.main import Engine
    from edumatcher.models.combo import ComboOrder
    from tests.engine_invariants import (
        assert_aon_combo_atomic_at_acceptance,
        assert_reject_count_matches,
        install_reject_tally,
    )

    engines: list[Engine] = []
    original_init = Engine.__init__
    original_accept_combo = Engine._accept_combo

    def init(self: Engine, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        install_reject_tally(self)
        engines.append(self)

    monkeypatch.setattr(Engine, "__init__", init)

    def checked_accept_combo(
        self: Engine,
        combo: ComboOrder,
        *,
        publish_ack: bool = True,
        is_seed: bool = False,
    ) -> bool:
        accepted = original_accept_combo(
            self, combo, publish_ack=publish_ack, is_seed=is_seed
        )
        if accepted:
            assert_aon_combo_atomic_at_acceptance(combo)
        return accepted

    monkeypatch.setattr(Engine, "_accept_combo", checked_accept_combo)
    yield
    for engine in engines:
        assert_reject_count_matches(engine)


@pytest.fixture(autouse=True)
def _auction_fill_invariant(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None, None, None]:
    from edumatcher.engine.order_book import OrderBook
    from tests.engine_invariants import assert_auction_invariants

    fills: list[tuple[Trade, Order, Order]] = []
    original = OrderBook._apply_fill

    def checked(
        book: OrderBook,
        aggressor: Order,
        passive: Order,
        fill_qty: int,
        fill_price: int,
        trades: list[Trade],
        events: list[Order],
        now: int,
        both_resting: bool = False,
    ) -> None:
        original(
            book,
            aggressor,
            passive,
            fill_qty,
            fill_price,
            trades,
            events,
            now,
            both_resting=both_resting,
        )
        if both_resting:
            fills.append((trades[-1], aggressor, passive))

    monkeypatch.setattr(OrderBook, "_apply_fill", checked)
    yield
    assert_auction_invariants(fills)


@pytest.fixture(autouse=True)
def _no_health_beacons(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep processes under test from beaconing to a real pm-monitor.

    The suite's data directory has no deployed artifact, so the ``monitor``
    section resolves to its defaults -- enabled, sending to 127.0.0.1:5610.
    Every test that runs a real process loop would then feed a developer's
    live pm-monitor, the same trap as ``_no_live_log_server_detection``.

    Tests *about* the reporter opt back in with
    ``@pytest.mark.real_health_reporter`` and point it at their own port.
    """
    if "real_health_reporter" in request.keywords:
        return
    from edumatcher.health.reporter import HealthReporter

    monkeypatch.setattr(
        HealthReporter,
        "from_compiled_config",
        classmethod(lambda cls, process, instance=None: None),
    )


@pytest.fixture(autouse=True)
def _private_clearing_health_endpoint(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Give every test's ClearingProcess.run() its own health endpoint.

    Many clearing tests run the real process loop, in parallel under xdist;
    binding the shipped 127.0.0.1:5563 in each would collide across workers
    (and with a real pm-clearing on the developer's machine). A per-test
    inproc address keeps the real REP socket in the loop without any port.
    """
    import uuid

    from edumatcher.clearing import main as clearing_main

    monkeypatch.setattr(
        clearing_main,
        "CLEARING_HEALTH_BIND_ADDR",
        f"inproc://clearing-health-{uuid.uuid4().hex}",
    )


def make_order(
    *,
    symbol: str = "AAPL",
    side: Side,
    order_type: OrderType,
    qty: int,
    gateway_id: str,
    tif: TIF = TIF.DAY,
    price: int | None = None,
    stop_price: int | None = None,
    visible_qty: int | None = None,
) -> Order:
    return Order.create(
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=qty,
        gateway_id=gateway_id,
        tif=tif,
        price_ticks=price,
        stop_price_ticks=stop_price,
        visible_qty=visible_qty,
    )
