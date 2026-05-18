"""Read the most recent TWS / IBC log lines to enrich disconnect incidents.

TWS itself writes its detailed internal log to ``.ibgzenc`` files which
are **encrypted** and cannot be read by third-party tools. What *is*
readable in plain text:

- ``C:\\Jts\\launcher.log`` (+ daily rotations ``launcher.YYYYMMDD.log``)
  — written by the TWS launcher binary on startup / shutdown / restart.
  Shows the build, the JVM choice, IBC-injected restart commands, and
  any startup error before the encrypted JVM log takes over.
- ``C:\\IBC\\Logs\\IBC-3.23.0_TWS-<vrsn>_<day>.txt`` — IBC's own
  diagnostic log. Captures auth-dialog timeouts, ``RESTART`` commands
  received over the CommandServer, hard-kill events, ``StartIBC.bat``
  parse errors. Critical for distinguishing "TWS died on its own" from
  "IBC killed TWS for a reason".

This module exposes a *read-only* tail helper. Called from
``paper_trader_v4.run_cycle`` when the supervisor detects a fresh
disconnect transition — running there (not inside ``_on_disconnected``)
keeps the file I/O outside ib_async's event loop where blocking calls
risk wedging the connection.

Returns an empty list (never raises) when logs are missing or
unreadable — the disconnect path itself must not break because the log
scraper had a bad day.
"""

from __future__ import annotations

import logging
from collections import deque
from pathlib import Path

logger = logging.getLogger(__name__)

# Default install paths. Match the values used elsewhere in the codebase
# (e.g. ``src.utils.ibc_hardkill._DEFAULT_START_BAT``). Override via the
# function arguments for tests.
_DEFAULT_TWS_LOG_DIR = Path(r"C:\Jts")
_DEFAULT_IBC_LOG_DIR = Path(r"C:\IBC\Logs")

# Cap how much each tail returns. 15 lines per source * 2 sources = 30
# lines per disconnect event — enough context to spot a "RESTART" or
# "shutdown" without flooding the bot log on a flapping connection.
_DEFAULT_TAIL = 15

# Safety cap on bytes read from any single log file. TWS's encrypted
# rotations are tiny but a runaway launcher.log can grow to many MB if
# a JVM stuck-loops. We only need the tail, so read at most this much
# from the end of the file.
_MAX_READ_BYTES = 65_536


def _read_tail_lines(path: Path, max_lines: int = _DEFAULT_TAIL) -> list[str]:
    """Return the last ``max_lines`` lines of ``path``.

    Reads at most ``_MAX_READ_BYTES`` from the file end to bound memory
    on pathological log growth. Returns ``[]`` on any failure (missing
    file, encoding error, permission denied) so callers can chain it
    without try/except.
    """
    try:
        if not path.is_file():
            return []
        size = path.stat().st_size
        offset = max(0, size - _MAX_READ_BYTES)
        with path.open("rb") as fh:
            fh.seek(offset)
            raw = fh.read()
        # TWS launcher and IBC both write ASCII / UTF-8 with locale-dependent
        # bits (German messages observed). ``errors="replace"`` keeps the
        # tail readable even on a mixed-encoding line.
        text = raw.decode("utf-8", errors="replace")
        lines = text.splitlines()
        # If we started mid-line because of the byte offset, drop the
        # first partial line. Only relevant when offset > 0.
        if offset > 0 and lines:
            lines = lines[1:]
        return list(deque(lines, maxlen=max_lines))
    except OSError:
        logger.debug("Failed to tail %s", path, exc_info=True)
        return []


def find_latest_launcher_log(tws_dir: Path = _DEFAULT_TWS_LOG_DIR) -> Path | None:
    """Return the most-recently-modified ``launcher*.log`` under ``tws_dir``.

    Prefers ``launcher.log`` (the current day's working file). Falls
    back to the most recent rotated ``launcher.YYYYMMDD.log`` so a
    weekend incident still finds Friday's log when Monday's hasn't
    rotated yet.
    """
    if not tws_dir.is_dir():
        return None
    try:
        candidates = [
            p
            for p in tws_dir.iterdir()
            if p.is_file() and p.name.startswith("launcher") and p.suffix == ".log"
        ]
    except OSError:
        return None
    if not candidates:
        return None
    # The plain "launcher.log" is always the live one, but the rotation
    # daemon may copy it to launcher.<date>.log mid-incident, so we
    # compare mtimes uniformly.
    return max(candidates, key=lambda p: p.stat().st_mtime)


def find_latest_ibc_log(ibc_dir: Path = _DEFAULT_IBC_LOG_DIR) -> Path | None:
    """Return the most-recently-modified IBC log under ``ibc_dir``.

    IBC names its logs ``IBC-<ver>_TWS-<vrsn>_<DayOfWeek>.txt`` so the
    same path is reused weekly. We pick by mtime to handle multiple
    TWS major versions installed side-by-side (e.g. ``TWS-1037`` and
    ``TWS-1044`` if a migration is in flight).
    """
    if not ibc_dir.is_dir():
        return None
    try:
        candidates = [
            p
            for p in ibc_dir.iterdir()
            if p.is_file() and p.name.startswith("IBC-") and p.suffix == ".txt"
        ]
    except OSError:
        return None
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def tail_disconnect_context(
    *,
    tws_dir: Path = _DEFAULT_TWS_LOG_DIR,
    ibc_dir: Path = _DEFAULT_IBC_LOG_DIR,
    max_lines: int = _DEFAULT_TAIL,
) -> dict[str, list[str]]:
    """Return the recent tail of both TWS launcher and IBC logs.

    Output shape::

        {
            "launcher": ["line1", "line2", ...],
            "ibc":      ["line1", "line2", ...],
        }

    Empty lists when the corresponding log can't be found or read.
    Callers should typically render each list with a header so a
    grep on "[TWS]" / "[IBC]" in the bot log lands you on the right
    source.
    """
    launcher_log = find_latest_launcher_log(tws_dir)
    ibc_log = find_latest_ibc_log(ibc_dir)
    return {
        "launcher": _read_tail_lines(launcher_log, max_lines) if launcher_log else [],
        "ibc": _read_tail_lines(ibc_log, max_lines) if ibc_log else [],
    }


def format_disconnect_context(
    context: dict[str, list[str]] | None = None,
    *,
    max_lines: int = _DEFAULT_TAIL,
) -> str:
    """Render a multi-line summary suitable for ``logger.info``.

    Pass a pre-fetched ``context`` to reuse one read in two places;
    otherwise the function reads fresh logs itself.
    """
    if context is None:
        context = tail_disconnect_context(max_lines=max_lines)
    sections: list[str] = []
    for source in ("launcher", "ibc"):
        lines = context.get(source, [])
        if not lines:
            sections.append(f"[{source.upper()}] (no recent log lines available)")
            continue
        sections.append(f"[{source.upper()}] last {len(lines)} lines:")
        sections.extend(f"  {ln}" for ln in lines)
    return "\n".join(sections)
