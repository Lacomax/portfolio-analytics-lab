"""Last-resort TWS hard-kill recovery for the IBC supervisor.

When ``src.utils.ibc_command.restart_ibc()`` cannot un-stick IBC (typical
signature: CommandServer timeout, or ``ERROR RESTART already in progress``
when the previous RESTART is queued behind a wedged AWT modal dialog),
the only thing that resolves the situation is killing the JVM at the OS
level and re-launching from scratch via ``StartTWS.bat``.

Empirical signature (incident 2026-05-05 06:52-07:59 UTC): the
"Unrecognized Username or Password" dialog from IbcAlpha/IBC issue #345
blocks the AWT event thread, IBC's CommandServer either times out or
queues commands behind it, and the bot is helpless until a human
clicks OK. This module provides the bot the muscle to bypass that.

Design notes:

- The module is a pure I/O wrapper. Every dependency (``psutil``,
  ``subprocess``) is dispatched through small functions so callers and
  tests can mock the boundary cleanly.
- ``find_ibc_processes`` is conservative: it only matches processes
  whose name is one of ``tws.exe`` / ``javaw.exe`` / ``java.exe`` AND
  whose command line contains ``Jts`` or ``IBC.jar``. Other JVMs on the
  same machine (Elasticsearch, Maven, IDEs) are left alone.
- ``kill_ibc_processes`` does terminate-then-kill: SIGTERM first, then
  SIGKILL after a short timeout. Most IBC instances die on terminate;
  the SIGKILL escape hatch handles JVMs deadlocked on AWT.
- ``relaunch_ibc`` is fire-and-forget — the new IBC takes ~30-60 s to
  finish login and we cannot block the supervisor cycle waiting.

See ``paper_trader_v4._maybe_hard_kill_ibc`` for the trigger logic.
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

import psutil  # type: ignore[import-untyped]

logger = logging.getLogger(__name__)

# Default StartTWS.bat path — matches IBC v3.23.0 install location.
_DEFAULT_START_BAT = Path(r"C:\IBC\StartTWS.bat")
_DEFAULT_KILL_TIMEOUT_S = 5.0

# Windows env vars that MUST be stripped before spawning StartTWS.bat.
# IBC v3.23.0's StartIBC.bat does ``pushd %JAVA_PATH% & java.exe ...``
# which relies on cmd.exe searching the current directory for the
# binary. ``NoDefaultCurrentDirectoryInExePath`` (set by some Windows
# security profiles and inherited through Python's process) disables
# that search, so ``java.exe`` returns 9009 and the bat dies before
# capturing the JVM version. Incident 2026-05-09: hard-kill triggered
# correctly but the relaunched IBC tripped this exact issue 4x in a
# row, leaving the bot disconnected for ~36 min.
_ENV_VARS_TO_STRIP_FOR_IBC = ("NoDefaultCurrentDirectoryInExePath",)

# Process names we are allowed to kill. Anything else stays untouched.
_KILLABLE_NAMES = frozenset({"tws.exe", "javaw.exe", "java.exe"})

# Substrings in the command line that mark a process as "ours" (TWS or IBC).
# Both must be checked because TWS launches via the JVM with IBC.jar on
# the classpath; either substring is enough.
_OWNERSHIP_MARKERS = ("Jts", "IBC.jar")


def find_ibc_processes() -> list[psutil.Process]:
    """Return the list of TWS/IBC JVM ``psutil.Process`` objects on this host.

    Strict filter — name must be in ``_KILLABLE_NAMES`` AND command line
    must contain at least one ``_OWNERSHIP_MARKERS`` substring. This
    guarantees we never kill an unrelated JVM (Elasticsearch, IDEs,
    backtesters running a separate Python).
    """
    matched: list[psutil.Process] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            info = proc.info
            name = (info.get("name") or "").lower()
            if name not in _KILLABLE_NAMES:
                continue
            cmdline_parts = info.get("cmdline") or []
            cmdline = " ".join(cmdline_parts)
            if any(marker in cmdline for marker in _OWNERSHIP_MARKERS):
                matched.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            # Race: process gone between iter and attribute lookup. Skip it.
            continue
        except Exception:
            # Defensive: any unexpected error during a single iteration must
            # not abort the whole scan — we still want to kill the others.
            logger.debug("find_ibc_processes: error inspecting a process", exc_info=True)
            continue
    return matched


def kill_ibc_processes(timeout: float = _DEFAULT_KILL_TIMEOUT_S) -> int:
    """Terminate then kill all TWS/IBC processes. Return killed count.

    Each process gets a SIGTERM first. If it does not exit within
    ``timeout`` seconds it gets a SIGKILL. Any per-process failure is
    logged and skipped so the rest still get killed.
    """
    procs = find_ibc_processes()
    if not procs:
        logger.info("[HARDKILL] No IBC/TWS processes found")
        return 0

    killed = 0
    for proc in procs:
        try:
            pid = proc.pid
            proc.terminate()
            try:
                proc.wait(timeout=timeout)
                logger.info("[HARDKILL] Terminated PID %d cleanly", pid)
            except psutil.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=timeout)
                logger.warning("[HARDKILL] PID %d ignored SIGTERM, SIGKILL'd", pid)
            killed += 1
        except psutil.NoSuchProcess:
            logger.debug("[HARDKILL] PID gone before kill — already dead")
        except Exception as e:
            logger.warning("[HARDKILL] Failed to kill PID %d: %s", proc.pid, e)
    return killed


def _build_ibc_spawn_env() -> dict[str, str]:
    """Return a sanitised env for spawning ``StartTWS.bat``.

    Strips ``NoDefaultCurrentDirectoryInExePath`` so cmd.exe searches
    the current directory when StartIBC.bat runs ``pushd %JAVA_PATH% &
    java.exe ...``. See module docstring + ``_ENV_VARS_TO_STRIP_FOR_IBC``
    for the incident this guards against.

    Windows note: ``os.environ.copy()`` returns a *plain* dict whose
    keys are stored uppercase as Windows holds them, even though
    ``os.environ`` itself behaves case-insensitively. A naive
    ``env.pop("NoDefault…", None)`` therefore matches nothing — the
    real key is ``NODEFAULTCURRENTDIRECTORYINEXEPATH``. We compare
    case-insensitively to be safe.
    """
    targets_upper = {v.upper() for v in _ENV_VARS_TO_STRIP_FOR_IBC}
    return {k: v for k, v in os.environ.items() if k.upper() not in targets_upper}


def relaunch_ibc(start_bat: Path = _DEFAULT_START_BAT) -> bool:
    """Fire-and-forget launch of ``StartTWS.bat``. Returns True on spawn success.

    The launcher takes ~30-60 s to finish (TWS download, JVM startup,
    credential login, config dialog handling). We do NOT wait — the
    supervisor's next cycle will see IB reconnected and emit a
    "RECONNECTED" Telegram automatically.

    Two safeguards must stay together:

    - ``stdin/stdout/stderr=DEVNULL`` + ``close_fds=True`` so inherited
      parent handles do not break the ``for /f`` pipe inside
      ``StartIBC.bat``.
    - ``env`` stripped of ``NoDefaultCurrentDirectoryInExePath`` so
      ``pushd %JAVA_PATH% & java.exe -XshowSettings:properties`` finds
      the local ``java.exe`` instead of returning 9009. This was the
      actual root cause of the 2026-05-09 incident; relaxing the I/O
      handles alone is not enough — both the env strip AND the DEVNULL
      handles must be in place for IBC to start cleanly from a
      non-interactive parent process.
    """
    try:
        subprocess.Popen(  # noqa: S603 — fixed launcher path, not user-controlled
            [str(start_bat), "/INLINE"],
            cwd=str(start_bat.parent),
            env=_build_ibc_spawn_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
        logger.info("[HARDKILL] Spawned %s", start_bat)
        return True
    except (FileNotFoundError, PermissionError, OSError) as e:
        logger.error("[HARDKILL] Failed to spawn %s: %s", start_bat, e)
        return False


def hard_kill_and_relaunch(
    *, kill_timeout: float = _DEFAULT_KILL_TIMEOUT_S
) -> tuple[bool, int, str]:
    """Orchestrate kill-then-relaunch. Returns ``(ok, killed_count, message)``.

    Safety: if zero processes are matched, do NOT relaunch — there might
    already be a healthy IBC running and a second instance would race on
    the same client_id. The supervisor caller should observe the zero
    count and decide what to do (likely escalate to operator alert).
    """
    killed = kill_ibc_processes(timeout=kill_timeout)
    if killed == 0:
        msg = "no IBC/TWS processes matched — refusing to relaunch blind"
        logger.warning("[HARDKILL] %s", msg)
        return False, 0, msg

    if not relaunch_ibc():
        msg = f"killed={killed} but StartTWS.bat relaunch failed"
        logger.error("[HARDKILL] %s", msg)
        return False, killed, msg

    msg = f"killed={killed} processes, StartTWS.bat spawned"
    logger.info("[HARDKILL] %s", msg)
    return True, killed, msg
