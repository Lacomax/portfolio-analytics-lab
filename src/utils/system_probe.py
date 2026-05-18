"""Lightweight system-state probe for IB connection diagnostics.

When the bot can't connect to IB (``WinError 1225`` / ``ConnectionRefusedError``)
the raw error doesn't say *why* — TWS dead, port firewalled, network down,
or just the API server still booting? This module turns that anonymous
failure into a one-line diagnostic such as
``tws_pid=10188, port_7497=open, net=ok`` so the logs answer "what
component is broken" without grepping multiple sources.

Used by:

- ``paper_trader_v4._connect_ib_with_backoff`` — logs the probe before
  the retry loop starts and again before abandoning, so cold-start
  failures carry their root cause forward into incident triage.
- ``src.ibkr.connector._on_error`` — when Error 1100 arrives, the
  probe distinguishes ``PROCESS_CRASH`` (TWS PID gone) from
  ``UPLINK_LOSS`` (TWS alive, broker reset). Different causes →
  different recovery (relaunch TWS vs. wait for IBKR).
- ``paper_trader_v4.run_cycle`` — periodic retry path when
  ``_ib_executor is None`` after a failed cold-start.

Design:

- **Pure read-only**: this module never kills, never connects, never
  modifies state. Safe to call from any event loop without races.
- **Bounded latency**: every probe has a small timeout (≤1 s) so a
  hung TCP stack can't stall the supervisor cycle.
- **No new dependencies**: uses ``psutil`` (already pinned in
  ``pyproject.toml``) + stdlib ``socket``. Mirror the strict filter
  pattern from ``src.utils.ibc_hardkill`` so we never confuse a
  back-tester JVM with a real TWS.
"""

from __future__ import annotations

import socket
from typing import NamedTuple

import psutil  # type: ignore[import-untyped]

# Process names that count as "a TWS instance" for the probe. We accept
# both the original ``tws.exe`` and the ``tws1.exe`` form IBC renames it
# to (StartIBC.bat moves the binary aside so a TWS internal auto-update
# can't restart without IBC). ``javaw.exe`` is the headless JVM that
# actually runs once IBC takes over; we match it only when its command
# line carries an ownership marker (see ``_OWNERSHIP_MARKERS``).
_TWS_PROCESS_NAMES = frozenset({"tws.exe", "tws1.exe", "tws2.exe", "javaw.exe", "java.exe"})

# Substrings in the command line that prove a JVM belongs to TWS/IBC.
# Without this, every Maven build and IDE on the same host would
# masquerade as a live TWS to the probe.
_OWNERSHIP_MARKERS = ("Jts", "IBC.jar", "twslaunch")

# Default Cloudflare endpoint — TCP 443 (HTTPS) is the universally
# allowed outbound port; corporate / residential firewalls regularly
# block 53 outbound even though they let everything else through. We
# use the IP literal so the local DNS resolver never enters the picture
# (the goal is "is *raw network* reachable?" not "is DNS working?").
_INTERNET_PROBE_HOST = "1.1.1.1"
_INTERNET_PROBE_PORT = 443


class ProbeResult(NamedTuple):
    """Snapshot of the host's IB-relevant state at probe time.

    Fields are tri-state on purpose: ``None`` means the probe itself
    failed (psutil AccessDenied, socket exception), distinct from a
    confident ``False``. Callers can render ``None`` as ``?`` in logs
    instead of misreporting.
    """

    tws_pid: int | None  # None = no TWS process found (confident)
    tws_count: int  # Number of matching processes (>1 means duplicate launch)
    port_open: bool | None  # None = probe error; True/False = confirmed
    internet_ok: bool | None  # None = probe error; True/False = confirmed


def get_tws_pid() -> int | None:
    """Return the PID of a running TWS process, or ``None`` if absent.

    If multiple TWS instances are running (rare but possible after a
    botched relaunch), the lowest PID is returned for stability — the
    full count is exposed through ``probe_full()``.
    """
    pids = _find_tws_pids()
    return pids[0] if pids else None


