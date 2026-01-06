#!/usr/bin/env python3
"""
Trade Analysis Logger
Captures detailed information about each closed trade for post-analysis.
"""

import json
import os
from datetime import datetime
from pathlib import Path
import yfinance as yf

LOG_FILE = Path(__file__).parent / "data" / "trade_analysis.json"

def ensure_log_file():
    """Ensure the log file exists."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not LOG_FILE.exists():
        with open(LOG_FILE, 'w') as f:
            json.dump([], f)

def load_logs():
    """Load existing logs."""
    ensure_log_file()
    try:
        with open(LOG_FILE, 'r') as f:
            return json.load(f)
    except Exception:
        return []

def save_logs(logs):
    """Save logs to file."""
    ensure_log_file()
    with open(LOG_FILE, 'w') as f:
        json.dump(logs, f, indent=2, default=str)

def get_price_history(symbol: str, period: str = "1d", interval: str = "5m"):
    """Get recent price history for analysis."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval)
        if df.empty:
            return None
        return {
            'high': float(df['High'].max()),
            'low': float(df['Low'].min()),
            'open': float(df['Open'].iloc[0]),
            'close': float(df['Close'].iloc[-1]),
            'avg_volume': float(df['Volume'].mean()),
            'volatility': float((df['High'] - df['Low']).mean()),
            'bars': len(df)
        }
    except Exception:
        return None

def analyze_what_if(trade: dict, price_during_trade: dict) -> dict:
    """
    Analyze what-if scenarios for the trade.
    """
    analysis = {}

    entry = trade['entry_price']
    exit_price = trade['exit_price']
    direction = trade['direction']
    stop = trade['stop_loss']
    target = trade['target']
    shares = trade['shares']
    actual_pnl = trade['pnl']

    if not price_during_trade:
        return {'error': 'No price data available'}

    high = price_during_trade['high']
    low = price_during_trade['low']

    # === STOP LOSS ANALYSIS ===
    if direction == 'long':
        # How much lower did price go?
        max_adverse = entry - low
        max_adverse_pct = (max_adverse / entry) * 100

        # Did price hit the stop?
        stop_distance = entry - stop
        stop_pct = (stop_distance / entry) * 100

        # What if we had a wider stop?
        wider_stops = [2.0, 3.0, 5.0]  # percentages
        stop_analysis = []
        for ws in wider_stops:
            wider_stop = entry * (1 - ws/100)
            would_have_stopped = low <= wider_stop
            stop_analysis.append({
                'stop_pct': ws,
                'stop_price': wider_stop,
                'would_have_stopped': would_have_stopped
            })

        # Best possible exit (highest price reached)
        best_exit = high
        best_pnl = (best_exit - entry) * shares

    else:  # short
        # How much higher did price go?
        max_adverse = high - entry
        max_adverse_pct = (max_adverse / entry) * 100

        # Did price hit the stop?
        stop_distance = stop - entry
        stop_pct = (stop_distance / entry) * 100

        # What if we had a wider stop?
        wider_stops = [2.0, 3.0, 5.0]
        stop_analysis = []
        for ws in wider_stops:
            wider_stop = entry * (1 + ws/100)
            would_have_stopped = high >= wider_stop
            stop_analysis.append({
                'stop_pct': ws,
                'stop_price': wider_stop,
                'would_have_stopped': would_have_stopped
            })

        # Best possible exit (lowest price reached)
        best_exit = low
        best_pnl = (entry - best_exit) * shares

    analysis['stop_loss'] = {
        'actual_stop_pct': stop_pct,
        'max_adverse_move_pct': max_adverse_pct,
        'wider_stop_scenarios': stop_analysis,
        'recommendation': 'WIDER_STOP_NEEDED' if max_adverse_pct < 2.0 else 'STOP_OK'
    }

    # === TARGET ANALYSIS ===
    if direction == 'long':
        max_favorable = high - entry
        max_favorable_pct = (max_favorable / entry) * 100
        target_distance = target - entry
        target_pct = (target_distance / entry) * 100
        reached_target = high >= target
    else:
        max_favorable = entry - low
        max_favorable_pct = (max_favorable / entry) * 100
        target_distance = entry - target
        target_pct = (target_distance / entry) * 100
        reached_target = low <= target

    # What if we had different targets?
    target_scenarios = [1.0, 2.0, 3.0, 5.0]
    target_analysis = []
    for tp in target_scenarios:
        if direction == 'long':
            test_target = entry * (1 + tp/100)
            would_have_hit = high >= test_target
            potential_pnl = (test_target - entry) * shares if would_have_hit else None
        else:
            test_target = entry * (1 - tp/100)
            would_have_hit = low <= test_target
            potential_pnl = (entry - test_target) * shares if would_have_hit else None

        target_analysis.append({
            'target_pct': tp,
            'target_price': test_target,
            'would_have_hit': would_have_hit,
            'potential_pnl': potential_pnl
        })

    analysis['target'] = {
        'actual_target_pct': target_pct,
        'max_favorable_move_pct': max_favorable_pct,
        'reached_target': reached_target,
        'target_scenarios': target_analysis,
        'best_possible_exit': best_exit,
        'best_possible_pnl': best_pnl
    }

    # === OPTIMAL TRADE ===
    analysis['optimal'] = {
        'best_pnl': best_pnl,
        'actual_pnl': actual_pnl,
        'missed_profit': best_pnl - actual_pnl,
        'efficiency': (actual_pnl / best_pnl * 100) if best_pnl > 0 else 0
    }

    return analysis

