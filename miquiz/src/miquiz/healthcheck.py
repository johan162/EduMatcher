"""Container health check: ``python -m miquiz.healthcheck`` (design §12.3).

A module rather than an inline ``python -c`` string, because the runtimes
pass a health command on differently: Docker keeps a ``CMD`` array as is,
while Podman's compose path split one ``-c`` argument at its spaces and
broke it. A module name has no spaces to split.

It asks ``/healthz`` on the address the server listens on, read from the
same config as ``miquiz-srv`` (so a changed ``MIQUIZ_PORT`` is followed),
and ignores proxy variables: runtimes pass the host's ``http_proxy`` into
the container, and a request for the container itself must never go to a
proxy. Exit 0 healthy, 1 not.
"""

from __future__ import annotations

import sys
import urllib.request

from miquiz.config import Config, ConfigError, load_config

TIMEOUT_SECONDS = 3.0
_ANY_ADDRESS = {"0.0.0.0", "::", ""}


def url(config: Config) -> str:
    host = "127.0.0.1" if config.bind in _ANY_ADDRESS else config.bind
    if ":" in host:  # an IPv6 literal
        host = f"[{host}]"
    return f"http://{host}:{config.port}/healthz"


def check(config: Config) -> int:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url(config), timeout=TIMEOUT_SECONDS) as response:
            return 0 if response.status == 200 else 1
    except OSError:  # URLError, HTTPError, timeouts, refused connections
        return 1


def main() -> int:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"miquiz healthcheck: {exc}", file=sys.stderr)
        return 1
    return check(config)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
