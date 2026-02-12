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
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from src.paper_trading.constants import STATE_FILE
from src.telegram.formatters import (
    extract_portfolios as _extract_portfolios,
)
from src.utils.trade_stats import calc_closed_trades_stats
from telegram import Update
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from telegram_daemon import TradingTelegramBot

logger = logging.getLogger(__name__)

# Config values set by telegram_daemon at import time
_MIN_RISK_REWARD = 1.2
_MIN_VOLUME_MULT = 1.3
_MIN_EFFICIENCY_RATIO = 0.15
_TG_ANALYSIS_DAYS = 45
_TG_MIN_BARS_ANALYSIS = 100


def _set_config(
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
        await update.message.reply_text("Uso: /analyze SYMBOL\nEjemplo: /analyze AAPL")  # type: ignore[union-attr]
        return

    try:
        from src.market_data.live_fetcher import LiveMarketFetcher
        from src.signals.unified_scorer import UnifiedSignalScorer

        SCORER_AVAILABLE = True
    except ImportError:
        SCORER_AVAILABLE = False

    if not SCORER_AVAILABLE:
        await update.message.reply_text("El analizador de senales no esta disponible.")  # type: ignore[union-attr]
        return

    symbol = context.args[0].upper()

    # Validate symbol (1-15 chars, alphanumeric with . - allowed)
    if (
        not symbol
        or len(symbol) > 15
        or not all(c.isalnum() or c in ".-" for c in symbol)
    ):
        await update.message.reply_text("Invalid symbol format.")  # type: ignore[union-attr]
        return

    await update.message.reply_text(f"Analizando {symbol}...")  # type: ignore[union-attr]

    try:
        from src.utils.file_io import safe_read_json

        # Check watchlist first for correct timeframe
        watchlist_interval = None
        watchlist_market = None
        try:
            watchlist_path = (
                Path(__file__).parent.parent.parent
                / "data"
                / "validated_watchlist.json"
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
            logger.debug(
                f"Watchlist lookup failed for {symbol}, using suffix detection: {e}"
            )

        if watchlist_interval:
            interval = watchlist_interval
            market = watchlist_market
            days = _TG_ANALYSIS_DAYS if interval in ["4h", "1h"] else 5
        else:
            # Fall back to suffix detection for unknown symbols
            is_crypto = symbol.endswith("-USD")
            is_europe = any(
                symbol.endswith(ext)
                for ext in [".L", ".MC", ".PA", ".DE", ".MI", ".AS", ".SW"]
            )
            is_asia = any(
                symbol.endswith(ext) for ext in [".T", ".HK", ".SI", ".NS", ".KS"]
            )
            is_emerging = any(
                symbol.endswith(ext) for ext in [".JO", ".BA", ".AX", ".SN"]
            )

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

        # Fetch data, signal, and stock info
        def _fetch_and_score():
            fetcher = LiveMarketFetcher()  # pyright: ignore[reportPossiblyUnboundVariable]
            df = fetcher.get_intraday_data(symbol, interval=interval, days=days)
            if df.empty or len(df) < _TG_MIN_BARS_ANALYSIS:
                return None, None, None

            scorer = UnifiedSignalScorer()  # pyright: ignore[reportPossiblyUnboundVariable]
            signal = scorer.generate_signal(df, symbol)

            # Try to get stock name
            stock_name = symbol
            try:
                import yfinance as yf

                ticker = yf.Ticker(symbol)
                info = ticker.info
                stock_name = info.get("shortName", info.get("longName", symbol))
                if stock_name and len(stock_name) > 40:
                    stock_name = stock_name[:37] + "..."
            except Exception:
                logger.debug("Stock name lookup failed for %s", symbol, exc_info=True)

            return df, signal, stock_name

        df, signal, stock_name = await asyncio.to_thread(_fetch_and_score)

        if df is None or signal is None:
            await update.message.reply_text(f"No hay suficientes datos para {symbol}")  # type: ignore[union-attr]
            return

        if signal.price == 0:
            await update.message.reply_text(f"No se pudo analizar {symbol}")  # type: ignore[union-attr]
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
        trend_dir = (
            "Alcista"
            if trend_score > 0
            else "Bajista"
            if trend_score < 0
            else "Neutral"
        )

        # Build message
        msg = f"<b>{symbol}</b> - {stock_name}\n"
        msg += f"<code>{market} | {interval.upper()}</code>\n"
        if positions_in:
            msg += f"<b>POSICION EN:</b> {', '.join(positions_in)}\n"
        msg += "\n"

        msg += "<b>SENAL</b>\n"
        msg += f"<pre>Direccion: {signal.direction}\n"
        msg += f"Score:     {signal.score:+.0f}/100\n"
        msg += f"Calidad:   {signal.entry_quality}\n"
        msg += f"Confianza: {signal.confidence*100:.0f}%</pre>\n\n"

        msg += "<b>NIVELES</b>\n"
        if signal.price > 100:
            msg += f"<pre>Precio:  ${signal.price:.0f}\n"
            msg += f"Target:  ${signal.target:.0f} ({target_pct:+.1f}%)\n"
            msg += f"Stop:    ${signal.stop_loss:.0f} ({stop_pct:+.1f}%)\n"
        else:
            msg += f"<pre>Precio:  ${signal.price:.2f}\n"
            msg += f"Target:  ${signal.target:.2f} ({target_pct:+.1f}%)\n"
            msg += f"Stop:    ${signal.stop_loss:.2f} ({stop_pct:+.1f}%)\n"
        msg += f"R:R:     {signal.risk_reward:.2f}x</pre>\n\n"

        msg += "<b>COMPONENTES</b>\n"
        msg += f"<pre>Trend:      {trend_score:+5.0f}  {trend_dir}\n"
        msg += f"Momentum:   {momentum_score:+5.0f}  {'MACD+' if macd_bullish else 'MACD-'}\n"
        msg += f"Volume:     {volume_score:+5.0f}\n"
        msg += f"Volatility: {volatility_score:+5.0f}  {signal.volatility_regime}</pre>\n\n"

        msg += "<b>FILTROS ENTRY</b>\n<pre>"
        # Efficiency Ratio
        er_ok = (
            efficiency_ratio is not None and efficiency_ratio >= _MIN_EFFICIENCY_RATIO
        )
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
        msg += (
            f"R:R:    {signal.risk_reward:>5.2f} {rr_status} (min {_MIN_RISK_REWARD})\n"
        )

        # ATR
        if atr:
            msg += f"ATR:    {atr:>5.2f}</pre>"
        else:
            msg += "</pre>"

        await update.message.reply_text(bot._truncate_message(msg), parse_mode="HTML")  # type: ignore[union-attr]
    except Exception as e:
        logger.exception(f"Error in cmd_analyze: {e}")
        await update.message.reply_text(bot._format_error("analizar simbolo"))  # type: ignore[union-attr]


# =========================================================================
# /metrics
# =========================================================================


async def cmd_metrics(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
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

        state = await bot._get_cached_state()
        if state is None:
            await update.message.reply_text("V4 no ha iniciado aun")  # type: ignore[union-attr]
            return

        portfolios_data = _extract_portfolios(state)
        portfolio_keys = ["conservative", "hybrid", "smart", "carver", "max"]
        pf_names = ["CON", "HYB", "SMT", "CVR", "MAX"]

        # Load IB Live V4 as 6th portfolio
        ib_state = await bot._read_ib_live_v4_state()
        if ib_state:
            ib_trades = ib_state.get("trades", [])
            if ib_trades:
                portfolio_keys.append("ib_live")
                pf_names.append("IB")
                portfolios_data["ib_live"] = bot._build_ib_portfolio_data(ib_state)

        # Calculate all metrics for each portfolio
        all_metrics = {}
        for pf_key, pf_short in zip(portfolio_keys, pf_names, strict=False):
            pdata = portfolios_data.get(pf_key, {})
            trades = pdata.get("trades_history", [])

            trade_stats = calc_closed_trades_stats(trades)
            wins_count = trade_stats["win_count"]
            losses_count = trade_stats["loss_count"]
            decisive = wins_count + losses_count

            # Basic stats
            total_pnl = trade_stats["realized_pnl"]
            win_rate = (wins_count / decisive * 100) if decisive > 0 else 0
            avg_win = trade_stats["avg_win"]
            avg_loss = trade_stats["avg_loss"]
            gross_wins = avg_win * wins_count if wins_count > 0 else 0
            gross_losses = avg_loss * losses_count if losses_count > 0 else 0
            profit_factor = (
                gross_wins / abs(gross_losses) if gross_losses < -0.01 else 0
            )

            # Expectancy: (WR x avg_win) + ((1-WR) x avg_loss)
            wr_decimal = win_rate / 100
            expectancy = (wr_decimal * avg_win) + ((1 - wr_decimal) * avg_loss)

            # Kelly: (p x b - q) / b where b = payoff ratio
            payoff_ratio = avg_win / abs(avg_loss) if avg_loss < -0.01 else 0
            if payoff_ratio > 0:
                kelly_pct = (
                    ((wr_decimal * payoff_ratio) - (1 - wr_decimal))
                    / payoff_ratio
                    * 100
                )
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

            # Sortino Ratio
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
                                e = datetime.strptime(entry[:19], fmt)
                                x = datetime.strptime(exit_t[:19], fmt)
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
                            first_dt = datetime.strptime(first_exit[:19], fmt)
                            last_dt = datetime.strptime(last_exit[:19], fmt)
                            days_span = max(1, (last_dt - first_dt).days)
                            trades_per_week = len(trades) / days_span * 7
                            break
                        except ValueError:
                            trades_per_week = 0
                except Exception:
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
        header_cols = " ".join(f"{n:>7}" for n in pf_names)
        sep_width = 8 + len(header_cols)
        msg = "<b>METRICS</b>\n\n<pre>"
        msg += f"{'':8}{header_cols}\n"
        msg += "\u2550" * sep_width + "\n"

        def fmt_int(v):
            return f"{v:>7}" if v else "      -"

        def fmt_pct(v):
            return f"{v:>6.0f}%" if v else "      -"

        def fmt_pnl(v):
            return f"{v:>+7,.0f}" if v else "      -"

        def fmt_pf(v):
            return f"{v:>7.2f}" if v and v > 0 else "      -"

        def fmt_exp(v):
            return f"{v:>+7.1f}" if v else "      -"

        def fmt_r(v):
            return f"{v:>+6.2f}R" if v else "      -"

        def fmt_sharpe(v):
            return f"{v:>7.2f}" if v else "      -"

        # Row: Trades
        msg += f"{'Trades':<8}"
        for pf in pf_names:
            msg += f"{fmt_int(all_metrics[pf]['trades'])} "
        msg = msg.rstrip() + "\n"

        # Row: W/L
        msg += f"{'W/L':<8}"
        for pf in pf_names:
            wins_n, loss_n = all_metrics[pf]["wins"], all_metrics[pf]["losses"]
            msg += f"{wins_n}/{loss_n}".rjust(7) + " "
        msg = msg.rstrip() + "\n"

        # Row: WR%
        msg += f"{'WR%':<8}"
        for pf in pf_names:
            msg += f"{fmt_pct(all_metrics[pf]['win_rate'])} "
        msg = msg.rstrip() + "\n"

        # Row: P&L
        msg += f"{'P&L $':<8}"
        for pf in pf_names:
            msg += f"{fmt_pnl(all_metrics[pf]['total_pnl'])} "
        msg = msg.rstrip() + "\n"

        # Row: Profit Factor
        msg += f"{'PF':<8}"
        for pf in pf_names:
            msg += f"{fmt_pf(all_metrics[pf]['profit_factor'])} "
        msg = msg.rstrip() + "\n"

        msg += "\u2500" * sep_width + "\n"

        # === RISK METRICS ===
        msg += f"{'MaxDD$':<8}"
        for pf in pf_names:
            v = float(all_metrics[pf]["max_dd"])
            msg += f"{-v:>+7,.0f} " if v > 0 else "      - "
        msg = msg.rstrip() + "\n"

        msg += f"{'Sortino':<8}"
        for pf in pf_names:
            msg += f"{fmt_sharpe(all_metrics[pf]['sortino'])} "
        msg = msg.rstrip() + "\n"

        msg += f"{'Recovry':<8}"
        for pf in pf_names:
            v = float(all_metrics[pf]["recovery"])
            msg += f"{v:>7.1f} " if v else "      - "
        msg = msg.rstrip() + "\n"

        msg += "\u2500" * sep_width + "\n"

        # === TRADE QUALITY ===
        msg += f"{'Expect$':<8}"
        for pf in pf_names:
            msg += f"{fmt_exp(all_metrics[pf]['expectancy'])} "
        msg = msg.rstrip() + "\n"

        msg += f"{'Payoff':<8}"
        for pf in pf_names:
            v = float(all_metrics[pf]["payoff"])
            msg += f"{v:>7.2f} " if v > 0 else "      - "
        msg = msg.rstrip() + "\n"

        msg += f"{'AvgW/L$':<8}"
        for pf in pf_names:
            w = float(all_metrics[pf]["avg_win"])
            lo = float(all_metrics[pf]["avg_loss"])
            if w > 0 or lo < 0:
                msg += f"{w:+.0f}/{lo:.0f} ".rjust(8)
            else:
                msg += "      - "
        msg = msg.rstrip() + "\n"

        msg += f"{'Best$':<8}"
        for pf in pf_names:
            v = float(all_metrics[pf]["best_trade"])
            msg += f"{v:>+7,.0f} " if v else "      - "
        msg = msg.rstrip() + "\n"

        msg += f"{'Worst$':<8}"
        for pf in pf_names:
            v = float(all_metrics[pf]["worst_trade"])
            msg += f"{v:>+7,.0f} " if v else "      - "
        msg = msg.rstrip() + "\n"

        msg += "\u2500" * sep_width + "\n"

        # === POSITION SIZING ===
        msg += f"{'Kelly%':<8}"
        for pf in pf_names:
            msg += f"{fmt_pct(all_metrics[pf]['kelly'])} "
        msg = msg.rstrip() + "\n"

        msg += f"{'Avg R':<8}"
        for pf in pf_names:
            msg += f"{fmt_r(all_metrics[pf]['avg_r'])} "
        msg = msg.rstrip() + "\n"

        msg += "\u2500" * sep_width + "\n"

        # === CONSISTENCY ===
        msg += f"{'Streaks':<8}"
        for pf in pf_names:
            w = int(all_metrics[pf]["max_win_streak"])
            lo = int(all_metrics[pf]["max_consec"])
            msg += f"{w}W/{lo}L".rjust(7) + " "
        msg = msg.rstrip() + "\n"

        msg += f"{'AvgHold':<8}"
        for pf in pf_names:
            h = float(all_metrics[pf]["avg_hold"])
            if h > 24:
                msg += f"{h / 24:>5.1f}d ".rjust(8)
            elif h > 0:
                msg += f"{h:>5.1f}h ".rjust(8)
            else:
                msg += "      - "
        msg = msg.rstrip() + "\n"

        msg += f"{'Trd/Wk':<8}"
        for pf in pf_names:
            v = float(all_metrics[pf]["trades_week"])
            msg += f"{v:>7.1f} " if v > 0 else "      - "
        msg = msg.rstrip() + "\n"

        msg += "\u2500" * sep_width + "\n"

        # === ALPHA DECAY (30d vs 6m) ===
        msg += f"{'Shrp30d':<8}"
        for pf in pf_names:
            msg += f"{fmt_sharpe(all_metrics[pf]['sharpe_30d'])} "
        msg = msg.rstrip() + "\n"

        msg += f"{'Shrp6m':<8}"
        for pf in pf_names:
            msg += f"{fmt_sharpe(all_metrics[pf]['sharpe_6m'])} "
        msg = msg.rstrip() + "\n"

        msg += f"{'WR30d%':<8}"
        for pf in pf_names:
            msg += f"{fmt_pct(all_metrics[pf]['wr_30d'])} "
        msg = msg.rstrip() + "\n"

        msg += f"{'WR6m%':<8}"
        for pf in pf_names:
            msg += f"{fmt_pct(all_metrics[pf]['wr_6m'])} "
        msg = msg.rstrip() + "\n"

        msg += "</pre>\n"

        # Alpha decay alerts
        degrading = [pf for pf in pf_names if all_metrics[pf]["is_degrading"]]
        if degrading:
            msg += f"\n\u26a0\ufe0f <b>Alpha Decay:</b> {', '.join(degrading)}\n"
        else:
            msg += "\n\u2705 No alpha decay detected\n"

        # VaR/CVaR metrics
        try:
            from src.risk.var_calculator import calculate_cvar, calculate_historical_var

            var_section = "\n<b>VaR/CVaR (95%)</b>\n<pre>"
            var_section += f"{'':8}{header_cols}\n"

            var_section += f"{'VaR%':<8}"
            for pf_key, _pf in zip(portfolio_keys, pf_names, strict=False):
                pnl_returns = []
                pdata = portfolios_data.get(pf_key, {})
                trades = pdata.get("trades_history", [])
                for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                    pnl_pct_val = t.get("pnl_pct", 0)
                    pnl_returns.append(pnl_pct_val / 100 if pnl_pct_val else 0)

                var_val = calculate_historical_var(pnl_returns) * 100
                var_section += f"{var_val:>7.2f} " if var_val > 0 else "      - "
            var_section = var_section.rstrip() + "\n"

            var_section += f"{'CVaR%':<8}"
            for pf_key, _pf in zip(portfolio_keys, pf_names, strict=False):
                pnl_returns = []
                pdata = portfolios_data.get(pf_key, {})
                trades = pdata.get("trades_history", [])
                for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                    pnl_pct_val = t.get("pnl_pct", 0)
                    pnl_returns.append(pnl_pct_val / 100 if pnl_pct_val else 0)

                cvar_val = calculate_cvar(pnl_returns) * 100
                var_section += f"{cvar_val:>7.2f} " if cvar_val > 0 else "      - "
            var_section = var_section.rstrip() + "\n"

            var_section += "</pre>"
            msg += var_section
        except Exception as e:
            logger.debug("VaR display error: %s", e)

        # Legend (expanded)
        msg += "\n<code>MaxDD=Max Drawdown | Sortino=Risk-adj</code>\n"
        msg += "<code>Payoff=AvgWin/AvgLoss | Recovry=PnL/DD</code>\n"
        msg += "<code>Streaks=MaxWin/MaxLoss consecutive</code>"

        await update.message.reply_text(bot._truncate_message(msg), parse_mode="HTML")  # type: ignore[union-attr]
    except Exception as e:
        logger.exception(f"Error in cmd_metrics: {e}")
        await update.message.reply_text(bot._format_error("calcular metrics"))  # type: ignore[union-attr]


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
            await update.message.reply_text("V4 no ha iniciado aun")  # type: ignore[union-attr]
            return

        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        portfolios = _extract_portfolios(state)

        # Collect trades for all portfolios
        pf_keys = ["conservative", "hybrid", "smart", "carver", "max"]
        pf_short = ["CON", "HYB", "SMT", "CVR", "MAX"]

        # Load IB Live V4 as 6th portfolio
        ib_state = await bot._read_ib_live_v4_state()
        if ib_state:
            ib_trades_list = ib_state.get("trades", [])
            if ib_trades_list:
                pf_keys.append("ib_live")
                pf_short.append("IB")
                portfolios["ib_live"] = bot._build_ib_portfolio_data(ib_state)

        # Build daily P&L map: {date: {portfolio: (gross_pnl, fees, trades)}}
        daily_data: dict[str, dict[str, tuple[float, float, int]]] = {}
        today = datetime.now().date()

        for pf_name in pf_keys:
            pf = portfolios.get(pf_name, {})
            trades = pf.get("trades_history", [])

            for trade in trades:
                exit_time_str = trade.get("exit_time", "")
                if not exit_time_str:
                    continue
                try:
                    exit_dt = datetime.fromisoformat(
                        exit_time_str.replace("Z", "+00:00")
                    )
                    trade_date = exit_dt.date()
                    days_ago = (today - trade_date).days
                    if days_ago >= days:
                        continue

                    date_key = trade_date.strftime("%d/%m")
                    if date_key not in daily_data:
                        daily_data[date_key] = dict.fromkeys(pf_keys, (0.0, 0.0, 0))

                    # Track GROSS P&L and fees separately
                    entry_fee = trade.get("entry_commission", 0)
                    exit_fee = trade.get("exit_commission", 0)
                    total_fees = entry_fee + exit_fee
                    gross_pnl = trade.get("pnl", 0) + total_fees

                    cur_pnl, cur_fees, cur_trades = daily_data[date_key][pf_name]
                    daily_data[date_key][pf_name] = (
                        cur_pnl + gross_pnl,
                        cur_fees + total_fees,
                        cur_trades + 1,
                    )
                except (ValueError, TypeError):
                    continue

        if not daily_data:
            await update.message.reply_text(f"No hay trades en los ultimos {days} dias")  # type: ignore[union-attr]
            return

        # Sort dates chronologically
        sorted_dates = sorted(
            daily_data.keys(), key=lambda d: datetime.strptime(d, "%d/%m")
        )

        # Build message — dynamic column width
        header_cols = " ".join(f"{n:>7}" for n in pf_short)
        sep_col_width = len(header_cols)
        msg = f"<b>\U0001f4c5 DAILY P&L ({days}d)</b>\n\n<pre>"
        msg += f"{'DATE':<6}{header_cols}\n"
        _dbl_line = "\u2550" * sep_col_width
        msg += f"{'':6}{_dbl_line}\n"

        totals_gross: dict[str, float] = dict.fromkeys(pf_keys, 0.0)
        totals_fees: dict[str, float] = dict.fromkeys(pf_keys, 0.0)

        for date_key in sorted_dates:
            row = f"{date_key:<6}"
            for pf_name in pf_keys:
                gross, fees, trades = daily_data[date_key].get(pf_name, (0.0, 0.0, 0))
                totals_gross[pf_name] += gross
                totals_fees[pf_name] += fees
                if trades > 0:
                    cell = f"{gross:+.0f}({trades})"
                    row += f"{cell:>8}"
                else:
                    row += "       \u00b7"
            msg += row + "\n"

        _sgl_line = "\u2500" * sep_col_width
        msg += f"{'':6}{_sgl_line}\n"

        # TOTAL row (GROSS)
        row = f"{'TOTAL':<6}"
        for pf_name in pf_keys:
            row += f"{totals_gross[pf_name]:>+8.0f}"
        msg += row + "\n"

        # FEES row (negative)
        row = f"{'FEES':<6}"
        for pf_name in pf_keys:
            row += f"{-totals_fees[pf_name]:>+8.0f}"
        msg += row + "\n"

        # NETTO row (GROSS - FEES)
        row = f"{'NETTO':<6}"
        for pf_name in pf_keys:
            netto = totals_gross[pf_name] - totals_fees[pf_name]
            row += f"{netto:>+8.0f}"
        msg += row + "\n"

        msg += "</pre>"

        await update.message.reply_text(bot._truncate_message(msg), parse_mode="HTML")  # type: ignore[union-attr]

    except Exception as e:
        logger.exception(f"Error in cmd_daily: {e}")
        await update.message.reply_text(bot._format_error("obtener daily"))  # type: ignore[union-attr]


# =========================================================================
# /slippage
# =========================================================================


async def cmd_slippage(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show execution quality metrics (TCA): avg slippage by portfolio, worst symbols."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return

    try:
        from src.analytics.tca import (
            slippage_by_hour,
            slippage_by_portfolio,
            slippage_by_symbol,
        )

        state = await bot._get_cached_state()
        if state is None:
            await update.message.reply_text("V4 no ha iniciado aun")  # type: ignore[union-attr]
            return

        portfolios_data = _extract_portfolios(state)
        all_trades = []

        for pf_key in ["conservative", "hybrid", "smart", "carver", "max"]:
            pdata = portfolios_data.get(pf_key, {})
            trades = pdata.get("trades_history", [])
            for t in trades:
                t["portfolio"] = pf_key
            all_trades.extend(trades)

        # Include IB Live trades if available
        ib_state = await bot._read_ib_live_v4_state()
        if ib_state:
            ib_trades = ib_state.get("trades", [])
            for t in ib_trades:
                t["portfolio"] = f"ib_{ib_state.get('portfolio', 'live')}"
            all_trades.extend(ib_trades)

        # Filter to trades with signal_price
        trades_with_sp = [t for t in all_trades if t.get("signal_price", 0) > 0]

        if not trades_with_sp:
            await update.message.reply_text(  # type: ignore[union-attr]
                "No trades with signal_price data yet.\n"
                "TCA tracking starts after v3.42.0 — new trades will have slippage data."
            )
            return

        by_pf = slippage_by_portfolio(trades_with_sp)
        by_sym = slippage_by_symbol(trades_with_sp)
        by_hr = slippage_by_hour(trades_with_sp)

        msg = "<b>EXECUTION QUALITY (TCA)</b>\n\n"

        # Portfolio slippage
        msg += "<pre>Portfolio  AvgSlip  Count\n"
        dbl = "\u2550" * 28
        msg += f"{dbl}\n"
        pf_short = {
            "conservative": "CON",
            "hybrid": "HYB",
            "smart": "SMT",
            "carver": "CVR",
            "max": "MAX",
        }
        for pf, data in by_pf.items():
            name = pf_short.get(pf, pf[:3].upper())
            msg += f"{name:<10}{data['avg_slippage_pct']:>+6.2f}%  {data['count']:>5}\n"
        msg += "</pre>\n"

        # Worst 5 symbols
        worst = list(by_sym.items())[:5]
        if worst:
            msg += "<b>Worst Symbols</b>\n<pre>"
            for sym, data in worst:
                msg += f"{sym:<12}{data['avg_slippage_pct']:>+6.2f}%  ({data['count']} trades)\n"
            msg += "</pre>\n"

        # Best/worst hours
        if by_hr:
            best_hr = min(by_hr.items(), key=lambda x: x[1]["avg_slippage_pct"])
            worst_hr = max(by_hr.items(), key=lambda x: x[1]["avg_slippage_pct"])
            msg += f"\nBest hour: {best_hr[0]:02d}:00 ({best_hr[1]['avg_slippage_pct']:+.3f}%)\n"
            msg += f"Worst hour: {worst_hr[0]:02d}:00 ({worst_hr[1]['avg_slippage_pct']:+.3f}%)\n"

        msg += f"\n<code>{len(trades_with_sp)} trades analyzed</code>"

        await update.message.reply_text(bot._truncate_message(msg), parse_mode="HTML")  # type: ignore[union-attr]

    except Exception as e:
        logger.exception(f"Error in cmd_slippage: {e}")
        await update.message.reply_text(bot._format_error("calcular slippage"))  # type: ignore[union-attr]
