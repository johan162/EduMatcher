"""``python -m miquiz.healthcheck``, the container health check (design §12.3)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from miquiz import healthcheck
from miquiz.config import Config


class _Handler(BaseHTTPRequestHandler):
    status = 200

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        code = self.status if self.path == "/healthz" else 404
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


@pytest.fixture
def server() -> Iterator[HTTPServer]:
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def config_for(data_dir: Path, port: int, bind: str = "0.0.0.0") -> Config:
    return Config(data_dir=data_dir, port=port, bind=bind)


def test_healthy_server_exits_0(server: HTTPServer, data_dir: Path) -> None:
    port = server.server_address[1]
    assert healthcheck.check(config_for(data_dir, port)) == 0


def test_error_status_exits_1(
    server: HTTPServer, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_Handler, "status", 503)
    assert healthcheck.check(config_for(data_dir, server.server_address[1])) == 1


def test_nothing_listening_exits_1(data_dir: Path) -> None:
    probe = HTTPServer(("127.0.0.1", 0), _Handler)
    port = probe.server_address[1]
    probe.server_close()
    assert healthcheck.check(config_for(data_dir, port)) == 1


def test_proxy_variables_are_ignored(
    server: HTTPServer, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Runtimes pass the host's proxy in; 127.0.0.1 must still be reached directly.
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert healthcheck.check(config_for(data_dir, server.server_address[1])) == 0


@pytest.mark.parametrize(
    ("bind", "host"),
    [
        ("0.0.0.0", "127.0.0.1"),
        ("::", "127.0.0.1"),
        ("10.1.2.3", "10.1.2.3"),
        ("::1", "[::1]"),  # an IPv6 literal needs brackets in a URL
    ],
)
def test_url_follows_the_bind_address(data_dir: Path, bind: str, host: str) -> None:
    url = healthcheck.url(config_for(data_dir, 8700, bind))
    assert url == f"http://{host}:8700/healthz"


def test_main_reads_the_config_from_the_environment(
    server: HTTPServer, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIQUIZ_DATA_DIR", str(data_dir))
    monkeypatch.setenv("MIQUIZ_PORT", str(server.server_address[1]))
    assert healthcheck.main() == 0


def test_main_with_a_broken_config_exits_1(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIQUIZ_DATA_DIR", str(data_dir))
    monkeypatch.setenv("MIQUIZ_PORT", "not-a-port")
    assert healthcheck.main() == 1