def log_closed_trade(trade: dict, signal_data: dict = None):
    """
    Log a closed trade with full analysis data.

    Args:
        trade: Dict with trade info (from get_trade_history)
        signal_data: Optional dict with original signal data
    """
    logs = load_logs()

    # Get price history during the trade period
    price_data = get_price_history(trade['symbol'], period="1d", interval="5m")

    # Run what-if analysis
    what_if = analyze_what_if(trade, price_data)

    # Calculate duration
    try:
        entry_time = datetime.fromisoformat(trade['entry_time'])
        exit_time = datetime.fromisoformat(trade['exit_time'])
        duration_seconds = (exit_time - entry_time).total_seconds()
    except Exception:
        duration_seconds = 0

    # Build the log entry
    log_entry = {
        'id': len(logs) + 1,
        'timestamp': datetime.now().isoformat(),

        # Basic trade info
        'symbol': trade['symbol'],
        'direction': trade['direction'],
        'entry_price': trade['entry_price'],
        'exit_price': trade['exit_price'],
        'shares': trade['shares'],
        'stop_loss': trade['stop_loss'],
        'target': trade['target'],
        'status': trade['status'],
        'pnl': trade['pnl'],
        'pnl_percent': trade.get('pnl_percent', 0),

        # Timing
        'entry_time': trade['entry_time'],
        'exit_time': trade['exit_time'],
        'duration_seconds': duration_seconds,
        'duration_human': f"{int(duration_seconds//60)}m {int(duration_seconds%60)}s",

        # Signal info
        'signal': {
            'score': signal_data.get('score') if signal_data else None,
            'quality': signal_data.get('quality') if signal_data else None,
            'notes': trade.get('notes', '')
        },

        # Price action during trade
        'price_action': price_data,

        # What-if analysis
        'what_if': what_if,

        # Quick flags for filtering
        'flags': {
            'was_stopped': trade['status'] == 'stopped_out',
            'hit_target': trade['status'] == 'target_hit',
            'quick_stop': duration_seconds < 60,  # stopped in < 1 min
            'profitable': trade['pnl'] > 0,
            'could_have_been_profitable': what_if.get('optimal', {}).get('best_pnl', 0) > 0
        }
    }

    logs.append(log_entry)
    save_logs(logs)

    print(f"  [ANALYSIS] Logged trade #{log_entry['id']}: {trade['symbol']} P&L: ${trade['pnl']:+.2f}")

    return log_entry

def get_analysis_summary():
    """Get a summary of all logged trades for analysis."""
    logs = load_logs()

    if not logs:
        return "No trades logged yet"

    total = len(logs)
    winners = sum(1 for l in logs if l['flags']['profitable'])
    losers = total - winners

    quick_stops = sum(1 for l in logs if l['flags']['quick_stop'])
    could_have_won = sum(1 for l in logs if not l['flags']['profitable'] and l['flags']['could_have_been_profitable'])

    total_pnl = sum(l['pnl'] for l in logs)
    total_best_pnl = sum(l['what_if'].get('optimal', {}).get('best_pnl', 0) for l in logs)

    summary = f"""
=== TRADE ANALYSIS SUMMARY ===
Total Trades Logged: {total}
Winners: {winners} ({winners/total*100:.1f}%)
Losers: {losers} ({losers/total*100:.1f}%)

Quick Stops (<1 min): {quick_stops} ({quick_stops/total*100:.1f}%)
Losers that could have won: {could_have_won}

Actual P&L: ${total_pnl:+,.2f}
Best Possible P&L: ${total_best_pnl:+,.2f}
Missed Profit: ${total_best_pnl - total_pnl:+,.2f}

=== RECOMMENDATIONS ===
"""

    # Analyze stop loss patterns
    stop_too_tight = sum(1 for l in logs
                        if l['what_if'].get('stop_loss', {}).get('recommendation') == 'WIDER_STOP_NEEDED')
    if stop_too_tight > total * 0.3:
        summary += f"- STOPS TOO TIGHT: {stop_too_tight}/{total} trades suggest wider stops\n"

    # Analyze by symbol
    symbol_stats = {}
    for l in logs:
        sym = l['symbol']
        if sym not in symbol_stats:
            symbol_stats[sym] = {'wins': 0, 'losses': 0, 'pnl': 0}
        if l['flags']['profitable']:
            symbol_stats[sym]['wins'] += 1
        else:
            symbol_stats[sym]['losses'] += 1
        symbol_stats[sym]['pnl'] += l['pnl']

    summary += "\n=== BY SYMBOL ===\n"
    for sym, stats in sorted(symbol_stats.items(), key=lambda x: x[1]['pnl']):
        total_sym = stats['wins'] + stats['losses']
        wr = stats['wins'] / total_sym * 100 if total_sym > 0 else 0
        summary += f"{sym}: {stats['wins']}/{total_sym} wins ({wr:.0f}%), P&L: ${stats['pnl']:+,.2f}\n"

    return summary

if __name__ == "__main__":
    # Test / show summary
    print(get_analysis_summary())
