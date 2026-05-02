"""IBC CommandServer client — used by the bot to recover from a stuck TWS.

When IBC (IB Controller) is configured with ``CommandServerPort=7462`` it
exposes a tiny TCP protocol on that port. Each command is plain ASCII
terminated by ``\\n``; the server replies with one line and closes the
connection.

We only need ``RESTART`` for the supervisor flow. The pattern that triggered
this module: IBKR's daily auth-server reset window (~07:00 UTC) sometimes
rejects IBC's cached re-login with an "Unrecognized Username or Password"
dialog. IBC has no handler for that dialog and gets stuck for 25+ minutes
until a human dismisses it. Sending ``RESTART`` to the CommandServer bounces
TWS in-place and lets IBC re-attempt login on the same daemon — far cleaner
than killing the OS process.

See: https://github.com/IbcAlpha/IBC/blob/master/userguide.md#commands
See: paper_trader_v4 main loop for the caller (>=5 min disconnect trigger).
See: incident 2026-04-30 / 2026-05-02 for context.
"""

from __future__ import annotations

import logging
import socket

logger = logging.getLogger(__name__)

# Defaults match the production ``%USERPROFILE%\\Documents\\IBC\\config.ini``.
# Override these in tests or for non-default IBC deployments.
_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_PORT = 7462
_DEFAULT_TIMEOUT_S = 5.0


def restart_ibc(
    host: str = _DEFAULT_HOST,
    port: int = _DEFAULT_PORT,
    timeout: float = _DEFAULT_TIMEOUT_S,
) -> tuple[bool, str]:
    """Send ``RESTART`` to IBC's CommandServer; return ``(ok, message)``.

    Args:
        host: Where IBC is listening. Default 127.0.0.1 (loopback only,
            matches IBC ``BindAddress=`` blank => loopback).
        port: ``CommandServerPort`` from IBC config (production: 7462).
        timeout: Socket connect + recv timeout in seconds. Short by design —
            IBC responds within milliseconds; longer waits suggest the
            CommandServer itself is wedged and a different recovery is
            warranted (e.g. OS-level kill of the process).

    Returns:
        ``(True, response)`` if IBC replied with ``OK ...``.
        ``(False, reason)`` for any failure: socket error, timeout,
        connection refused (IBC not running), unexpected response, or
        ``ERROR`` reply from IBC.

    The function never raises — every error path is captured into the
    boolean return so callers can log + decide without try/except.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall(b"RESTART\n")
            response = sock.recv(4096)
    except TimeoutError as e:
        msg = f"timeout contacting IBC CommandServer at {host}:{port}: {e}"
        logger.warning(msg)
        return False, msg
    except ConnectionRefusedError as e:
        msg = f"IBC CommandServer at {host}:{port} refused connection (IBC not running?): {e}"
        logger.warning(msg)
        return False, msg
    except OSError as e:
        msg = f"socket error talking to IBC CommandServer at {host}:{port}: {e}"
        logger.warning(msg)
        return False, msg

    if not response:
        msg = "IBC CommandServer returned empty response"
        logger.warning(msg)
        return False, msg

    text = response.decode("ascii", errors="replace").strip()
    if text.startswith("OK"):
        logger.info("IBC RESTART succeeded: %s", text)
        return True, text

    logger.warning("IBC RESTART failed: %s", text)
    return False, text
