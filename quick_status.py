#!/usr/bin/env python3
"""
Quick Status
============
One-command system status overview.

Usage:
    python quick_status.py
    python quick_status.py --json
"""

import argparse
import sys
import os
from datetime import datetime
from typing import Dict, Any

sys.path.insert(0, '.')


def get_market_status() -> Dict[str, Any]:
    """Get current market status."""
    try:
        from src.utils.market_hours import MarketHours, MarketType
        hours = MarketHours()

        us_status = hours.get_market_status(MarketType.US_EQUITY)
        crypto_status = hours.get_market_status(MarketType.CRYPTO)

        return {
            'us_equity': {
                'open': us_status.is_open,
                'session': us_status.current_session.value,
                'can_trade': us_status.trading_allowed,
                'reason': us_status.reason
            },
            'crypto': {
                'open': crypto_status.is_open,
                'can_trade': crypto_status.trading_allowed
            }
        }
    except Exception as e:
        return {'error': str(e)}


def get_database_status() -> Dict[str, Any]:
    """Check database status."""
    result = {'signals_db': False, 'paper_trading_db': False}

    signals_path = 'data/signals.db'
    paper_path = 'data/paper_trading.db'

    if os.path.exists(signals_path):
        size = os.path.getsize(signals_path)
        result['signals_db'] = True
        result['signals_db_size'] = f"{size / 1024:.1f} KB"

    if os.path.exists(paper_path):
        size = os.path.getsize(paper_path)
        result['paper_trading_db'] = True
        result['paper_trading_db_size'] = f"{size / 1024:.1f} KB"

    return result


def get_daemon_status() -> Dict[str, Any]:
    """Check if daemon is running."""
    import subprocess
    try:
        result = subprocess.run(
            ['pgrep', '-f', 'trader_daemon.py'],
            capture_output=True,
            text=True
        )
        running = result.returncode == 0
        return {'running': running, 'pid': result.stdout.strip() if running else None}
    except (subprocess.SubprocessError, OSError):
        return {'running': False, 'error': 'Could not check'}


def get_recent_signals() -> Dict[str, Any]:
    """Get recent signal counts."""
    try:
        from src.persistence.signal_store import SignalStore
        store = SignalStore()

        signals = store.get_signals(hours=24)
        actionable = [s for s in signals if s.get('status') == 'new' and abs(s.get('score', 0)) >= 25]

        return {
            'last_24h': len(signals),
            'actionable': len(actionable),
            'top_signal': actionable[0] if actionable else None
        }
    except Exception as e:
        return {'error': str(e)}


