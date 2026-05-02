"""Tests for ``src.utils.ibc_command`` — IBC CommandServer client.

The IBC (IB Controller) CommandServer listens on a TCP port (7462 in our
config) and accepts plain-text commands terminated by newline:

- ``RESTART`` — full TWS restart in-place (closes TWS, reopens, re-logins)
- ``STOP`` — terminates IBC entirely (no recovery path; not used by us)
- ``RECONNECTDATA`` / ``RECONNECTACCOUNT`` — narrower than RESTART
- ``ENABLEAPI`` / ``DISABLEAPI`` — toggle API connections

We only need ``RESTART`` for the supervisor flow: when the bot detects an
IB disconnect that has lasted >N minutes (i.e. IBC stuck on a dialog like
"Unrecognized Username or Password" during IBKR's auth-server reset window),
we send ``RESTART`` to bounce TWS cleanly.

IBC responds with a status line. Examples we've seen:
- ``OK Restart\n``
- ``ERROR ...`` for invalid commands

This module abstracts the socket details so the rest of the bot just calls
``restart_ibc()`` and gets a bool back.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# restart_ibc
# ---------------------------------------------------------------------------


class TestRestartIbc:
    @staticmethod
    def _mk_sock(response: bytes) -> MagicMock:
        """Build a MagicMock that behaves correctly as a socket context manager."""
        mock_sock = MagicMock()
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.__exit__.return_value = None
        mock_sock.recv.return_value = response
        return mock_sock

    def test_sends_restart_command_with_newline(self):
        """``restart_ibc`` writes ``RESTART\\n`` to the CommandServer socket.

        The IBC protocol terminates commands with newline. Without the
        terminator the server waits forever — looks like a hang.
        """
        from src.utils.ibc_command import restart_ibc

        mock_sock = self._mk_sock(b"OK Restart\n")

        with patch("socket.create_connection", return_value=mock_sock) as mock_conn:
            ok, msg = restart_ibc(host="127.0.0.1", port=7462, timeout=5.0)

        assert ok is True
        assert "Restart" in msg or "OK" in msg
        mock_conn.assert_called_once_with(("127.0.0.1", 7462), timeout=5.0)
        sent = mock_sock.sendall.call_args[0][0]
        assert sent == b"RESTART\n", f"Expected b'RESTART\\n', got {sent!r}"

    def test_parses_ok_response(self):
        """An ``OK ...`` response means the restart was accepted."""
        from src.utils.ibc_command import restart_ibc

        mock_sock = self._mk_sock(b"OK Restart\n")
        with patch("socket.create_connection", return_value=mock_sock):
            ok, msg = restart_ibc()
        assert ok is True

    def test_parses_error_response(self):
        """An ``ERROR ...`` response means the restart failed."""
        from src.utils.ibc_command import restart_ibc

        mock_sock = self._mk_sock(b"ERROR Restart failed: TWS not running\n")
        with patch("socket.create_connection", return_value=mock_sock):
            ok, msg = restart_ibc()
        assert ok is False
        assert "ERROR" in msg or "fail" in msg.lower()

    def test_timeout_returns_false(self):
        """Network/socket timeout returns ``(False, msg)`` — no exception."""
        from src.utils.ibc_command import restart_ibc

        with patch("socket.create_connection", side_effect=TimeoutError("socket timeout")):
            ok, msg = restart_ibc(timeout=1.0)
        assert ok is False
        assert "timeout" in msg.lower() or "fail" in msg.lower()

        # ConnectionRefusedError too (IBC not running, command server not bound)
        with patch("socket.create_connection", side_effect=ConnectionRefusedError):
            ok, msg = restart_ibc()
        assert ok is False

        # Generic OSError (any other socket failure) — must not propagate
        with patch("socket.create_connection", side_effect=OSError("network unreachable")):
            ok, msg = restart_ibc()
        assert ok is False

    def test_default_host_port(self):
        """Production defaults: host=127.0.0.1, port=7462 (matches IBC config.ini)."""
        from src.utils.ibc_command import restart_ibc

        mock_sock = MagicMock()
        mock_sock.recv.return_value = b"OK Restart\n"

        with patch("socket.create_connection", return_value=mock_sock) as mock_conn:
            restart_ibc()
        mock_conn.assert_called_once()
        args = mock_conn.call_args[0][0]
        assert args == ("127.0.0.1", 7462)

    def test_socket_is_closed_after_use(self):
        """The socket is closed even if the response is empty.

        IBC's CommandServer closes the connection after processing each
        command, but our side should also close (defence in depth — leaking
        sockets adds up over months of running)."""
        from src.utils.ibc_command import restart_ibc

        mock_sock = MagicMock()
        mock_sock.__enter__.return_value = mock_sock
        mock_sock.__exit__.return_value = None
        mock_sock.recv.return_value = b"OK Restart\n"

        with patch("socket.create_connection", return_value=mock_sock):
            restart_ibc()
        # Either close() or context manager exit must have run
        assert mock_sock.close.called or mock_sock.__exit__.called

    def test_handles_partial_or_empty_response(self):
        """If IBC returns an empty bytestring, treat as failure."""
        from src.utils.ibc_command import restart_ibc

        mock_sock = self._mk_sock(b"")

        with patch("socket.create_connection", return_value=mock_sock):
            ok, msg = restart_ibc()
        assert ok is False
