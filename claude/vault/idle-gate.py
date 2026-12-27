#!/usr/bin/python3
"""Throttle claude-mem-inference.service while the local 35B LLM is actively generating.

Reads the active llama-server child port from ~/AI/llama-server.log and polls its
local Prometheus /metrics endpoint. When requests_processing + requests_deferred > 0,
applies a runtime CPUQuota=25% so DDR4 bandwidth stays free for the 35B model without
breaking HTTP connections or losing queued observations. Restores CPUQuota=infinity
once the 35B server has been idle for IDLE_RELEASE_SEC (or is stopped).
"""
from __future__ import annotations

import logging
import re
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

LOG_PATH = Path.home() / "AI" / "llama-server.log"
SERVICE = "claude-mem-inference.service"
POLL_SEC = 2.0
IDLE_RELEASE_SEC = 15.0
BUSY_QUOTA = "25%"
IDLE_QUOTA = ""

PORT_RE = re.compile(r"listening on http://127\.0\.0\.1:(\d+)")
METRIC_RE = re.compile(r"^llamacpp:requests_(?:processing|deferred)\s+([0-9.eE+-]+)", re.M)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] idle-gate: %(message)s",
)
logger = logging.getLogger("idle-gate")

_stop = False


def _find_child_port() -> int | None:
    if not LOG_PATH.exists():
        return None
    try:
        size = LOG_PATH.stat().st_size
        with LOG_PATH.open("rb") as f:
            # Scan the beginning (startup) and tail if log is large.
            head = f.read(min(size, 32768)).decode("utf-8", errors="ignore")
            tail = ""
            if size > 32768:
                f.seek(max(0, size - 65536))
                tail = f.read().decode("utf-8", errors="ignore")
        matches = PORT_RE.findall(tail) or PORT_RE.findall(head)
        return int(matches[-1]) if matches else None
    except OSError:
        return None


def _is_35b_busy(port: int) -> bool | None:
    """Return True if busy, False if idle, None if unreachable."""
    url = f"http://127.0.0.1:{port}/metrics"
    try:
        req = urllib.request.Request(url)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=1.5) as resp:
            text = resp.read().decode("utf-8", errors="ignore")
        values = [float(v) for v in METRIC_RE.findall(text)]
        if not values:
            return None
        return sum(values) > 0.0
    except OSError:
        return None


def _set_quota(quota: str) -> None:
    subprocess.run(
        ["systemctl", "--user", "set-property", "--runtime", SERVICE, f"CPUQuota={quota}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=5,
        check=False,
    )


def _handle_stop(signum, frame) -> None:
    global _stop
    _stop = True


def main() -> int:
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    port = _find_child_port()
    throttled = False
    last_busy_at = 0.0
    logger.info("Started (busy=%s, idle=%s, release=%.0fs)", BUSY_QUOTA, IDLE_QUOTA, IDLE_RELEASE_SEC)

    try:
        while not _stop:
            busy = _is_35b_busy(port) if port else None
            if busy is None:
                port = _find_child_port()
                busy = _is_35b_busy(port) if port else None

            now = time.monotonic()
            if busy is True:
                last_busy_at = now
                if not throttled:
                    _set_quota(BUSY_QUOTA)
                    throttled = True
                    logger.info("35B active on :%s -> %s CPUQuota=%s", port, SERVICE, BUSY_QUOTA)
            elif throttled and (busy is None or (now - last_busy_at) >= IDLE_RELEASE_SEC):
                _set_quota(IDLE_QUOTA)
                throttled = False
                logger.info("35B idle/stopped -> %s CPUQuota=%s", SERVICE, IDLE_QUOTA)

            time.sleep(POLL_SEC)
    finally:
        if throttled:
            _set_quota(IDLE_QUOTA)
            logger.info("Exiting -> restored %s CPUQuota=%s", SERVICE, IDLE_QUOTA)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