def get_paper_trading_status() -> Dict[str, Any]:
    """Get paper trading portfolio status."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio
        portfolio = PaperPortfolio()

        state = portfolio.get_state()
        stats = portfolio.get_stats()
        positions = portfolio.get_open_positions()

        return {
            'portfolio_value': portfolio.get_equity(),
            'cash': portfolio.get_cash(),
            'open_positions': len(positions),
            'total_pnl': stats.total_pnl if stats else 0,
            'win_rate': stats.win_rate if stats else 0
        }
    except Exception as e:
        return {'error': str(e)}


def get_system_health() -> Dict[str, Any]:
    """Quick system health check."""
    checks = {
        'python_ok': True,
        'imports_ok': True,
        'data_dir_ok': os.path.exists('data'),
        'config_ok': os.path.exists('config/trading_config.yaml')
    }

    # Test key imports
    try:
        from src.signals.unified_scorer import UnifiedSignalScorer
        from src.mcp_server.server import TradingMCPServer
    except Exception as e:
        checks['imports_ok'] = False
        checks['import_error'] = str(e)

    checks['all_ok'] = all([
        checks['python_ok'],
        checks['imports_ok'],
        checks['data_dir_ok'],
        checks['config_ok']
    ])

    return checks


def print_status(status: Dict[str, Any]) -> None:
    """Print formatted status."""
    print("\n" + "=" * 60)
    print(f"TRADEBOT QUICK STATUS - {status['timestamp']}")
    print("=" * 60)

    # Market Status
    print("\nMARKET STATUS:")
    market = status.get('market', {})
    if 'error' not in market:
        us = market.get('us_equity', {})
        print(f"  US Equity: {'OPEN' if us.get('open') else 'CLOSED'} "
              f"({us.get('session', 'unknown')})")
        print(f"  Trading Allowed: {'Yes' if us.get('can_trade') else 'No'} "
              f"- {us.get('reason', '')}")
        crypto = market.get('crypto', {})
        print(f"  Crypto: {'OPEN' if crypto.get('open') else 'CLOSED'} (24/7)")
    else:
        print(f"  Error: {market.get('error')}")

    # Daemon Status
    print("\nDAEMON STATUS:")
    daemon = status.get('daemon', {})
    if daemon.get('running'):
        print(f"  Status: RUNNING (PID: {daemon.get('pid')})")
    else:
        print("  Status: NOT RUNNING")

    # Signals
    print("\nSIGNALS (24h):")
    signals = status.get('signals', {})
    if 'error' not in signals:
        print(f"  Total: {signals.get('last_24h', 0)}")
        print(f"  Actionable: {signals.get('actionable', 0)}")
        top = signals.get('top_signal')
        if top:
            print(f"  Best: {top.get('symbol')} score {top.get('score')}")
    else:
        print(f"  Error: {signals.get('error')}")

    # Paper Trading
    print("\nPAPER TRADING:")
    paper = status.get('paper_trading', {})
    if 'error' not in paper:
        print(f"  Portfolio: ${paper.get('portfolio_value', 0):,.2f}")
        print(f"  Cash: ${paper.get('cash', 0):,.2f}")
        print(f"  Open Positions: {paper.get('open_positions', 0)}")
        print(f"  Total P&L: ${paper.get('total_pnl', 0):,.2f}")
        print(f"  Win Rate: {paper.get('win_rate', 0):.1f}%")
    else:
        print(f"  Error: {paper.get('error')}")

    # System Health
    print("\nSYSTEM HEALTH:")
    health = status.get('health', {})
    if health.get('all_ok'):
        print("  All systems OK")
    else:
        for key, value in health.items():
            if key != 'all_ok' and not value:
                print(f"  Warning: {key} failed")

    # Databases
    print("\nDATABASES:")
    db = status.get('databases', {})
    print(f"  Signals DB: {'OK' if db.get('signals_db') else 'Missing'} "
          f"({db.get('signals_db_size', 'N/A')})")
    print(f"  Paper Trading DB: {'OK' if db.get('paper_trading_db') else 'Missing'} "
          f"({db.get('paper_trading_db_size', 'N/A')})")

    print("\n" + "=" * 60)

    # Quick recommendation
    market_ok = market.get('us_equity', {}).get('can_trade') or market.get('crypto', {}).get('open')
    signals_ok = signals.get('actionable', 0) > 0
    health_ok = health.get('all_ok', False)

    if health_ok and market_ok and signals_ok:
        print("STATUS: READY TO TRADE")
    elif health_ok and not market_ok:
        print("STATUS: MARKET CLOSED - Wait for open")
    elif health_ok and not signals_ok:
        print("STATUS: NO SIGNALS - Wait for opportunities")
    else:
        print("STATUS: ISSUES DETECTED - Check warnings above")

    print("=" * 60 + "\n")


def main():
    parser = argparse.ArgumentParser(description="Quick system status")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    status = {
        'timestamp': datetime.now().isoformat(),
        'market': get_market_status(),
        'daemon': get_daemon_status(),
        'signals': get_recent_signals(),
        'paper_trading': get_paper_trading_status(),
        'health': get_system_health(),
        'databases': get_database_status()
    }

    if args.json:
        import json
        print(json.dumps(status, indent=2, default=str))
    else:
        print_status(status)


if __name__ == "__main__":
    main()
