"""
Analytics command handlers for the Telegram trading bot.

Extracted from telegram_daemon.py (Phase 3 of 7-phase refactor).

Commands:
- cmd_metrics: Unified metrics table (combines analytics + alpha decay)
- cmd_daily: Daily P&L breakdown
- cmd_analyze: Full symbol analysis

All functions are async and receive (update, context, bot) where bot is the
TradingTelegramBot instance that holds state, config, and helper methods.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from telegram.ext import ContextTypes

from src.core.commission import calculate_overnight_fee, count_overnights
from src.paper_trading.constants import STATE_FILE
from src.telegram._db_helpers import get_trading_db, trade_row_to_dict
from src.telegram.formatters import (
    extract_portfolios as _extract_portfolios,
)
from src.utils.trade_stats import calc_closed_trades_stats
from telegram import Update

if TYPE_CHECKING:
    from telegram_daemon import TradingTelegramBot

logger = logging.getLogger(__name__)

# Config values set by telegram_daemon at import time
_MIN_RISK_REWARD = 1.2
_MIN_VOLUME_MULT = 1.3
_MIN_EFFICIENCY_RATIO = 0.15
_TG_ANALYSIS_DAYS = 45
_TG_MIN_BARS_ANALYSIS = 100


def _set_config(  # pyright: ignore[reportUnusedFunction]  # called from telegram_daemon.py
    min_rr: float,
    min_vol: float,
    min_er: float,
    analysis_days: int,
    min_bars: int,
) -> None:
    """Set module-level config values (called once from telegram_daemon.py)."""
    global _MIN_RISK_REWARD, _MIN_VOLUME_MULT, _MIN_EFFICIENCY_RATIO
    global _TG_ANALYSIS_DAYS, _TG_MIN_BARS_ANALYSIS
    _MIN_RISK_REWARD = min_rr
    _MIN_VOLUME_MULT = min_vol
    _MIN_EFFICIENCY_RATIO = min_er
    _TG_ANALYSIS_DAYS = analysis_days
    _TG_MIN_BARS_ANALYSIS = min_bars


# =========================================================================
# /analyze
# =========================================================================


async def cmd_analyze(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Analyze a symbol: /analyze AAPL (C5)"""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not context.args:
        await bot._safe_reply(update, "Uso: /analyze SYMBOL\nEjemplo: /analyze AAPL")
        return

    try:
        from src.market_data.live_fetcher import LiveMarketFetcher
        from src.signals.unified_scorer import UnifiedSignalScorer

        scorer_available = True
    except ImportError:
        scorer_available = False

    if not scorer_available:
        await bot._safe_reply(update, "El analizador de senales no esta disponible.")
        return

    symbol = context.args[0].upper()

    # Validate symbol (1-15 chars, alphanumeric with . - allowed)
    if not symbol or len(symbol) > 15 or not all(c.isalnum() or c in ".-" for c in symbol):
        await bot._safe_reply(update, "Invalid symbol format.")
        return

    await bot._safe_reply(update, f"Analizando {symbol}...")

    try:
        from src.utils.file_io import safe_read_json

        # Check watchlist first for correct timeframe
        watchlist_interval = None
        watchlist_market = None
        try:
            watchlist_path = (
                Path(__file__).parent.parent.parent / "data" / "validated_watchlist.json"
            )
            wl = safe_read_json(watchlist_path, default={})
            if wl is None:
                wl = {}
            if symbol in wl.get("validated", []):
                watchlist_interval = "5m"
                watchlist_market = "US"
            elif symbol in wl.get("validated_4h", []):
                watchlist_interval = "4h"
                watchlist_market = "CRYPTO"
            elif symbol in wl.get("validated_europe_4h", []):
                watchlist_interval = "4h"
                watchlist_market = "EUROPA"
            elif symbol in wl.get("validated_asia_1h", []):
                watchlist_interval = "1h"
                watchlist_market = "ASIA"
            elif symbol in wl.get("validated_emerging_1h", []):
                watchlist_interval = "1h"
                watchlist_market = "EMERGENTE"
            elif symbol in wl.get("validated_futures_4h", []):
                watchlist_interval = "4h"
                watchlist_market = "FUTURES"
            elif symbol in wl.get("validated_forex_4h", []):
                watchlist_interval = "4h"
                watchlist_market = "FOREX"
            elif symbol in wl.get("validated_cfds_4h", []):
                watchlist_interval = "4h"
                watchlist_market = "CFD"
        except (FileNotFoundError, json.JSONDecodeError, KeyError, TypeError) as e:
            logger.debug(f"Watchlist lookup failed for {symbol}, using suffix detection: {e}")

        if watchlist_interval:
            interval = watchlist_interval
            market = watchlist_market
            days = _TG_ANALYSIS_DAYS if interval in ["4h", "1h"] else 5
        else:
            # Fall back to suffix detection for unknown symbols
            is_crypto = symbol.endswith("-USD")
            is_europe = any(
                symbol.endswith(ext) for ext in [".L", ".MC", ".PA", ".DE", ".MI", ".AS", ".SW"]
            )
            is_asia = any(symbol.endswith(ext) for ext in [".T", ".HK", ".SI", ".NS", ".KS"])
            is_emerging = any(symbol.endswith(ext) for ext in [".JO", ".BA", ".AX", ".SN"])

            is_futures = symbol.endswith("-FUT")
            is_forex = symbol.endswith("-FX")
            is_cfd = symbol.endswith("-CFD")

            if is_crypto:
                market = "CRYPTO"
                interval = "4h"
                days = _TG_ANALYSIS_DAYS
            elif is_futures:
                market = "FUTURES"
                interval = "4h"
                days = _TG_ANALYSIS_DAYS
            elif is_forex:
                market = "FOREX"
                interval = "4h"
                days = _TG_ANALYSIS_DAYS
            elif is_cfd:
                market = "CFD"
                interval = "4h"
                days = _TG_ANALYSIS_DAYS
            elif is_europe:
                market = "EUROPA"
                interval = "4h"
                days = _TG_ANALYSIS_DAYS
            elif is_asia:
                market = "ASIA"
                interval = "1h"
                days = _TG_ANALYSIS_DAYS
            elif is_emerging:
                market = "EMERGENTE"
                interval = "1h"
                days = _TG_ANALYSIS_DAYS
            else:
                market = "US"
                interval = "5m"
                days = 5

        # Translate internal symbol to Yahoo ticker (e.g. ZW-FUT -> ZW=F)
        from src.core.symbol_registry import get as get_registry_entry
        from src.core.symbol_registry import to_yahoo_ticker

        yahoo_symbol = to_yahoo_ticker(symbol)

        # Pre-fetch name and metadata from registry (no network, no rate limiting)
        _registry_entry = get_registry_entry(symbol)
        _registry_name = _registry_entry.name if _registry_entry else None
        _registry_currency = _registry_entry.currency if _registry_entry else None
        _registry_group = _registry_entry.market_group if _registry_entry else None

        # Fetch data, signal, and stock info
        def _fetch_and_score() -> tuple[Any, Any, Any]:
            import pandas as pd

            fetcher = LiveMarketFetcher()  # pyright: ignore[reportPossiblyUnboundVariable]

            # Yahoo doesn't support 4h interval natively — fetch 1h and resample
            if interval == "4h":
                fetch_interval = "1h"
                fetch_days = days * 4  # Compensate for resampling 4:1
                df = fetcher.get_intraday_data(
                    yahoo_symbol, interval=fetch_interval, days=fetch_days
                )
                if not df.empty and len(df) >= 4:
                    # Need a datetime index for resample; use RangeIndex as proxy
                    # LiveMarketFetcher resets index to integer, so create a synthetic one
                    df.index = pd.date_range(  # pyright: ignore[reportAttributeAccessIssue]
                        end=pd.Timestamp.now(tz="UTC"),
                        periods=len(df),
                        freq="1h",
                    )
                    df = (
                        df.resample("4h")
                        .agg(
                            {
                                "open": "first",
                                "high": "max",
                                "low": "min",
                                "close": "last",
                                "volume": "sum",
                            }
                        )
                        .dropna(subset=["close"])  # pyright: ignore[reportCallIssue]
                    )
                    df = df.reset_index(drop=True)
            else:
                df = fetcher.get_intraday_data(yahoo_symbol, interval=interval, days=days)

            if df.empty or len(df) < _TG_MIN_BARS_ANALYSIS:
                return None, None, None

            scorer = UnifiedSignalScorer()  # pyright: ignore[reportPossiblyUnboundVariable]
            signal = scorer.generate_signal(df, symbol)

            # Stock name: registry first (local, no rate limiting), yfinance fallback
            stock_name = _registry_name or symbol
            if stock_name == symbol:
                try:
                    import yfinance as yf

                    from src.utils.timeout import run_with_timeout

                    info = run_with_timeout(
                        lambda: yf.Ticker(yahoo_symbol).info,
                        timeout=5.0,
                        default=None,
                        label=f"stock_name({symbol})",
                    )
                    if info:
                        stock_name = info.get("shortName", info.get("longName", symbol))
                except Exception:
                    logger.debug("Stock name lookup failed for %s", symbol, exc_info=True)
            if stock_name and len(stock_name) > 40:
                stock_name = stock_name[:37] + "..."

            return df, signal, stock_name

        df, signal, stock_name = await asyncio.to_thread(_fetch_and_score)

        if df is None or signal is None:
            await bot._safe_reply(update, f"No hay suficientes datos para {symbol}")
            return

        if signal.price == 0:
            await bot._safe_reply(update, f"No se pudo analizar {symbol}")
            return

        # Check if symbol has position in any portfolio
        state = await bot._get_cached_state()
        positions_in = []
        if state:
            portfolios = _extract_portfolios(state)
            for pf_name in ["conservative", "hybrid", "smart", "carver", "max"]:
                pf_data = portfolios.get(pf_name, {})
                for pos in pf_data.get("position_details", []):
                    if pos.get("symbol") == symbol:
                        pf_short = {
                            "conservative": "CON",
                            "hybrid": "HYB",
                            "smart": "SMT",
                            "carver": "CVR",
                            "max": "MAX",
                        }
                        positions_in.append(pf_short.get(pf_name, pf_name.upper()))

        # Calculate percentages
        target_pct = ((signal.target / signal.price) - 1) * 100
        stop_pct = ((signal.stop_loss / signal.price) - 1) * 100

        # Extract component scores
        trend_score = signal.components.get("trend", 0)
        momentum_score = signal.components.get("momentum", 0)
        volume_score = signal.components.get("volume", 0)
        volatility_score = signal.components.get("volatility", 0)

        # New indicators
        efficiency_ratio = getattr(signal, "efficiency_ratio", None)
        volume_mult = getattr(signal, "volume_multiplier", None)
        atr = getattr(signal, "atr", None)

        # Determine trend direction
        macd_bullish = momentum_score > 0
        trend_dir = "Alcista" if trend_score > 0 else "Bajista" if trend_score < 0 else "Neutral"

        # Currency symbol for price display
        _ccy_sym_map = {
            "USD": "$",
            "EUR": "€",
            "GBP": "£",
            "JPY": "¥",
            "CHF": "Fr",
            "AUD": "A$",
            "CAD": "C$",
            "HKD": "HK$",
            "SGD": "S$",
            "SEK": "kr",
            "NOK": "kr",
            "DKK": "kr",
            "INR": "₹",
            "KRW": "₩",
            "TWD": "NT$",
        }
        ccy = _registry_currency or "USD"
        ccy_sym = _ccy_sym_map.get(ccy, ccy + " ")

        # Sector / group info
        group_str = _registry_group or market
        if group_str:
            group_str = group_str.replace("_", " ").title()

        # Build message
        msg = f"<b>{symbol}</b> — {stock_name}\n"
        msg += f"<code>{market} | {interval.upper()} | {ccy}</code>"
        if group_str and group_str.upper() != market:
            msg += f"<code> | {group_str}</code>"
        msg += "\n"
        if positions_in:
            msg += f"<b>POSICION EN:</b> {', '.join(positions_in)}\n"
        msg += "\n"

        msg += "<b>SENAL</b>\n"
        msg += f"<pre>Direccion: {signal.direction}\n"
        msg += f"Score:     {signal.score:+.0f}/100\n"
        msg += f"Calidad:   {signal.entry_quality}</pre>\n\n"

        msg += "<b>NIVELES</b>\n"
        if signal.price > 100:
            msg += f"<pre>Precio:  {ccy_sym}{signal.price:.0f}\n"
            msg += f"Target:  {ccy_sym}{signal.target:.0f} ({target_pct:+.1f}%)\n"
            msg += f"Stop:    {ccy_sym}{signal.stop_loss:.0f} ({stop_pct:+.1f}%)\n"
        else:
            msg += f"<pre>Precio:  {ccy_sym}{signal.price:.2f}\n"
            msg += f"Target:  {ccy_sym}{signal.target:.2f} ({target_pct:+.1f}%)\n"
            msg += f"Stop:    {ccy_sym}{signal.stop_loss:.2f} ({stop_pct:+.1f}%)\n"
        msg += f"R:R:     {signal.risk_reward:.2f}x</pre>\n\n"

        msg += "<b>COMPONENTES</b>\n"
        msg += f"<pre>Trend:      {trend_score:+5.0f}  {trend_dir}\n"
        msg += f"Momentum:   {momentum_score:+5.0f}  {'MACD+' if macd_bullish else 'MACD-'}\n"
        msg += f"Volume:     {volume_score:+5.0f}\n"
        msg += f"Volatility: {volatility_score:+5.0f}  {signal.volatility_regime}</pre>\n\n"

        msg += "<b>FILTROS ENTRY</b>\n<pre>"
        # Efficiency Ratio
        er_ok = efficiency_ratio is not None and efficiency_ratio >= _MIN_EFFICIENCY_RATIO
        er_str = f"{efficiency_ratio:.2f}" if efficiency_ratio else "N/A"
        er_status = "OK" if er_ok else "!!"
        msg += f"ER:     {er_str:>5} {er_status} (min {_MIN_EFFICIENCY_RATIO})\n"

        # Volume multiplier
        vol_ok = volume_mult is not None and volume_mult >= _MIN_VOLUME_MULT
        vol_str = f"{volume_mult:.1f}x" if volume_mult else "N/A"
        vol_status = "OK" if vol_ok else "!!"
        msg += f"Vol:    {vol_str:>5} {vol_status} (min {_MIN_VOLUME_MULT}x)\n"

        # R:R
        rr_ok = signal.risk_reward >= _MIN_RISK_REWARD
        rr_status = "OK" if rr_ok else "!!"
        msg += f"R:R:    {signal.risk_reward:>5.2f} {rr_status} (min {_MIN_RISK_REWARD})\n"

        # ATR
        if atr:
            msg += f"ATR:    {atr:>5.2f}</pre>\n\n"
        else:
            msg += "</pre>\n\n"

        # Conclusion — quick actionable summary
        all_filters_ok = er_ok and vol_ok and rr_ok
        _entry_score = 23 if symbol.endswith("-FX") else 45  # Forex: TECHNICAL_SCALE 0.5x
        if (
            signal.score >= _entry_score
            and signal.entry_quality in ("EXCELLENT", "GOOD")
            and all_filters_ok
        ):
            verdict = "ENTRY CANDIDATE"
        elif signal.score >= 20 and rr_ok:
            verdict = "WATCHLIST"
        elif signal.score <= -20:
            verdict = "BEARISH — NO ENTRY"
        else:
            verdict = "NO ENTRY"
        msg += f"<b>{verdict}</b>"

        await bot._safe_reply(update, bot._truncate_message(msg))
    except Exception as e:
        logger.exception(f"Error in cmd_analyze: {e}")
        await bot._safe_reply(update, bot._format_error("analizar simbolo"))


