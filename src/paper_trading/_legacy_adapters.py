"""Portfolio -> legacy JSON dict adapters + state-loader helper.

Used by callers (cli/stats, Telegram /status /positions /close, Dashboard
collect_data) that historically read paper_trading_v4.json directly. After
PR-A1 they go through ``state_manager.load_state(portfolios)`` and use
these helpers to translate back into the legacy dict shape that
downstream formatters expect.

Phase 3a goal: this module is the ONLY adapter layer between the
DB-mediated load and legacy formatters. PR-A2 will then remove the JSON
dual-write path, making the DB the single source of truth.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager


_PORTFOLIO_NAMES: tuple[str, ...] = (
    "CONSERVATIVE",
    "HYBRID",
    "SMART",
    "CARVER",
    "MAX",
)


def portfolio_to_legacy_dict(p: Portfolio) -> dict[str, Any]:
    """Per-portfolio dict in the legacy paper_trading_v4.json shape.

    Delegates to ``Portfolio.to_dict`` since that already produces the
    canonical shape consumed by every downstream formatter (CLI stats,
    Telegram /status /positions, Dashboard).

    NOTE: ``to_dict`` ratchets ``peak_equity`` as a monotonic, idempotent
    side-effect.  Callers that need a strictly read-only translation
    should snapshot ``peak_equity`` first and restore afterwards; in
    practice no caller depends on this being side-effect-free.
    """
    return p.to_dict()


def portfolios_to_legacy_state(
    portfolios: dict[str, Portfolio],
    *,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Full state-dict shape matching paper_trading_v4.json.

    Mirrors what ``StateManager._save_state_internal`` historically
    wrote: top-level ``portfolios`` map keyed by lowercase portfolio
    name (e.g. ``"conservative"``), plus a ``metadata`` block.

    Empty ``metadata`` is rendered as ``{}`` rather than omitted so
    callers can ``state["metadata"].get(...)`` without KeyError.
    """
    return {
        "portfolios": {key.lower(): portfolio_to_legacy_dict(p) for key, p in portfolios.items()},
        "metadata": metadata or {},
    }


def load_legacy_state_via_sm(
    sm: StateManager,
    *,
    initial_capital: float = 10000.0,
) -> dict[str, Any]:
    """Build a legacy-shape state dict by loading via ``state_manager``.

    Constructs the standard 5 portfolios (CONSERVATIVE/HYBRID/SMART/
    CARVER/MAX), populates them from the StateManager (DB-first when
    ``trading_db`` was provided at construction), and assembles the
    legacy state dict for downstream formatters.

    Used by Telegram /status, /positions, /close (paper path), Dashboard
    /api/data, and CLI stats. Passes ``initial_capital`` through so
    fresh portfolios start at the right level when no snapshot exists.
    """
    from src.paper_trading.portfolio import Portfolio

    portfolios = {
        name: Portfolio(name=name, initial_capital=initial_capital) for name in _PORTFOLIO_NAMES
    }
    metadata = sm.load_state(portfolios, initial_capital=initial_capital)
    return portfolios_to_legacy_state(portfolios, metadata=metadata)
