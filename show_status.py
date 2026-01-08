#!/usr/bin/env python3
"""Show V1 and V2 status side by side."""

import json
from pathlib import Path
from src.paper_trading.portfolio import PaperPortfolio

# Fetch live prices
def get_live_prices(symbols):
    try:
        import yfinance as yf
        prices = {}
        for symbol in symbols:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period='1d')
            if not data.empty:
                prices[symbol] = float(data['Close'].iloc[-1])
        return prices
    except Exception:
        return {}

print("=" * 60)
print("V1 STATUS")
print("=" * 60)

p = PaperPortfolio()
state = p.get_state()
stats = p.get_stats()
positions = p.get_open_positions()

# Get live prices
symbols = [pos.symbol for pos in positions]
live_prices = get_live_prices(symbols)

# Calculate unrealized P&L from open positions with live prices
unrealized_pnl = 0.0
position_details = []
for pos in positions:
    current = live_prices.get(pos.symbol, pos.current_price)
    if pos.direction == 'long':
        pos_pnl = (current - pos.entry_price) * pos.shares
    else:
        pos_pnl = (pos.entry_price - current) * pos.shares
    unrealized_pnl += pos_pnl
    position_details.append((pos, current, pos_pnl))

# Total P&L = realized + unrealized
realized_pnl = state['total_pnl']
total_pnl = realized_pnl + unrealized_pnl

# Calculate equity with live prices
equity = state['cash']
for pos in positions:
    current = live_prices.get(pos.symbol, pos.current_price)
    if pos.direction == 'long':
        # Long: position value = shares × current_price
        equity += pos.shares * current
    else:
        # Short: position value = entry_value + unrealized_pnl
        # = entry_value + (entry_price - current_price) × shares
        entry_value = pos.shares * pos.entry_price
        unrealized = (pos.entry_price - current) * pos.shares
        equity += entry_value + unrealized

pnl_pct = (total_pnl / state['initial_capital']) * 100 if state['initial_capital'] > 0 else 0

# Get commissions if available
commissions = p.get_total_commissions() if hasattr(p, 'get_total_commissions') else 0

print(f"Equity: ${equity:,.2f}")
print(f"Cash: ${state['cash']:,.2f}")
print(f"P&L Realized: ${realized_pnl:+,.2f}")
print(f"P&L Unrealized: ${unrealized_pnl:+,.2f}")
print(f"P&L Total: ${total_pnl:+,.2f} ({pnl_pct:+.2f}%)")
print(f"Commissions: -${commissions:.2f}")
print(f"Drawdown: {state['max_drawdown']:.2f}%")
print(f"Trades: {state['trade_count']}")
print(f"Wins: {state['win_count']}")
wr = (state['win_count'] / state['trade_count'] * 100) if state['trade_count'] > 0 else 0
print(f"Win Rate: {wr:.1f}%")
if stats:
    print(f"Profit Factor: {stats.profit_factor:.2f}")
print(f"Positions: {len(positions)}")
for pos, current, pos_pnl in position_details:
    pnl_pct_pos = (pos_pnl / (pos.entry_price * pos.shares)) * 100
    print(f"  - {pos.symbol} {pos.direction} @ ${pos.entry_price:.2f} -> ${current:.2f} (${pos_pnl:+.2f} / {pnl_pct_pos:+.1f}%)")

print()
print("=" * 60)
print("V2 STATUS")
print("=" * 60)

v2_file = Path(__file__).parent / "data" / "paper_trading_v2.json"
if v2_file.exists():
    with open(v2_file) as f:
        v2 = json.load(f)

    # Get V2 position symbols for live prices
    v2_positions = v2.get('position_details', [])
    v2_symbols = [p['symbol'] for p in v2_positions]

    # Merge with existing live_prices
    for sym in v2_symbols:
        if sym not in live_prices:
            prices = get_live_prices([sym])
            live_prices.update(prices)

    # Calculate unrealized P&L with live prices
    v2_unrealized = 0.0
    v2_position_details = []
    for pos in v2_positions:
        current = live_prices.get(pos['symbol'], pos['current_price'])
        if pos['direction'] == 'long':
            pos_pnl = (current - pos['entry_price']) * pos['shares']
        else:
            pos_pnl = (pos['entry_price'] - current) * pos['shares']
        v2_unrealized += pos_pnl
        v2_position_details.append((pos, current, pos_pnl))

    # Calculate equity with live prices
    v2_equity = v2['cash']
    for pos in v2_positions:
        current = live_prices.get(pos['symbol'], pos['current_price'])
        if pos['direction'] == 'long':
            # Long: position value = shares × current_price
            v2_equity += pos['shares'] * current
        else:
            # Short: position value = entry_value + unrealized_pnl
            entry_value = pos['shares'] * pos['entry_price']
            unrealized = (pos['entry_price'] - current) * pos['shares']
            v2_equity += entry_value + unrealized

    v2_realized = 0.0  # No closed trades yet
    v2_total_pnl = v2_realized + v2_unrealized
    v2_pnl_pct = (v2_total_pnl / 10000) * 100  # Initial capital 10000

    print(f"Equity: ${v2_equity:,.2f}")
    print(f"Cash: ${v2['cash']:,.2f}")
    print(f"P&L Realized: ${v2_realized:+,.2f}")
    print(f"P&L Unrealized: ${v2_unrealized:+,.2f}")
    print(f"P&L Total: ${v2_total_pnl:+,.2f} ({v2_pnl_pct:+.2f}%)")
    print(f"Commissions: -${v2.get('total_commissions', 0):.2f}")
    print(f"Drawdown: {v2['max_drawdown']:.2f}%")
    print(f"Trades: {v2['total_trades']}")
    print(f"Wins: {v2['wins']} | Losses: {v2['losses']}")
    wr_v2 = v2['win_rate']
    print(f"Win Rate: {wr_v2:.1f}%")
    print(f"Regime: {v2['regime']}")
    print(f"Volatility: {v2['volatility']}")
    print(f"Health: {v2['health']}")
    print(f"Positions: {v2['positions']}")
    for pos, current, pos_pnl in v2_position_details:
        pnl_pct_pos = (pos_pnl / (pos['entry_price'] * pos['shares'])) * 100
        print(f"  - {pos['symbol']} {pos['direction']} @ ${pos['entry_price']:.2f} -> ${current:.2f} (${pos_pnl:+.2f} / {pnl_pct_pos:+.1f}%)")
    print(f"Last Update: {v2['last_update']}")
else:
    print("V2 state file not found")
