"""IB Live V4 package (post-unification v3.103.0).

Active modules in the unified executor architecture:
- constants: Paths, intervals, limits
- helpers: Price, ATR, contract cache, equity calc
- expiry_validator: Futures expiry date validation against IB contract details
- ib_executor: IBExecutor adapter (BaseExecutor protocol)
- reconciler: Startup IB ↔ paper position reconciliation (v3.103.0+)

Phase 3 + 3b archived all pre-unification modules to
`archive/ib_live_pre_unification/`:
- F057-F064 (Phase 3): entry_executor, exit_executor, scanner,
  reconciliation, state_manager, connection_manager, trader_state
- F049-F050 (Phase 3b): contract_mapper, notifications

paper_trader_v4.py drives all decisions through `ib_executor.py` and
`reconciler.py`. No live code references the archived modules.
"""