def _find_tws_pids() -> list[int]:
    """Internal: enumerate all TWS-owned PIDs sorted ascending."""
    matched: list[int] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            info = proc.info
            name = (info.get("name") or "").lower()
            if name not in _TWS_PROCESS_NAMES:
                continue
            # tws.exe / tws1.exe are unambiguous. JVMs need ownership proof.
            if name in {"javaw.exe", "java.exe"}:
                cmdline = " ".join(info.get("cmdline") or [])
                if not any(m in cmdline for m in _OWNERSHIP_MARKERS):
                    continue
            matched.append(int(info["pid"]))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return sorted(matched)


def is_port_open(host: str = "127.0.0.1", port: int = 7497, timeout: float = 0.5) -> bool | None:
    """Test whether a TCP port accepts connections.

    Returns ``True`` if the connect succeeds, ``False`` if the OS
    actively rejects (port closed / connection refused), and ``None``
    if the probe itself raised an unexpected exception (DNS error,
    socket library missing — should never happen but we don't want to
    misreport ``False`` either).
    """
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((host, port))
        # connect_ex returns 0 on success, errno on failure. Both are
        # meaningful — only an exception triggers ``None`` below.
        return result == 0
    except (socket.gaierror, OSError):
        return None
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


def is_internet_ok(timeout: float = 1.0) -> bool | None:
    """Cheap reachability check via TCP 53 to a public resolver.

    Distinguishes "TWS specifically broken" from "the whole host lost
    Internet" — without this, log readers see ``WinError 1225`` and
    blame TWS when actually WiFi dropped. We use the IP literal so the
    local DNS resolver never enters the picture.
    """
    return is_port_open(_INTERNET_PROBE_HOST, _INTERNET_PROBE_PORT, timeout)


def probe_full(host: str = "127.0.0.1", port: int = 7497) -> ProbeResult:
    """One-shot snapshot of every probe field. Safe under all errors."""
    pids = _find_tws_pids()
    return ProbeResult(
        tws_pid=pids[0] if pids else None,
        tws_count=len(pids),
        port_open=is_port_open(host, port),
        internet_ok=is_internet_ok(),
    )


def probe_summary(host: str = "127.0.0.1", port: int = 7497) -> str:
    """Render a one-line diagnostic string for logs.

    Format::

        tws_pid=10188 (count=1), port_7497=open, net=ok

    Special tokens:

    - ``tws_pid=None`` means no TWS process found.
    - ``port_<n>=closed`` means the OS actively refused (TCP RST).
    - ``port_<n>=?`` means the probe itself errored (rare).
    - ``net=ok|down|?`` follows the same convention for Internet
      reachability.
    """
    p = probe_full(host, port)
    pid_str = f"{p.tws_pid}" if p.tws_pid is not None else "None"
    count_str = f" (count={p.tws_count})" if p.tws_count > 1 else ""
    port_str = {True: "open", False: "closed", None: "?"}[p.port_open]
    net_str = {True: "ok", False: "down", None: "?"}[p.internet_ok]
    return f"tws_pid={pid_str}{count_str}, port_{port}={port_str}, net={net_str}"


def categorize_failure(host: str = "127.0.0.1", port: int = 7497) -> str:
    """Map the current probe state to a one-word failure category.

    Returns one of:

    - ``OK`` — TWS alive + port open + Internet OK. If the caller still
      sees a disconnect, the cause is application-layer (broker reset,
      stale session) rather than infrastructure.
    - ``PROCESS_CRASH`` — no TWS PID. TWS died (OOM, manual kill, IBC
      bug). Recovery = relaunch.
    - ``API_NOT_READY`` — TWS PID exists but port is closed. TWS still
      booting, or stuck on auth dialog. Recovery = wait or RESTART
      IBC.
    - ``UPLINK_LOSS`` — TWS PID + port open, but Internet down. TWS
      can't reach IBKR even though the local API is fine. Recovery =
      wait for network.
    - ``UNKNOWN`` — probe itself failed (psutil/socket exception).
    """
    p = probe_full(host, port)
    if p.tws_pid is None:
        return "PROCESS_CRASH"
    if p.port_open is False:
        return "API_NOT_READY"
    if p.internet_ok is False:
        return "UPLINK_LOSS"
    if p.port_open is True and p.internet_ok is True:
        return "OK"
    return "UNKNOWN"
