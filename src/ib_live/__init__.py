"""IB Live V4 package — decomposed from ib_live_v4.py (4,003 LOC).

Modules:
- constants: Paths, intervals, limits
- notifications: Telegram notification wrappers
- state_manager: Load/save state, heartbeat, decisions
- helpers: Price, ATR, contract cache, equity calc
- connection_manager: IB connect/reconnect/error handling
- reconciliation: Position sync with IB broker
- scanner: Signal scanning + entry orchestration
- entry_executor: IB order placement + sizing + fill
- exit_executor: Trailing stops, exits, partials, rolls
- expiry_validator: Futures expiry date validation against IB contract details
"""
