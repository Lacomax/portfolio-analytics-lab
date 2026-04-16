"""IB Live V4 package (post-unification v3.103.0).

Active modules in the unified executor architecture:
- constants: Paths, intervals, limits
- helpers: Price, ATR, contract cache, equity calc
- expiry_validator: Futures expiry date validation against IB contract details
- ib_executor: IBExecutor adapter (BaseExecutor protocol)
- reconciler: Startup IB ↔ paper position reconciliation (v3.103.0+)

F057-F064 (Phase 3, 2026-04-17): The following pre-unification modules were
archived to `archive/ib_live_pre_unification/`:
entry_executor, exit_executor, scanner, reconciliation, state_manager,
connection_manager, trader_state. They had no production import sites since
v3.103.0; `paper_trader_v4.py` drives all decisions through `ib_executor.py`
and `reconciler.py`.

F049/F050 (LOW DEAD_CODE — pending): `contract_mapper.py` and
`notifications.py` remain in this package but are also unreferenced in
production; they will be archived alongside the LOW-tier DEAD_CODE findings.
"""