# =========================================================================
# /metrics
# =========================================================================


async def cmd_metrics(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show unified trading metrics table: combines analytics + alpha decay."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return
    try:
        from src.analytics.alpha_decay import detect_alpha_decay

        # --- DB path: query V4-DB when bot.trading_db is a real TradingDB instance ---
        if db := get_trading_db(bot):
            paper_keys_upper = ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]
            portfolios_data: dict[str, Any] = {}
            for pf_upper in paper_keys_upper:
                pf_lower = pf_upper.lower()
                rows = db.trades.get_closed(portfolio=pf_upper, limit=10_000)
                portfolios_data[pf_lower] = {
                    "trades_history": [trade_row_to_dict(r) for r in rows],
                }
        else:
            state = await bot._get_cached_state()
            if state is None:
                await bot._safe_reply(update, "V4 no ha iniciado aun")
                return
            portfolios_data = _extract_portfolios(state)

        portfolio_keys = ["conservative", "hybrid", "smart", "carver", "max", "ib"]
        pf_names = ["CON", "HYB", "SMT", "CVR", "MAX", "IB"]

        # Collect IB trades from all portfolios (trades with ib_execution)
        ib_trades_all = [
            t
            for pk in ("conservative", "hybrid", "smart", "carver", "max")
            for t in portfolios_data.get(pk, {}).get("trades_history", [])
            if t.get("ib_execution") and t["ib_execution"].get("status") != "FAILED"
        ]

        # Calculate all metrics for each portfolio
        all_metrics: dict[str, dict[str, Any]] = {}
        for pf_key, pf_short in zip(portfolio_keys, pf_names, strict=False):
            if pf_key == "ib":
                trades = ib_trades_all
            else:
                pdata = portfolios_data.get(pf_key, {})
                trades = pdata.get("trades_history", [])

            trade_stats = calc_closed_trades_stats(trades)
            wins_count = trade_stats["win_count"]
            losses_count = trade_stats["loss_count"]
            decisive = wins_count + losses_count

            # Basic stats
            # F026: TradeStatsResult returns GROSS sum — subtract fees here for net total.
            total_pnl_gross = trade_stats["realized_pnl_gross"]
            total_fees = sum(t.get("fees", 0) for t in trades)
            total_pnl = total_pnl_gross - total_fees
            win_rate = (wins_count / decisive * 100) if decisive > 0 else 0
            avg_win = trade_stats["avg_win"]
            avg_loss = trade_stats["avg_loss"]
            gross_wins = avg_win * wins_count if wins_count > 0 else 0
            gross_losses = avg_loss * losses_count if losses_count > 0 else 0
            profit_factor = gross_wins / abs(gross_losses) if gross_losses < -0.01 else 0

            # Expectancy: (WR x avg_win) + ((1-WR) x avg_loss)
            wr_decimal = win_rate / 100
            expectancy = (wr_decimal * avg_win) + ((1 - wr_decimal) * avg_loss)

            # Kelly: (p x b - q) / b where b = payoff ratio
            payoff_ratio = avg_win / abs(avg_loss) if avg_loss < -0.01 else 0
            if payoff_ratio > 0:
                kelly_pct = ((wr_decimal * payoff_ratio) - (1 - wr_decimal)) / payoff_ratio * 100
                kelly_pct = max(0, min(kelly_pct, 100))
            else:
                kelly_pct = 0

            # R-Multiples
            r_multiples = []
            for t in trades:
                mae = abs(t.get("mae", 0))
                initial_risk_pct = max(mae, 2.0) if mae > 0 else 2.0
                pnl_pct = t.get("pnl_pct", 0)
                if initial_risk_pct > 0:
                    r_multiples.append(pnl_pct / initial_risk_pct)
            avg_r = sum(r_multiples) / len(r_multiples) if r_multiples else 0

            # Max consecutive losses
            max_consec = 0
            current = 0
            for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                if t.get("pnl", 0) < -1:
                    current += 1
                    max_consec = max(max_consec, current)
                else:
                    current = 0

            # Alpha decay (30d vs 6m)
            alpha_metrics = detect_alpha_decay(trades)

            # NOTE: Dollar-based Sortino (not %-returns) — comparable within same portfolio only
            negative_returns = [t.get("pnl", 0) for t in trades if t.get("pnl", 0) < 0]
            downside_std = (
                (sum(r**2 for r in negative_returns) / len(negative_returns)) ** 0.5
                if negative_returns
                else 0
            )
            sortino = expectancy / downside_std if downside_std > 0.01 else 0

            # Max Drawdown (from cumulative P&L)
            cumulative = 0
            peak = 0
            max_dd = 0
            for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                cumulative += t.get("pnl", 0)
                peak = max(peak, cumulative)
                dd = peak - cumulative
                max_dd = max(max_dd, dd)

            # Best/Worst single trade
            pnls = [t.get("pnl", 0) for t in trades]
            best_trade = max(pnls) if pnls else 0
            worst_trade = min(pnls) if pnls else 0

            # Payoff Ratio (avg_win / avg_loss)
            payoff = avg_win / abs(avg_loss) if avg_loss < -0.01 else 0

            # Average hold time (hours)
            hold_times = []
            for t in trades:
                entry = t.get("entry_time", "")
                exit_t = t.get("exit_time", "")
                if entry and exit_t:
                    try:
                        for fmt in ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"]:
                            try:
                                e = datetime.strptime(entry[:19], fmt).replace(tzinfo=UTC)
                                x = datetime.strptime(exit_t[:19], fmt).replace(tzinfo=UTC)
                                hold_times.append((x - e).total_seconds() / 3600)
                                break
                            except ValueError:
                                continue
                    except Exception:
                        logger.debug("Hold time calc error", exc_info=True)
            avg_hold_hours = sum(hold_times) / len(hold_times) if hold_times else 0

            # Trades per week
            trades_per_week: float = 0
            if len(trades) >= 2:
                sorted_trades = sorted(trades, key=lambda x: x.get("exit_time", ""))
                first_exit = sorted_trades[0].get("exit_time", "")
                last_exit = sorted_trades[-1].get("exit_time", "")
                try:
                    for fmt in ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"]:
                        try:
                            first_dt = datetime.strptime(first_exit[:19], fmt).replace(tzinfo=UTC)
                            last_dt = datetime.strptime(last_exit[:19], fmt).replace(tzinfo=UTC)
                            days_span = max(1, (last_dt - first_dt).days)
                            trades_per_week = len(trades) / days_span * 7
                            break
                        except ValueError:
                            trades_per_week = 0
                except Exception:
                    logger.debug("trades_per_week calculation failed", exc_info=True)
                    trades_per_week = 0
            else:
                trades_per_week = 0

            # Recovery Factor: Net Profit / Max Drawdown
            recovery_factor = total_pnl / max_dd if max_dd > 0.01 else 0

            # Max consecutive wins
            max_win_streak = 0
            current_win = 0
            for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                if t.get("pnl", 0) > 1:
                    current_win += 1
                    max_win_streak = max(max_win_streak, current_win)
                else:
                    current_win = 0

            all_metrics[pf_short] = {
                "trades": trade_stats["total_positions"],
                "wins": wins_count,
                "losses": losses_count,
                "win_rate": win_rate,
                "total_pnl": total_pnl,
                "profit_factor": profit_factor,
                "expectancy": expectancy,
                "kelly": kelly_pct,
                "avg_r": avg_r,
                "max_consec": max_consec,
                "sharpe_30d": alpha_metrics.sharpe_30d,
                "sharpe_6m": alpha_metrics.sharpe_6m,
                "wr_30d": alpha_metrics.win_rate_30d,
                "wr_6m": alpha_metrics.win_rate_6m,
                "pf_30d": alpha_metrics.profit_factor_30d,
                "pf_6m": alpha_metrics.profit_factor_6m,
                "is_degrading": alpha_metrics.is_degrading,
                "alert": alpha_metrics.alert_level,
                "sortino": sortino,
                "max_dd": max_dd,
                "best_trade": best_trade,
                "worst_trade": worst_trade,
                "payoff": payoff,
                "avg_hold": avg_hold_hours,
                "trades_week": trades_per_week,
                "recovery": recovery_factor,
                "max_win_streak": max_win_streak,
                "avg_win": avg_win,
                "avg_loss": avg_loss,
            }

        # Format unified table
        header_cols = "".join(f"{n:>6}" for n in pf_names)
        sep_width = 6 + len(header_cols)
        msg = "<b>METRICS</b>\n\n<pre>"
        msg += f"{'':6}{header_cols}\n"
        msg += "\u2550" * sep_width + "\n"

        def fmt_int(v: int | float) -> str:
            return f"{v:>6}" if v else "     -"

        def fmt_pct(v: float) -> str:
            return f"{v:>5.0f}%" if v else "     -"

        def fmt_pnl(v: float) -> str:
            return f"{v:>+6.0f}" if v else "     -"

        def fmt_pf(v: float) -> str:
            return f"{v:>6.2f}" if v and v > 0 else "     -"

        def fmt_exp(v: float) -> str:
            return f"{v:>+6.1f}" if v else "     -"

        def fmt_r(v: float) -> str:
            return f"{v:>+5.1f}R" if v else "     -"

        def fmt_sharpe(v: float) -> str:
            return f"{v:>6.2f}" if v else "     -"

        # Row: Trades
        msg += f"{'Trd':<6}"
        for pf in pf_names:
            msg += fmt_int(all_metrics[pf]["trades"])
        msg += "\n"

        # Row: W/L
        msg += f"{'W/L':<6}"
        for pf in pf_names:
            wins_n, loss_n = all_metrics[pf]["wins"], all_metrics[pf]["losses"]
            msg += f"{wins_n}/{loss_n}".rjust(6)
        msg += "\n"

        # Row: WR%
        msg += f"{'WR%':<6}"
        for pf in pf_names:
            msg += fmt_pct(all_metrics[pf]["win_rate"])
        msg += "\n"

        # Row: P&L
        msg += f"{'P&L':<6}"
        for pf in pf_names:
            msg += fmt_pnl(all_metrics[pf]["total_pnl"])
        msg += "\n"

        # Row: Profit Factor
        msg += f"{'PF':<6}"
        for pf in pf_names:
            msg += fmt_pf(all_metrics[pf]["profit_factor"])
        msg += "\n"

        msg += "\u2500" * sep_width + "\n"

        # === RISK METRICS ===
        msg += f"{'MaxDD':<6}"
        for pf in pf_names:
            v = float(all_metrics[pf]["max_dd"])
            msg += f"{-v:>+6.0f}" if v > 0 else "     -"
        msg += "\n"

        msg += f"{'Sort':<6}"
        for pf in pf_names:
            msg += fmt_sharpe(all_metrics[pf]["sortino"])
        msg += "\n"

        msg += f"{'Recov':<6}"
        for pf in pf_names:
            v = float(all_metrics[pf]["recovery"])
            msg += f"{v:>6.1f}" if v else "     -"
        msg += "\n"

        msg += "\u2500" * sep_width + "\n"

        # === TRADE QUALITY ===
        msg += f"{'Expct':<6}"
        for pf in pf_names:
            msg += fmt_exp(all_metrics[pf]["expectancy"])
        msg += "\n"

        msg += f"{'Payof':<6}"
        for pf in pf_names:
            v = float(all_metrics[pf]["payoff"])
            msg += f"{v:>6.2f}" if v > 0 else "     -"
        msg += "\n"

        msg += f"{'AvgWL':<6}"
        for pf in pf_names:
            w = float(all_metrics[pf]["avg_win"])
            lo = float(all_metrics[pf]["avg_loss"])
            if w > 0 or lo < 0:
                msg += f"{w:+.0f}/{lo:.0f}".rjust(6)
            else:
                msg += "     -"
        msg += "\n"

        msg += f"{'Best':<6}"
        for pf in pf_names:
            v = float(all_metrics[pf]["best_trade"])
            msg += f"{v:>+6.0f}" if v else "     -"
        msg += "\n"

        msg += f"{'Worst':<6}"
        for pf in pf_names:
            v = float(all_metrics[pf]["worst_trade"])
            msg += f"{v:>+6.0f}" if v else "     -"
        msg += "\n"

        msg += "\u2500" * sep_width + "\n"

        # === POSITION SIZING ===
        msg += f"{'Kelly':<6}"
        for pf in pf_names:
            msg += fmt_pct(all_metrics[pf]["kelly"])
        msg += "\n"

        # Label flagged with (MAE) so users don't confuse this with a
        # standard R-multiple. Formula = pnl_pct / max(mae_pct, 2%) — see legend.
        msg += f"{'R(MAE)':<6}"
        for pf in pf_names:
            msg += fmt_r(all_metrics[pf]["avg_r"])
        msg += "\n"

        msg += "\u2500" * sep_width + "\n"

        # === CONSISTENCY ===
        msg += f"{'Mxlos':<6}"
        for pf in pf_names:
            msg += fmt_int(all_metrics[pf]["max_consec"])
        msg += "\n"

        msg += f"{'Mxwin':<6}"
        for pf in pf_names:
            msg += fmt_int(all_metrics[pf]["max_win_streak"])
        msg += "\n"

        msg += f"{'Hold':<6}"
        for pf in pf_names:
            h = float(all_metrics[pf]["avg_hold"])
            if h > 24:
                msg += f"{h / 24:>4.1f}d".rjust(6)
            elif h > 0:
                msg += f"{h:>4.1f}h".rjust(6)
            else:
                msg += "     -"
        msg += "\n"

        msg += f"{'Tr/wk':<6}"
        for pf in pf_names:
            v = float(all_metrics[pf]["trades_week"])
            msg += f"{v:>6.1f}" if v > 0 else "     -"
        msg += "\n"

        msg += "\u2500" * sep_width + "\n"

        # === ALPHA DECAY (30d vs 6m) ===
        msg += f"{'Sh30d':<6}"
        for pf in pf_names:
            msg += fmt_sharpe(all_metrics[pf]["sharpe_30d"])
        msg += "\n"

        msg += f"{'Sh6m':<6}"
        for pf in pf_names:
            msg += fmt_sharpe(all_metrics[pf]["sharpe_6m"])
        msg += "\n"

        msg += f"{'WR30d':<6}"
        for pf in pf_names:
            msg += fmt_pct(all_metrics[pf]["wr_30d"])
        msg += "\n"

        msg += f"{'WR6m':<6}"
        for pf in pf_names:
            msg += fmt_pct(all_metrics[pf]["wr_6m"])
        msg += "\n"

        msg += "</pre>\n"

        # Alpha decay alerts
        # Distinguish three verdicts so the ✅ doesn't get used when the bot
        # simply has too short a history to compare 30d vs 6m windows.
        degrading = [pf for pf in pf_names if all_metrics[pf]["is_degrading"]]
        insufficient = [
            pf for pf in pf_names if all_metrics[pf].get("alert") == "INSUFFICIENT_DATA"
        ]
        if degrading:
            msg += f"\n\u26a0\ufe0f <b>Alpha Decay:</b> {', '.join(degrading)}\n"
        elif len(insufficient) == len(pf_names):
            msg += (
                "\n\U0001f4ca <b>Alpha decay:</b> n/a "
                "(window <30d, need \u226510 trades in 30d AND \u226530 in 6m)\n"
            )
        elif insufficient:
            n_ok = len(pf_names) - len(insufficient)
            msg += (
                f"\n\u2705 No alpha decay detected "
                f"({n_ok} OK, {len(insufficient)} insufficient data)\n"
            )
        else:
            msg += "\n\u2705 No alpha decay detected\n"

        # VaR/CVaR metrics
        try:
            from src.risk.var_calculator import calculate_cvar, calculate_historical_var

            var_section = "\n<b>VaR/CVaR (95%)</b>\n<pre>"
            var_section += f"{'':6}{header_cols}\n"

            var_section += f"{'VaR%':<6}"
            for pf_key, _pf in zip(portfolio_keys, pf_names, strict=False):
                pnl_returns = []
                pdata = portfolios_data.get(pf_key, {})
                trades = pdata.get("trades_history", [])
                for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                    pnl_pct_val = t.get("pnl_pct", 0)
                    pnl_returns.append(pnl_pct_val / 100 if pnl_pct_val else 0)

                var_val = calculate_historical_var(pnl_returns) * 100
                var_section += f"{var_val:>6.2f}" if var_val > 0 else "     -"
            var_section += "\n"

            var_section += f"{'CVaR%':<6}"
            for pf_key, _pf in zip(portfolio_keys, pf_names, strict=False):
                pnl_returns = []
                pdata = portfolios_data.get(pf_key, {})
                trades = pdata.get("trades_history", [])
                for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                    pnl_pct_val = t.get("pnl_pct", 0)
                    pnl_returns.append(pnl_pct_val / 100 if pnl_pct_val else 0)

                cvar_val = calculate_cvar(pnl_returns) * 100
                var_section += f"{cvar_val:>6.2f}" if cvar_val > 0 else "     -"
            var_section += "\n"

            var_section += "</pre>"
            msg += var_section
        except Exception as e:
            logger.debug("VaR display error: %s", e)

        # Legend (expanded)
        msg += "\n<code>MaxDD=Max Drawdown | Sort=Sortino</code>\n"
        msg += "<code>Payof=AvgWin/AvgLoss | Recov=PnL/DD</code>\n"
        msg += "<code>Mxlos/Mxwin=Max consecutive streaks</code>\n"
        msg += "<code>R(MAE)=PnL%/max(MAE,2%) (MAE-based, not stop-based)</code>"

        await bot._safe_reply(update, bot._truncate_message(msg))
    except Exception as e:
        logger.exception(f"Error in cmd_metrics: {e}")
        await bot._safe_reply(update, bot._format_error("calcular metrics"))


