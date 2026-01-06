#!/usr/bin/env python3
"""Auto-execute trades from daemon signals."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from src.paper_trading.portfolio import PaperPortfolio
from src.persistence.signal_store import SignalStore

def main():
    print("=" * 60)
    print("AUTO-TRADER - EJECUTANDO TRADES")
    print("=" * 60)

    portfolio = PaperPortfolio()
    store = SignalStore()

    print(f"Capital: ${portfolio.initial_capital:,.2f}")
    print(f"Cash: ${portfolio.get_cash():,.2f}")
    print()

    # Get new signals
    signals = store.get_signals(status='new', hours=1)
    print(f"Senales nuevas: {len(signals)}")

    trades_executed = 0

    for signal in signals:
        symbol = signal['symbol']
        direction = signal['direction']
        score = signal['score']
        entry = signal['price']
        stop = signal['stop_loss']
        target = signal['target']
        quality = signal['entry_quality']

        print()
        print(f">>> {symbol}")
        print(f"    Direccion: {direction} | Score: {score:.1f} | Quality: {quality}")
        print(f"    Entry: ${entry:.2f} | Stop: ${stop:.2f} | Target: ${target:.2f}")

        # Trade if score >= 40 and quality is GOOD or better
        if abs(score) >= 40 and quality in ['EXCELLENT', 'GOOD']:
            if not portfolio.can_open_position(symbol):
                print("    SKIP: max posiciones o ya existe")
                continue

            # Calculate position size
            cash = portfolio.get_cash()
            risk_per_share = abs(entry - stop)
            max_risk = cash * 0.02  # 2% risk
            shares = max_risk / risk_per_share if risk_per_share > 0 else 0

            # Max 20% position
            max_shares = (cash * 0.20) / entry if entry > 0 else 0
            shares = min(shares, max_shares)

            # Determine direction for portfolio
            dir_clean = 'long' if 'LONG' in direction.upper() else 'short'

            if shares > 0.0001:
                success = portfolio.open_position(
                    symbol=symbol,
                    shares=shares,
                    entry_price=entry,
                    stop_loss=stop,
                    target=target,
                    direction=dir_clean
                )

                if success:
                    print(f"    EJECUTADO: {dir_clean.upper()} {shares:.4f} {symbol} @ ${entry:.2f}")
                    print(f"    Valor: ${shares * entry:,.2f} | Risk: ${shares * risk_per_share:,.2f}")
                    store.mark_signal_status(signal['id'], 'traded')
                    trades_executed += 1
                else:
                    print("    ERROR: No se pudo abrir posicion")
            else:
                print("    SKIP: posicion muy pequena")
        else:
            print(f"    SKIP: score={score:.1f}, quality={quality}")

    # Status
    print()
    print("=" * 60)
    print("PORTFOLIO STATUS")
    print("=" * 60)
    positions = portfolio.get_open_positions()
    cash = portfolio.get_cash()
    equity = portfolio.get_equity()

    print(f"Cash: ${cash:,.2f}")
    print(f"Equity: ${equity:,.2f}")
    print(f"P&L: ${equity - portfolio.initial_capital:+,.2f}")
    print(f"Posiciones abiertas: {len(positions)}")
    print(f"Trades ejecutados: {trades_executed}")
    print()

    for pos in positions:
        pnl_pct = ((pos['current_price'] - pos['entry_price']) / pos['entry_price'] * 100)
        if pos['direction'] == 'short':
            pnl_pct = -pnl_pct
        print(f"{pos['symbol']}:")
        print(f"  {pos['direction'].upper()} {pos['shares']:.4f} @ ${pos['entry_price']:.2f}")
        print(f"  Current: ${pos['current_price']:.2f} | P&L: {pnl_pct:+.2f}%")
        print(f"  Stop: ${pos['stop_loss']:.2f} | Target: ${pos['target']:.2f}")

    return trades_executed

if __name__ == "__main__":
    main()