# =========================================================================
# /daily
# =========================================================================


async def cmd_daily(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show daily P&L breakdown for all portfolios.

    Usage:
        /daily       - Show last 7 days
        /daily 14    - Show last 14 days (max 30)
    """
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return

    try:
        # Parse days argument (default 7, max 30)
        days = 7
        if context.args and context.args[0].isdigit():
            days = min(30, max(1, int(context.args[0])))

        # Load V4 state
        if not STATE_FILE.exists():
            await bot._safe_reply(update, "V4 no ha iniciado aun")
            return

        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        portfolios = _extract_portfolios(state)

        # Collect trades for all portfolios (+ IB column from ib_execution trades)
        pf_keys = ["conservative", "hybrid", "smart", "carver", "max", "ib"]
        pf_short = ["CON", "HYB", "SMT", "CVR", "MAX", "IB"]

        # Build daily P&L map: {date: {portfolio: (gross_pnl, comm_fees, on_fees, trades)}}
        daily_data: dict[str, dict[str, tuple[float, float, float, int]]] = {}
        today = datetime.now(tz=UTC).date()

        for pf_name in [k for k in pf_keys if k != "ib"]:
            pf = portfolios.get(pf_name, {})
            trades = pf.get("trades_history", [])

            for trade in trades:
                exit_time_str = trade.get("exit_time", "")
                if not exit_time_str:
                    continue
                try:
                    exit_dt = datetime.fromisoformat(exit_time_str)
                    trade_date = exit_dt.date()
                    days_ago = (today - trade_date).days
                    if days_ago > days:
                        continue

                    date_key = trade_date.strftime("%Y-%m-%d")
                    if date_key not in daily_data:
                        daily_data[date_key] = dict.fromkeys(pf_keys, (0.0, 0.0, 0.0, 0))

                    # Trade.pnl is GROSS (price_diff * shares * multiplier, no fees)
                    entry_fee = trade.get("entry_commission", 0)
                    exit_fee = trade.get("exit_commission", 0)
                    comm_fees = entry_fee + exit_fee
                    gross_pnl = trade.get("pnl", 0)

                    # Overnight financing estimate
                    on_nights = count_overnights(trade.get("entry_time", ""), exit_time_str)
                    notional = (
                        float(trade.get("shares", 0))
                        * float(trade.get("entry_price", 0))
                        * float(trade.get("multiplier", 1.0))
                    )
                    on_fee = calculate_overnight_fee(trade.get("symbol", ""), notional, on_nights)

                    cur_pnl, cur_fees, cur_on, cur_trades = daily_data[date_key][pf_name]
                    daily_data[date_key][pf_name] = (
                        cur_pnl + gross_pnl,
                        cur_fees + comm_fees,
                        cur_on + on_fee,
                        cur_trades + 1,
                    )
                except (ValueError, TypeError):
                    continue

        # IB column: aggregate trades with ib_execution from all portfolios
        for pf_name in [k for k in pf_keys if k != "ib"]:
            pf = portfolios.get(pf_name, {})
            for trade in pf.get("trades_history", []):
                ib_exec = trade.get("ib_execution")
                if not ib_exec or ib_exec.get("status") == "FAILED":
                    continue
                exit_time_str = trade.get("exit_time", "")
                if not exit_time_str:
                    continue
                try:
                    exit_dt = datetime.fromisoformat(exit_time_str)
                    trade_date = exit_dt.date()
                    days_ago = (today - trade_date).days
                    if days_ago > days:
                        continue
                    date_key = trade_date.strftime("%Y-%m-%d")
                    if date_key not in daily_data:
                        daily_data[date_key] = dict.fromkeys(pf_keys, (0.0, 0.0, 0.0, 0))
                    # Use paper P&L for IB — IB fill prices are in local currency
                    # (GBp, EUR, JPY) and cannot be mixed without FX conversion.
                    # Paper P&L is already FX-converted and consistent.
                    gross_pnl = trade.get("pnl", 0)
                    entry_fee = float(ib_exec.get("commission") or trade.get("entry_commission", 0))
                    exit_fee = float(
                        ib_exec.get("exit_commission") or trade.get("exit_commission", 0)
                    )
                    on_nights = count_overnights(trade.get("entry_time", ""), exit_time_str)
                    mult = float(trade.get("multiplier", 1.0) or 1.0)
                    notional = (
                        float(trade.get("shares", 0)) * float(trade.get("entry_price", 0)) * mult
                    )
                    on_fee = calculate_overnight_fee(trade.get("symbol", ""), notional, on_nights)
                    cur_pnl, cur_fees, cur_on, cur_trades = daily_data[date_key].get(
                        "ib", (0.0, 0.0, 0.0, 0)
                    )
                    daily_data[date_key]["ib"] = (
                        cur_pnl + gross_pnl,
                        cur_fees + entry_fee + exit_fee,
                        cur_on + on_fee,
                        cur_trades + 1,
                    )
                except (ValueError, TypeError):
                    continue

        if not daily_data:
            await bot._safe_reply(update, f"No hay trades en los ultimos {days} dias")
            return

        # Sort dates chronologically
        sorted_dates = sorted(daily_data.keys())

        # Build message — dynamic column width
        _dot = "\u00b7"
        header_cols = "".join(f"{n:>6}" for n in pf_short)
        sep_col_width = len(header_cols)
        msg = f"<b>\U0001f4c5 DAILY P&L ({days}d)</b>\n\n<pre>"
        msg += f"{'DATE':<6}{header_cols}\n"
        _dbl_line = "\u2550" * sep_col_width
        msg += f"{'':6}{_dbl_line}\n"

        totals_gross: dict[str, float] = dict.fromkeys(pf_keys, 0.0)
        totals_fees: dict[str, float] = dict.fromkeys(pf_keys, 0.0)
        totals_on: dict[str, float] = dict.fromkeys(pf_keys, 0.0)

        for date_key in sorted_dates:
            display_date = (
                datetime.strptime(date_key, "%Y-%m-%d").replace(tzinfo=UTC).strftime("%d/%m")
            )
            row = f"{display_date:<6}"
            for pf_name in pf_keys:
                gross, fees, on_f, trades = daily_data[date_key].get(pf_name, (0.0, 0.0, 0.0, 0))
                totals_gross[pf_name] += gross
                totals_fees[pf_name] += fees
                totals_on[pf_name] += on_f
                if trades > 0:
                    row += f"{gross:>+6.0f}"
                else:
                    row += f"{_dot:>6}"
            msg += row + "\n"

        _sgl_line = "\u2500" * sep_col_width
        msg += f"{'':6}{_sgl_line}\n"

        # Trade count row
        row = f"{'#Trd':<6}"
        for pf_name in pf_keys:
            total_trades = sum(
                daily_data[d].get(pf_name, (0.0, 0.0, 0.0, 0))[3] for d in sorted_dates
            )
            row += f"{total_trades:>6}"
        msg += row + "\n"

        # Real row (GROSS realized = matches /status Real)
        row = f"{'Real':<6}"
        for pf_name in pf_keys:
            row += f"{totals_gross[pf_name]:>+6.0f}"
        msg += row + "\n"

        # Commission fees row (negative)
        row = f"{'Fees':<6}"
        for pf_name in pf_keys:
            row += f"{-totals_fees[pf_name]:>+6.0f}"
        msg += row + "\n"

        # Overnight financing row (negative, estimated)
        has_on = any(totals_on[pf] > 0.5 for pf in pf_keys)
        if has_on:
            row = f"{'ON':<6}"
            for pf_name in pf_keys:
                row += f"{-totals_on[pf_name]:>+6.0f}"
            msg += row + "\n"

        # Net row (GROSS - Fees - ON = NET realized)
        row = f"{'Net':<6}"
        for pf_name in pf_keys:
            net = totals_gross[pf_name] - totals_fees[pf_name] - totals_on[pf_name]
            row += f"{net:>+6.0f}"
        msg += row + "\n"

        msg += "</pre>"

        await bot._safe_reply(update, bot._truncate_message(msg))

    except Exception as e:
        logger.exception(f"Error in cmd_daily: {e}")
        await bot._safe_reply(update, bot._format_error("obtener daily"))


# =========================================================================
# /slippage
# =========================================================================


async def cmd_slippage(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """IB-only execution quality: slippage + fees breakdown.

    Paper trading has no real slippage (fill = signal), so only IB Live
    trades are analyzed. Shows per-symbol slippage $, fees $, and hourly
    patterns to identify execution cost drivers.
    """
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return

    try:
        # Read IB trades from paper state (trades with ib_execution data)
        state = await bot._get_cached_state()
        if state is None:
            await bot._safe_reply(update, "V4 no ha iniciado aun")
            return

        portfolios_data = _extract_portfolios(state)
        ib_trades: list[dict[str, Any]] = [
            t
            for _pk in ("conservative", "hybrid", "smart", "carver", "max")
            for t in portfolios_data.get(_pk, {}).get("trades_history", [])
            if t.get("ib_execution") and t["ib_execution"].get("status") != "FAILED"
        ]

        if not ib_trades:
            await bot._safe_reply(update, "No hay trades IB en historial.")
            return

        portfolio_name = "UNIFIED"

        # Analyze each trade: slippage + fees
        from src.core.symbol_registry import get as _get_reg_entry

        analyzed: list[dict[str, Any]] = []
        for t in ib_trades:
            signal_price = t.get("signal_price", 0)
            entry_price = t.get("entry_price", 0)
            shares = t.get("shares", 0)
            direction = t.get("direction", "long")
            multiplier = t.get("multiplier", 1.0)
            # Display-time multiplier correction for historical trades (stored as 1.0)
            sym = t.get("symbol", "")
            if multiplier == 1.0 and sym:
                reg = _get_reg_entry(sym)
                if reg and reg.multiplier and reg.multiplier > 1.0:
                    multiplier = reg.multiplier
            entry_fee = t.get("entry_commission", 0)
            exit_fee = t.get("exit_commission", 0)

            # Entry slippage: signal -> fill (multiplier-aware for futures)
            has_signal = signal_price > 0 and entry_price > 0
            if has_signal:
                if direction == "long":
                    slip_pct = (entry_price - signal_price) / signal_price * 100
                    slip_usd = (entry_price - signal_price) * shares * multiplier
                else:
                    slip_pct = (signal_price - entry_price) / signal_price * 100
                    slip_usd = (signal_price - entry_price) * shares * multiplier
            else:
                slip_pct = 0.0
                slip_usd = 0.0

            total_fees = entry_fee + exit_fee

            # IB vs Paper slippage (real fill vs Yahoo price)
            # Skip reconciled trades (fill_price is paper estimate, not real IB fill)
            ib_exec = t.get("ib_execution") or {}
            is_reconciled = ib_exec.get("reconciled", False)
            ib_entry_fill = ib_exec.get("fill_price") if not is_reconciled else None
            ib_entry_paper = ib_exec.get("entry_paper_price", entry_price)
            ib_exit_fill = ib_exec.get("exit_fill_price")
            ib_exit_paper = ib_exec.get("exit_paper_price")

            ib_entry_slip_usd = 0.0
            ib_exit_slip_usd = 0.0
            has_ib_entry = ib_entry_fill is not None and ib_entry_paper > 0
            has_ib_exit = (
                ib_exit_fill is not None and ib_exit_paper is not None and ib_exit_paper > 0
            )

            if has_ib_entry and ib_entry_fill is not None:
                # Sanity check: skip if fill/paper ratio > 2x (corrupted pre-v3.118.5 data)
                ratio = ib_entry_fill / ib_entry_paper if ib_entry_paper > 0 else 999
                if 0.5 < ratio < 2.0:
                    if direction == "long":
                        ib_entry_slip_usd = (ib_entry_fill - ib_entry_paper) * shares * multiplier
                    else:
                        ib_entry_slip_usd = (ib_entry_paper - ib_entry_fill) * shares * multiplier
                else:
                    has_ib_entry = False  # Exclude from count

            if has_ib_exit and ib_exit_fill is not None and ib_exit_paper is not None:
                ratio = ib_exit_fill / ib_exit_paper if ib_exit_paper > 0 else 999
                if 0.5 < ratio < 2.0:
                    if direction == "long":
                        ib_exit_slip_usd = (ib_exit_paper - ib_exit_fill) * shares * multiplier
                    else:
                        ib_exit_slip_usd = (ib_exit_fill - ib_exit_paper) * shares * multiplier
                else:
                    has_ib_exit = False  # Exclude from count

            analyzed.append(
                {
                    "symbol": t.get("symbol", ""),
                    "direction": direction,
                    "pnl": t.get("pnl", 0),
                    "slip_pct": slip_pct,
                    "slip_usd": slip_usd,
                    "has_signal": has_signal,
                    "entry_fee": entry_fee,
                    "exit_fee": exit_fee,
                    "total_fees": total_fees,
                    "entry_time": t.get("entry_time", ""),
                    "ib_entry_slip": ib_entry_slip_usd,
                    "ib_exit_slip": ib_exit_slip_usd,
                    "has_ib_entry": has_ib_entry,
                    "has_ib_exit": has_ib_exit,
                }
            )

        # Totals
        with_signal = [a for a in analyzed if a["has_signal"]]
        total_slip = sum(a["slip_usd"] for a in with_signal)
        total_fees = sum(a["total_fees"] for a in analyzed)
        total_pnl = sum(a["pnl"] for a in analyzed)
        total_cost = total_slip + total_fees

        # Per-symbol aggregation
        by_sym: dict[str, dict[str, Any]] = {}
        for a in analyzed:
            sym = a["symbol"]
            if sym not in by_sym:
                by_sym[sym] = {
                    "count": 0,
                    "slip_usd": 0.0,
                    "fees": 0.0,
                    "pnl": 0.0,
                    "slip_pcts": [],
                }
            by_sym[sym]["count"] += 1
            by_sym[sym]["slip_usd"] += a["slip_usd"]
            by_sym[sym]["fees"] += a["total_fees"]
            by_sym[sym]["pnl"] += a["pnl"]
            if a["has_signal"]:
                by_sym[sym]["slip_pcts"].append(a["slip_pct"])

        for data in by_sym.values():
            pcts = data["slip_pcts"]
            data["avg_slip_pct"] = sum(pcts) / len(pcts) if pcts else 0.0

        # Sort by worst total cost (slippage + fees, most negative first)
        sorted_syms = sorted(by_sym.items(), key=lambda x: x[1]["slip_usd"] + x[1]["fees"])

        # Format header
        msg = f"<b>EXECUTION QUALITY \u2014 IB {portfolio_name}</b>\n\n"
        msg += f"<code>{len(analyzed)} trades | P&amp;L: ${total_pnl:+,.0f}</code>\n"

        # Slippage + fees summary
        if with_signal:
            msg += f"<code>Slippage: ${total_slip:+,.0f} ({len(with_signal)} w/signal)</code>\n"
        msg += f"<code>Fees:     ${total_fees:,.0f} (entry+exit)</code>\n"
        if total_pnl != 0:
            cost_pct = abs(total_cost / total_pnl) * 100
            msg += f"<code>Cost:     ${total_cost:,.0f} ({cost_pct:.0f}% of P&amp;L)</code>\n"
        else:
            msg += f"<code>Cost:     ${total_cost:,.0f}</code>\n"

        # Per-symbol table
        msg += "\n<pre>Symbol     N  Slip%  Slip$  Fees$ P&amp;L$\n"
        dbl = "\u2550" * 42
        msg += f"{dbl}\n"
        for sym, data in sorted_syms[:12]:
            avg_s = f"{data['avg_slip_pct']:+.2f}" if data["slip_pcts"] else "  n/a"
            msg += (
                f"{sym:<10}{data['count']:>2} {avg_s:>6}% "
                f"{data['slip_usd']:>+5.0f} {data['fees']:>+5.0f} "
                f"{data['pnl']:>+5.0f}\n"
            )
        msg += "</pre>\n"

        # Hourly patterns (only trades with signal_price)
        by_hr: dict[int, list[float]] = {}
        for a in with_signal:
            entry_time = a.get("entry_time", "")
            if not entry_time:
                continue
            try:
                if isinstance(entry_time, str):
                    dt = datetime.fromisoformat(entry_time)
                elif isinstance(entry_time, datetime):
                    dt = entry_time
                else:
                    continue
                by_hr.setdefault(dt.hour, []).append(a["slip_pct"])
            except (ValueError, TypeError):
                continue

        if by_hr:
            best_hr = min(by_hr.items(), key=lambda x: sum(x[1]) / len(x[1]))
            worst_hr = max(by_hr.items(), key=lambda x: sum(x[1]) / len(x[1]))
            best_avg = sum(best_hr[1]) / len(best_hr[1])
            worst_avg = sum(worst_hr[1]) / len(worst_hr[1])
            msg += f"Best hour: {best_hr[0]:02d}:00 ({best_avg:+.3f}%)\n"
            msg += f"Worst hour: {worst_hr[0]:02d}:00 ({worst_avg:+.3f}%)\n"

        # IB vs Paper slippage section
        with_ib = [a for a in analyzed if a["has_ib_entry"] or a["has_ib_exit"]]
        if with_ib:
            ib_entry_total = sum(a["ib_entry_slip"] for a in with_ib if a["has_ib_entry"])
            ib_exit_total = sum(a["ib_exit_slip"] for a in with_ib if a["has_ib_exit"])
            ib_total = ib_entry_total + ib_exit_total
            n_entry = sum(1 for a in with_ib if a["has_ib_entry"])
            n_exit = sum(1 for a in with_ib if a["has_ib_exit"])
            msg += "\n<b>IB vs PAPER (real fill vs Yahoo)</b>\n"
            msg += f"<code>Entry slip: ${ib_entry_total:+,.1f} ({n_entry} trades)</code>\n"
            msg += f"<code>Exit slip:  ${ib_exit_total:+,.1f} ({n_exit} trades)</code>\n"
            msg += f"<code>Total:      ${ib_total:+,.1f}</code>\n"

        msg += "\n<i>Slip=signal vs fill | IB=real vs Yahoo | Paper excluded</i>"

        await bot._safe_reply(update, bot._truncate_message(msg))

    except Exception as e:
        logger.exception(f"Error in cmd_slippage: {e}")
        await bot._safe_reply(update, bot._format_error("calcular slippage"))
