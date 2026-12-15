# Recurring Bug Prevention (Lessons from CHANGELOG)

Based on analysis of 50+ bug fixes, these patterns recur frequently. **Avoid them proactively.**

> **Note on legacy references**: Some patterns mention `ib_live_v4.py` or `symbol_classifier.py` — these refer to archived/deprecated modules. The current implementations are: `src/ib_live/` package (unified executor, v3.103.0+) and `src/core/symbol_registry.py` (v3.71.0+). Historical patterns remain for design lessons.

## 1. Function Argument Mismatches (5+ occurrences)
- **Pattern**: Wrong argument order in notification calls
- **Examples**: v3.28.18, v3.28.7 - entry/exit notification args wrong order
- **Prevention**: Use **keyword arguments** for functions with 4+ parameters
- **Bad**: `add_notification(portfolio, symbol, price, shares, direction, stop)`
- **Good**: `add_notification(portfolio=p, symbol=s, price=pr, direction=d)`

## 2. V3/V4 Data Structure Differences (4+ occurrences)
- **Pattern**: V3 `{"con": {...}}` vs V4 `{"portfolios": {"conservative": {...}}}`
- **Examples**: v3.28.14, v3.28.21 - Telegram reading wrong structure
- **Prevention**: Always use `_extract_portfolios(state)` helper when reading state

## 3. Case-Sensitivity in DataFrame Columns (3+ occurrences)
- **Pattern**: `df["Close"]` fails when HybridFetcher returns `df["close"]`
- **Examples**: v3.29.11, v3.28.22 - MO/VL columns showing "--"
- **Prevention**: Use case-insensitive access:
  ```python
  close_col = "close" if "close" in df.columns else "Close"
  ```

## 4. Dataclass vs Dict Access Confusion (3+ occurrences)
- **Pattern**: `obj.get("field")` on dataclass (should be `obj.field`)
- **Examples**: v3.28.7 - MarketHours treated as dict
- **Prevention**: Check type annotation before access

## 5. Silent Exception Handlers (34+ occurrences)
- **Pattern**: `except Exception: pass` hides bugs
- **Examples**: v3.28.0, v3.28.11 - 34 silent handlers found
- **Prevention**: Always log at DEBUG level:
  ```python
  except Exception:
      logger.debug("Context: %s", context, exc_info=True)
  ```

## 6. Missing Currency Conversion (3+ occurrences)
- **Pattern**: International stocks use local currency (JPY, GBP pence)
- **Examples**: v3.28.16, v3.28.20 - Cash check failed for .T, .L stocks
- **Prevention**: Always use `get_price_in_usd(price, symbol)` for comparisons

## 7. Market Hours/Timezone Bugs (5+ occurrences)
- **Pattern**: EOD close only checked US, missing EU/Asia markets
- **Examples**: v3.28.6, v3.28.20 - European stocks not closing at EOD
- **Prevention**: Use `should_close_for_eod(symbol)` which detects market from suffix

## 8. Threading/Cache Issues (4+ occurrences)
- **Pattern**: Race conditions, cache not working, memory leaks
- **Examples**: v3.28.0 - correlation cache never used, ThreadPoolExecutor leak
- **Prevention**:
  - Use persistent thread pools (create once in `__init__`)
  - Set cache TTL > max cycle time
  - Use locks around shared dict access

## 9. Portfolio Letter Collision
- **Pattern**: `pname[0]` fails when multiple portfolios start with same letter
- **Example**: v3.28.15 - CONSERVATIVE and CARVER both 'c'
- **Prevention**: Use explicit mapping: `flag_letters = {"conservative": "C", "carver": "K"}`

## 10. Partial Exit Tracking (3+ occurrences)
- **Pattern**: Partial exits counted separately inflate win rate
- **Examples**: v3.29.8, v3.28.1, v3.29.11
- **Prevention**: Link via `position_id`, combine for WR calculation

## 11. Telegram Message Truncation
- **Pattern**: Messages >4096 chars cause BadRequest
- **Example**: v3.28.0
- **Prevention**: Always truncate before send: `msg[:4000] + "..." if len(msg) > 4000 else msg`

## 12. Hardcoded Values (12+ CRITICAL fixes)
- **Pattern**: Magic numbers instead of config.yaml
- **Examples**: v3.25.0 - 12 CRITICAL hardcoded value fixes
- **Prevention**: NEVER hardcode. Always: `cfg.risk.min_rr_ratio`

## 13. IB Async Order Rejection (Phantom Positions)
- **Pattern**: `placeOrder()` returns an ID immediately, but IB rejects the order 50-200ms later
- **Example**: v3.39.6 — 4 phantom crypto SHORT positions, 211 orphan recovery loops
- **Prevention**: ALWAYS call `wait_for_fill()` after `create_order()` before writing state
- **Also**: Use `qualifyContracts()` validation (conId > 0) to catch unsupported instruments early

## 14. IB Exit Flow Needs Same Fill Confirmation as Entry
- **Pattern**: `_execute_full_exit()` assumes close order fills immediately, removes position from state, but IB may reject or delay the fill (market closed, insufficient margin, etc.)
- **Example**: v3.44.1 — position removed from state but close order not filled; IB position orphaned with no stop protection and no bot tracking
- **Prevention**: Exit flow MUST mirror entry flow: call `wait_for_fill()` after `create_order()`. On failure, set `orders.state = "CLOSING"` (prevents duplicate orders) and keep position in state for retry next cycle. Use `TIF=GTC` for manual/roll/crypto closes so orders survive market close.
- **General rule**: Any time an IB order is placed (entry, exit, modify), confirm the outcome before mutating local state. The async nature of IB applies equally to all order types.

## 15. Watchlist Keys Must ALL Be Loaded
- **Pattern**: Scanner `_load_validated_symbols()` only loads some watchlist keys, not all instrument types
- **Example**: v3.44.5 — `validated_futures_4h` (9 CME) and `validated_forex_4h` (4 pairs) were in the watchlist but never loaded → 13 symbols invisible to scanner for days
- **Prevention**: When adding new instrument types, update THREE places: watchlist JSON, `_load_validated_symbols()` loader, and `/signals` market grouping (markets dict + headers + loop + market_hours mapping)

## 16. SHORT Signals Must Check Direction
- **Pattern**: Scanner `_build_portfolio_flags()` checks regime/quality/score but not signal direction
- **Example**: v3.44.5 — STRONG_SHORT signals showed "." flag (passes scan checks), but entry pipeline silently rejected them because no portfolio trades shorts
- **Prevention**: Include `is_long` in `_base_ok` computation. Only bullish signals should show "." flag.

## 17. IB Fractional Shares Rejected (Error 10243)
- **Pattern**: Position sizers return floats, IB requires integers for non-crypto
- **Example**: v3.44.5 — ALL stock/ETF/futures entries blocked with "Fractional-sized order cannot be placed via API"
- **Prevention**: ALWAYS `int(shares)` for stocks/ETFs/futures. Only spot crypto keeps decimals. Pattern: `if spot_crypto: round(shares, 8) else: int(shares)`

## 18. Futures Sizing Is Margin-Based, Not Notional
- **Pattern**: Stocks/crypto sizing compares notional value (shares * price) against equity %. Futures sizing was incorrectly comparing notional instead of margin.
- **Example**: v3.44.6 — MGC-FUT at $2,900 * 10 multiplier = $29,000 notional vs $2,000 cap (20% of $10K) = 0 contracts. But futures only require $1,500 margin deposit → should allow 1 contract.
- **Prevention**: `calculate_futures_size()` uses `max_value / margin_per_contract`, NOT `max_value / (price * multiplier)`. Notional is implicit exposure, margin is actual capital requirement. At $10K equity with 20% cap = $2K, most CME micros allow 0-2 contracts based on margin.

## 19. Telegram Sent Log for Debugging
- **Pattern**: Debugging what the user sees requires Telegram access or log reconstruction
- **Example**: v3.44.5 — Added `data/telegram_sent.log` with RotatingFileHandler (512KB, 2 backups) logging every outgoing message (HTML stripped, timestamped, source-tagged)
- **Prevention**: Read `telegram_sent.log` to see exactly what was sent to user. Enables debugging without Telegram client or bot token.

## 20. Watchlist Keys Must ALL Be Loaded (v3.44.5)
- **Pattern**: When adding a new instrument type (futures/forex/CFDs), add its `validated_*` key to `_load_validated_symbols()` in paper_trader_v4.py AND ib_live_v4.py.
- **v3.44.5 bug**: `validated_futures_4h` (9 CME) and `validated_forex_4h` (4 pairs) never loaded → 13 symbols invisible. Also update `/signals` market grouping in commands_market.py.
- **Prevention**: After adding new watchlist JSON key → grep for `validated_` in paper_trader_v4.py, ib_live_v4.py, and commands_market.py.

## 21. IB Fractional Shares → Error 10243 (v3.44.5)
- **Pattern**: IB API requires integer `totalQuantity` for all non-crypto instruments. Position sizers return floats.
- **Prevention**: ALWAYS `int(shares)` for stocks/ETFs/futures/CFDs. Only spot crypto keeps decimals.

## 22. IB + Yahoo Currency Mismatch for International Stocks (v3.44.5)
- **Pattern**: Yahoo returns local-currency prices (.JO=ZAR, .L=GBp, .T=JPY). IB expects instrument's trading currency (usually USD).
- **Prevention**: Convert ALL signal prices (entry/stop/target/ATR) via `get_price_in_usd()` BEFORE IB order placement.

## 23. Futures Sizing Is Margin-Based, Not Notional (v3.44.6)
- **Pattern**: Stocks/crypto sizing compares notional against equity %. Futures sizing must compare **margin** against equity %.
- **Prevention**: `calculate_futures_size()` uses `max_value / margin_per_contract`, NOT `max_value / (price * multiplier)`.

## 24. IPC Between Daemons Must Use Files, Not Memory (v3.44.4)
- **Pattern**: Telegram and paper_trader_v4.py are separate processes. Communication MUST go through JSON files (e.g. `close_requests.json`).
- **v3.44.4 bug**: During god-file decomposition, the file-reading code was lost, making `/close` silently dead for months.

## 25. IB Repriced Orders (Error 399) Need Extra Wait (v3.44.7)
- **Pattern**: When IB reprices an order, it stays alive with status "Submitted"/"PreSubmitted". Do NOT cancel after initial `wait_for_fill()` timeout.
- **Prevention**: Check order status — if still Submitted/PreSubmitted, wait one additional timeout period. The repriced order may fill at the exchange-adjusted price.

## 26. CFD/Futures Margin-Based Cash Accounting (v3.45.1)
- **Pattern**: Leveraged derivatives (CFDs, futures) require **margin deposits** (5-20% of notional), not full notional value. ALL cash checks, position caps, and exit cash returns must use **margin cost**, not notional exposure.
- **v3.45.0 bug**: IBUS500-CFD at $6,000 with 6 contracts → entry pipeline compared $36,000 notional against $14,000 cash → rejected. Should compare $1,800 margin (5% * $6,000 * 6) → accepted. Same bug blocked ALL futures since v3.44.0.
- **Prevention**:
  - **Position dataclass**: Store `margin_cost` per contract (0.0 for stocks/crypto = use notional)
  - **Entry cash checks**: For CFDs use `price * margin_pct/100`, for futures use `margin_per_contract` from registry
  - **20% equity cap**: Compare `contracts * margin_cost` against cap, not `contracts * price * multiplier`
  - **Exit cash return**: Release `margin_cost * shares + P&L` for derivatives (margin_cost > 0)
  - **Sizing formulas**: CFDs: `int((equity * max_pct/100) / (price * margin_pct/100))`. Futures: `int((equity * max_pct/100) / margin_per_contract)`
- **Files**: entry_pipeline.py (early check, cap, deduction), exit_pipeline.py (cash return), types.py (margin_cost field)

## 27. IB Partial Exits Need Fill Confirmation Too (v3.45.2)
- **Pattern**: ANY IB order that modifies state (entry, full exit, OR partial exit) must call `wait_for_fill()` before updating position fields. This was already documented for entry (#13) and full exit (#14), but partial exits were missing the same protection.
- **v3.45.2 bug**: `_execute_partial_exit()` placed a market close order via `create_order()` then immediately reduced `pos.shares` and modified the bracket stop order quantity — WITHOUT confirming the close order filled. If rejected (market closed, insufficient margin), position shares would be desynchronized from IB.
- **Prevention**:
  - After `create_order()` → `wait_for_fill(timeout=bracket_order_timeout)`
  - Handle Error 399 repricing: if still "Submitted"/"PreSubmitted", wait one more timeout period
  - If still unfilled: `cancel_order()` + `return` (defer to next cycle, do NOT update state)
  - Only reduce shares, modify stops, and save state AFTER confirmed fill
- **General rule**: Search `create_order(` in ib_live_v4.py — every occurrence MUST be followed by `wait_for_fill()` before any state change.

## 28. IB Bracket Orders Must Use Native Currency (v3.45.3)
- **Pattern**: Signal prices are stored in USD (converted by scanner via `get_price_in_usd()`). IB API interprets bracket order prices (stop_loss, target) in the **contract's trading currency** (EUR for .MC/.MI/.PA, GBX for .L, JPY for .T). Sending USD prices to IB for European stocks creates a stop loss ABOVE market price → immediate trigger → phantom loop.
- **v3.45.3 bug**: IBE.MC entry at 19.49 EUR. Stop loss 22.31 USD sent to IB, interpreted as 22.31 EUR (above market) → stop triggered instantly → reconciliation removed phantom → next cycle re-entered → **infinite loop**. 21 phantom removals for IBE.MC on Feb 10, plus UCG.MI, BNP.PA, TEF.MC all affected.
- **Prevention**: Convert USD back to native currency (`price / get_fx_rate(symbol)`) at ALL IB price interfaces:
  - `_execute_entry()`: bracket order stop_loss and target
  - `_sync_stop_to_ib()`: trailing stop modifications
  - `_place_protective_stop()`: emergency protective stops
  - `_get_current_price()` override: live price → USD conversion before storing
- **General rule**: Search `OrderRequest(` and `modify_order(` in ib_live_v4.py — every stop/target price MUST pass through `/ get_fx_rate(symbol)` for non-USD instruments.

## 29. Python Logger Handler Duplication (v3.45.3)
- **Pattern**: `logging.getLogger(name)` returns a singleton. `addHandler()` on module-level code adds handlers cumulatively if the module is imported more than once. Running `python script.py` loads it as `__main__`, but another module importing `from script import func` loads it again as `script` — doubling all handlers.
- **v3.45.3 bug**: `telegram_daemon.py` (runs as `__main__`) + `scheduler.py` does `from telegram_daemon import async_read_json` → module-level `_sent_logger.addHandler(handler)` runs twice → every log entry appears twice in `telegram_sent.log`.
- **Prevention**: Always guard handler addition:
  ```python
  if not logger.handlers:
      logger.addHandler(handler)
  ```

## 30. CFD Symbols Need Registry-Based Currency Lookup (v3.45.5)
- **Pattern**: CFD symbols (IBJP225-CFD, IBUS500-CFD) do NOT encode their trading currency in the exchange suffix. Unlike stocks (.T=JPY, .L=GBX) or forex (EURUSD), CFDs use generic `-CFD` suffix regardless of currency. Using exchange-suffix matching treats all CFDs as USD.
- **v3.45.5 bug**: `get_fx_rate("IBJP225-CFD")` returned 1.0 (USD) because suffix `-CFD` has no currency mapping. IBJP225 trades in JPY → sizing calculated ~150x too few contracts, P&L conversion wrong.
- **Prevention**: For CFD symbols, look up `CfdIndexSpec.currency` from `src/core/futures_registry.py` and map to the correct FX rate. The registry is the single source of truth for CFD contract specs including currency.
  ```python
  # CORRECT - registry lookup
  spec = get_cfd_spec(symbol)  # → CfdIndexSpec(currency="JPY", ...)
  rate = get_fx_rate_for_currency(spec.currency)

  # WRONG - suffix matching
  rate = get_fx_rate(symbol)  # → 1.0 (no suffix match for -CFD)
  ```

## 31. Margin Instruments Equity = Margin Deposited + PnL, NOT Full Notional (v3.45.5)
- **Pattern**: Equity recalculation for portfolio tracking must distinguish between cash instruments (stocks, crypto) and margin instruments (CFDs, futures, forex). Cash instruments contribute `shares * current_price` to equity. Margin instruments contribute `margin_deposited + unrealized_PnL` — the actual capital at risk.
- **v3.45.5 bug**: `_recalculate_equity()` in ib_live_v4.py used `shares * price * multiplier` for ALL instruments. One IBUS30-CFD position (6 contracts * $42,000 notional = $252K) inflated equity from $10K to $109K. This caused position sizing to allow 10x more entries than intended.
- **Prevention**:
  - **Check `margin_cost > 0`** to distinguish margin vs cash instruments
  - **Margin instruments**: equity contribution = `margin_cost * shares + unrealized_pnl`
  - **Cash instruments**: equity contribution = `shares * current_price`
  - **Applies to**: equity calculation, heat/drawdown checks, position sizing caps
  ```python
  if pos.margin_cost > 0:
      value = pos.margin_cost * pos.shares + unrealized_pnl
  else:
      value = pos.shares * pos.current_price
  ```

---

## 32. IB Partial Exit Cash Must Match Full Exit for Margin Instruments (v3.45.6)
- **Pattern**: `_execute_partial_exit()` in IB Live must use the same margin-aware cash return formula as `_execute_full_exit()` and the paper trader's `exit_pipeline.py`. For margin instruments (`margin_cost > 0`), cash returned = `margin_cost * partial_shares + PnL_cash`. For cash instruments, cash returned = `partial_shares * exit_price`.
- **v3.45.6 bug**: `_execute_partial_exit()` returned `partial_shares * exit_price` (full notional) for ALL instruments, ignoring `margin_cost`. A single IBUS30-CFD partial exit of 3 contracts at $50K notional returned ~$48K phantom cash instead of ~$2.5K (margin + PnL). Equity inflated from $14K to $62K, which then allowed 4x oversized entries.
- **Also fixed**: `_import_ib_position()` was not setting `margin_cost` or `multiplier` on imported CFD/futures positions, and used notional-based cash deduction. Imported positions had `margin_cost=0.0` forever, so ALL exit cash paths took the notional branch.
- **Prevention**:
  - **Partial exit cash**: Check `pos.margin_cost > 0` before calculating cash return (same pattern as full exit)
  - **Import positions**: Set `margin_cost` and `multiplier` from registry for CFDs/futures/forex
  - **Import cash deduction**: Use `shares * margin_cost_unit` for margin instruments, `shares * avg_cost` for cash instruments
  - **General rule**: ANY code path that returns cash to portfolio (full exit, partial exit, import, manual close) must use the same margin-aware formula. Search `self.cash +=` in ib_live_v4.py -- every occurrence must check `margin_cost > 0`.
  ```python
  # CORRECT (margin-aware, matches paper trader exit_pipeline.py:332-343)
  if pos.margin_cost > 0:
      pnl_cash = partial_shares * (exit_price - pos.entry_price) * pos.multiplier * d_sign
      self.cash += pos.margin_cost * partial_shares + pnl_cash - commission
  else:
      self.cash += partial_shares * exit_price - commission

  # WRONG (returns full notional for derivatives)
  self.cash += partial_shares * exit_price - commission
  ```

## 33. CFD Margin-Only Sizing Allows 20:1 Leverage → Circuit Breaker Saturation (v3.45.6)
- **Pattern**: CFDs have low margin requirements (e.g. 5%) but multiplier=1.0. Margin-only sizing (`max_margin / margin_per_contract`) produces contracts proportional to 1/margin_pct — effectively allowing 20:1 leverage. A $10K account gets 103 contracts of IBJP225-CFD ($386 USD), creating $39.8K notional exposure with $1,609 risk-at-stop = 16.1% portfolio heat. The 6% circuit breaker triggers instantly, blocking ALL further entries from a single CFD position.
- **Prevention**: Use **dual-cap sizing** — `min(margin_contracts, notional_contracts)`. The `max_notional_pct` (default 100%) limits total market exposure to 1x equity regardless of margin. This reduces Nikkei from 103 to 25 contracts, S&P from 6 to 1 contract.
- **Config sync**: `max_notional_pct` synced across `config.yaml` (cfd section), `CfdLimits` dataclass, and `_from_raw_dict()` factory.
  ```python
  # CORRECT (dual-cap: margin + notional)
  margin_contracts = int(max_margin / margin_per_contract)
  notional_contracts = int(max_notional / price)
  contracts = min(margin_contracts, notional_contracts)

  # WRONG (margin-only: allows 20:1 leverage for 5% margin)
  contracts = int(max_margin / margin_per_contract)
  ```

## 34. IB Live Sizing Must Use Instrument-Specific Sizers (v3.46.0)
- **Pattern**: `_calculate_position_size()` in IB Live must dispatch to the correct sizer based on instrument type. Stock sizers use notional-based sizing (`shares = max_value / price`), but futures need margin-based sizing (`contracts = max_value / margin_per_contract`) and forex needs lot-based sizing (`lots = risk / (pip_value * stop_pips)`). Using the stock sizer for derivatives produces wrong quantities (usually 0 or wildly oversized).
- **v3.46.0 bug**: IB Live had NO `is_futures()` or `is_forex()` branch in position sizing. All instruments used the stock/crypto sizer. CME futures got 0 contracts (notional too large for equity cap). Forex got fractional shares rejected by IB (Error 10243).
- **Prevention**: Any new instrument type added to the system needs a corresponding branch in `_calculate_position_size()` in ib_live_v4.py. The dispatch chain should be:
  ```python
  if is_cfd(symbol):
      calculate_cfd_size(...)
  elif is_futures(symbol):
      calculate_futures_size(...)
  elif is_forex(symbol):
      calculate_forex_size(...)
  elif is_crypto(symbol):
      calculate_crypto_size(...)  # or stock sizer with crypto params
  else:
      calculate_stock_size(...)
  ```
- **General rule**: Search `_calculate_position_size` in ib_live_v4.py after adding any new instrument type. The paper trader's `entry_pipeline.py` already has full dispatch — use it as reference.

## 35. `_get_current_price()` Must Return USD for All Instruments (v3.46.0)
- **Pattern**: `_get_current_price()` in IB Live fetches live prices via Yahoo/IBKR. Yahoo returns prices in the instrument's local currency (.T=JPY, .L=GBX, .MC=EUR, IBJP225-CFD=JPY). All internal logic (stop comparison, trailing stop calculation, breakeven check, P&L) expects USD. If `_get_current_price()` returns a non-USD price, every exit decision is wrong.
- **v3.46.0 bug**: `_get_current_price()` returned raw Yahoo prices without conversion. European stocks had stops in USD compared against EUR prices — stops never triggered (USD price > EUR price for same stock). CFDs denominated in JPY had breakeven trigger at 0.75% of JPY price (e.g. 300 JPY = $2 → breakeven at $0.015 instead of $2.25).
- **Prevention**: `_get_current_price()` must call `get_price_in_usd(raw_price, symbol)` before returning. This is the ONLY place that needs the conversion — all downstream code (exit engine, trailing stop, breakeven) can assume USD.
  ```python
  # CORRECT
  def _get_current_price(self, symbol: str) -> float:
      raw = self._fetch_price(symbol)  # local currency
      return get_price_in_usd(raw, symbol)  # USD


  # WRONG
  def _get_current_price(self, symbol: str) -> float:
      return self._fetch_price(symbol)  # local currency leaks through
  ```

## 36. Yahoo Stale Data on Market Holidays Causes PnL=$0 (v3.46.1)
- **Pattern**: Yahoo Finance's `period='1d', interval='1m'` returns the *last trading session's* data on market holidays. The price is valid (non-null, positive) but stale. If the scanner caches this price at entry time, the exit engine reuses it indefinitely (MAE=MFE=0.0, PnL=$0.00 on every trade).
- **v3.46.1 bug**: Japan's National Foundation Day (2026-02-11): TSE closed, but scanner entered 9984.T and 8306.T across 4 portfolios using Feb 10 prices. Exit engine polled the same stale price for 5 hours, then EOD-exited at identical price. 8 trades with $0.00 P&L.
- **Three-layer fix**:
  1. **PriceFetcher** (`src/utils/price_fetcher.py`): Reject 1m data where `hist.index[-1].date() < today` — returns None instead of stale price.
  2. **Scanner** (`src/paper_trading/scanner.py`): Max 10-minute staleness on cache fallback. After 10 min without fresh data, returns None instead of recycling entry-time price.
  3. **Entry pipeline** (`src/paper_trading/entry_pipeline.py`): Market-open guard + fresh-price check before entry. `is_market_open()` catches weekends/after-hours; `get_current_price() is None` catches holidays where calendar says open but no data exists.
- **Prevention**: When adding new data sources, always validate data freshness (date check), not just data existence (non-null check). Stale data that looks valid is worse than missing data.

## 37. Circuit Breaker Heat Uses Local Currency for Candidate Position (v3.47.1)
- **Pattern**: Circuit breaker pre-checks heat including the candidate (about-to-enter) position. Signal prices from the scanner are in the instrument's **local currency** (GBp for .L, EUR for .MC, JPY for .T). When adding candidate risk to the positions dict for heat calculation, these raw prices were used directly alongside existing positions (which are tracked in USD). This inflates the candidate's risk by 100-1000x depending on the currency.
- **v3.47.1 bug**: AZN.L at 14,314 GBp added as `entry_price: 14314` (raw) instead of ~$180 USD. A single candidate position added +6.6% phantom heat on $10K portfolio, causing ALL international stock entries to be blocked by the 6% heat threshold. Heat checks were too conservative, blocking legitimate trades for days.
- **Prevention**: Convert ALL signal prices (entry_price, stop_loss) via `get_price_in_usd(price, symbol)` **before** adding candidate to the positions dict. This matches existing position prices (already in USD) and makes heat calculation accurate.
- **Files affected**: `src/paper_trading/entry_pipeline.py` (lines 266-272) and `ib_live_v4.py` (lines 3203-3206)
  ```python
  # CORRECT (after fix)
  cand_entry = get_price_in_usd(signal.get("entry_price", 0), cand_sym)
  cand_stop = get_price_in_usd(signal.get("stop_loss", 0), cand_sym)
  positions_dict[cand_sym] = {"entry_price": cand_entry, "stop_loss": cand_stop, ...}

  # WRONG (before fix)
  cand_entry = signal.get("entry_price", 0)  # local currency!
  cand_stop = signal.get("stop_loss", 0)     # local currency!
  positions_dict[cand_sym] = {"entry_price": cand_entry, "stop_loss": cand_stop, ...}  # 100-1000x overestimate
  ```

## 38. CFD Market Hours Must Map to Underlying Market (v3.48.1)
- **Pattern**: CFD indices (IBUS500-CFD, IBJP225-CFD, etc.) were blanket-mapped to "CME" in `get_market_for_symbol()`, treating them as near-24h instruments. In reality, CFD prices only move when the underlying cash market is open. Entering when closed = frozen price = 0 P&L until market reopens.
- **v3.48.1 bug**: IBJP225-CFD entered at 22:48 CET (06:48 JST) — Nikkei 225 closed (09:00-15:00 JST). Price was frozen at entry_price for hours.
- **Prevention**: Each `CfdIndexSpec` in `futures_registry.py` has a `market: str` field mapping to the `MARKET_HOURS` key (US/EU/UK/JP/HK/AU). `get_market_for_symbol()` uses `spec.market` for CFDs. Do NOT add `is_cfd_index()` to scan/EOD/entry exemption lists — CFDs must respect their underlying market hours.
- **Key rule**: Futures (CME Globex near-24h) and Forex (24/5) are genuinely exempt from market hours. CFDs are NOT — they track cash indices with limited hours.

## 39. Telegram Display P&L Must Include Multiplier (v3.48.2)
- **Pattern**: Telegram notifications and `/positions` command calculate expected P&L (stop loss, partial target, full target) to show "what if" scenarios. These calculations must include the contract multiplier for derivatives. The **trading pipeline** P&L was always correct — this was purely a display bug.
- **v3.48.2 bug**: MCL-FUT (Micro Crude Oil, multiplier=100) entry notification showed target P&L as $3 instead of $253. Stop loss was correct (-$175) because sizing formula's `risk_amount = shares * (entry - stop) * multiplier` was pre-calculated. Target used `shares * (target - entry)` without multiplier.
- **Prevention**:
  - **Entry notifications** (`notification_queue.py`): Calculate `target_amount = shares * (target - entry) * multiplier` (same pattern as existing `risk_amount`)
  - **/positions command** (`commands_basic.py`): Extract `multiplier` from position dict and pass to `calc_position_pnl()` plus all three P&L scenarios (`pnl_sl`, `pnl_pt`, `pnl_tp`)
  - **General rule**: Any user-facing P&L display (Telegram, CLI, dashboard) for derivatives must check `multiplier` field and apply it. Search for `"entry_price"` and `"stop_loss"` in Telegram/dashboard code — if nearby code calculates P&L, it needs multiplier.
  ```python
  # CORRECT (display P&L with multiplier)
  mult = float(pos.get("multiplier", 1.0) or 1.0)
  pnl_sl = shares * (stop_loss - entry_price) * mult * direction_sign
  pnl_pt = shares * (partial_target - entry_price) * mult * direction_sign
  pnl_tp = shares * (target_price - entry_price) * mult * direction_sign

  # WRONG (missing multiplier for derivatives)
  pnl_sl = shares * (stop_loss - entry_price) * direction_sign
  ```
- **Files to check**: `src/utils/notification_queue.py`, `src/telegram/commands_*.py`, any CLI that shows projected P&L

## 40. PriceFetcher Symbol Translation for Non-Stock Instruments (v3.48.4)
- **Pattern**: When adding new instrument types (futures, forex, CFDs), ensure ALL price-fetching code paths translate internal symbols to Yahoo tickers. `HybridFetcher` (OHLCV data, `src/market_data/hybrid_fetcher.py`) and `PriceFetcher` (single tick, `src/utils/price_fetcher.py`) are separate code paths with independent symbol translation. Fixing one does NOT fix the other.
- **v3.48.4 bug**: `HybridFetcher._to_yahoo_ticker()` correctly translated `MCL-FUT` to `MCL=F` for OHLCV data. But `PriceFetcher` lacked any translation -- it sent `MCL-FUT` directly to yfinance, which returned no data. P&L froze at entry price for ALL futures/forex/CFD positions.
- **Prevention**: When adding a new instrument type or suffix, search for ALL yfinance call sites (`yf.download`, `yf.Ticker`) and ensure each one passes through a `_to_yahoo_ticker()` translation. The registry (`src/core/futures_registry.py`) is the single source of truth for Yahoo ticker mappings.
  ```python
  # CORRECT - translate before yfinance call
  yahoo_sym = _to_yahoo_ticker(symbol)  # MCL-FUT -> MCL=F
  data = yf.download(yahoo_sym, ...)

  # WRONG - raw internal symbol to yfinance
  data = yf.download(symbol, ...)  # MCL-FUT -> no data
  ```
- **General rule**: Any new price data source (real-time, historical, tick) must handle symbol translation. Grep for `-FUT`, `-FX`, `-CFD` suffix handling in the new code path.

## 41. YAML Key Typo Silently Returns Empty Dict (v3.50.0)
- **Pattern**: When loading nested config from YAML via `_cfg.get("section", {}).get("key", default)`, a typo in the section key (e.g. `time_exit` instead of `time_exits`) silently returns the empty dict `{}`, and every `.get()` downstream returns its default value. No error, no warning — the config just silently uses defaults.
- **v3.50.0 bug**: `src/paper_trading/constants.py` used `_max_cfg.get("time_exit", {})` but config.yaml had `time_exits:` (plural). Result: `MAX_CRYPTO_HOLD_HOURS` and `MAX_STOCK_HOLD_HOURS` always got defaults regardless of config.yaml values.
- **Prevention**: When adding new config sections, verify the exact YAML key matches the Python `.get()` string. Search for the key string in config.yaml to confirm.

## 42. IB CLOSING State Must Store close_order_id (v3.50.1)
- **Pattern**: When an IB close order is placed but doesn't fill (market closed), the position enters CLOSING state. The next cycle must check the *close* order status, not the *entry* order status. If the close order ID is lost, the position gets stuck in CLOSING forever.
- **v3.50.1 bug**: `_execute_full_exit()` stored `close_order_id` as a local variable but never saved it to `IBOrderState`. In the next cycle, `run_exit_loop()` checked `bridge.orders.parent_order_id` (the entry order). Since the entry order was long since Filled/expired, `get_order_status()` returned stale data, and the position remained stuck.
- **Prevention**: Any time an IB order is placed (entry, exit, partial), the order ID must be stored on the bridge. For close orders specifically, save to `bridge.orders.close_order_id`. The CLOSING check must use `close_order_id` (falling back to `parent_order_id` for legacy compatibility).

## 43. Entry Pipeline eod_exempt Must Match Exit Pipeline (v3.50.1)
- **Pattern**: The entry pipeline and exit pipeline both have an "exempt from EOD logic" list of instrument types (crypto, futures, forex, etc.). These lists must be kept in sync. If a new type is added to one but not the other, instruments can enter during closed markets (with stale prices) or get unexpected EOD closes.
- **v3.50.1 bug**: Exit pipeline exempted `is_cfd_index()` from EOD close but entry pipeline did not. CFDs could enter during closed markets using stale Yahoo prices, resulting in PnL=0 trades.
- **Prevention**: When adding a new instrument type to the EOD exempt list, grep for `_eod_exempt` and `is_crypto(symbol) and not is_futures` patterns in BOTH entry_pipeline.py and exit_pipeline.py.

## 44. min_stop_distance Must Use stop_multiplier, Not Hardcoded 2.5 (v3.50.1)
- **Pattern**: The signal scorer enforces a minimum stop distance to prevent tiny stops on low-volatility assets. This floor must use the same `stop_multiplier` that determines the stop, not a hardcoded value. A hardcoded floor wider than the intended stop creates a mathematical ceiling on R:R.
- **v3.50.1 bug**: `max(2.5 * atr, price * 0.02)` hardcoded 2.5x ATR floor, but normal-vol uses 2.0x and low-vol uses 1.5x. With target at 3.0x (boosted to 4.2x), the R:R could never exceed 4.2/2.5 = 1.68. MAX portfolio needed >= 1.70 for stocks — mathematically impossible.
- **Prevention**: `min_stop_distance = max(stop_multiplier * atr, price * 0.02)` — always use the same multiplier that computes the stop.

## 37. IB Import Native Currency Not Converted to USD (v3.51.1)
- **Pattern**: IB API reports `avg_cost` in the contract's trading currency (JPY for .T, ZAR for .JO, GBp for .L, EUR for European). `import_ib_position()` stored this value directly as USD.
- **Impact**: $22M phantom P&L (57,910 JPY stored as $57,910), $1.1M phantom equity, wrong stop orders sent to IB
- **Root cause**: The import function was the only entry point that skipped currency conversion — manual entries via scanner already used `get_price_in_usd()`
- **Prevention**: ANY value from IB API that represents a price or cost must be converted via `get_price_in_usd()` before storage. This applies to: `avg_cost`, `lastPrice`, `unrealizedPnL`.
- **Corollary**: ATR from Yahoo OHLCV is also in native currency. Must multiply by `fx_rate` before combining with USD prices. Fixed: `atr_usd = atr_native * fx_rate`.
- **Test**: After import, verify `entry_price < 1000` for non-crypto positions (sanity bound)

## 38. IB CLOSING Handler Missing Inactive/Cancelled Status (v3.51.1)
- **Pattern**: Exit executor's CLOSING check only handled `Filled` and legacy `None` statuses. When IB rejects a close order (Error 201: negative NLV), the order goes to `Inactive` status — the handler falls through without re-attempting.
- **Impact**: Position stuck in CLOSING forever; no new close order placed.
- **Prevention**: CLOSING handler must also handle `Inactive`, `Cancelled`, and `ApiCancelled` by resetting to OPEN with `close_order_id = None`.

## 45. CPCV Commission Must Use USD Prices, Not Local Currency (v3.53.2)
- **Pattern**: `calc_comm(shares, local_price)` passes local-currency prices to `calculate_commission()`. The non-linear slippage model uses `value = shares * price` → `size_ratio = value / typical_trade_size` → `size_ratio²`. For 000660.KS at ₩196,400: `size_ratio = 2,596,408 / 2000 = 1,298` → `size_ratio² = 1,686,625` → **$438M commission per trade**.
- **Impact**: 4/5 CPCV portfolios showed OVERFIT with billions in negative PnL. Breakeven stop set to ₩33M on a ₩196K stock → instant exit. Only CARVER survived (Kelly sizing = tiny shares).
- **Prevention**: Commission lambda must convert local price to USD: `_calc_comm(shares, price * fx_rate, symbol) / fx_rate`. This returns commission in local currency for consistent P&L math, while the slippage model sees realistic USD values.
- **Corollary**: `Trade.pnl` must be in USD for `compute_fold_metrics()` cross-symbol aggregation. Multiply local P&L by `fx_rate` before storing in Trade objects.
- **General rule**: Any function with non-linear price sensitivity (quadratic, exponential) MUST receive prices in a consistent base currency.

## 46. IB Spot Crypto cashQty Must Be Rounded to 2 Decimal Places (v3.53.3)
- **Pattern**: `cashQty = shares * entry_price` produces floating-point noise (e.g., `2000.00000069`). IB Error 10317 requires `cashQty` to have 0.01 minimum price variation.
- **Impact**: Crypto entries silently rejected — `order(id) cannot be placed. cashQty value 2000.00000069 does not conform to minimum increment 0.01`.
- **Prevention**: `cash_qty = round(shares * entry_price, 2)` before passing to `OrderRequest`.
- **General rule**: All IB monetary values (price, stop, cashQty) should be rounded to tick/increment precision before submission.

## 48. Reconciliation Equity Uses Stale self.cash (v3.55.2)
- **Pattern**: `reconciliation.py` modifies a LOCAL `cash` variable (deducting margin costs for imported positions), then calls `recalculate_equity_fn()` which reads `self.cash` on the class instance — still the OLD value. The wrapper in `ib_live_v4.py` only assigns `self.cash = cash` AFTER reconciliation returns. So equity = old_cash + positions = grossly inflated.
- **v3.55.2 bug**: After importing IBJP225-CFD (383 contracts, $7,378 margin), equity was calculated as $10,000 (old cash) + $9,378 (positions) = $19,378 instead of $2,593 (current cash) + $9,378 = $11,971. This also caused Telegram to show $9,938 (wrong fallback calculation) while dashboard showed $11,970 (correct recalculation).
- **Prevention**: Any function that passes `recalculate_equity_fn` as a callback must call `self._recalculate_equity()` AGAIN after assigning the returned cash/commissions to `self.cash`. The internal call uses stale instance state; the post-assignment call uses correct state.
- **General rule**: Closures/callbacks that read instance state (`self.X`) inside a function that modifies a LOCAL copy of that state will always use the stale instance value. Either pass the local value as a parameter, or re-run after updating the instance.

## 47. CFD Indices Are NOT 24h Markets — Never Blanket-Exempt from EOD (v3.55.2)
- **Pattern**: CFD indices (IBUS500-CFD, IBJP225-CFD, etc.) track cash indices with limited hours, NOT 24h like CME futures or forex. They must NOT be blanket-exempted from EOD close, Friday close, or market-hours checks.
- **v3.55.2 bug**: `is_cfd_index()` was added to the `_eod_exempt` list in entry_pipeline.py, exit_pipeline.py, and ib_live/scanner.py. This blanket-exempted ALL CFDs from EOD close logic. Result: 4 IBJP225-CFD positions (across CON/HYBRID/SMART/CARVER) stayed open into the weekend because `should_close_for_eod()` was never called for CFDs. Additionally, `should_close_for_eod()` returned `(False, "Weekend")` on Saturday/Sunday for ALL markets, so even if called, weekend close wouldn't trigger.
- **Prevention**:
  - **Never add `is_cfd_index()` to EOD/market-hours exemption lists.** CFDs follow their underlying exchange hours via `CfdIndexSpec.market` → `get_market_for_symbol()` → `should_close_for_eod()`.
  - **Weekend handling**: `should_close_for_eod()` must return `True` on weekends for non-overnight (daytime) markets. Only overnight markets (CME Globex, forex) skip weekend close.
  - **Friday close**: Must be wired up in exit_pipeline.py for non-crypto/non-futures/non-forex instruments.
  - **Grep check**: Search for `is_cfd_index` in entry/exit pipelines — it should NOT appear in any exemption condition.
  ```python
  # CORRECT — CFDs go through normal market hours checks
  _eod_exempt = is_crypto(symbol) or is_futures(symbol) or is_forex(symbol)

  # WRONG — CFDs blanket-exempted
  _eod_exempt = is_crypto(symbol) or is_futures(symbol) or is_forex(symbol) or is_cfd_index(symbol)
  ```

## 49. CLOSING Exit Fallback Must NOT Double-Convert Currency (v3.55.2)

- **Root cause**: `complete_closing_exit()` used to call `get_price_in_usd(exit_price, symbol)` internally. When the CLOSING fill had an IB fill price (native currency), this was correct. But when falling back to `bridge.position.current_price` (already USD), it was double-converted.
- **Example**: IBJP225-CFD `current_price = $385.26 USD` → `get_price_in_usd(385.26, 'IBJP225-CFD')` → `385.26 × 0.0067 = $2.58` → P&L catastrophe.
- **Fix**: Caller converts IB fill prices to USD BEFORE calling `complete_closing_exit()`. The callee receives USD directly. Never let the callee guess which currency the caller passed — **convert at the source**.
- **Pattern**: When a function processes prices, document whether it expects USD or native. Use explicit function names: `get_price_in_usd()` (native→USD) and `get_usd_to_native()` (USD→native).
- **Defensive guards**: Entry rejects prices > $150K. Reconciliation import rejects prices > $150K or < $0.001. State loader warns on non-USD instruments with price > $10K.
- **Related**: Bug Prevention #28 (IB bracket orders must use native currency), #37 (IB import avg_cost conversion).

## 50. Backtest Sequential Processing Leaks State Across Symbols (v3.55.3)

- **Pattern**: Production scans all 102 symbols simultaneously each cycle. Backtest processes all bars of symbol A, then all bars of symbol B, etc. Per-symbol state (cooldown bar numbers, consecutive losses, peak equity, daily P&L) leaks across symbols.
- **Example**: Crypto symbol sets `cooling_until = bar 1826` (from 2185-bar dataset). Next stock has only 1771 bars, so bar 1770 < 1826 → 100% blocked by leftover cooldown.
- **Fix**: Reset `cooling_until`, `consecutive_losses`, `peak_equity`, and `daily_pnl` at the start of each symbol in `_run_symbol()`.
- **Trade-off**: Resetting `peak_equity` per symbol effectively disables the cross-symbol drawdown circuit breaker. The alternative (not resetting) causes 0 non-crypto trades because crypto losses alone trigger the 10% threshold.
- **Root cause**: Sequential vs parallel architecture difference. True fix would be round-robin bar processing across all symbols.

## 51. Backtest R:R Must Use Signal's Own Value, Not Hardcoded (v3.55.3)

- **Pattern**: `_signal_to_dict()` calculated R:R as `target_distance / stop_distance = 3*ATR / 2*ATR = 1.50` — a constant that ignores the signal scorer's volatility-adaptive multipliers.
- **Impact**: HYBRID (min R:R 1.70) and MAX (min R:R 1.70) got 0 trades because 1.50 < 1.70.
- **Fix**: Use `getattr(signal, "risk_reward", 0)` and only fall back to ATR-based calculation if the signal doesn't provide one.
- **Related**: Backtest position creation also used hardcoded `2*ATR / 3*ATR` for stop/target instead of `signal.stop_loss` and `signal.target`.

## 52. Forex Signal Scorer R:R Too Low for Entry Filters (Known Limitation)

- **Status**: NOT FIXED — documented limitation as of v3.55.3
- **Pattern**: UnifiedSignalScorer generates R:R of 0.28-0.40 for forex pairs (EURUSD, GBPUSD, USDJPY, AUDUSD), far below the 1.2 minimum required by entry filters.
- **Root cause**: The signal scorer's ATR-based stop/target multipliers were tuned for stocks/crypto where absolute price movements are larger. Forex 4h ATR is ~50 pips but the scorer produces very wide stops relative to targets.
- **Secondary issue**: `calculate_forex_size()` JPY detection uses `endswith("JPY")` but forex symbols end with `-FX` (e.g., `USDJPY-FX`), causing wrong pip_value calculation for JPY pairs.

## 53. EOD Close Blocked by Price Fetch Failure (v3.57.0)

- **Pattern**: `update_position()` had the EOD calendar check AFTER the `current_price <= 0` guard. When Yahoo price fetch fails near market close (returns 0), the function returns early, skipping EOD close entirely.
- **Incident**: 2026-02-16 — 4 `.MI` positions (INW, SPM, SRG, TIT) stayed open overnight because Yahoo prices returned 0 near 17:30 CET market close.
- **Root cause**: Guard clause ordering — price fetch failure prevented time-critical EOD check from executing.
- **Fix**: Move EOD calendar check BEFORE the price guard. Use `pos.entry_price` as fallback exit price when current price unavailable. Upgrade EOD exception logging from `_log.debug` to `_log.warning`.
- **Rule**: **Time-critical or safety-critical checks (EOD close, circuit breakers) must ALWAYS run before optional data fetches.** Data unavailability should degrade gracefully, never silently skip mandatory operations.
- **Also fixed**: Price fetch failure logging upgraded from `_log.debug` to `_log.warning` in `helpers.py` — failures were invisible at INFO log level.

## 54. IB CLOSING State Stuck When Close Order Expires (v3.56.2)

- **Pattern**: CLOSING check has three branches: (a) status=Filled → complete exit, (b) status=Inactive/Cancelled → reset to OPEN, (c) status=None AND no close_order_id → reset to OPEN. **Missing branch**: status=None AND close_order_id IS set → falls through, position stuck CLOSING forever.
- **Incident**: 2026-02-17 — HUBS short position stuck in CLOSING state. Close order #56523 placed on Sunday (market closed), order expired. IB returned "Order not found" every 60s cycle. Cash locked at -$7661, blocking ALL new entries.
- **Root cause**: The `elif status is None and not bridge.orders.close_order_id` condition fails when `close_order_id` IS set. No branch handles the case where an order ID exists but IB can't find it.
- **Fix**: Add explicit branch for `status is None and bridge.orders.close_order_id` — reset to OPEN and clear `close_order_id`. Must come BEFORE the legacy branch (no close_order_id).
- **Rule**: **Every state machine branch must handle ALL possible combinations of its inputs.** When IB order status has 4 states {Filled, Inactive/Cancelled, PreSubmitted/Submitted, None}, ensure all are explicitly handled. Missing branches cause silent infinite loops.

## 55. IB Stop Fill Must NOT Trigger Replacement (Infinite Buy Loop) (v3.57.1)

- **Pattern**: OrderMonitor detects stop order status "Filled" → fires `on_orphaned` callback → `on_orphaned_order()` unconditionally places replacement stop → price already past stop → replacement fills instantly → creates unwanted position → loop repeats infinitely.
- **Incident**: 2026-02-17 — HUBS short -72 shares. BUY stop triggered @ $255 (correct exit). OrderMonitor detected "Filled" → placed replacement BUY stop @ $246.50 → filled @ $253 (price > stop) → now LONG 72. Second replacement → LONG 144. Third replacement (order 522) placed. State showed SHORT 72, IB had LONG 144 — massive divergence.
- **Root cause**: `order_monitor.py` added "Filled" to `unhealthy` list alongside "Cancelled"/"Missing"/"Inactive". Same `on_orphaned` callback fired for ALL. The handler (`on_orphaned_order` in `connection_manager.py`) only checked `bridge.is_open` (still True since state not updated) and unconditionally placed replacement stop.
- **Fix (2 layers)**:
  1. `order_monitor.py`: "Filled" status auto-untracks order, does NOT add to `unhealthy` list, does NOT fire callback
  2. `connection_manager.py`: Defensive check — if `"filled" in reason.lower()`, mark position CLOSING with `close_order_id = filled_order_id`, do NOT place replacement
- **Rule**: **Stop order "Filled" is a success, not an error.** NEVER treat a filled stop the same as a cancelled/missing one. A filled stop means the position was legitimately exited — the correct action is to clean up state, NOT to replace the stop.
- **Corollary**: Any callback handler that receives reasons from multiple sources must distinguish between them. "Filled" ≠ "Cancelled" ≠ "Missing".

## 56. Partial Exit Must Reduce position.entry_commission (v3.57.4)

- **Pattern**: Partial exit pro-rates entry_commission for the Trade record (`entry_commission * shares_to_close / original_shares`) but does NOT reduce `position.entry_commission`. Final exit then records the full entry_commission again → total recorded = ~150% of actual. Also: partial exit stored Trade.pnl as NET (fees deducted), but full exit stored GROSS → inconsistent semantics cause Telegram to double-subtract fees.
- **Fix**: (1) `exit_pipeline.py:300`: Partial Trade.pnl = GROSS (consistent with full exit). (2) `exit_pipeline.py:360`: `position.entry_commission -= entry_commission_portion`. (3) Telegram: Compute realized P&L from entry/exit prices, use stored `total_commissions` for fees.
- **Rule**: When splitting a position into partial+final exits, ALL accounting fields (`shares`, `entry_commission`) must be proportionally reduced on the position after the partial. The final exit uses whatever remains on the position — no field should carry the original "full" value.
- **Corollary**: For display calculations, prefer stored aggregates (`total_commissions`, `equity`) over summing per-trade fields. Trade records may have legacy format inconsistencies.

## 57. SYMBOL_MARKET_MAP Must Cover All Watchlist Suffixes (v3.57.5)

- **Pattern**: `symbol_classifier.py` classifies `.OL`/`.AT`/`.LS`/`.HE` as EUROPEAN (for position counting), but `SYMBOL_MARKET_MAP` in `trading_calendar.py` didn't include these suffixes → `get_market_for_symbol()` defaulted to "US". Result: US market hours applied, entries after actual market close, stale Yahoo data, $0 P&L trades.
- **Fix**: Added `.OL`, `.HE`, `.LS`, `.AT` → "EU" in `SYMBOL_MARKET_MAP`.
- **Rule**: When adding new exchange suffixes to `data/symbol_registry.json` (and `src/core/symbol_registry.py`), also add to `SYMBOL_MARKET_MAP` in `trading_calendar.py`. These are TWO INDEPENDENT classification systems that must stay in sync. *(Note: `symbol_classifier.py` is deprecated since v3.71.0 — use `src/core/symbol_registry.py` as primary.)*

## 58. Telegram Equity Must Use Live P&L, Not Stored State (v3.57.5)

- **Pattern**: `_calc_portfolio_stats()` used stored `equity` from state file, but computed unrealized P&L from live prices. When prices moved between daemon write and Telegram display, equity didn't match the Real+Unrl-Fees breakdown.
- **Fix**: Compute `equity = initial_capital + total_pnl` from live-derived P&L. Stored equity remains correct for internal circuit breaker decisions.
- **Rule**: Display layers that mix stored state (cash, equity) with live-computed values (unrealized) must recompute derived values from the live data, not use stale stored aggregates.

## 59. Dashboard Must Fetch Live Prices, Not Use Stale State (v3.57.6)

- **Pattern**: Dashboard used `current_price` from state files for IB equity and per-position P&L. When the IB daemon hadn't refreshed prices (market moved, daemon stopped), dashboard equity diverged from Telegram `/status` which fetches live Yahoo prices.
- **Fix**: Added `_refresh_live_prices()` — fetches live Yahoo prices for ALL open positions (paper + IB) on each dashboard request. Updates `current_price` in-place before equity calc. Also recalculates paper portfolio equity.
- **Rule**: ALL display layers (dashboard, Telegram, CLI) must fetch live prices independently. Never trust `current_price` from daemon state files for display — it may be minutes or hours stale.

## 60. Duplicate IB Stop Orders After Daemon Restart (v3.57.7)

- **Pattern**: `OrderManager.active_orders` is an in-memory dict that is empty after daemon restart. `OrderMonitor` calls `get_order_status()` which looks up this dict — returns `None` for ALL pre-existing stops → false "orphaned" detection every ~60s → `on_orphaned_order()` places new stop WITHOUT cancelling old one. Over hours, this creates N duplicate stop orders on IB at the same price. If stop triggers, ALL N execute simultaneously (N x intended position size).
- **Fix**: Re-adopt existing IB trades into `active_orders` from `connector.ib.trades()` in `setup_order_manager()`. Defense-in-depth: `on_orphaned_order()` now cancels the old stop before placing replacement.
- **Rule**: Any in-memory order tracking dict (`active_orders`, `_tracked`) must be repopulated from IB on startup/reconnect. Never assume in-memory state survives daemon restart. Also: `cancel_order()` depends on `active_orders` — if the order isn't adopted, even explicit cancellation fails silently.

## 61. IB Live Scanner Double Currency Conversion on Live Price Override (v3.57.12)

- **Pattern**: `helpers.get_current_price()` returns USD-converted prices (calls `get_price_in_usd()` internally at line 305). But `scanner.py:1012` called `get_price_in_usd()` again on the result, dividing by the FX rate a second time. For USD symbols (rate=1.0), the double conversion is invisible. For JPY/EUR/GBP/HKD/AUD symbols, prices are divided by the FX rate twice.
- **v3.57.12 bug**: IBJP225-CFD live price = ¥38,247 → `helpers.get_current_price()` → $382.47 USD (correct) → scanner `get_price_in_usd(382.47)` → $382.47 × 0.0067 = $2.56 (catastrophic). Sized 3,901 contracts instead of ~26. $1.48M phantom P&L on $10K account.
- **Why not caught earlier**: Only affects non-USD symbols when `get_current_price_fn` succeeds (returns non-zero). USD stocks and crypto (rate=1.0) are invisible. Paper trader's `scanner.get_current_price()` does NOT convert (returns raw Yahoo price), so the paper trader was never affected.
- **Rule**: When a function returns "price in USD", NEVER wrap it again with `get_price_in_usd()`. Document return currency in function docstrings. Functions named `get_current_price` in IB Live vs paper trader return different currencies — this asymmetry is the root cause. Consider renaming to `get_current_price_usd()` in IB Live helpers.

## 62. Module-Level Config Loading Crashes on Import (v3.58.0)

- **Pattern**: `_CFG = TradingConfig.from_config_yaml()` at module level crashes if config.yaml is missing or malformed. This makes the entire module unimportable — breaking backtests, tests, and any code that imports the module.
- **Examples**: `cpcv_entry_precompute.py`, `unified_scorer.py` — both crashed on `import` when config.yaml wasn't present.
- **Prevention**: Always use lazy initialization:
  ```python
  _CFG: TradingConfig | None = None


  def _get_cfg() -> TradingConfig:
      global _CFG
      if _CFG is None:
          _CFG = TradingConfig.from_config_yaml()
      return _CFG
  ```
- **Rule**: NEVER call config loading at module level. Use lazy `_get_cfg()` or try/except with sensible defaults.

## 63. IB reqMktData Subscription Leak (v3.58.0)

- **Pattern**: `ib.reqMktData(contract, ...)` creates a streaming subscription on IB's servers. If the code returns early (exception, timeout, early exit) without calling `ib.cancelMktData(contract)`, the subscription persists until IB disconnects. With enough leaks, IB hits the 100-subscription limit and rejects new requests.
- **Prevention**: Always use try/finally:
  ```python
  self.ib.reqMktData(contract, snapshot=True)
  try:
      # ... extract data ...
  finally:
      self.ib.cancelMktData(contract)
  ```
- **Rule**: Every `reqMktData` must have a matching `cancelMktData` in a `finally` block.

## 64. Dict Mutation in Telegram Commands (v3.58.0)

- **Pattern**: Telegram command handlers iterate over trade/position dicts from shared state and mutate them (e.g., `t["portfolio"] = pf_key`). This corrupts the shared state for subsequent readers in the same cycle.
- **Example**: `commands_analytics.py` mutated trade dicts with portfolio key, affecting other commands reading the same state.
- **Prevention**: Always copy before mutating: `{**t, "portfolio": pf_key}` instead of `t["portfolio"] = pf_key`.
- **Rule**: NEVER mutate dicts received from state readers. Create a new dict with the additional field.

## 65. IB Historical Data Timeout Cascade Kills Daemon (v3.58.1)

- **Pattern**: `reqHistoricalData` requires Level 1 **real-time** market data subscriptions per exchange. Delayed data (what TWS GUI charts use) is NOT sufficient for the API. Without subscriptions, every request times out after `ib_timeout_seconds` (default 15s).
- **Effect**: 80 symbols × 15s timeout = 20 min per scan cycle. Heartbeat goes stale → watchdog kills process → restart → repeat.
- **Fix**: Set `prefer_ib: false` in config.yaml to use Yahoo for OHLCV. IB connection still works for order execution.
- **To enable IB data in future**: Subscribe to Level 1 real-time data for each exchange in Client Portal (LSE ~GBP 1/mo, Borsa Italiana ~EUR 4/mo, Euronext ~EUR 24.50/mo). Paper accounts inherit subscriptions from the linked live account.
- **Rule**: NEVER enable `prefer_ib: true` without first verifying market data subscriptions cover ALL exchanges in the watchlist. Test with a single symbol first.

## 66. IB Import GBP vs GBp Price Mismatch for .L Stocks (v3.58.2)

- **Pattern**: IB's `avgCost` for `.L` stocks is in **GBP (pounds)** (e.g., BA. = 20.99 GBP). But `get_price_in_usd()` uses the `.L` rate (0.0127) designed for **Yahoo prices in GBp (pence)**. Result: `20.99 × 0.0127 = $0.267` instead of correct `20.99 × 1.27 = $26.66`. All `.L` imported positions 100x too cheap.
- **Effect**: Imported position values = 1% of real value. Cash not properly deducted. Equity completely wrong.
- **Fix**: In `reconciliation.py import_ib_position()`, multiply IB avgCost by 100 for `.L` stocks before calling `get_price_in_usd()`. Added `currency` field to connector `get_positions()` to detect GBP.
- **Rule**: IB reports prices in the contract's `currency` field (GBP, EUR, JPY). Yahoo's `.L` rate is for pence. Always check if IB currency convention differs from Yahoo before calling `get_price_in_usd()`.

## 67. Entry Price Sanity: Double Conversion Detection (v3.58.2)

- **Pattern**: If `get_current_price()` returns USD but scanner/import calls `get_price_in_usd()` again, the price gets double-converted. For JPY: `$382 × 0.0067 = $2.56`. For GBP pence: `$26.66 × 0.0127 = $0.34`. Entry at wrong price → oversized position → phantom P&L.
- **Fix**: Added ratio check in `entry_executor.py`: if `entry_price / signal_price` ratio is outside 0.2–5.0 range, reject entry. Signal price is captured before live price override (scanner.py line 1006), so it stays correct even if the override has a bug.
- **Rule**: Always add sanity checks that compare derived values against independently-computed reference values (signal_price vs entry_price, stop_loss vs entry, position_value vs equity).

## 68. Forex min_stop_distance: price*0.02 Floor Kills R:R (v3.58.3)

- **Pattern**: `min_stop_distance = max(stop_mult * atr, price * 0.02)` uses a 2% price floor to prevent tiny stops. For stocks at $50-500, this is negligible (< ATR). For forex at ~1.08 (EURUSD), `price * 0.02 = 0.0216` is **6x wider** than the ATR-based stop (1.5 * 0.0035 = 0.00525). This crushes R:R to ~0.40, far below the 1.2 minimum, making ALL forex entries impossible.
- **Root cause**: The 2% floor was designed for stocks where prices are $10-$500. Forex pairs trade near 1.0 (or 100-150 for JPY), so 2% of price dominates the ATR stop. Related to #44 (hardcoded 2.5 multiplier), but this is the *floor* component, not the multiplier.
- **Fix**: Forex signals use dedicated `FOREX_STOP_MULT` (1.5) and `FOREX_TARGET_MULT` (2.5) with pure ATR-based stop — the `price * 0.02` floor is skipped entirely for forex.
- **Rule**: Any stop/target formula with an absolute or percentage price floor must be validated across all instrument types. Instruments with vastly different price scales (forex ~1.0, stocks ~50-500, JPY pairs ~150, crypto ~60K) will hit different branches of `max()` expressions. Test with representative prices from each asset class.

## 69. EOD Close + Orphan Recovery Race → Phantom Position (v3.59.3)

- **Pattern**: `execute_full_exit()` cancels the existing SL, places a market close order, then calls `wait_for_fill()` (10-30s timeout). During this wait window, the position state is still `"OPEN"`. The `OrderMonitor` thread detects the cancelled SL and fires `on_orphaned_order()`, which passes the `bridge.is_open` check and places a **replacement stop**. For SHORT positions, this means TWO BUY orders (close + replacement stop) sit on IB overnight. At market open, both fill: position goes -8490 → 0 → +8490, creating an unwanted LONG phantom position. Reconciliation then reimports it.
- **Root cause**: State was set to `"CLOSING"` only AFTER `wait_for_fill()` timed out. The orphan handler didn't check for CLOSING state either.
- **Fix**: (1) Set `bridge.orders.state = "CLOSING"` and `bridge.orders.close_order_id` immediately after placing the close order, BEFORE `wait_for_fill()`. This makes `bridge.is_open == False`, blocking orphan recovery. (2) Added explicit CLOSING check in `on_orphaned_order()` as defense-in-depth.
- **Rule**: Any state transition that should block other subsystems (orphan recovery, stop sync, etc.) must happen BEFORE any waiting/blocking call, not after. The race window between "cancel old order" and "set new state" is the danger zone.
- **Incident**: TIT.MI 2026-02-19: SHORT -8490 imported → EOD close → orphan replaced stop → both filled at open → LONG +8490 reimported → $175 loss + phantom.

---

## 70. Stop Floor 2% Crushes R:R for Low-Volatility Stocks (v3.59.4)

- **Pattern**: `min_stop_distance = max(stop_multiplier * atr, price * 0.02)` was a data-quality safety net (catches near-zero ATR). But for low-volatility stocks, 2% is many times wider than ATR, forcing stops so wide that R:R drops below the 0.5 minimum. The stock is **permanently untradeable** — every scan cycle rejects it.
- **Example**: 9432.T (NTT) at ¥155, ATR ≈ 0.36 JPY (0.23% daily vol). Floor: ¥3.10 (4.3x wider than intended stop ¥0.72). Target: ¥1.08. R:R = 1.08/3.10 = 0.35 → always rejected.
- **Fix**: Reduced floor from `price * 0.02` (2%) to `price * 0.005` (0.5%). Still catches zero/near-zero ATR data errors. Forex already fully bypasses the floor (v3.58.3, Bug #68).
- **Rule**: Safety-net floors should be just tight enough to catch data errors, not so wide they override legitimate ATR readings. If ATR says 0.23% daily vol, that's the stock's real behavior — don't force a 2% stop.

## 71. IB Futures avgCost Includes Multiplier — Double-Multiplication Bug (v3.62.0)

- **Pattern**: IB API's `avgCost` for futures contracts = `price × multiplier` (e.g., MCL-FUT at $66.06/bbl → avgCost = $6,606.23 with multiplier=100). For stocks, `avgCost` = per-share price. If `import_ib_position()` stores `avgCost` directly as `entry_price`, the equity recalculation (`(entry_price - current_price) × shares × multiplier`) multiplies by multiplier TWICE.
- **v3.62.0 bug**: MCL-FUT short: `avgCost = 6606.23` (IB's price × 100) stored as `entry_price`. `recalculate_equity()`: `(6606.23 - 66.54) × 1 × 100 = $653,969` phantom P&L. Equity spiked from $9.6K to $663K. Circuit breaker didn't trigger because it was a positive spike.
- **Fix**: In `reconciliation.py import_ib_position()`, after determining multiplier from registry: `if is_futures(sym) and multiplier > 1: avg_cost /= multiplier`. This stores per-unit price matching Yahoo OHLCV format.
- **Prevention**:
  - IB `avgCost` semantics differ by instrument type — ALWAYS check IB docs
  - After import, add sanity check: `entry_price * multiplier < equity * 10` (catches inflation)
  - Test imports with both stocks and futures in unit tests
  ```python
  # CORRECT (divide out multiplier for futures)
  if is_futures(symbol) and multiplier > 1:
      entry_price = avg_cost / multiplier  # per-unit price

  # WRONG (avgCost already includes multiplier)
  entry_price = avg_cost  # 100x too high for futures
  ```
- **Related**: Bug #37 (IB import native currency), Bug #66 (IB import GBp vs GBP). All three are `import_ib_position()` price normalization bugs.

## 72. EOD Close Retry Loop on Closed Markets (v3.65.0)

- **Pattern**: `should_close_for_eod()` has two branches — Branch 1 fires in the 15-min pre-close window (`"{market} closes {time}"`), Branch 2 fires when market is already closed (`"Market closed ({market})"`). If a DAY MKT close order doesn't fill (exchange closed), IB cancels it, `exit_executor` resets the position from CLOSING→OPEN, and Branch 2 re-triggers EOD every cycle → infinite loop sending orders to a closed exchange.
- **Incident**: AUTO.OL got 2 stuck orders (order 9052 at 17:15, order 9338 at 18:05) to closed OSE (Oslo Stock Exchange). Both DAY orders were cancelled by IB. Each cycle re-detected "Market closed (EU)" and placed a new order without checking whether the market was actually accepting orders.
- **Root cause**: Branch 2 ("Market closed") exists to close positions that weren't caught in the pre-close window. But it was designed for the case where the daemon starts AFTER market close — not for handling a failed close order during a closed session. After the failed DAY MKT order resets state to OPEN, Branch 2 fires on every subsequent cycle until the next session.
- **Fix (v3.65.0)**: Guard in `update_position()` checks `"Market closed" in eod_reason` and returns early (skips order placement). The IB hardware stop still protects the position. EOD close is retried at the start of the NEXT session's pre-close window (Branch 1).
  ```python
  # CORRECT — skip EOD retry on closed market, rely on hardware stop
  eod_close, eod_reason = should_close_for_eod(symbol)
  if eod_close:
      if "Market closed" in eod_reason:
          _log.debug("EOD guard: market closed, deferring to next session: %s", symbol)
          return  # hardware stop still active
      # ... proceed with close order ...

  # WRONG — sends DAY MKT order to closed exchange every cycle
  if eod_close:
      execute_full_exit(...)  # fills CLOSING → reset OPEN → fires again next cycle
  ```
- **Rule**: When an EOD close order fails and state resets to OPEN, the "Market closed" branch MUST NOT immediately retry. Distinguish between "market closed, position needs closing" (first detection, pre-close window missed) and "market closed, close order already attempted and failed" (subsequent cycles). Use the hardware stop for overnight protection; retry only when Branch 1 can fire in the next session.

## 74. droplevel vs get_level_values for MultiIndex (v3.67.0)

- **Pattern**: When dropping a level from a MultiIndex, `df.droplevel(0)` drops the first level but the correct level depends on the index structure. Using the wrong integer or name silently produces a wrong index (no error) or discards the wanted level.
- **Prevention**: Always confirm MultiIndex level order with `df.index.names` before calling `droplevel`. Prefer the named form `droplevel("date")` over positional `droplevel(0)`. If the intended result is to extract values from one level, use `df.index.get_level_values("date")` instead.
- **Rule**: Positional `droplevel(N)` is fragile — confirm level names first or use the named form.

## 75. tz_convert(None) Not tz_localize(None) for tz-aware DatetimeIndex (v3.67.0)

- **Pattern**: Calling `index.tz_localize(None)` on a tz-aware DatetimeIndex raises `TypeError: Already tz-aware, use tz_convert to convert`. The correct method to strip timezone info from a tz-aware index is `tz_convert(None)`. `tz_localize(None)` is only valid for tz-naive indexes (to assert they have no timezone or to remove a mistaken annotation).
- **Prevention**: Use `tz_convert(None)` to strip an existing timezone. Use `tz_localize("UTC")` to assign a timezone to a naive index.
- **Rule**: `tz_localize(None)` = remove annotation from naive index. `tz_convert(None)` = strip timezone from aware index.

## 76. Wilder's ATR (ewm alpha=1/period) vs Simple Rolling Mean — Must Match Across Codebase (v3.67.0)

- **Pattern**: Wilder's ATR uses an exponential moving average with `alpha = 1 / period` (not `span = period`). Using `df["tr"].rolling(period).mean()` computes a simple average ATR, which produces different values. If the scorer uses Wilder's EWM and the optimizer uses simple rolling (or vice versa), backtested parameter values are not comparable to live values and the CPCV-optimized `atr_period` cannot be trusted.
- **Prevention**: Standardize on one formula project-wide. The project standard is Wilder's: `tr.ewm(alpha=1/period, min_periods=period, adjust=False).mean()`. When adding any ATR computation, search for other ATR sites and verify they use the same formula.
- **Rule**: `ewm(alpha=1/period)` ≠ `rolling(period).mean()`. If both exist, the optimizer and scorer disagree on what ATR means.

## 73. VIX Penalty Test Pattern: Score Modifiers Can Break Unrelated Tests (v3.66.0)

- **Pattern**: When adding or modifying score modifiers (like VIX graduated penalty -10/-20), always grep tests for the VIX level that triggers the penalty (e.g. `vix_level=30`). Tests that assert rejection "for R:R" or other non-score reasons may now be rejected for score first if the penalty drops the effective score below threshold. Fix: bump test score so `score - penalty >= threshold`.
- **v3.66.0 bug**: v3.63.0 added VIX graduated penalty (-10 at VIX>=25, -20 at VIX>=30). 4 tests in 2 files used `vix_level=30` with scores near the threshold. After the penalty, effective score dropped below minimum → tests failed with "score too low" instead of the expected rejection reason. Tests had been passing for weeks because they were written before the VIX penalty existed.
- **Prevention**:
  - After adding ANY score modifier, run full test suite and check for "score" rejection messages in failures
  - `grep -r "vix_level=30\|vix_level=25\|vix_level=35" tests/` to find affected tests
  - Bump test scores by the maximum penalty amount so the modifier doesn't change which filter triggers first
  - General: When a test asserts a SPECIFIC rejection reason, ensure the test input passes ALL earlier filters. If a new filter is added upstream, tests asserting downstream rejections will break silently.
- **Rule**: Score modifiers are global — they affect every test that uses scores near thresholds. When adding a new modifier, the blast radius is ALL tests with scores in the `[threshold, threshold + max_penalty]` range.

## 77. TSE/HKEX Board Lot Minimum — 100 Shares (v3.68.0)

- **Pattern**: Japanese (.T) and Hong Kong (.HK) exchanges enforce a minimum board lot of 100 shares. Position sizer returns e.g. 37 shares, but exchange rejects any order < 100.
- **Prevention**: After calculating shares, check `is_board_lot_market(symbol)`. If true, round UP to 100: `shares = max(100, math.ceil(shares / 100) * 100)`. Then verify `100 * price <= max_position_value`. If 100 shares exceeds the max position value, cache the rejection for 24h (the price won't change enough to make it viable within one scan cycle).
- **v3.68.0 bug**: Scanner repeatedly attempted entry on 7203.T (Toyota, ~$25 USD) every 5-minute cycle, calculating 37 shares each time, getting rejected by sizing, wasting ~2s per attempt.
- **Rule**: Always check minimum lot size AFTER `int(shares)` but BEFORE submitting to IB. Board lot markets: `.T` (TSE, 100), `.HK` (HKEX, 100).

## 78. IB Error 201 = Stop Order Not Supported — Fall Back to Software Stops (v3.68.0)

- **Pattern**: IB Error 201 on a protective stop order means the contract does not support stop orders at the exchange level. The entry order filled, but the bracket stop was rejected.
- **Prevention**: In the error handler for protective stop placement, check for Error 201. If detected, set `bridge.orders.software_stop = True` and let the exit engine manage stops in software (same polling mechanism as spot crypto). Log at WARNING level.
- **v3.68.0 context**: Same root cause as spot crypto (Error 10292 for bracket orders) but different error code. Affects some international stock exchanges that don't support native stop orders.
- **Rule**: Any instrument that triggers Error 201 or 10292 on stop placement must fall back to software-managed stops. The position is unprotected if the daemon crashes — same trade-off as spot crypto.

## 79. Futures Protective Stops Need TIF=GTC, Not DAY (v3.68.0)

- **Pattern**: Futures/CFD protective stop orders placed with `TIF=DAY` expire at market close. If the position is held overnight (common for swing trading), it becomes unprotected until the next cycle places a new stop at market open.
- **Prevention**: Always use `TIF=GTC` (Good Till Cancelled) for protective stop orders on futures and CFDs. DAY is only appropriate for entry orders where you want automatic cancellation.
- **v3.68.0 bug**: MGC (Micro Gold) position held overnight had its protective stop expire at 17:00 ET (COMEX close). Position was unprotected from 17:00 to 18:00 (COMEX reopen). A gap move during that window would have been unmitigated.
- **Rule**: Entry orders = DAY or IOC. Protective stops = GTC. Trailing stop modifications preserve GTC.

## 80. Bimonthly Roll Cycle — COMEX MGC/SIL Only Trade Even Months (v3.68.0)

- **Pattern**: Most futures trade every month (`monthly`) or every quarter (`quarterly`). COMEX Micro Gold (MGC) and Silver (SIL) only trade even months: Feb, Apr, Jun, Aug, Oct, Dec.
- **Prevention**: Use `roll_cycle="bimonthly_even"` in the futures registry for MGC and SIL. The roll logic must skip odd months when calculating the next contract expiry. `get_next_expiry(bimonthly_even)` returns the next even month's expiry.
- **v3.68.0 bug**: MGC was configured as `monthly`, so the roll calculator generated a March contract (MGCJ26) which doesn't exist. IB rejected the contract qualification, and the scanner silently skipped MGC every cycle.
- **Rule**: When adding a new futures contract to the registry, verify its delivery/expiry months on the exchange website. Common patterns: `monthly` (most), `quarterly` (index futures), `bimonthly_even` (COMEX metals), `cbot_grain` (HKNUZ), `cbot_soybean` (FHKNQUX).

## 81. WQL/WMI Backslash Escape in Process Search (v3.70.0)

- **Pattern**: WQL (Windows Management Language) uses `\` as an escape character. Searching for a process like `scripts/serve_dashboard.py` with forward slashes fails because WQL interprets `\s` as an escape sequence instead of a literal path separator.
- **Example**: `scripts/serve_dashboard.py` becomes `scripts\serve_dashboard.py` (interpreted as `scripts[escaped-s]erve_dashboard.py`, invalid), causing process lookup to fail silently.
- **Prevention**: In WMI queries or process searches, always use the **basename only** (e.g., `serve_dashboard.py`) rather than a full path. This avoids the backslash escape issue entirely.
  ```python
  # CORRECT — search by basename, avoids WQL escaping issues
  for proc in wmi_obj.ExecQuery(f"select * from Win32_Process where name='{basename}'"):

  # WRONG — path with backslashes triggers escape sequences
  for proc in wmi_obj.ExecQuery(f"select * from Win32_Process where CommandLine like '%{script_path}%'"):
  ```
- **Rule**: Process searches via WMI/WQL must use basename only. Store the full path separately if needed for verification.

## 82. Telegram /signals R:R Display Must Use max(), Not min() (v3.70.0)

- **Pattern**: When a portfolio has different R:R thresholds for stocks vs crypto (e.g., `rr_stock=1.9`, `rr_crypto=1.7`), the `/signals` command displays the binding constraint. Using `min()` shows the crypto threshold while stocks are actually blocked at the higher value — misleading the user about what signals can enter.
- **Example**: HYBRID portfolio with `rr_stock=1.9` and `rr_crypto=1.7`. `/signals` displays `rr=1.7`. User sees a stock with `rr=1.8` and asks "why didn't this enter?" The answer is the stock threshold of 1.9, but the display only mentioned 1.7.
- **Prevention**: Always use `max(config.rr_stock, config.rr_crypto)` when displaying the "effective" or "minimum required" R:R to the user. This shows the most restrictive constraint.
  ```python
  # CORRECT — shows the binding constraint
  effective_rr = max(config.entry.rr_stock, config.entry.rr_crypto)
  f"Minimum R:R: {effective_rr:.2f}"

  # WRONG — misleads user about stock constraint
  effective_rr = min(config.entry.rr_stock, config.entry.rr_crypto)
  ```
- **Files affected**: `src/telegram/commands_market.py` (build `/signals` response), any CLI that displays effective entry criteria
- **Rule**: When multiple thresholds apply to one filter (stock-specific, crypto-specific), always display the most restrictive one (`max` for ≥ constraints, `min` for ≤ constraints). Document which category each signal belongs to so the user understands which threshold applies.

## 84. Heat Calculation Must Use trailing_stop, Not stop_loss (v3.75.0)

- **Pattern**: Portfolio heat calculation (risk-at-stop for all open positions) uses the original `stop_loss` price. But after entry, the stop is adjusted for breakeven shields (at +1% profit) and trailing adjustments (tightening tiers). Using stale `stop_loss` inflates heat by the difference between original stop and current trailing stop. A position with +2% profit and trailing stop at 0.5% distance shows 2.5% heat instead of 0.5% heat.
- **Impact**: Circuit breaker (6% heat threshold) triggers prematurely, blocking legitimate entries. Or worse, heat calculation shows inflated risk, causing trader to manually close profitable positions thinking the portfolio is over-hedged.
- **v3.75.0 bug**: MGC-FUT short at breakeven with trailing stop at 0.5% distance was reported as 12.6% heat (using original 2.5x ATR stop), preventing any new entries. Actual risk was 0.5%.
- **Prevention**: Use `pos.get("trailing_stop") or pos.get("stop_loss", 0)` when calculating portfolio heat. The position dict structure always has one of these fields — use the trailing stop if available (current effective stop after breakeven/tiered adjustments), fallback to original stop_loss only if no trailing stop has been set.
- **Files affected (6 locations)**:
  1. `src/ib_live/circuit_breaker.py` — `_calculate_portfolio_heat()` (after entry, during pre-checks)
  2. `src/paper_trading/entry_pipeline.py` — heat check for candidate position (before entry)
  3. `src/paper_trading/scanner.py` — heat display in signals output
  4. `src/telegram/commands_basic.py` or `commands_market.py` — `/positions` and `/status` heat display
  5. `scripts/serve_dashboard.py` — HTML dashboard position risk display
  6. `assets/app.js` — frontend JavaScript that computes heat client-side
- **Pattern**:
  ```python
  # CORRECT — use trailing stop (current effective stop)
  stop_price = pos.get("trailing_stop") or pos.get("stop_loss", 0)
  risk_at_stop = abs(entry_price - stop_price) * shares * direction_sign

  # WRONG — always uses original stop, inflates heat
  risk_at_stop = abs(entry_price - pos.get("stop_loss", 0)) * shares * direction_sign
  ```
- **Rule**: After ANY exit engine adjustment (breakeven shield, trailing tier tightening), the position's effective stop changes but `stop_loss` field remains stale. ALL heat calculations must use the current effective stop. This applies to both pre-entry circuit breaker checks and post-entry display/monitoring.

## 83. Silent Crash from Unprotected Main Loop Operations (v3.72.0)

- **Pattern**: In long-running daemons, ALL operations in the main loop must be wrapped in try/except — not just the main cycle. Auxiliary operations such as `cleanup_old_data()`, emergency halt checks, and shutdown handlers in `finally` blocks can all crash independently. If any crashes without a catch, the process dies with no traceback, no heartbeat update, and the watchdog may not detect it for up to 120s.
- **v3.72.0 bug**: Three unprotected paths in the daemon main loop:
  1. `cleanup_old_data()` called before the main try/except — an I/O error or unexpected state silently killed the process.
  2. Emergency halt check logic outside the guarded cycle block — a config read error propagated uncaught.
  3. `finally` block shutdown handler raised an exception — suppressed the real exit reason and left state files in mid-write.
- **Prevention**: Wrap every distinct operation in the main loop with its own try/except:
  ```python
  # CORRECT — each auxiliary operation is independently guarded
  try:
      cleanup_old_data()
  except Exception:
      logger.warning("cleanup_old_data failed", exc_info=True)

  try:
      run_main_cycle()
  except Exception:
      logger.error("Main cycle error", exc_info=True)

  # CORRECT — finally block is also guarded
  try:
      shutdown()
  except Exception:
      logger.warning("Shutdown handler failed", exc_info=True)

  # WRONG — single outer try/except leaves auxiliary ops unguarded
  try:
      cleanup_old_data()  # unprotected
      run_main_cycle()
  except Exception:
      logger.error("Cycle error", exc_info=True)
  ```
- **Also fixed**: Added a global `FATAL` catch at the outermost level of `main()` so any completely unexpected exception is logged with a full traceback before the process exits. Without it, some Python-level errors (e.g. `SystemExit` from a badly-caught signal) left no log entry.
- **Rule**: A daemon's liveness depends on its heartbeat being updated each cycle. Any uncaught exception anywhere in the loop body prevents the heartbeat write. Guard every top-level operation independently so one failing component cannot take down the entire process.

## 85. DTZ Cascade: tz-aware datetime.now() vs tz-naive State File Datetimes (v3.79.0)

- **Pattern**: Making `datetime.now()` tz-aware (`datetime.now(tz=UTC)`) for DTZ compliance causes comparison failures (`TypeError: can't compare offset-naive and offset-aware datetimes`) when comparing against datetimes loaded from state files. State files store ISO strings without timezone info, which deserialize as tz-naive.
- **v3.79.0 cascade**: DTZ linting required `datetime.now()` → `datetime.now(tz=UTC)` across 41 files (311 fixes). Each fix required normalization guards at comparison points in 8 production files + 15 test files.
- **Prevention**: At every datetime comparison site, normalize both sides:
  ```python
  # CORRECT — strip tz before comparing with state file timestamps
  now = datetime.now(tz=UTC).replace(tzinfo=None)
  if now > entry_time:  # entry_time from state file (tz-naive)

  # ALSO CORRECT — make state timestamp tz-aware before comparing
  entry_time_aware = entry_time.replace(tzinfo=UTC)
  if datetime.now(tz=UTC) > entry_time_aware:

  # WRONG — mixed comparison crashes at runtime
  if datetime.now(tz=UTC) > entry_time:  # TypeError
  ```
- **Rule**: When adding `tz=UTC` to any `datetime.now()` or `datetime.utcnow()` call, trace ALL comparison sites where the result is used. If the other operand comes from JSON/state deserialization, add a normalization guard. The DTZ fix is not complete until all downstream comparisons are patched.
- **Testing**: Run `pytest -x` after every DTZ change — the cascade is non-local and will surface as runtime TypeErrors.

## 86. Agent/Automated Code Output Must Be Verified to Compile (v3.79.0)

- **Pattern**: Automated code agents (linting fixers, refactoring agents) may add references without importing them. The code passes the agent's own validation (e.g., the linting rule is satisfied) but fails at runtime because a required import is missing.
- **v3.79.0 bug**: DTZ agent added `tz=UTC` to `datetime.now()` calls across 41 files but did NOT add `from datetime import UTC` (or `from datetime import timezone; UTC = timezone.utc`) imports. Code passed ruff DTZ checks but failed at runtime with `NameError: name 'UTC' is not defined`.
- **Prevention**:
  - After ANY automated code transformation, run `python -c "import module"` on every changed file to verify it compiles
  - Better: run `pytest -x` or `python -m py_compile <file>` as a post-step
  - For DTZ specifically: `from datetime import UTC` requires Python 3.11+. For 3.10 compat: `from datetime import timezone; UTC = timezone.utc`
- **Rule**: Automated refactoring tools fix what they're told to fix. They do NOT verify imports, type compatibility, or runtime behavior. Human verification (or a test suite) is mandatory after every automated batch change.

## 87. Commission Filter: Round-Trip Commission vs Position Value (v3.78.0)

- **Pattern**: New `check_commission_viable()` filter rejects entries where round-trip commission exceeds a threshold percentage of position value. This prevents micro-positions where fees dominate P&L.
- **Config**: `positions.commission_threshold_pct: 0.70` (v3.141.0: was 1.5; 0 = disabled)
- **Formula**: `round_trip_commission / position_value > threshold_pct / 100` → reject
- **Debugging**: If entries are blocked with reason "Commission X% > threshold Y%", check:
  - Is the position value too small? (min_position_value in config)
  - Is the commission model correct for the instrument type? (per-share vs percentage)
  - Is the threshold too tight? (v3.141.0: 0.70 is deliberately tight — it blocks EU stocks whose round-trip is ~1.02% of the $2,000 estimation basis; at 1.5 the gate passed every EU entry)
- **Rule**: Commission filter runs AFTER position sizing but BEFORE other entry checks. It uses estimated position value from `equity * max_position_pct`, not actual shares * price.

## 88. Auto-Blacklist State Persists in Portfolio State (v3.78.0)

- **Pattern**: `check_symbol_performance()` tracks per-symbol consecutive losses and cumulative P&L in the portfolio's `auto_blacklist` dict (persisted in `paper_trading_v4.json`). After 4 consecutive losses or -$100 cumulative loss, the symbol is blocked for 168 hours.
- **Config**: `auto_blacklist.enabled`, `consecutive_losses: 4`, `loss_threshold: -100`, `lookback_trades: 20`, `cooldown_hours: 168`
- **State format**: `portfolio.auto_blacklist[symbol] = {"blocked_until": "2026-02-28T12:00:00", "reason": "4 consecutive losses"}`
- **Debugging**: If a symbol is unexpectedly blocked:
  ```python
  import json

  state = json.loads(open("data/paper_trading_v4.json").read())
  for pf_name, pf in state.get("portfolios", {}).items():
      bl = pf.get("auto_blacklist", {})
      if bl:
          print(f"{pf_name}: {json.dumps(bl, indent=2)}")
  ```
- **Rule**: Auto-blacklist cooldowns survive daemon restarts (persisted). To manually unblock a symbol, edit the state file and remove its entry from `auto_blacklist`. Or wait for the cooldown to expire.

## 89. Fail-Close Principle: Entry Filter Except Blocks Must Return False (v3.81.0)

- **Pattern**: Entry filter functions wrapped in `try/except Exception` return `True` (allow entry) on exception. This is **fail-open** — any unexpected error silently bypasses the safety check, allowing entries that should have been blocked.
- **v3.81.0 audit**: Three fail-open `except` blocks found in `entry_pipeline.py`:
  1. `check_eod_entry_guard()` — exception allowed entries near market close (stale price risk)
  2. `check_sector_regime()` — exception skipped sector regime veto (enters during sector BEAR)
  3. `check_calendar_guard()` — exception allowed entries on holidays (no liquidity)
- **Prevention**: ALL entry filter `except` blocks must `return False` (deny entry). The only safe default for a broken guard is to block. If the guard is unavailable, the entry can be retried next cycle when the guard is healthy.
  ```python
  # CORRECT — fail-close (deny entry on error)
  def check_sector_regime(symbol: str, ...) -> bool:
      try:
          regime = get_sector_regime(symbol)
          return regime != "BEAR"
      except Exception:
          logger.warning("Sector regime check failed for %s", symbol, exc_info=True)
          return False  # block entry until check works

  # WRONG — fail-open (allow entry on error)
  def check_sector_regime(symbol: str, ...) -> bool:
      try:
          regime = get_sector_regime(symbol)
          return regime != "BEAR"
      except Exception:
          return True  # silently skips safety check
  ```
- **Exception to the rule**: Circuit breakers already follow fail-close (verified in audit). This pattern applies specifically to entry filters that were missed.
- **Rule**: When writing any boolean guard function for entry/exit pipelines, ask: "If this function is broken, is it safer to allow or deny?" For entry guards, the answer is always deny. For exit guards (e.g., EOD close), the answer is usually allow (close the position).

## 90. TOCTOU on PID and State Files: Always Use FileLock (v3.81.0)

- **Pattern**: Read-then-write sequences on shared files (PID files, state files) are vulnerable to TOCTOU (Time-of-Check-Time-of-Use) races when two processes operate concurrently. The read sees consistent state, but by the time the write occurs, another process has modified the file.
- **v3.81.0 audit**: Three TOCTOU vulnerabilities fixed:
  1. `daemon_watchdog.py` — Two watchdog instances could both pass the PID existence check and write their PID, creating dual-instance corruption.
  2. `paper_trader_v4.py --reset` — Deletes state file without acquiring FileLock. A running daemon's `save_state()` can race, leaving undefined state.
  3. `src/ib_live/state_manager.py` — `save_state()` reads existing state to preserve `initial_capital`, then writes. Read+write not under single lock — concurrent save could see a partial update.
- **Prevention**: Wrap ALL read+modify+write sequences in a single `FileLock` acquisition:
  ```python
  # CORRECT — single lock covers read+modify+write
  with FileLock(state_path + ".lock"):
      state = json.loads(Path(state_path).read_text())
      state["equity"] = new_equity
      Path(state_path).write_text(json.dumps(state))

  # WRONG — separate lock acquisitions (or no lock)
  state = safe_read_json(state_path)  # acquires+releases lock
  state["equity"] = new_equity
  safe_write_json(state_path, state)  # acquires+releases lock (TOCTOU gap!)
  ```
- **OneDrive amplifier**: OneDrive sync can introduce 100-500ms delays on file operations, widening the race window significantly on synced directories.
- **Rule**: Any code that reads a file to make a decision and then writes back must hold the lock for the entire duration. This is especially critical for daemon startup (PID files) and state management.

## 91. HTML Injection in Telegram: Always html.escape() User Input (v3.81.0)

- **Pattern**: Telegram bot replies using `parse_mode="HTML"` interpret HTML tags in the message text. If user-supplied text (symbol names, portfolio filters, error messages) is echoed back without escaping, a crafted input like `<b>bold</b>` or `<script>` can break message formatting or cause Telegram API errors.
- **v3.81.0 audit**: Four files fixed:
  1. `src/telegram/commands_actions.py` — `/close` reflected unsanitized `portfolio_filter` in HTML reply
  2. `src/telegram/commands_basic.py` — `handle_unknown` echoed raw user command in HTML
  3. `src/telegram/commands_market.py` — `/regime SYMBOL` reflected unsanitized symbol in error message
  4. `src/telegram/commands_market.py` — `/regime` error path reflected unsanitized symbol
- **Prevention**: Always wrap user-supplied text with `html.escape()` before including in HTML-mode replies:
  ```python
  import html

  # CORRECT — escaped user input
  await reply(f"Unknown command: <code>{html.escape(user_text)}</code>")

  # WRONG — raw user input in HTML context
  await reply(f"Unknown command: <code>{user_text}</code>")
  ```
- **Rule**: ANY string that originates from user input (message text, callback data, command arguments) must be escaped before inclusion in an HTML-mode Telegram message. Search for `parse_mode="HTML"` or `_safe_reply` calls where user text is interpolated.

## 92. NaN/Zero Price Propagation: Guard at Every Layer (v3.81.0)

- **Pattern**: NaN and zero prices can enter the pipeline from multiple sources (Yahoo returning NaN, IB timeout, stale cache, division by zero in indicators). IEEE 754 makes NaN comparisons return False, so guards like `if price <= 0` do NOT catch NaN. A single NaN price can propagate through scoring, sizing, entry, and corrupt equity calculations.
- **v3.81.0 audit**: Guards added in 6 files across the data flow:
  1. `src/signals/unified_scorer.py` — `if price <= 0 or math.isnan(price): return neutral_signal` before ATR fallback
  2. `src/paper_trading/entry_pipeline.py` — `math.isnan(entry_price)` added to entry guard
  3. `src/market_data/hybrid_fetcher.py` — NaN validation on returned DataFrames
  4. `src/market_data/live_fetcher.py` — NaN/zero validation on returned data
  5. `src/signals/indicators/core.py` — NaN guard on ATR calculation input
  6. `src/market_data/ohlcv_cache.py` — Validation after `pd.read_parquet()` for corrupt cache
- **Prevention**: Use explicit NaN checks at every boundary:
  ```python
  import math

  # CORRECT — catches both zero and NaN
  if price <= 0 or math.isnan(price):
      return None

  # WRONG — NaN passes this guard (NaN <= 0 is False)
  if price <= 0:
      return None

  # For DataFrames:
  if df["close"].isna().any() or (df["close"] <= 0).any():
      logger.warning("Invalid prices in data for %s", symbol)
      return None
  ```
- **Rule**: Defense-in-depth for price validity. Guard at data fetch, indicator calculation, signal scoring, AND entry pipeline. A single missing guard allows NaN to propagate to the next layer. The entry pipeline guard is the last line of defense but should never be the only one.

## 93. Path Traversal in Caches: Sanitize Symbol Names (v3.81.0)

- **Pattern**: Cache file paths constructed from symbol names (e.g., `cache_dir / f"{symbol}.parquet"`) are vulnerable to path traversal if the symbol contains `..`, `/`, or `\`. A crafted symbol like `../../etc/passwd` or `..\\..\\.env` could read or write outside the cache directory.
- **v3.81.0 audit**: Two files fixed:
  1. `src/market_data/ohlcv_cache.py` — `_cache_path()` sanitized `/`, `=`, `^` but not `\` or `..`
  2. `scripts/serve_dashboard.py` — Static file serving already had path traversal protection, but defense-in-depth added
- **Prevention**: Sanitize ALL path-unsafe characters and verify the resolved path:
  ```python
  import os

  # CORRECT — sanitize + verify containment
  safe_name = symbol.replace("/", "_").replace("\\", "_").replace("..", "_")
  cache_path = (cache_dir / f"{safe_name}.parquet").resolve()
  if not str(cache_path).startswith(str(cache_dir.resolve())):
      raise ValueError(f"Path traversal detected for symbol: {symbol}")

  # WRONG — incomplete sanitization
  safe_name = symbol.replace("/", "_")  # misses backslash and ..
  cache_path = cache_dir / f"{safe_name}.parquet"
  ```
- **Rule**: Any file path constructed from external input (symbol names, user commands, API responses) must be sanitized and verified. Even if the symbol registry is trusted, defense-in-depth protects against registry corruption or injection at other layers.

## 94. Pickle Safety: Always try/except and Delete Corrupt Cache (v3.81.0)

- **Pattern**: `pickle.load()` on cache files can raise various exceptions (corrupt data, truncated file, version mismatch) or, in adversarial scenarios, execute arbitrary code. Unhandled pickle errors crash the backtest or daemon.
- **v3.81.0 audit**: 8 `pickle.load()` call sites in backtests wrapped with safety:
  ```python
  # CORRECT — safe pickle loading with fallback
  try:
      with open(cache_path, "rb") as f:
          data = pickle.load(f)  # noqa: S301
  except (pickle.UnpicklingError, EOFError, ModuleNotFoundError, Exception):
      logger.warning("Corrupt cache %s, deleting", cache_path)
      cache_path.unlink(missing_ok=True)
      data = None  # fall through to recomputation

  # WRONG — unguarded pickle load
  with open(cache_path, "rb") as f:
      data = pickle.load(f)  # crashes on corrupt cache
  ```
- **Rule**: Every `pickle.load()` must be wrapped in `try/except`. On failure, delete the corrupt cache file and fall through to recomputation. Never let a corrupt cache file persist within its TTL window, or the same crash will repeat every cycle.
- **Long-term**: Consider migrating caches from pickle to parquet or JSON for safety and portability. Pickle files are not safe to share between machines or Python versions.

## 95. Nested FileLock Deadlock: Don't Double-Lock the Same Path (v3.81.0)

- **Pattern**: `safe_write_json()` internally acquires a `FileLock` on `path + ".lock"`. If caller code wraps `safe_write_json()` in its own `FileLock` on the same path, the inner lock blocks on the outer lock (deadlock on non-reentrant locks) or acquires a second lock instance (potential corruption on reentrant locks).
- **Prevention**: When you need to perform read+modify+write under a single lock, use raw file I/O inside the outer lock instead of calling `safe_write_json()`:
  ```python
  # CORRECT — raw I/O inside outer lock
  with FileLock(state_path + ".lock"):
      state = json.loads(Path(state_path).read_text())
      state["equity"] = new_equity
      # Write directly, don't call safe_write_json (it would double-lock)
      tmp = state_path + ".tmp"
      Path(tmp).write_text(json.dumps(state, indent=2))
      os.replace(tmp, state_path)

  # WRONG — nested lock on same path
  with FileLock(state_path + ".lock"):
      state = safe_read_json(state_path)  # acquires same lock again!
      state["equity"] = new_equity
      safe_write_json(state_path, state)  # acquires same lock again!
  ```
- **Rule**: Before wrapping any function call in a `FileLock`, check if that function already acquires the same lock internally. If so, use raw file operations inside the outer lock. `safe_read_json()` and `safe_write_json()` both acquire their own locks.

---

## 96. Ruff ARG002 Auto-Fix Breaks Keyword Arguments (v3.83.0)

- **Severity**: CRITICAL (silently prevents ALL position entries)
- **What happened**: Ruff's `ARG002` (unused method argument) flagged `df` in `enter_position()`. The auto-fix renamed `df` → `_df` (underscore prefix convention). However, the caller passed `df=...` as a keyword argument, which no longer matched the renamed parameter `_df`. This caused `TypeError: got an unexpected keyword argument 'df'` on every entry attempt across all 5 portfolios.
- **Detection**: Zero new entries for hours despite strong signals. Error visible in `logs/paper_trader_v4.log` but swallowed by generic `except Exception` in the main loop.
- **Fix**: Renamed `_df` back to `df` and added `# noqa: ARG002` to suppress the lint warning.
- **Rule**: **NEVER auto-rename public method parameters** to suppress ARG002. If a parameter is part of the method's public interface (called with keyword args), use `# noqa: ARG002` instead. The underscore prefix convention (`_param`) is only safe for truly internal parameters never passed by name.
- **Prevention**: After any ruff auto-fix session, search for renamed parameters: `git diff | grep "^[-+].*_\w\+:.*="` and verify no callers use the old name as a keyword argument.

---

## 97. Pre-Commit Hooks Must Not Auto-Modify Files (v3.83.0)

- **Pattern**: Pre-commit hooks that auto-modify files (e.g., `ruff format` without `--check`) always cause "files were modified by this hook" failures. The hook reformats staged files in-place, making them differ from the staged version, so git rejects the commit. This forces a re-stage + re-commit dance on every commit attempt.
- **What happened**: `.pre-commit-config.yaml` ran `ruff format` (which rewrites files) as a pre-commit hook. Every commit with formatting changes failed on the first attempt because the hook modified the files after they were staged.
- **Fix**: Changed `ruff format` to `ruff format --check` in `.pre-commit-config.yaml`. The `--check` flag makes the hook verify-only: it exits non-zero if formatting is wrong but never modifies files.
- **Rule**: **Pre-commit hooks must be read-only validators, not auto-fixers.** Run formatters (`ruff format`, `black`, `prettier`) BEFORE `git add`, not during commit. The pre-commit hook should only verify that formatting is correct.
- **Prevention**:
  ```yaml
  # CORRECT — verify-only (exits non-zero if unformatted)
  - repo: local
    hooks:
      - id: ruff-format
        entry: ruff format --check
        language: system

  # WRONG — auto-modifies staged files, causes commit failure
  - repo: local
    hooks:
      - id: ruff-format
        entry: ruff format
        language: system
  ```
- **Workflow**: Format first, then stage and commit:
  ```bash
  ruff format <files>       # Fix formatting
  git add <files>           # Stage formatted files
  git commit -m "message"   # Hook verifies with --check (no modification)
  ```

---

## 98. Telegram Equity Double-Counted Unrealized P&L (v3.84.0)

- **Pattern**: `_calc_portfolio_stats()` treated `state_total_pnl` as "realized only" and added fresh live unrealized on top. But `state_total_pnl = equity(stale) - initial`, which already includes unrealized at last-save prices. Result: equity inflated by the stale unrealized amount (double-counting).
- **Fix**: Compute equity directly as `cash + position_value(live)` (same formula used by dashboard and `portfolio.get_equity()`). Derive realized algebraically: `realized = total_pnl + fees - unrealized`.
- **Rule**: Any code computing equity MUST use `cash + position_value`. Never derive equity from `state_total_pnl` which includes stale position values. This supersedes pattern #58 which used `initial_capital + total_pnl` — that formula still depended on the stale `total_pnl` aggregate.
- **Prevention**: When reviewing equity calculations, verify the formula traces back to `cash` (a concrete ledger value) plus live-priced positions, not to any pre-aggregated P&L field from the state file.

---

## 99. LSE GBP vs GBp Denomination — UCITS ETFs (v3.85.0)

- **Pattern**: Most `.L` stocks (LSE) trade in GBp (pence), so their `fx_rate` is ~0.0127 (pence-to-USD). But UCITS ETFs like IBTM.L and VWRL.L trade in GBP pounds on both Yahoo and IB. Using the pence fx_rate (0.0127) instead of the pounds fx_rate (1.27) causes position sizing to be 100x too small and P&L calculations to show massive phantom losses.
- **Severity**: CRITICAL — caused $-27,744 phantom loss in IB Live state, corrupting portfolio equity.
- **Detection**: When adding new `.L` symbols, check Yahoo's `fast_info.currency` field. If it says `'GBP'` (not `'GBp'`), the symbol trades in pounds and needs `fx_rate=1.27`, not `fx_rate=0.0127`.
- **Examples**:
  ```python
  # GBp pence stocks (most .L symbols) — fx_rate ~0.0127
  # HSBA.L, SHEL.L, AZN.L → currency="GBp" → fx_rate = 0.0127

  # GBP pounds stocks (UCITS ETFs) — fx_rate ~1.27
  # IBTM.L, VWRL.L → currency="GBP" → fx_rate = 1.27
  ```
- **Fix**: Set correct `fx_rate` in `symbol_registry.json`. Do NOT use `* 100` hacks in reconciliation or P&L code to compensate for wrong fx_rate.
- **Rule**: Always verify the denomination (GBP vs GBp) before setting fx_rate for any `.L` symbol. The 100x difference between pounds and pence will silently corrupt all P&L and sizing calculations.
- **Related**: Bug #6 (currency conversion), Bug #66 (IB GBP vs GBp import mismatch).

## 100. Cent-Quoted Futures Multiplier (v3.86.0)

- **Pattern**: CBOT grains (ZC/ZW/ZS), ICE softs (CT/KC/SB), and CME livestock (HE/LE) are quoted in **cents** on Yahoo (not dollars). The registry `multiplier` must be the "point value" (contract_size / 100), NOT the raw contract size. Example: Corn (ZC) = 5,000 bushels but Yahoo quotes 440 cents/bu, so multiplier must be 50 (= $50 per 1-cent move), not 5,000. Using the raw contract size gives **100x wrong P&L**, which cascades: inflated equity -> oversized subsequent entries -> phantom profits -> corrupted `peak_equity` ratchet.
- **Severity**: CRITICAL — 100x P&L error cascades into sizing, circuit breakers, and equity tracking corruption. Identical cascade pattern to Bug #99 (GBP/GBp 100x mismatch).
- **Detection**: Sanity-check `price * multiplier` for any futures symbol. The result should give a reasonable per-contract notional:
  ```python
  # CORRECT (cent-quoted, multiplier = point value)
  # Corn:  440 (cents) * 50 = $22,000 notional  ✓
  # Wheat: 550 (cents) * 50 = $27,500 notional  ✓
  # Cotton: 80 (cents) * 500 = $40,000 notional  ✓
  # Hogs:  90 (cents) * 400 = $36,000 notional  ✓

  # WRONG (cent-quoted, multiplier = contract size)
  # Corn:  440 (cents) * 5000 = $2,200,000 notional  ✗ (100x too high)
  ```
- **Affected symbols** (cent-quoted on Yahoo — multiplier = contract_size / 100):
  - CBOT grains: ZC (corn, 50), ZW (wheat, 50), ZS (soybeans, 50)
  - ICE softs: CT (cotton, 500), KC (coffee, 375), SB (sugar, 1120)
  - CME livestock: HE (lean hogs, 400), LE (live cattle, 400)
- **NOT affected** (dollar-quoted on Yahoo — multiplier = contract_size):
  - Energy: CL, HO, NG, RB (dollar-quoted)
  - Metals: GC, SI, PL (dollar-quoted)
  - Indices: ES, NQ, YM, RTY (dollar-quoted)
  - Bonds: ZB, ZN, ZT, ZF (dollar-quoted)
  - Currencies: 6E, 6J, 6B, 6A (dollar-quoted)
- **Special case**: HG (copper) is cent-quoted on CME, but Yahoo converts to dollars, so multiplier = 25,000 (full contract size) is correct.
- **Rule**: When adding any futures symbol, verify whether Yahoo quotes in cents or dollars. If cents: `multiplier = contract_size / 100`. If dollars: `multiplier = contract_size`. Always validate with the `price * multiplier` sanity check.
- **Related**: Bug #18/#23 (futures margin-based sizing), Bug #71 (IB avgCost includes multiplier), Bug #99 (100x denomination mismatch pattern).

## 101. CBOT Grain Futures Market Hours Gap (v3.87.0)

- **Pattern**: CBOT grain futures (ZC/ZW/ZS) have two trading sessions with a **5h40m afternoon gap** (1:20-7:00 PM CT / 2:20-8:00 PM ET) and a **45min morning gap** (7:45-8:30 AM CT / 8:45-9:30 AM ET). The scanner blanket-exempted ALL futures from `is_market_open()` on the assumption "CME futures ~23h". This caused repeated order failures during closed hours (6+ attempts, PendingSubmit→cancel→retry loop).
- **Severity**: HIGH — creates noisy retry loops (6+ failed order attempts per scan cycle), wastes API rate limit, floods logs with PendingSubmit→cancel sequences, and can trigger IB rate-limiting or temporary bans.
- **Detection**: Look for repeated PendingSubmit→cancelled order patterns in `logs/ib_live_v4.log` during afternoon/evening hours:
  ```
  # Symptom: repeated failed orders for grain futures between 2:20-8:00 PM ET
  WARN  ZC-FUT order PendingSubmit → Cancelled (market closed)
  WARN  ZC-FUT order PendingSubmit → Cancelled (market closed)
  WARN  ZC-FUT order PendingSubmit → Cancelled (market closed)
  ```
- **Fix**: Added `CBOT_GRAIN` market hours entry in market hours config, fixed `is_market_open()` to check breaks in overnight sessions, and split the scanner exemption so futures go through exchange-specific hour checks instead of blanket bypass.
- **Rule**: When adding new futures, always verify individual exchange hours — don't assume all futures trade ~23h. CBOT grains have significant intraday gaps, and other exchanges (ICEEU, NYBOT) may have similar non-obvious session breaks. Check the exchange website for exact session times including breaks.
- **Related**: Bug #7 (market hours/timezone bugs), Bug #38 (CFD market hours must map to underlying), Bug #47 (CFD indices are NOT 24h), Bug #72 (EOD close retry loop on closed markets).

## 102. IB Tick Size Priority — Hardcoded Tables Over IB Cache (v3.87.0)

- **Pattern**: IB `reqMarketRule()` returns generic exchange-level tick rules that may be too fine for specific contracts. CBOT rule 151 returns 0.01 for all CBOT products, but ZC/ZW grain futures actually require 0.25 (quarter-cent). LSE rules can also be too fine for high-ADNT stocks. Using IB's rules directly causes Error 110 (order rejected for invalid tick size).
- **Root cause**: `get_tick_size()` checked IB tick cache (from `reqMarketRule()`) before hardcoded per-contract tables. IB's rules are generic per-exchange, not per-contract. The design priority was reversed: IB cache should only be a fallback for symbols not in hardcoded tables.
- **Severity**: MEDIUM — affects order placement reliability for grain futures and high-velocity LSE stocks. Not a data corruption issue, but causes repeated order rejections and requires manual intervention.
- **Detection**: Monitor logs for Error 110 patterns during order placement for grain futures or LSE stocks:
  ```
  ERROR  Order rejected: IB Error 110 "Reject: [IBKR] Invalid tick size"
  Symbol: ZC-FUT, Tick Size: 0.01, Should be: 0.25
  ```
- **Fix**: Hardcoded tables (futures, LSE, TSE, HK, KRX) now take priority over IB cache. Call order:
  1. Check hardcoded futures contract specs (if `get_tick_size()` has per-contract entry, use it)
  2. Check hardcoded exchange tables (LSE, TSE, HK, KRX)
  3. Fall back to IB cache (only for symbols not in hardcoded tables, e.g., EU MiFID II stocks on .MI, .MC, .PA, .DE)
  4. Fall back to default 0.01
- **Key insight**: Too-coarse ticks are SAFE (price is valid, just less precise). Too-fine ticks cause Error 110 (order rejected). Always err on the side of coarser ticks. Examples:
  ```python
  # CORRECT — coarse tick (safe)
  # Order with tick 0.25 on ZC-FUT (actually supports 0.25) → Accepted

  # WRONG — too-fine tick (Error 110)
  # Order with tick 0.01 on ZC-FUT (requires 0.25) → Rejected
  ```
- **Affected symbols** (require hardcoded tick priority):
  - CBOT grains: ZC (0.25), ZW (0.25), ZS (0.25)
  - ICE softs: CT (0.01), KC (0.05), SB (0.01)
  - CME livestock: HE (0.025), LE (0.025)
  - LSE high-liquidity stocks: HSBA, SHEL, BP, LLOY (verify with exchange documentation)
  - TSE, HK, KRX: Check exchange rules for stocks, not just default 0.01
- **Rule**: When adding new futures or exchange-specific symbols, verify tick sizes with the exchange (not IB) and add to hardcoded tables BEFORE relying on IB cache. For exchanges with variable tick sizes (e.g., LSE tiered tick), document the rule in the hardcoded table comment.
- **Related**: Bug #18 (futures margin-based sizing), Bug #43 (IB order field validation), Bug #37 (contract validation), Bug #70 (IB bracket order structure).

## 103. Stale Close Requests from OneDrive Sync Conflicts (v3.89.0)

**Pattern**: `data/close_requests.json` and `data/ib_close_requests.json` live in OneDrive. File sync conflicts can restore old file versions, causing already-processed close requests to reappear. This generates hundreds of "Manual close: AAPL not found" warnings every scan cycle.

**Root cause**: The paper trader reads close requests, processes them, then clears the file with `[]`. If OneDrive restores an older version between clears, requests reappear indefinitely.

**Fix**: Both `exit_pipeline.py` and `state_manager.py` now filter requests older than 1 hour using the `requested_at` timestamp. Stale requests are logged at INFO level and ignored.

**Prevention**:
- Close request files should always have a TTL/expiry mechanism
- Any file-based IPC in OneDrive-synced directories is vulnerable to sync conflicts
- Consider moving IPC files to a non-synced temp directory (future improvement)

## 104. Physical Delivery Futures roll_days (v3.90.0)

- **Pattern**: Futures with physical delivery have a **First Notice Day (FND)** typically 10-14 days before the last trading day. If `roll_days` is set to 5, the auto-roll logic triggers too late and the broker (IB) issues a forced liquidation warning or auto-closes the position at an unfavorable price.
- **Severity**: HIGH — IB forced liquidation warnings mean the broker will close the position automatically if not rolled. This can cause slippage, unexpected losses, and loss of trading privileges for repeated violations.
- **Affected symbols**: All physically-delivered futures need `roll_days: 15`:
  - **Grains (CBOT)**: ZW, ZC, ZS
  - **Metals (COMEX)**: GC, SI, HG, PL
  - **Energy (NYMEX)**: CL, NG, HO, RB
  - **Softs (NYBOT/ICE)**: CC, CT, KC, SB
  - **Meats (CME)**: HE, LE
  - **Treasuries (CBOT)**: ZB, ZN, ZF, ZT
- **Safe symbols** (cash-settled, keep `roll_days: 5`): ES, NQ, RTY, YM, VIX, NKD, all forex futures, all crypto futures.
- **Detection**: IB logs warning about First Notice Day or forced liquidation:
  ```
  WARN  ZW-FUT: Position will be liquidated — First Notice Day approaching
  ```
- **Fix**: Set `roll_days: 15` for all physically-delivered futures in **both** `data/symbol_registry.json` AND `src/core/futures_registry.py`. The registry is the source of truth, but `futures_registry.py` is still used by the generation script and must stay in sync.
- **Rule**: When adding new futures, check if the contract is physically delivered or cash-settled. Physically delivered → `roll_days: 15`. Cash-settled → `roll_days: 5`. When in doubt, use 15 (rolling early is safe; rolling late triggers forced liquidation).
- **Related**: Bug #18 (futures sizing is margin-based), Bug #80 (bimonthly roll cycle), Bug #101 (CBOT grain market hours).

## 105. Telegram /analyze Yahoo Ticker Translation (v3.90.0)

- **Pattern**: The `/analyze` Telegram command calls `LiveMarketFetcher` with internal symbol names (e.g., `AAPL`, `BTC-USD`, `ZC-FUT`). `LiveMarketFetcher` passes these directly to Yahoo Finance, but Yahoo uses different ticker formats (e.g., `BTC-USD` works but `ZC-FUT` does not — Yahoo expects `ZC=F`). Additionally, Yahoo does not support the `4h` interval — requesting it raises a `ValueError`.
- **Severity**: MEDIUM — `/analyze` silently returns empty or error results for futures, forex, and some international symbols. Not a data corruption issue, but makes the Telegram analysis command unreliable for non-stock instruments.
- **Root cause**: `HybridFetcher` (used by the scanner) already handles Yahoo ticker translation via `to_yahoo_ticker()` and resamples 1h data to 4h. But `cmd_analyze` in the Telegram daemon used `LiveMarketFetcher` directly without translation or interval adaptation.
- **Detection**: `/analyze ZC-FUT` returns "No data available" or a Python traceback in Telegram:
  ```
  /analyze ZC-FUT
  ❌ Error: No data returned for ZC-FUT
  # or
  ❌ Error: ValueError: '4h' is not a valid interval
  ```
- **Fix**:
  1. Translate internal symbols to Yahoo tickers using `to_yahoo_ticker()` from `src.core.symbol_registry` before calling `LiveMarketFetcher`.
  2. For 4h timeframe: fetch `1h` data from Yahoo and resample to 4h using standard OHLCV aggregation (`Open=first, High=max, Low=min, Close=last, Volume=sum`).
- **Code pattern**:
  ```python
  from src.core.symbol_registry import to_yahoo_ticker

  # WRONG — passes internal name directly
  data = fetcher.get_ohlcv(symbol, interval="4h")

  # CORRECT — translate first, then handle 4h via 1h resample
  yahoo_ticker = to_yahoo_ticker(symbol)
  data = fetcher.get_ohlcv(yahoo_ticker, interval="1h")
  data_4h = (
      data.resample("4h")
      .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
      .dropna()
  )
  ```
- **Rule**: Any code path that calls Yahoo Finance (directly or via `LiveMarketFetcher`) must use `to_yahoo_ticker()` for symbol translation. Only `HybridFetcher` handles this internally. All other callers must translate explicitly. Also, always check Yahoo's supported intervals — `4h` is not one of them; use `1h` + resample.
- **Related**: Bug #40 (PriceFetcher symbol translation), Bug #3 (DataFrame column case sensitivity), Bug #57 (SYMBOL_MARKET_MAP coverage).

---

## 106. Bracket Stop on Wrong Side of Entry — Immediate Fill (v3.91.0)

- **Pattern**: A LONG entry with `stop_loss >= entry_price` creates a bracket SELL STP that triggers immediately (IB triggers SELL STP when market ≤ stop price, and market is already below the stop). The position closes in seconds, and if the OrderMonitor doesn't mark CLOSING, the exit engine places a duplicate SELL creating a phantom SHORT.
- **Severity**: CRITICAL — Creates unintended SHORT positions that accumulate losses. BN.PA incident: 17-share phantom SHORT from $71.96 to unknown exit.
- **Root cause**: Stale signal `stop_loss` from a prior chart level (e.g., Feb 23 entry $78.39 used as stop for Feb 25 entry at $71.96). The scorer/signal generator doesn't validate stop vs entry direction.
- **Detection**: IB logs show bracket BUY fill followed by bracket SELL STP fill within seconds. Position goes flat, then exit engine places another SELL.
  ```
  09:33:56 BUY 17 BN.PA filled @ 71.96 EUR
  09:33:58 SELL STP 17 BN.PA filled @ 71.94 EUR  ← 2 seconds later!
  09:42:40 SELL 17 BN.PA MKT placed  ← duplicate, creates SHORT
  ```
- **Fix**: Validate stop direction before placing bracket:
  ```python
  if direction == "long" and stop_loss >= entry_price:
      return False  # Would trigger immediately
  if direction == "short" and stop_loss <= entry_price:
      return False  # Would trigger immediately
  ```
- **Rule**: ALWAYS validate that stop_loss is on the correct side of entry_price before placing any bracket/stop order. For LONG: stop < entry. For SHORT: stop > entry. This validation exists in both `entry_executor.py` (IB) and `entry_pipeline.py` (paper).
- **Related**: Bug #40 (stop fill replacement loop), Bug #13 (IB async order phantom), Bug #41 (CLOSING skip recovery).

## 107. OrderMonitor Must Fire Callback on Stop Fill — CLOSING State (v3.91.0)

- **Pattern**: When a stop order legitimately fills (hardware stop triggered on IB), the OrderMonitor detected "Filled" status but only untracked the order without firing the `on_orphaned` callback. The position stayed in "OPEN" state, so the exit engine's next cycle placed a duplicate close order on an already-flat position.
- **Severity**: CRITICAL — The exit engine SELL on a flat position creates an unintended SHORT. Combined with Bug #106, this is the second half of the BN.PA phantom SHORT incident.
- **Root cause**: OrderMonitor's `check_all()` had a code path for "Filled" that just untracked + continued (no callback). The orphan handler in `connection_manager.py` already had correct "Filled" handling (marks CLOSING, no replacement stop), but it was never called.
- **Fix**: OrderMonitor now adds filled orders to the `unhealthy` list with "Filled (stop {order_id})" reason, which fires `on_orphaned`. The handler:
  1. Marks `bridge.orders.state = "CLOSING"`
  2. Sets `bridge.orders.close_order_id = order_id`
  3. Clears `bridge.orders.sl_order_id = None`
  4. Saves state
  5. Untracks from monitor
- **Rule**: ALL stop status changes must flow through the `on_orphaned` callback. The callback dispatches based on reason string: "Filled" → mark CLOSING (no replacement), "Cancelled"/"Missing" → place replacement stop. Never silently untrack without callback.
- **Related**: Bug #106 (bracket stop wrong side), Bug #40 (replacement stop loop), Bug #41 (CLOSING skip recovery).

## 108. IB Heartbeat Stale During Long Scan Cycles (v3.91.0)

- **Pattern**: The IB Live main loop writes heartbeat only once at the end of each cycle. The scan (`_scan_and_enter()`) takes 8-9 minutes for 191 symbols, and `prequalify_contracts()` takes 3+ minutes for 420 symbols. During these long operations, the heartbeat ages past the 300s Telegram timeout, causing intermittent "⚫ IB off" that flips back to "🟢 IB" when the operation finishes.
- **Severity**: MEDIUM — False status display in Telegram `/status`. No data corruption or trading impact, but confusing for the operator and hides real outages.
- **Root cause**: Heartbeat written at one point in the main loop cycle. Long-running operations (scan, qualification) block the loop for minutes without any heartbeat refresh.
- **Detection**: Telegram `/status` alternates between "⚫ IB off" and "🟢 IB" every ~10 minutes while IB Live is actually running normally. Log shows continuous scan activity.
- **Fix**: Multiple heartbeat writes per cycle:
  1. Pre-scan heartbeat (before `_scan_and_enter()`)
  2. Mid-scan heartbeat (between batch fetch and scoring, via `heartbeat_fn` on `ScanContext`)
  3. Pre-qualification heartbeat (before `prequalify_contracts()`)
  4. Mid-qualification heartbeat (every 100 symbols, via `heartbeat_fn` callback)
  5. Post-scan heartbeat (existing, at end of loop)
- **Rule**: Any operation that blocks the main loop for >60 seconds must include periodic heartbeat writes. Pass a `heartbeat_fn` callback into long-running functions and call it at natural breakpoints (e.g., between phases, every N items in a loop).
- **Related**: Paper trader v3.89.0 had same bug (heartbeat timeout 360→900s + mid-cycle write). Bug #106 (OrderMonitor fill callback).

## 109. Forex(symbol=, currency=) Fails qualifyContracts (v3.92.0)

- **Pattern**: `connector.py` used `Forex(symbol="EUR", exchange="IDEALPRO", currency="USD")` for forex contracts. While this doesn't raise an AssertionError (unlike positional args in Bug #72), `qualifyContracts()` silently fails with Error 200. The `contract_mapper.py` (historical data path) already used the correct `Forex(pair="EURUSD")` API.
- **Severity**: HIGH — All 4 forex pairs (EURUSD/GBPUSD/USDJPY/AUDUSD) were permanently excluded from IB Live trading.
- **Root cause**: Two code paths for Forex contract creation existed: `contract_mapper.py` (correct, `pair=`) and `connector.py` (incorrect, `symbol=`+`currency=`). The `symbol`+`currency` kwarg approach creates a valid-looking Contract object but IB cannot resolve it during qualification.
- **Fix**: Changed `connector.py` to use `Forex(pair=f"{symbol}{currency}", exchange=exchange)` — same pattern as `contract_mapper.py`.
- **Rule**: For `ib_async.Forex()`, ALWAYS use the `pair` kwarg: `Forex(pair="EURUSD", exchange="IDEALPRO")`. Never use `symbol`+`currency` kwargs.
- **Related**: Bug #72 (Forex positional arg trap), updated #72 example to reflect correct fix.

## 110. NSE Stocks Restricted to Indian Residents (v3.92.0)

- **Pattern**: SEBI (Indian securities regulator) restricts direct NSE equity trading to Indian residents only. IBKR Ireland/UK/LLC accounts **cannot** trade .NS stocks — `qualifyContracts()` always returns Error 200.
- **Severity**: LOW (configuration, not code bug) — 10 .NS stocks were permanently unreachable.
- **Fix**: Removed all 10 .NS symbols from registry and watchlists. Replaced 4 with NYSE-traded ADRs: INFY, HDB (HDFC Bank), IBN (ICICI Bank), WIT (Wipro). 6 others (TCS, ITC, ADANIENT, IDEA, TMPV, RELIANCE) have no viable ADR.
- **Rule**: Before adding new international stocks, verify the exchange is accessible from the account's regulatory jurisdiction. Key restrictions: NSE (India-only), SSE/SZSE (China A-shares, restricted).
- **Related**: HK/TW/SG/UCITS ETF Error 200 is typically a trading permissions issue (fixable in Client Portal), NOT a regulatory restriction.

## 111. Insufficient Buying Power Not Cached — Infinite Retry Loop (v3.93.0)

- **Pattern**: `orders.py` `create_order()` catches `IBKRInsufficientFundsError` with a generic `except Exception` and returns `None`. The caller (`_place_and_retry()`) retries after 3s (pointless — buying power won't change in 3s), then `entry_executor` returns `False` without caching the rejection. The scanner has no cache entry, so it retries every 5-minute cycle. Result: 262 ERROR lines in 6 hours for IBJP225-CFD (Nikkei 225 CFD).
- **Severity**: MEDIUM — No incorrect trades, but 95% of IB Live errors were from this one symbol. Floods logs, wastes API calls.
- **Root cause**: `orders.py` generic `except Exception` swallowed `IBKRInsufficientFundsError`. The pre-check uses notional value (`price * quantity`) instead of margin cost for CFDs, so the buying power check is too strict.
- **Fix**: Let `IBKRInsufficientFundsError` propagate from `create_order()` through `_place_and_retry()`. `entry_executor` catches it, logs a SKIP decision, and caches the symbol in `entry_rejection_cache` (24h TTL). Scanner skips cached symbols.
- **Rule**: Specific exception types that indicate a persistent condition (insufficient funds, permissions, contract not found) must propagate to callers for caching. NEVER swallow them with generic `except Exception`. The pattern: `except SpecificError: raise` before `except Exception`.
- **Related**: Bug #13 (IB orders async), entry_rejection_cache pattern (Error 200, lot-size validation).

## 112. Event Loop Already Running on IB Reconnect (v3.99.0)

- **Pattern**: `_on_ib_reconnected()` callback calls `_prequalify_contracts()` → `qualifyContracts()` inside ib_async's `connectedEvent` handler. `qualifyContracts()` internally calls `loop.run_until_complete()`, but the event loop is already running (we're inside the `connectedEvent` callback chain). Result: ALL 386+ symbols fail with "This event loop is already running" on every reconnect. 0 symbols qualified → "No validated symbols to scan" → bot cannot trade after any disconnect.
- **Severity**: HIGH — Bot is completely non-functional after any IB Gateway restart until the process is restarted.
- **Root cause**: `connectedEvent` fires inside `ib.connect()` during its async synchronization phase. The callback `_on_ib_reconnected()` is called within this event loop context. ib_async's synchronous wrappers (`qualifyContracts`) use `loop.run_until_complete()` which cannot be called from within an already-running loop without `nest_asyncio`.
- **Why initial startup worked**: At startup, `on_connected_callback` is not set yet (lines 1028-1029 run AFTER `_connect_with_retry()` returns). The `connectedEvent` fires during `ib.connect()` but the callback is `None`.
- **Fix**: Deferred flag pattern — `_on_ib_reconnected()` sets `self._needs_requalify = True` instead of calling `_prequalify_contracts()` directly. The main loop (outside the event loop) checks this flag and runs qualification.
- **Rule**: NEVER call synchronous ib_async methods (`qualifyContracts`, `placeOrder`, etc.) from inside ib_async event callbacks (`connectedEvent`, `disconnectedEvent`, `errorEvent`). These callbacks run inside the asyncio event loop. Use deferred flags instead, same pattern as `_needs_reconnect`.
- **Related**: Bug #72 (`_on_error` reconnect crash — same root cause, same deferred-flag solution).

## 113. qualifyContracts Hangs Indefinitely When secdefil Down (v3.100.0)

- **Pattern**: `ib_async.IB.RequestTimeout` defaults to `0` (no timeout). `qualifyContracts()` calls `reqContractDetails()` which creates a Future without timeout. When IB's security definition server (`secdefil`) is disconnected (Error 2157), the request never gets a response and the Future never resolves. Each call hangs indefinitely. With ~386 symbols during startup qualification, the bot blocks completely — no scanning, no exit management, no heartbeat.
- **Severity**: HIGH — Bot completely blocked for hours. Positions unmanaged.
- **Root cause**: `Wrapper.startReq()` creates a bare `asyncio.Future()` without timeout. `IB._run()` passes `timeout=self.RequestTimeout` to `util.run()`, but `RequestTimeout=0` means no timeout.
- **When it triggers**: IB Gateway restart, secdefil outage (common overnight), or any period where `Error 2157` is active during startup.
- **Fix**: Set `self.ib.RequestTimeout = 10` after creating the IB object. Catch `asyncio.TimeoutError` in `create_contract()`. Progress logging every 50 symbols during qualification.
- **Rule**: Always set `RequestTimeout` to a non-zero value when creating `ib_async.IB()` objects. 10s is reasonable for contract qualification; increase for long operations.
- **Related**: Bug #112 (event loop crash prevented qualification from even starting).

## 114. IB primaryExchange by Country of Registration, Not Listing (v3.100.1)

- **Pattern**: IB's `primaryExchange` for cross-listed stocks is determined by the **country of company registration** (ISIN prefix), not where the stock trades. Dutch companies (NL ISIN) use `AEB` (Amsterdam), even if they trade on Euronext Milan (.MI). Italian companies (IT ISIN) use `BVME`. Example: Stellantis NV (NL00150001Q9) trades on Milan, Paris, and Amsterdam — `primaryExchange="BVME"` fails with Error 200, but `primaryExchange="AEB"` works. Same pattern: EXOR NV (NL) → AEB, ASML (NL) → AEB, Ferrari NV (NL) → BVME (exception: Ferrari's primary listing is Milan despite NL registration).
- **Severity**: MEDIUM — Symbol excluded from scanning/trading until fixed.
- **When it triggers**: Adding cross-listed stocks (multiple Euronext exchanges, same ticker + currency). SMART routing without `primaryExchange` fails due to ambiguity.
- **Fix**: Check the ISIN prefix and IB's Contract Information Center to determine the correct `primaryExchange`. Don't assume `.MI` → BVME for all stocks.
- **Rule**: For cross-listed European stocks, always verify `primaryExchange` via IB Contract Information Center (`pennies.interactivebrokers.com/cstools/contract_info/`). Country of registration matters more than trading venue.

## 115. Dashboard vs Telegram Sharpe Formula Mismatch (v3.100.2)

- **Pattern**: Dashboard JS `calcSharpe()` computed simple `mean/std` ratio without risk-free rate or annualization. Telegram used `calc_sharpe_ratio()` from `src/utils/trade_stats.py` with risk-free subtraction (5%/250) and `× √250` annualization. Result: dashboard Sharpe was ~15.8x lower than Telegram for identical data (e.g., 0.40 vs 6.22).
- **Severity**: MEDIUM — Misleading metrics, users see inconsistent numbers across views.
- **When it triggers**: Any time trades exist. The discrepancy is always present, not conditional.
- **Fix**: Aligned `calcSharpe()` in `app.js` to match Python's formula: `(mean - rfDaily) / std * sqrt(250)` with `pnl_pct / 100` conversion.
- **Rule**: Financial metric calculations must have ONE canonical implementation. If Python computes it server-side, send the pre-computed value. If computed client-side, the JS formula MUST mirror the Python formula exactly. Add a comment linking to the source function (e.g., `// Must match calc_sharpe_ratio() in src/utils/trade_stats.py`).

## 116. Notification Timestamps Displayed in UTC Instead of User Timezone (v3.100.7)

- **Pattern**: `format_notification_message()` for COOLING notifications used `dt.strftime("%H:%M")` on a UTC datetime without converting to the user's timezone (`Europe/Berlin`). The EXIT notification in the same file already had `astimezone(munich_tz)` conversion. Result: COOLING pause showed "12:30" when the actual local time was 13:30 (CET) or 14:30 (CEST).
- **Severity**: LOW — Display-only, but confusing when user sees a time that doesn't match their clock.
- **When it triggers**: Any COOLING notification during non-UTC hours. Always wrong except for users in UTC+0.
- **Fix**: Parse ISO datetime, localize to UTC if naive (`pytz.utc.localize(dt)`), then `dt.astimezone(munich_tz)` before `strftime`.
- **Rule**: Any `strftime()` for user-facing display MUST convert to `Europe/Berlin` first via `astimezone(munich_tz)`. Grep for `strftime` in notification/Telegram code to verify all paths convert. The EXIT notification is the reference pattern.
- **Related**: Bug #85 (DTZ cascade — tz-aware vs tz-naive), Bug #7 (Market Hours/Timezone Bugs).

## 117. /daily GROSS P&L Double-Counting Fees (v3.100.6)

- **Pattern**: `/daily` command computed `gross_pnl = trade.pnl + total_fees`, adding fees back to what it assumed was NET P&L. But `trade.pnl` is already GROSS — it is set in `exit_pipeline.py` (lines 139-141) as `(exit_price - entry_price) * shares * direction` without fee subtraction. Result: displayed "Real" (gross) P&L was inflated by the fee amount. Example: trade with GROSS $5.00 and $2.50 fees displayed as $7.50 gross / $5.00 net instead of correct $5.00 gross / $2.50 net.
- **Severity**: MEDIUM — Misleading daily P&L breakdown. Users see inflated gross figures.
- **When it triggers**: Every `/daily` command when trades have non-zero fees.
- **Fix**: `gross_pnl = trade.pnl` (already GROSS). Labels renamed from "Bruto/Neto" to "Real/Net" to match `/status` terminology.
- **Rule**: `Trade.pnl` is ALWAYS gross (before fees). To get NET: `trade.pnl - trade.entry_fee - trade.exit_fee`. Never add fees to `trade.pnl` — that double-counts. When in doubt, check `exit_pipeline.py` where `trade.pnl` is assigned.

## 118. CfdIndexScorer Double VIX Exposure (v3.102.0)

- **Pattern**: In `CfdIndexScorer` (`src/signals/cfd_scorer.py`), VIX z-score appears in **two** scoring stages: (1) `score_volatility()` applies VIX z-score × 17 → ±50 raw, weighted at 20% = ±10 net contribution; (2) `_apply_post_composition()` applies VIX z-score × 5 → ±15 additive (post-weighting). Total VIX influence on the composite score can reach **±25 points** out of ±100. This is intentional (volatility component = regime sensitivity, post-composition = macro direction shift), but future developers must be aware of the cumulative exposure.
- **Severity**: LOW — By design, but creates a hidden coupling. A VIX z-score of +2.5 contributes ~+25 points, which can single-handedly push a NEUTRAL signal to LONG or vice versa.
- **When it triggers**: Every `CfdIndexScorer.generate_signal()` call when VIX deviates >1σ from its 63-bar mean.
- **Rule**: Before adding any new VIX-dependent logic to CfdIndexScorer (or any scorer that feeds into it), audit total VIX influence across all scoring stages. The two current paths are `score_volatility()` (weight-scaled) and `_apply_post_composition()` (additive). Adding a third VIX path risks >33% of the score being driven by a single external indicator.

## 119. pymoo Callback Must Be Callable, Not notify() (v3.101.0)

- **Pattern**: `RestartOnStagnation` in `backtests/indicator_optimizer.py` is a standalone callback (not inheriting from `pymoo.core.callback.Callback`). pymoo's `minimize()` invokes the callback via `self.callback(self)` — i.e., it calls `__call__()` directly. If you inherit from `pymoo.core.callback.Callback`, the base class provides `__call__` → `notify()` delegation. But standalone callback classes (like `RestartOnStagnation`) MUST implement `__call__`, not `notify()`.
- **Severity**: HIGH — Using `notify()` instead of `__call__()` means the callback silently never fires. No error, no warning — the stagnation restart logic simply doesn't run, leading to premature convergence.
- **When it triggers**: When creating new pymoo callbacks or refactoring `RestartOnStagnation` to inherit from `pymoo.core.callback.Callback` without verifying the dispatch mechanism.
- **Fix**: Either (a) keep standalone class with `__call__(self, algorithm)`, or (b) inherit from `pymoo.core.callback.Callback` and override `notify(self)` (accessing `self.algorithm` via the base class property).
- **Rule**: Always verify pymoo callback dispatch: standalone = `__call__`, inheriting `Callback` = `notify()`. Test by adding a print/log inside the method and confirming it fires on generation 1.

## 120. pymoo Unevaluated Individuals Crash Survival Selection (v3.101.0)

- **Pattern**: When injecting new `Population` individuals into a pymoo algorithm (e.g., `RestartOnStagnation` merging random individuals into `algorithm.pop`), the new individuals MUST have `F` (objective values), `G` (constraints), and `CV` (constraint violation) arrays set. pymoo's survival selection concatenates `F` arrays from all individuals; unevaluated individuals have `F=None`, causing NumPy to raise `ValueError: could not broadcast input array from shape (N,2) into shape (N+M,2)` ("inhomogeneous shape").
- **Severity**: HIGH — Crashes the entire optimization run, typically after hours of computation when stagnation is first detected.
- **When it triggers**: Any time new individuals are created and merged into an existing population without evaluation. Common in restart/injection callbacks.
- **Fix**: Always evaluate before merging:
  ```python
  from pymoo.core.evaluator import Evaluator

  Evaluator().eval(algorithm.problem, new_pop)  # Sets F, G, CV
  algorithm.pop = Population.merge(survivors, new_pop)
  ```
- **Rule**: Never merge unevaluated `Population` objects into `algorithm.pop`. The `Evaluator().eval()` call is mandatory. This applies to any pymoo version — the survival operator always expects homogeneous `F` arrays.

## 121. Telegram Unsent Notification Flood Loop (v3.103.0)

- **Pattern**: When Telegram flood control hits (HTTP 429 / RetryAfter), `_send_with_retry` fails and the scheduler calls `persist_unsent_notification()` to save the message for retry. On the next 30-second check cycle, `get_unsent_notifications()` loads ALL persisted messages and retries them in a burst. If the flood control window has not expired, ALL messages fail again and are ALL re-persisted. This creates an amplifying loop: N unsent messages generate N flood errors per cycle, each re-persisted, forever.
- **Severity**: HIGH — 250 queued messages produced 3,901 flood errors in one day. Log files grow uncontrollably, Telegram rate limit never clears, and legitimate notifications are blocked.
- **When it triggers**: Any time many notifications queue up simultaneously (e.g., daemon restart with 5 portfolios x 10 positions = 50 status messages, or batch signal alerts during volatile market open).
- **Fix**: (1) Rate-limit unsent retries to max 3 per cycle with exponential backoff between retries. (2) Drop messages older than `_UNSENT_MAX_AGE_SECONDS` (1h) instead of retrying. (3) On RetryAfter, respect the `retry_after` field from the Telegram API response and skip ALL sends until that time elapses.
- **Rule**: Any retry-on-failure mechanism that re-persists failures for the same retry queue creates a potential infinite loop. Always cap retries per cycle AND enforce a cooldown that respects the upstream rate limit.

## 122. Config 4-File Sync Extends to ib_executor Section (v3.103.0)

- **Pattern**: The unified executor architecture added `ib_executor` as a new top-level section in `config.yaml` with 8 fields (enabled, host, port, client_id, bracket_order_timeout, contract_cache_ttl, use_native_trailing, dry_run) plus per-portfolio `executor: paper | ib | both` keys. All 4 config sync points must be updated:
  1. `config.yaml` — `ib_executor:` section + `executor:` per portfolio
  2. `src/config/dataclasses.py` — `IBExecutorConfig` frozen dataclass
  3. `src/config/loader.py` — `ib_executor` property + `_known_sections` set
  4. `src/core/trading_config.py` — `ib_executor_*` fields + `get_executor()` method + `_from_raw_dict()` parsing
- **Severity**: MEDIUM — Missing a sync point means the field silently falls back to its default value. For `ib_executor_enabled`, the default is `False`, so IB execution silently disables itself. For `dry_run`, the default is `False`, so a missing sync could cause real orders when dry-run was intended.
- **When it triggers**: Adding new fields to the `ib_executor` section or changing defaults.
- **Fix**: Follow the existing 4-file sync pattern (Bug #1). Search all 4 files for `ib_executor` before declaring a config change complete.
- **Rule**: The 4-file config sync rule (Bug #1) now covers `ib_executor` in addition to all other config sections. When adding ANY config field, grep all 4 files for the section name to verify consistency.

---

## Test Conventions

### Default Test Execution
- `pytest` (no args) runs only fast tests (`-m 'not slow'` via `pyproject.toml` addopts).
- **Full suite** (including slow tests): `pytest -m ""` — removes the marker filter.
- **Parallel execution**: `pytest -n auto` (requires `pytest-xdist`).

### `@pytest.mark.slow` Convention
- Any test that takes **>5 seconds** must be marked `@pytest.mark.slow`.
- Slow tests are skipped by default in CI and local development.
- Examples: CPCV optimization tests, full indicator optimizer runs, large parametrized sweeps.
- When adding new tests, time them first. If >5s, add the marker:
  ```python
  @pytest.mark.slow
  def test_full_optimization_run(): ...
  ```

### Bulk-Loop Test Pattern (for Parity/Validation Tests)
- When testing many items (e.g., 452 symbols in the registry), do NOT use `@pytest.mark.parametrize` with thousands of cases — it inflates collection time and test count.
- Instead, use the **bulk-loop pattern**: iterate all items inside a single test, collect failures in a list, and assert at the end:
  ```python
  def test_all_symbols_have_valid_currency():
      failures = []
      for symbol, entry in registry.items():
          if entry.currency not in VALID_CURRENCIES:
              failures.append(f"{symbol}: currency={entry.currency}")
      assert not failures, f"{len(failures)} failures:\n" + "\n".join(failures)
  ```
- This produces a single test that runs in <1s instead of 4,741 parametrized cases that take 30s+ to collect. On failure, the assertion message lists all failing items.

---

## Quick Checklist Before PR

- [ ] Function calls with 4+ args use keyword arguments?
- [ ] DataFrame columns accessed case-insensitively?
- [ ] All exceptions logged (not silently caught)?
- [ ] Currency conversion for international symbols?
- [ ] Cache TTL > max cycle time?
- [ ] Telegram messages truncated?
- [ ] Config YAML keys match Python `.get()` strings exactly (no singular/plural mismatch)?
- [ ] All constants from config.yaml?
- [ ] IB orders: `wait_for_fill()` before state mutation?
- [ ] New instrument type: watchlist + loader + `/signals` updated?
- [ ] Non-crypto IB orders: `int(shares)`?
- [ ] All `self.cash +=` paths in ib_live_v4.py check `margin_cost > 0`?
- [ ] IB Live `_calculate_position_size()` has branch for new instrument type?
- [ ] `_get_current_price()` returns USD (not local currency)?
- [ ] IB close order ID stored on bridge (`bridge.orders.close_order_id`)?
- [ ] Partial exit reduces `position.entry_commission` proportionally?
- [ ] Entry pipeline eod_exempt matches exit pipeline eod_exempt?
- [ ] `min_stop_distance` uses `stop_multiplier`, not hardcoded value?
- [ ] IB import: `avg_cost` converted via `get_price_in_usd()` before storage?
- [ ] Commission/slippage models receive USD prices (not local currency)?
- [ ] Live price override does NOT re-convert already-USD prices via `get_price_in_usd()`?
- [ ] Safety-critical checks (EOD close, circuit breakers) run BEFORE data fetch guards?
- [ ] IB `cashQty` rounded to 2 decimal places?
- [ ] CPCV param names match production config field names? (`tiered_tier1_pct` ≠ `tier1_profit_pct`)
- [ ] CFD indices NOT in `_eod_exempt` list? (CFDs follow underlying market hours, not 24h)
- [ ] Functions that receive prices document whether they expect USD or native currency?
- [ ] USD→native conversion uses `get_usd_to_native()` (not manual `price / fx_rate`)?
- [ ] Phantom removal cash restoration matches import deduction (margin vs notional)?
- [ ] Notification function signatures accept what callers actually send (keyword args)?
- [ ] Stop order "Filled" status fires `on_orphaned` callback with "Filled" reason (marks CLOSING, no replacement)?
- [ ] Entry stop_loss validated: LONG requires stop < entry, SHORT requires stop > entry?
- [ ] IB futures `avgCost` divided by multiplier before storing as `entry_price`?
- [ ] Board lot markets (.T, .HK): shares rounded UP to 100, then checked against max position value?
- [ ] IB protective stop orders use TIF=GTC (not DAY)?
- [ ] Futures registry `expiry_cycle` matches actual exchange delivery months (monthly/quarterly/bimonthly_even/cbot_grain/cbot_soybean)?
- [ ] IB Error 201 on stop placement triggers software-stop fallback?
- [ ] New slow tests (>5s) marked with `@pytest.mark.slow`?
- [ ] DTZ changes: all downstream datetime comparisons have tz normalization guards?
- [ ] Automated refactoring: verified all changed files compile (`python -m py_compile`)?
- [ ] New entry filter: wired into `_common_entry_checks()` in entry_filters.py?
- [ ] Commission filter: position value estimation uses correct sizing formula?
- [ ] Auto-blacklist state: serialized/deserialized correctly in state manager?
- [ ] Pre-commit hooks pass: `pre-commit run --all-files` (ruff, mypy, pyright, pytest)?
- [ ] Entry filter `except` blocks return `False` (fail-close), not `True` (fail-open)?
- [ ] PID/state file read+modify+write sequences wrapped in single `FileLock`?
- [ ] User-supplied text in Telegram HTML replies wrapped with `html.escape()`?
- [ ] Price guards check `math.isnan(price)` in addition to `price <= 0`?
- [ ] Cache file paths sanitized for `\`, `..`, `/` and verified to stay within expected directory?
- [ ] `pickle.load()` calls wrapped in `try/except` with corrupt cache deletion?
- [ ] No nested `FileLock` on the same path (don't call `safe_write_json` inside outer lock)?
- [ ] Equity calculations use `cash + position_value(live)`, not `state_total_pnl`-derived formulas?
- [ ] New `.L` symbols: checked Yahoo `fast_info.currency` — GBP (pounds, fx=1.27) vs GBp (pence, fx=0.0127)?
- [ ] User-facing `strftime()` calls convert to `Europe/Berlin` via `astimezone(munich_tz)` first?
- [ ] P&L display: `Trade.pnl` used as GROSS (never `trade.pnl + fees`)?
- [ ] New `ib_executor` config fields synced across all 4 files (config.yaml, dataclasses.py, loader.py, trading_config.py)?
- [ ] Notification retry mechanisms capped per cycle (no unbounded retry-persist loops)?
- [ ] Tests that write IPC/state files patch `PROJECT_ROOT` (or equivalent base path) to `tmp_path`?
- [ ] IB visibility: UI gates on "configured" (show historical data) vs "connected" (add live data), never hides entire section on disconnect?
- [ ] Adapter `is_connected` properties delegate to wrapped object's socket/status check, not just `is not None`?

## 123. Config vs TradingConfig — _cfg Has No get_executor() (v3.104.0)

- **Pattern**: `telegram_daemon.py` uses `_cfg` which is a `Config` instance (from `src/config/`), NOT a `TradingConfig` (from `src/core/trading_config.py`). `Config` is a frozen dataclass with `._raw` dict access. `TradingConfig` has convenience methods like `get_executor()`. Calling `_cfg.get_executor()` raises `AttributeError: 'Config' object has no attribute 'get_executor'`.
- **Severity**: HIGH — Blocked `/close ALL IB` and `/close SYM IB` in production (v3.103.1). Any IB close attempt crashed with error.
- **When it triggers**: When code in telegram modules (which use `Config`) tries to call methods that only exist on `TradingConfig` (used in paper_trader_v4 / ib_executor).
- **Fix**: Read executor config directly from `_cfg._raw`:
  ```python
  # WRONG — Config has no get_executor()
  executor = _cfg.get_executor(pname.upper())

  # CORRECT — read from raw YAML dict
  if pname == "max":
      executor = _cfg._raw.get("max", {}).get("executor", "paper")
  else:
      executor = _cfg._raw.get("entry", {}).get(pname, {}).get("executor", "paper")
  ```
- **Rule**: In telegram modules, always use `_cfg._raw` for ad-hoc config lookups. Only `paper_trader_v4.py` and `src/ib_live/` modules have access to `TradingConfig`.

## 124. IB Equity Metric Selection — net_liquidation vs gross_position_value (v3.107.0)

- **Pattern**: IB's `accountSummary()` exposes three metrics that all sound like "equity" but differ by up to 25x. Using the wrong one makes IB-tracked portfolios appear to have wildly different equity than paper portfolios:
  - `net_liquidation` (~$124K) = full IB account value (all cash + all open positions). Wrong: includes uninvested cash, not comparable to $10K paper portfolio allocations.
  - `abs(market_value)` (~$30K) = sum of absolute market values per position. Wrong: uses NOTIONAL for futures (e.g., MYM micro Dow ≈ $24K notional but only ≈$1K margin), inflating equity 10-30x for futures-heavy portfolios.
  - `gross_position_value` (~$5K) = IB's own margin-aware valuation. Correct: accounts for margin on futures, comparable to paper portfolio equity.
- **Severity**: HIGH — Using `net_liquidation` showed $124K IB equity vs $10K paper equity in Telegram `/status`, causing user confusion and incorrect risk calculations.
- **When it triggers**: Any time IB account summary is read for portfolio equity display or risk calculations in portfolios that hold futures or have large uninvested cash balances.
- **Fix**:
  ```python
  # WRONG — full account, not comparable to paper portfolio slice
  equity = account_summary.get("NetLiquidation", 0)

  # WRONG — futures notional inflates values 10-30x
  equity = sum(abs(pos.market_value) for pos in ib_positions)

  # CORRECT — margin-aware, comparable to paper equity
  equity = account_summary.get("GrossPositionValue", 0)
  ```
- **Rule**: Always use `gross_position_value` (IB tag: `"GrossPositionValue"`) from `accountSummary()` for IB equity display. Never use `net_liquidation` (full account) or `abs(market_value)` (futures notional inflation). When in doubt, cross-check against the paper portfolio equity for the same symbols.

## 125. Heartbeat Field Passthrough — Intermediate Repackagers Drop New Fields (v3.107.0)

- **Pattern**: When a new field is added to a shared data structure (e.g., the IB heartbeat JSON), ALL intermediate consumers that repackage the data must be updated. In v3.107.0, `account` was added to the IB heartbeat. `_check_ib_v4_heartbeat()` in `telegram_daemon.py` constructed a filtered dict containing only `{"status": ..., "dry_run": ..., "positions": ...}`, silently dropping `account`. The Dashboard read the heartbeat file directly and saw the new field correctly. Telegram commands read through `_check_ib_v4_heartbeat()` and fell back to the wrong equity calculation.
- **Severity**: HIGH — Caused Telegram `/status` to display incorrect IB equity (fell back to `net_liquidation` ≈ $124K) while the Dashboard showed the correct `gross_position_value` (≈ $5K). Data inconsistency across two UI surfaces from a single source.
- **When it triggers**: Whenever a field is added to a shared data structure that is consumed via intermediate wrapper/parser functions rather than directly. Intermediate functions that build explicit dicts (allowlists) silently drop any field not listed.
- **Fix**: Either (a) update the intermediate repackager to include the new field explicitly, or (b) use `**rest` / `dict(original)` spread to forward all fields and only override what is needed:
  ```python
  # WRONG — allowlist silently drops new fields
  return {"status": hb["status"], "dry_run": hb["dry_run"], "positions": hb["positions"]}

  # CORRECT — forward all fields, override only what changes
  return {**hb, "positions": _enrich_positions(hb["positions"])}
  ```
- **Rule**: When adding fields to shared data structures (heartbeats, state dicts, API responses), grep for ALL readers and verify they propagate the new field. Prefer spread (`{**original, "key": new_val}`) over explicit allowlist dicts in pass-through functions to avoid silent field loss.

## 72. ib_async.Forex() Positional Argument Trap (v3.82.0)

- **Pattern**: `ib_async.Forex(pair, exchange, symbol, currency)` — the first positional arg is `pair` (6-char string like "EURCHF"), NOT `symbol`. Calling `Forex("EUR", "IDEALPRO", "CHF")` maps pair="EUR" → `assert len(pair)==6` → AssertionError with empty message.
- **Severity**: HIGH — silently broke all 39 forex pairs in IB Live. The contract was never created, so `placeOrder()` received `None`, logged an empty error, and the order silently failed.
- **Examples**:
  ```python
  # WRONG — positional args (pair="EUR" fails the len(pair)==6 assertion)
  contract = Forex("EUR", "IDEALPRO", "CHF")  # AssertionError: (empty)

  # WRONG — keyword args with symbol+currency (Bug #109, still broken in connector.py until v3.92.0)
  contract = Forex(symbol="EUR", exchange="IDEALPRO", currency="USD")  # qualifyContracts fails!

  # CORRECT — use pair kwarg (contract_mapper.py already did this correctly)
  contract = Forex(pair="EURUSD", exchange="IDEALPRO")
  ```
- **Fix**: Use `Forex(pair="EURUSD", exchange="IDEALPRO")` — the `pair` kwarg is the correct API. The `symbol`+`currency` keyword approach also fails `qualifyContracts()` (discovered in Bug #109, v3.92.0).
- **Rule**: For `ib_async.Forex()`, ALWAYS use the `pair` kwarg. For `Stock()`, use keyword args: `Stock(symbol=..., exchange=..., currency=..., primaryExchange=...)`.
- **Related**: Bug #43 (IB order field assertion failures), Bug #37 (contract validation), Bug #109 (connector.py Forex fix).

## 126. portfolio() Contracts Missing Exchange for placeOrder (v3.107.1)

- **Pattern**: `ib.portfolio()` returns contracts with `primaryExchange` (where the instrument lists) populated, but `exchange` (routing destination) left empty. `placeOrder()` requires `exchange` to be set — without it, IB returns Error 321 "Orderbörse fehlt" (order exchange missing). Contracts from `portfolio()` cannot be passed directly to `placeOrder()` without first setting the routing exchange.
- **Severity**: HIGH — Orders silently fail with Error 321. IB logs the error, but if error handling is generic or incomplete, the order appears to succeed locally (fills state dict) while never reaching IB. Reconciliation mismatch → phantom positions.
- **When it triggers**: When reading positions from `ib.portfolio()` (done during startup reconciliation or heartbeat updates) and immediately using those contracts for `placeOrder()` calls (e.g., closing positions from portfolio data).
- **Examples**:
  ```python
  # WRONG — contract from portfolio() has empty exchange field
  positions = ib.portfolio()
  for pos in positions:
      contract = pos.contract  # exchange="" (empty)
      ib.placeOrder(contract, sell_order)  # Error 321: Orderbörse fehlt

  # CORRECT — set exchange before placeOrder
  for pos in positions:
      contract = pos.contract
      if contract.secType in ["STK", "OPT"]:
          contract.exchange = "SMART"  # IB smart routing
      else:  # FUT, CASH, CFD
          contract.exchange = contract.primaryExchange  # Use listing exchange
      ib.placeOrder(contract, sell_order)  # OK
  ```
- **Rule**: After reading contracts from `ib.portfolio()`, ALWAYS set `contract.exchange` before passing to `placeOrder()`. For stocks/ETFs/options, use "SMART" routing. For futures/forex/CFDs, use the `primaryExchange` value (if available) or the known exchange from symbol_registry.
- **Related**: Bug #43 (IB order field assertion), Bug #72 (Forex API), reconciler.py startup position handling

## 127. Test File I/O Isolation — IPC Files Must Use tmp_path (v3.108.0)

- **Pattern**: Tests that exercise code paths which write IPC files (e.g., `ib_close_requests.json`, `close_requests.json`) write to the **real** `data/` directory unless the base path is patched. On paper_trader restart (or while the daemon is running), `_process_ib_close_requests()` reads those files, finds phantom symbol entries written by tests, and sends spurious Telegram notifications like "IB CLOSE AAPL: FAIL".
- **Severity**: HIGH — Phantom close requests pollute live trading state. With OneDrive sync, the corrupted file can persist across machine reboots and survive process restarts.
- **Incident**: `test_cmd_close_single_ib` and `test_cmd_close_all_ib` in `tests/test_ib_heartbeat_positions.py` wrote AAPL and NVDA entries to the real `data/ib_close_requests.json`. After the test suite finished, a paper_trader restart read those entries and broadcast "IB CLOSE AAPL: FAIL" to Telegram.
- **Root cause**: `src/telegram/commands_actions.py` uses a module-level `PROJECT_ROOT` constant to build IPC file paths. Tests do not patch `PROJECT_ROOT`, so all file writes land in the real data directory.
- **Fix**: Patch `PROJECT_ROOT` in each test that triggers IPC file writes:
  ```python
  # CORRECT — redirects all IPC file writes to isolated tmp directory
  def test_cmd_close_single_ib(tmp_path):
      with patch("src.telegram.commands_actions.PROJECT_ROOT", tmp_path):
          # now ib_close_requests.json is written to tmp_path, not data/
          ...


  # WRONG — writes to real data/ib_close_requests.json
  def test_cmd_close_single_ib(): ...  # no path patch, IPC file goes to production data directory
  ```
- **Rule**: Any test that exercises a code path which **writes files** must patch the base path constant to `tmp_path`. Apply this proactively when writing tests for: `commands_actions.py` (`/close`), `exit_pipeline.py` (close requests), state managers, and any other module that constructs file paths from `PROJECT_ROOT` or similar constants.
- **Prevention**: When reviewing new tests, search for file-writing code paths in the function under test. If found, confirm a path patch is present. The pattern to look for: `PROJECT_ROOT / "data" / "*.json"` — any such construction in production code must be patchable in tests.

## 128. IB Cash Formula Must Include Realized P&L and Fees (v3.108.0)

- **Pattern**: IB portfolio cash was computed as `initial_capital - open_position_cost`, ignoring closed-trade realized P&L and fees. This creates an impossible state: with 0 open positions and realized losses, cash equals `$10,000` while equity shows `$8,700` (since equity includes realized losses). Cash > equity is arithmetically impossible and signals a formula error.
- **Severity**: HIGH — Incorrect cash misleads the portfolio heat check (too much apparent free cash → allows oversized entries), the `/status` display (shows wrong "free cash"), and any circuit breaker that relies on cash as a liquidity proxy.
- **Affected files**: Both `src/telegram/commands_basic.py` (Telegram `/status` IB column) and `scripts/serve_dashboard.py` (dashboard IB equity panel) used the same broken formula.
- **Correct formula**:
  ```python
  # WRONG — ignores realized P&L and fees
  cash = initial_capital - sum(pos["cost"] for pos in open_positions)

  # CORRECT — mirrors paper executor cash ledger
  realized = sum(t.get("pnl", 0) for t in closed_trades)
  fees = sum(t.get("fees", 0) for t in closed_trades)
  open_cost = sum(pos.get("cost", 0) for pos in open_positions)
  cash = initial_capital + realized - fees - open_cost
  ```
- **Invariant to enforce**: `cash + position_value == equity` at all times. If this does not hold after computing cash, the formula is wrong.
- **Rule**: IB cash is a ledger value. Start with `initial_capital`, add realized P&L, subtract fees, subtract the capital currently locked in open positions. Never derive cash purely from open positions without accounting for the history of realized trades. The paper executor's `exit_pipeline.py` is the reference — IB display code must produce an identical cash figure given the same trade history.
- **Related**: Bug #98 (equity double-counted unrealized P&L), Bug #31 (margin instrument equity formula), Bug #58 (Telegram equity must use live P&L).

## 129. IB Column Visibility Gate: Connected State, Not Position Count (v3.108.0)

- **Pattern**: Telegram `/status` gated the IB column on `if ib_positions_raw:` — the column was hidden entirely when IB had 0 open positions. This caused equity, cash, realized P&L, and connection status to disappear from the display the moment the last IB position closed, even though IB was still connected and actively tracking the portfolio.
- **Severity**: MEDIUM — Users lose visibility into IB account state (equity, realized P&L, connection health) precisely after exiting all positions, which is when the realized P&L summary is most relevant. Also masks the case where IB is connected but positions were missed (reconciliation gap).
- **Root cause**: Conflated "has positions" with "is connected". An empty position list is a valid and common IB state (fully flat portfolio, between trades).
- **Fix**: Gate the IB column on `if ib_connected:` (derived from heartbeat freshness or explicit connection flag), not on position count. Operations on an empty list (`sum([])`, `len([])`, `for x in []`) are always safe no-ops:
  ```python
  # WRONG — hides IB column when position list is empty
  if ib_positions_raw:
      rows.append(build_ib_column(ib_positions_raw))

  # CORRECT — shows IB column whenever IB is connected
  if ib_connected:
      rows.append(build_ib_column(ib_positions_raw))  # safe even if ib_positions_raw == []
  ```
- **Rule**: UI visibility gates must reflect **connection state**, not **data emptiness**. An empty result set is valid data — hiding the column on empty data breaks the display for legitimate states (flat portfolio, post-trade summary). Reserve hiding for truly disconnected / unavailable services.
- **Related**: Bug #124 (IB equity metric selection), Bug #125 (heartbeat field passthrough).

## 130. IBExecutor.is_connected Checked Object Existence, Not Socket State (v3.109.0)

- **Pattern**: `IBExecutor.is_connected` was implemented as `return self._connector is not None` — a simple null check on the wrapper object. Since `_connector` is assigned during `__init__`, this returned `True` permanently after construction, even when the IB TCP socket had been down for hours. Heartbeat was silently reporting `connected: true` the entire time, masking connectivity failures from the dashboard, Telegram `/status`, and the reconciler.
- **Severity**: HIGH — False `connected: true` in heartbeat makes all downstream consumers (dashboard, Telegram, monitoring scripts) believe IB is online. No alerts fire for disconnection. The reconciler skips requalification because it thinks the connection is healthy. Positions can drift unreconciled indefinitely.
- **Root cause**: Adapter pattern shortcut — checking whether the adapter *has* a reference to the wrapped object instead of *asking* the wrapped object its actual state.
- **Fix**: Delegate to the connector's own connection check, which inspects the actual TCP socket state:
  ```python
  # WRONG — always True after __init__
  @property
  def is_connected(self) -> bool:
      return self._connector is not None


  # CORRECT — delegates to wrapped object's socket-level check
  @property
  def is_connected(self) -> bool:
      return self._connector is not None and self._connector.is_connected()
  ```
- **Rule**: Adapter/wrapper properties that report connection state MUST delegate to the wrapped object's own status method, never just check wrapper-level field existence. The wrapper existing says nothing about the underlying resource's liveness. This applies to any adapter pattern: database connections, API clients, message queues.
- **Detection**: Search for `is not None` patterns in `is_connected` properties. If the property doesn't call through to the wrapped object, it is likely a false-positive bug.
- **Related**: Bug #124 (IB equity metric selection), Bug #125 (heartbeat field passthrough), Bug #129 (IB column visibility gate).

## 131. "Connected" Gate Hiding Configured-but-Offline Features (v3.109.0)

- **Pattern**: Telegram `/status`, dashboard API, and the equity curve JS all used `connected == True` as the gate to SHOW the IB column/portfolio. When IB disconnected (or Bug #130 reported false disconnection), the entire IB section disappeared — losing historical trade data, equity curve, win rate, and realized P&L from view. The data still existed in state files, but the UI hid it.
- **Severity**: MEDIUM — Historical IB data (closed trades, realized P&L, equity curve) is valuable whether or not IB is currently connected. Hiding the entire section on disconnect means users lose visibility into their IB portfolio precisely when they most need it (investigating why IB went offline, reviewing last trades before disconnect).
- **Root cause**: Conflated two distinct concepts: "IB is configured for this deployment" vs "IB TCP socket is alive right now". Used a single boolean `connected` for both, then gated all UI rendering on it.
- **Fix**: Separate "configured" from "connected" in all consumers:
  ```python
  # WRONG — hides all IB data when socket is down
  if ib_data.get("connected"):
      show_ib_column(ib_data)

  # CORRECT — show IB section if configured, annotate live status
  ib_configured = "ib_executor" in heartbeat  # or ib_data is not None
  if ib_configured:
      show_ib_column(ib_data, connected=ib_data.get("connected", False))
      # "connected" only controls: live positions, unrealized P&L, real-time equity
      # Always show: historical trades, realized P&L, equity curve, win rate
  ```
- **Same bug in 3 files**: `src/telegram/commands_basic.py`, `scripts/serve_dashboard.py`, and `scripts/dashboard_static/app.js` all had the same `connected`-gated rendering. When fixing visibility logic, always grep for the pattern across ALL consumers — if one file had the bug, the others likely do too.
- **Rule**: "Configured" means always show with historical data. "Connected" means additionally show live data (open positions, unrealized P&L, real-time price updates). Never hide an entire feature section based on transient connection state. The UI should degrade gracefully: show what is available, annotate what is stale or unavailable.
- **Related**: Bug #129 (IB column gated on position count), Bug #130 (false `connected` from adapter null check), Bug #124 (IB equity metric selection).

## 132. EOD Check Must Respect Overnight Session Flag (v3.110.0)

- **Pattern**: `should_close_for_eod()` used a naive `if t >= close_time: return True` fallback that assumed daytime sessions. For overnight markets (CME, FOREX, CBOT, NYMEX, COMEX, CFE, ICEEU, NYBOT) where `open_time > close_time` (e.g., 18:00→17:00 ET), any time after 17:00 was flagged as "Market closed" even though the market was in its active overnight session. This blocked 84 of 102 signals with `~~~~~` (cool/EOD) in `/signals` and rejected real entries in `entry_pipeline.py`.
- **Severity**: HIGH — False EOD detection blocked ALL entries for futures, forex, and CFDs during active trading hours. Every 5-minute scan cycle marked these instruments as closed.
- **Root cause**: `is_market_open()` (line 665) correctly used `in_session = (t >= open_time) or (t < close_time)` for overnight markets, but `should_close_for_eod()` was written later without the same overnight logic. Classic case of duplicated time-of-day check missing a constraint the original had.
- **Fix**: Check `market_hours.overnight` before the close/EOD window logic:
  ```python
  if market_hours.overnight:
      in_session = (t >= market_hours.open_time) or (t < close_time)
      if not in_session:
          return True, f"Market closed ({market})"
      # EOD window only in pre-close part of session (t < close_time)
      if t < close_time and eod_start <= t:
          return True, f"{market} closes {close_time_str}"
      return False, "Market open"
  ```
- **Rule**: Any function that compares current time against `close_time` MUST check `market_hours.overnight` first. Overnight sessions wrap midnight — `t >= close_time` means "past close" for daytime markets but "mid-session" for overnight ones. When adding new time-of-day checks, always look at how `is_market_open()` handles the same market.

## 133. Persist State After Each Entry, Not Just Cycle End (v3.110.1)

- **Pattern**: `save_state()` only ran at the end of the scan cycle (~5-10 min). If the process was killed mid-scan (watchdog timeout, crash, battery loss), all entries made during that cycle were lost from disk. On restart, the bot loaded stale state and re-entered the same symbols — creating duplicate positions and confusing `/status` (positions missing until next `save_state()`).
- **Severity**: HIGH — Duplicate entries risk double exposure. Missing positions in `/status` cause operator confusion and incorrect manual closes.
- **Root cause**: `save_state()` was at the end of `run_cycle()` (line ~927), but entries happened in a loop above (line ~872). A 4+ hour hang during scan meant entries at 02:57 UTC never persisted — watchdog killed at ~06:10 UTC, restart entered MET-FUT again.
- **Fix**: Add `self.save_state()` immediately after each successful entry, before IB dispatch:
  ```python
  if entered:
      pf_cycle.append(symbol)
      self.save_state()  # Persist immediately — protects against process kill
      # IB executor dispatch follows...
  ```
- **Rule**: Any operation that modifies portfolio state (entry, exit, stop modification) should persist to disk immediately, not batch at cycle end. The overhead of an extra `save_state()` (~1ms with FileLock + atomic write) is negligible compared to the risk of losing state on process kill.

## 134. IB Heartbeat Status Must Use Shared Module (v3.111.0)

- **Pattern**: IB heartbeat status logic (read `heartbeat_v4.json`, check age, determine connected/stale/off) was duplicated in `telegram_daemon.py` (`_check_ib_v4_heartbeat()`) and `scripts/serve_dashboard.py` (`collect_data()`). Bugs #129-131 required fixing the same logic in 3+ places. The dashboard copy lacked staleness checking entirely — showing IB as "connected" with 2-hour-old heartbeat data.
- **Severity**: MEDIUM — Stale heartbeat data displayed as live causes incorrect operator decisions. Divergent logic means fixing one consumer doesn't fix others.
- **Fix**: Created `src/utils/ib_status.py` with `check_ib_heartbeat()` as the single source of truth. Both consumers delegate to it. Added `IbHeartbeatStatus` frozen dataclass with `configured`, `connected`, `stale`, `status` fields.
- **Rule**: Any logic that reads `heartbeat_v4.json` for IB status MUST use `check_ib_heartbeat()` from `src/utils/ib_status`. Never inline heartbeat parsing. The shared module handles all edge cases (missing file, corrupt JSON, stale timestamp, timezone-naive timestamps).

## 135. IB Connection Drops During Long Scans (v3.112.0)

- **Pattern**: `ensure_connected()` is called once at cycle start, then the scanner runs for 3-10 minutes (Yahoo batch fetch of 387+ symbols). IB TWS drops the connection during this idle period (Error 1100, idle timeout). By entry time, `IBExecutor.enter()` finds IB disconnected and fails silently. Paper entry succeeds, IB entry never executes — every cycle, every portfolio.
- **Severity**: HIGH — CARVER with `executor: both` never enters IB positions. No error in logs unless specifically looking for "IB entry failed" warnings. Operator thinks IB is trading when it's not.
- **Root cause (3 layers)**:
  1. No `ensure_connected()` before IB entry dispatch (only at cycle start)
  2. `is_operational` checked object references (`self._connector is not None`) not live socket (`self._connector.is_connected()`) — returned True when disconnected
  3. Reconciler emitted `CLOSE_PAPER` for positions with `ib_execution is None` or `status == "FAILED"` — positions never sent to IB were flagged for closure
- **Fix**:
  1. Added `ensure_connected()` right before the IB entry block in `paper_trader_v4.py`. Fast path (<100ms reqCurrentTime) when connected, slow path (5-30s reconnect) when dropped. If reconnect fails, paper position gets `ib_execution = {"status": "FAILED", "error": "IB disconnected at entry time"}`.
  2. `is_operational` now checks `connector.is_connected()` for live TCP socket state.
  3. Reconciler emits `PAPER_ONLY` (not `CLOSE_PAPER`) when `ib_execution is None` or `status == "FAILED"`.
- **Rule**: Any code that uses IB connection after a long operation (scan, qualification, batch fetch) MUST re-verify connection with `ensure_connected()` before proceeding. Never assume a connection that was alive 5+ minutes ago is still alive. Also: `is_operational`/`is_connected` properties must always delegate to actual socket state, never just check object existence (see also Bug #34).

## 136. NaN Bypass in Position Dataclass (v3.113.0, Audit v8)

- **Pattern**: `Position.__post_init__` had no NaN guards. IEEE 754 makes `NaN <= 0` return `False`, so NaN entry_price/shares bypass all `if price <= 0` guards. NaN propagates to equity calculation, P&L, and sizing — corrupting portfolio state silently.
- **Fix**: Added `math.isnan()` checks in `__post_init__`. NaN `entry_price` or `shares` raises `ValueError`. NaN `lowest_price`/`highest_price`/`current_price` normalized to `entry_price`.
- **Rule**: Any numeric field in Position that participates in arithmetic (P&L, equity, sizing) MUST be NaN-guarded at construction time. Use `math.isnan()` explicitly — relying on comparison operators is unsound with IEEE 754.

## 137. VIX Penalty Must Dampen Both Directions (v3.113.0, Audit v8)

- **Pattern**: `apply_vix_score_penalty()` subtracted penalty from score regardless of sign. For negative scores (SHORT signals), this amplified magnitude (−50 − 10 = −60) instead of dampening it (−50 + 10 = −40). Made SHORT entries MORE likely during high VIX — opposite of intended safety behavior.
- **Fix**: Check score sign: positive scores subtract penalty, negative scores add penalty (toward zero).
- **Rule**: Any modifier that dampens signal strength must reduce absolute magnitude, not just subtract. Test with both positive AND negative input scores.

## 138. Falsy Checks on Numeric Fields (v3.113.0, Audit v8)

- **Pattern**: `if position.target:` or `if exit_price_override:` treats `0.0` as `False` in Python. Legitimate zero values (e.g., a target at exactly $0.00 for a short) are silently ignored.
- **Fix**: Use `if x is not None:` for all optional numeric fields.
- **Rule**: Never use `if x` or `if not x` to check optional numeric values. Always use `is not None` / `is None`. This applies to: price, stop_loss, target, trailing_stop, exit_price_override, risk_reward, and any other float field.

## 139. IB Scanner Entry Filters Must Fail-Close (v3.113.0, Audit v8)

- **Pattern**: IB `scanner.py` had 4 exception handlers (EOD check, sector regime, calendar safety, market-open) that caught exceptions and returned `True` (pass). Any exception in entry filtering logic silently allowed the entry through.
- **Fix**: All 4 handlers now `return False` with `WARNING` log on exception.
- **Rule**: All entry filter exception handlers MUST reject (return False). This is the same principle as Bug #12 (fail-close not fail-open) but specifically for the IB scanner which had its own copy of filter logic.

## 140. TOCTOU on IB Close Requests File (v3.113.0, Audit v8)

- **Pattern**: `_process_ib_close_requests()` read `ib_close_requests.json` under lock, released lock, processed requests, then re-acquired lock to clear. New requests written by Telegram `/close SYM IB` between the release and re-acquire were silently deleted without being processed.
- **Fix**: Atomic read + clear under single lock acquisition. Process the snapshot after releasing.
- **Rule**: Read-then-clear patterns on shared IPC files MUST be atomic under a single lock. Same principle as Bug #13 (TOCTOU single-lock) but for IPC files between processes.

## 141. is_operational Over-Gating Blocks All IB Entries (v3.114.1)

- **Pattern**: `IBExecutor.is_operational` checked `order_manager is not None`, but `enter()` and `exit()` don't use `order_manager` (they use `entry_executor` and `flatten_position`). `paper_trader_v4.py` passes `order_manager=None`. Result: all IB entries/exits blocked even with a live connection.
- **Fix**: `is_operational` only checks `connector` + live socket. Methods needing `order_manager` have their own guard.
- **Rule**: `is_operational` should gate on the minimum dependencies for the most common operations (enter/exit). Optional subsystems (order_manager for stop modifications) must guard themselves at the call site, not block the entire executor.

## 142. get_drawdown() Side-Effect Mutation (v3.114.0, Audit v8 Full Fix)

- **Pattern**: `get_drawdown()` mutated `peak_equity` as a side-effect. Callers expected idempotency — calling it twice could yield different results because the first call updated internal state.
- **Fix**: Split into pure `get_drawdown()` (read-only) + explicit `update_peak_equity()` (mutation).
- **Rule**: Getter methods (`get_*`) MUST be pure — no side-effects, no state mutation. If a method both reads and writes, split it into a pure getter and an explicit updater. Callers should never fear that reading a value changes internal state.

## 143. Thread-Unsafe Caches in Concurrent Daemon (v3.114.0, Audit v8 Full Fix)

- **Pattern**: `carry_scorer._pair_cache`, `unified_scorer._indicator_cache`, and `parquet_cache._freshness` had no thread locks. Telegram daemon runs concurrent handlers (via `python-telegram-bot` thread pool), causing potential dict mutation during iteration and stale reads.
- **Fix**: Added `threading.RLock()` to `carry_scorer` and `unified_scorer`, `threading.Lock()` to `parquet_cache`, wrapping all read/write access.
- **Rule**: Any module-level or instance-level cache dict accessed from Telegram command handlers MUST be protected with a threading lock. The Telegram daemon is multi-threaded — assume concurrent access to all shared state.

## 144. IB Direction Inversion — Signal vs Position Direction (v3.114.3)

- **Pattern**: Unified scorer sets `signal.direction` to compound strings (`STRONG_LONG`, `LONG`, `SHORT`, `STRONG_SHORT`). `_execute_entry()` checked `direction.lower() in ("long", "buy")` — exact match. `"strong_long"` didn't match `("long", "buy")`, so ALL entries defaulted to SELL, creating inverted IB positions (paper LONG, IB SHORT).
- **Fix**: (1) Use substring match `"long" in direction.lower()`. (2) Use paper position's direction (`_pos.direction` which is always `"long"`/`"short"`) instead of raw signal direction.
- **Rule**: When passing values across system boundaries (scorer → executor), always verify the actual enum/string values. Use the paper Position's direction (normalized to `"long"`/`"short"`) instead of raw signal data which uses a different vocabulary.

## 145. IB Inactive/Rejected Orders Treated as Success (v3.114.3)

- **Pattern**: When IB rejects a MKT order (status `Inactive`, `Cancelled`, `ApiCancelled`), `_execute_entry()` returned `success=True` with the paper price as fallback. This set `ib_execution.status = "OPEN"` for positions that IB never actually opened, causing reconciliation to see "OPEN in paper, not in IB" → `CLOSE_PAPER`.
- **Fix**: Check `trade.orderStatus.status` after `ib.sleep(3)`. If Inactive/Cancelled/ApiCancelled, return `success=False` with error message.
- **Rule**: After `placeOrder()` + `sleep()`, always check for rejection statuses before assuming success. Only `Filled`, `Submitted`, `PreSubmitted` indicate the order was accepted.

## 146. flatten_position Yahoo vs IB Symbol Format (v3.114.4)

- **Pattern**: `flatten_position()` received Yahoo-format symbols (`ZC-FUT`, `GLEN.L`, `EURUSD-FX`) but searched `ib.portfolio()` with `item.contract.symbol` which uses IB format (`ZC`, `GLEN`, `EUR`). Only US stocks matched by coincidence since both formats are identical (e.g., `PLTR`).
- **Fix**: Use `parse_symbol()` from `symbol_router.py` to convert Yahoo→IB format before portfolio matching. Match on both `symbol` and `secType` for precision.
- **Rule**: IB API always uses raw symbols. Yahoo uses suffixed format. Any function searching IB portfolio must convert Yahoo→IB first. Use `parse_symbol()` which handles ALL types (futures, forex, CFDs, international, crypto).

## 147. IB Exit Sync Must Be Inside exit_position (v3.114.4)

- **Pattern**: `_sync_ib_exit()` was called externally before `exit_position()` only in the `check_exits` flow. ROLL exits, SECTOR_MOVE exits, and MANUAL_TELEGRAM exits called `exit_position()` directly without IB sync, leaving orphan positions on IB.
- **Fix**: Moved `_sync_ib_exit()` call inside `exit_position()` itself, before the position is removed. Guards (`ib_execution is None` or `status != "OPEN"`) prevent double-sync.
- **Rule**: Cross-system sync operations must be in the shared exit path (`exit_position`), not sprinkled at call sites. When adding a new exit path, the sync is automatically included.

## 148. Trade.ib_execution Not Copied on Exit (v3.114.4)

- **Pattern**: `exit_position()` created `Trade` records with 14 fields from `Position` but omitted `ib_execution`. Telegram `/status` and dashboard filtered IB trades by `t.get("ib_execution")`, making all unified executor trades invisible. IB equity = $10K + unrealized only.
- **Fix**: Add `ib_execution=position.ib_execution` to both `exit_position()` and `partial_exit_position()` Trade creation.
- **Rule**: When a Position exits and becomes a Trade, ALL metadata fields must be copied — especially cross-system tracking fields like `ib_execution`. The Trade is the permanent record; the Position is transient.

## 149. IB TCA Slippage Not Tracked (v3.114.5)

- **Pattern**: `_sync_ib_exit()` discarded `ExecutorResult.fill_price` — only set `status: "CLOSED"`. Entry `fill_price` was saved but `entry_paper_price` (Yahoo) was missing. Exit had no IB fill data at all. This made Transaction Cost Analysis (TCA) impossible: `/slippage` couldn't compare IB fill prices vs paper (Yahoo) prices to measure real slippage.
- **Fix**: Entry now stores both `fill_price` (IB) and `entry_paper_price` (Yahoo). Exit stores `exit_fill_price`, `exit_paper_price`, `exit_commission`, and `exit_reason` in the `ib_execution` dict. `/slippage` compares IB vs Paper prices for real slippage measurement.
- **Rule**: Every field in `ExecutorResult` must be persisted in `ib_execution` for downstream TCA analysis. When adding new fields to `ExecutorResult`, always update both the entry and exit persistence paths to store them.

## 150. Trade() Missing Position Fields — Multiplier/ContractMonth (v3.115.0)

- **Pattern**: `exit_pipeline.py` created `Trade()` without passing `multiplier=position.multiplier` or `contract_month=position.contract_month`. Trade dataclass defaults both to 1.0 and "" respectively. This caused cascading display errors: wrong MAE/MFE $ in `/trades`, wrong overnight notional in `/daily`, wrong slippage $ in `/slippage`, wrong IB heat in `/status`.
- **Fix**: Pass `multiplier=position.multiplier` and `contract_month=position.contract_month` in both `Trade()` constructor calls (full exit and partial exit). For historical trades already saved with multiplier=1.0, added display-time correction using symbol_registry lookup.
- **Rule**: When creating `Trade()` from a `Position`, explicitly pass ALL derivative-specific fields (multiplier, contract_month, margin_cost). Rely on defaults ONLY for stock/ETF positions where 1.0 is genuinely correct. Test with futures trades to verify fields propagate.

## 151. IB avg_cost Includes Multiplier for Futures (v3.115.0)

- **Pattern**: IB `portfolio()` returns `avg_cost` that includes multiplier for futures (e.g. M2K price 2523 x multiplier 5 = avg_cost 12646). Using `shares * avg_cost` as position cost gives inflated numbers. Displaying `avg_cost` as entry price shows wrong value. Computing slippage with `avg_cost` gives -$10K instead of -$2.
- **Fix**: In Telegram commands, look up real multiplier from `symbol_registry.get()` and divide `avg_cost / multiplier` to get true entry price. For cash calculation, use `equity - unrealized` instead of `10K + realized - fees - shares*avg_cost`.
- **Rule**: NEVER use IB `avg_cost` directly as entry price or position cost for futures. Always normalize: `real_price = avg_cost / multiplier`. This is IB-specific — paper trading stores raw prices.

## 152. Forex Entry min_score Not Scaled for TECHNICAL_SCALE (v3.116.2)

- **Pattern**: `ForexScorer` applies `TECHNICAL_SCALE = 0.5` to composite scores (proven no technical edge on forex), so a stock score of 46 becomes 23 for forex. But `entry_filters.py` used stock thresholds (`min_score=45`) for all asset classes. Forex signals with GOOD quality, R:R=2.0, ER=0.35 were always rejected ("Score 23 below 45") — making forex entries effectively impossible despite valid carry/macro signals.
- **Fix**: Added `FOREX_MIN_SCORE_SCALE = 0.5` in `entry_filters.py` that scales `min_score` for forex symbols (e.g. 45 -> 22), matching the scorer's `TECHNICAL_SCALE` factor. Forex signals now pass entry filters when they meet the proportionally-adjusted threshold.
- **Rule**: When a scorer applies a scaling factor to scores for a specific market type, entry filter thresholds must scale proportionally. Otherwise the threshold becomes unreachable for that market. Any new `*_SCALE` constant in a scorer must have a matching scale applied in `entry_filters.py`.

## 153. CBOT Grain Futures Wrong Expiry Rule (v3.117.1)

- **Pattern**: ZW/ZC/ZS used `last_business_day` (end of month) but real CME last trading day is the business day before the 15th of the delivery month. With `roll_days=15`, the bot calculated roll_date = March 16 for a March contract, so on March 6 it still used the March contract. IB rejected with Error 201 (physical delivery restriction near FND).
- **Fix**: New expiry rule `biz_day_before_15th` in `futures_roll.py`. Updated `symbol_registry.json` + `futures_registry.py` for ZW/ZC/ZS. With correct expiry (March 13) and roll_days=15, March 6 correctly selects April contract.
- **Rule**: Always verify futures expiry rules against the exchange rulebook (CME, CBOT, COMEX, NYMEX). "Last business day" is rarely correct for physically-delivered commodities. Check FND (First Notice Date) and LTD (Last Trading Day) on the exchange website.

## 154. Drawdown Override Feedback Loop (v3.117.1)

- **Pattern**: `/resume` sets drawdown override → next scan: `entry_pipeline._check_emergency_halt()` returns `ok=True` (override masks drawdown) → main loop else branch interprets `ok=True` as "recovered" → clears override → next scan: no override, drawdown re-triggers halt. 1-cycle feedback loop.
- **Fix**: Main loop only clears override when `current_dd < emergency_drawdown_pct` (true recovery), not when entry check returns ok (which could mean override is active).
- **Rule**: When a bypass/override system returns "ok" to the caller, the caller must NOT interpret "ok" as "condition resolved". Check the underlying condition directly before clearing the override.

## 155. IB Entry Failure Not Reported to User (v3.117.1)

- **Pattern**: `executor: both` creates paper position + dispatches IB order. If IB rejects (Error 201, margin, permissions), only a `logger.warning()` was emitted. No Telegram notification. User discovers discrepancy days later when paper has position but IB doesn't.
- **Fix**: Added `telegram.send()` with `IB ENTRY FAILED` alert including error details. User can then manually intervene or close the paper-only position.
- **Rule**: Any failure in a dual-execution path (paper+IB) that leaves the two systems diverged MUST notify the user immediately. Silent paper-only fallback is unacceptable for `executor: both` portfolios.

## 156. IB Disconnected Heartbeat Loses Last-Known Data (v3.117.6)

- **Pattern**: `state_manager.py` writes heartbeat every cycle. When IB is configured but disconnected, it wrote empty `ib_positions=[]` and `ib_account={}`. v3.117.5 fixed the stale path (`check_ib_heartbeat()` returning data from old heartbeats) but `state_manager` was still overwriting good data with empty data on each fresh write. Similarly, `check_ib_heartbeat()` in `ib_status.py` only preserved `last_positions`/`last_account` for stale or connected states — explicit `connected=False` returned empty.
- **Fix**: `state_manager.py` reads the previous heartbeat before writing and carries forward `ib_positions`/`ib_account` when current status is disconnected. `ib_status.py` returns `last_positions`/`last_account` regardless of connection flag.
- **Rule**: When preserving data across connection states, handle ALL state transitions (connected->stale AND connected->disconnected), not just one. Any heartbeat writer that can overwrite shared state must read-before-write to preserve data from prior connected sessions. Test all three states: connected (fresh data), stale (old data), disconnected (no data source).

## 157. Peak Equity Ratchet Trap in Drawdown Circuit Breaker (v3.118.0)

- **Pattern**: Drawdown circuit breaker used `peak_equity` (high-water mark) as reference. When a portfolio had a big profitable day (e.g. grain futures +$1,916), peak_equity ratcheted up. Subsequent normal losses triggered -10% drawdown from peak even though the portfolio was +14.5% above initial capital. SMART was halted 6 times in 4 days while profitable. The ratchet only goes up, so every new profit peak raises the bar for what counts as "acceptable" drawdown.
- **Fix**: Changed to realized drawdown from `initial_capital`. Formula: `max(0, (initial_capital - realized_equity) / initial_capital)` where `realized_equity = initial_capital + sum(trade.pnl - fees)` for closed trades only. Ignores unrealized P&L from open positions.
- **Rule**: Drawdown circuit breakers should measure against a FIXED reference (initial capital), not a ratcheting one (peak equity), unless you specifically want a high-water mark strategy (e.g., hedge fund fee calculation). A ratcheting reference turns profitable portfolios into halt machines — every new high raises the threshold, making normal volatility look like a crisis.

## 158. IB Exit Orders Sent After Market Close (v3.118.2)

- **Pattern**: Trailing stop triggered ~10 minutes after LSE close (16:30 London). `_sync_ib_exit()` placed a MarketOrder for SHEL.L that sat unfilled in IB queue until next market open — unpredictable fill at open price, potentially gapped.
- **Fix**: `_sync_ib_exit()` now calls `is_market_open()` before placing IB exit orders for stocks. When the market is closed, the exit is deferred to `data/ib_close_requests.json` and processed at the next scan cycle when the market is open.
- **Rule**: Always verify market hours before placing IB orders for stocks/ETFs/international. Futures and forex may trade nearly 24h, but stock exchanges have strict hours. An unfilled MarketOrder queued after-hours will fill at unpredictable open prices. Defer to IPC file and process when market reopens.

## 159. IB Stock Symbols Not Unified with Paper Yahoo Symbols in /status (v3.118.1)

- **Pattern**: IB returns raw symbol "SHEL" but paper portfolios use Yahoo-format "SHEL.L". `/status` position table showed them as separate rows — one from paper state, one from IB heartbeat — causing confusion about duplicate positions.
- **Fix**: Match IB STK symbols to existing paper position keys by prefix. When IB symbol "SHEL" matches paper key "SHEL.L", they merge into one row in the position table.
- **Rule**: IB API uses raw symbols (no suffix), Yahoo uses suffixed format (.L, .T, .DE, -FUT, -FX). Any display that merges paper + IB data must unify symbol formats before comparison. For STK type, match by prefix; for FUT/CASH/CFD, use sec_type suffix mapping (see also Bug #25 in CLAUDE.md, Bug #146).

## 160. IB Entry Commission Hardcoded + Insufficient Fill Wait (v3.118.4)

- **Pattern**: `execute_entry()` hardcoded `commission=0.0` in `ExecutorResult` instead of reading `trade.fills[].commissionReport`. Additionally, only waited 3s for fill — insufficient for adaptive algo orders that may take up to 45s. Commission data was always zero in `ib_execution` dict, making TCA analysis useless and portfolio fee totals under-reported.
- **Fix**: Poll up to 10s for fill completion (check `trade.fills` every 0.5s). After fill, extract actual commission from `fill.commissionReport.commission` (filter IB sentinel value 1e308). If no fills within timeout, fall back to estimated commission. Also aggregated `ib_execution.exit_commission` into portfolio fee totals.
- **Rule**: Never hardcode commission=0.0 for IB orders. Always extract from `trade.fills[].commissionReport` after fill confirmation. Use polling (not fixed sleep) for fill wait — adaptive algo orders can take variable time. IB commission reports may arrive slightly after fill status; poll with reasonable timeout.

## 161. IB avgFillPrice in Local Currency vs Paper USD (v3.118.5)

- **Pattern**: IB `avgFillPrice` returns prices in the exchange's local currency (GBp for LSE, JPY for TSE, EUR for Euronext). Paper positions store USD-converted prices. Storing raw IB fill prices in `ib_execution.fill_price` without fx conversion made TCA slippage calculations meaningless (e.g., SHEL.L paper entry $32.50 vs IB fill 2650 GBp = apparent 8000% slippage). Reconciled positions used IB `avg_cost` (includes multiplier for futures) as entry price, compounding the error.
- **Fix**: Apply `get_fx_rate()` to IB fill prices before storing in `ib_execution` dict (both entry and exit paths). Reconciler uses paper `entry_price` for reconciled positions instead of IB `avg_cost`. `/slippage` filters out reconciled trades (no real fill to compare) and applies 2x ratio sanity check.
- **Rule**: IB fill prices are ALWAYS in local exchange currency. Convert to USD via `get_fx_rate(symbol)` before storing alongside paper (USD) prices. For reconciled positions (IB exists but no `ib_execution` at startup), use the paper entry price — IB `avg_cost` is unreliable (includes multiplier for futures, local currency for stocks).

## 163. IB FAILED Trades Counted in IB P&L Column (v3.118.6)

- **Pattern**: When IB entry fails (connection lost, rejection), Position gets `ib_execution: {"status": "FAILED"}`. On exit, `exit_pipeline.py` copies this dict to the Trade (line 295: `ib_execution=position.ib_execution`). All 6 IB trade collectors (`/status`, `/trades`, `/daily`, `/metrics`, `/slippage`, dashboard) filtered by `t.get("ib_execution")` which is truthy for `{"status": "FAILED"}`. Result: phantom trades inflating IB realized P&L, trade count, and win rate.
- **Fix**: All 6 collectors now add `and t["ib_execution"].get("status") != "FAILED"` to the filter. The heat calculation (line 393) already correctly checked `status == "OPEN"`.
- **Rule**: When filtering trades/positions by `ib_execution`, ALWAYS check status. Valid IB trade statuses: `OPEN`, `CLOSED`, `PENDING_EXIT`. `FAILED` means IB entry never happened — position is paper-only. Pattern: `t.get("ib_execution") and t["ib_execution"].get("status") != "FAILED"`.

## 162. EU Stocks DAY TIF Rejected by LSE (v3.118.4)

- **Pattern**: IB bracket orders used `tif='DAY'` for all stocks. LSE and some European exchanges reject DAY time-in-force for certain order types (IB Warning 2161: "order would be rejected"). The `whatIf` margin check didn't catch Warning 2161 (only checked Error codes), so entries proceeded and failed at order placement.
- **Fix**: Detect EU stock suffixes (.L, .DE, .AS, .PA, .MI, .MC, .BR, .LS, .HE, .ST, .CO, .OL) and use `tif='GTC'` instead of `'DAY'`. Also updated `whatIf` to catch Warning 2161 alongside Error codes.
- **Rule**: EU exchanges (LSE, Xetra, Euronext, etc.) may reject DAY TIF for bracket/attached orders. Always use GTC for EU stocks. When adding `whatIf` checks, catch both Error AND Warning message types — IB signals some rejections as Warnings, not Errors.

## 164. Position Sizer Validates Notional but Not Dollar Risk (v3.119.0)

- **Pattern**: Position sizer enforces `max_position_pct` (15% of equity) as notional cap, but for margin-based instruments (futures, CFDs) the notional is the margin cost — not the actual dollar risk. A single MGC-FUT contract costs $1,500 margin (passes 15% check on $10K) but with CARVER's 4.5x ATR stop, the dollar risk at stop was $2,181 (21.8% of equity). No filter caught this because position sizing checks max notional exposure, not max risk.
- **Fix**: Added `max_risk_at_stop_pct: 5.0` config + entry filter in `entry_pipeline.py` after shares/multiplier are finalized. Formula: `abs(entry - stop) * shares * multiplier > equity * max_risk_pct / 100`. Also tightened CARVER futures stop via `market_overrides.futures.stop_atr_minimum: 2.5` (was inheriting global 4.5).
- **Rule**: Position size (notional/margin) and position risk (dollar loss at stop) are DIFFERENT things. Both must be capped. Margin-based instruments can have small notional but large risk when ATR stops are wide. Always validate both dimensions before entry.

## 165. CBOT Grain Futures Wrong Delivery Cycle Causes IB Error 200 (v3.120.0)

- **Pattern**: ZC-FUT (Corn) and ZW-FUT (Wheat) had `expiry_cycle: monthly` in `symbol_registry.json`, but CBOT grains only deliver in specific months (H/K/N/U/Z = Mar/May/Jul/Sep/Dec). `get_front_month()` with `monthly` cycle returned April 2026 for ZC — a nonexistent contract — causing IB Error 200 "No security definition found". Similarly, ZS-FUT (Soybeans) was `monthly` but only delivers in F/H/K/N/Q/U/X months.
- **Severity**: HIGH — IB rejects the contract qualification, blocking all entries for the affected future. No fallback — the symbol is silently skipped every scan cycle until the current month happens to align with a real delivery month.
- **Fix**: New named delivery-month schedules in `futures_roll.py`: `_CYCLE_MONTHS = {"cbot_grain": [3,5,7,9,12], "cbot_soybean": [1,3,5,7,8,9,11]}`. `get_front_month()` and `get_next_contract_month()` look up named cycles before falling through to generic monthly/quarterly logic. Symbol registry updated: ZC/ZW → `cbot_grain`, ZS → `cbot_soybean`.
- **Rule**: When adding futures to the registry, verify the delivery/expiry months on the exchange website. Not all futures are monthly or quarterly. CBOT grains, softs (KC, CT, SB), and meats (HE, LE) all have non-standard delivery schedules. Using `monthly` for a non-monthly future generates phantom contract months that IB will reject. Common cycles: `monthly` (most), `quarterly` (HMUZ, equity indexes), `bimonthly_even` (COMEX micro metals), `cbot_grain` (HKNUZ), `cbot_soybean` (FHKNQUX).
- **Related**: Bug #80 (MGC bimonthly_even cycle), Bug #153 (CBOT grain wrong expiry rule).

## 166. /status LSE Dot-Dash Symbol Mismatch (v3.120.1)

- **Pattern**: IB uses dots in multi-part symbols (e.g., `BT.A`) but Yahoo uses dashes (e.g., `BT-A.L`). When `/status` merges paper positions (keyed by Yahoo symbol) with IB portfolio positions (keyed by raw IB symbol), the match fails for LSE stocks with multi-part names. Result: duplicate rows in `/status` — one from paper state (`BT-A.L`) and one from IB (`BT.A`) — causing user confusion about phantom positions.
- **Fix**: Added `raw_sym.replace(".", "-")` conversion when matching IB position symbols to paper position keys, so `BT.A` matches `BT-A.L` by prefix after normalization.
- **Rule**: IB and Yahoo use different punctuation in multi-part symbols: IB uses dots (`BT.A`, `RIO.L`), Yahoo uses dashes for the symbol part and dots for the exchange suffix (`BT-A.L`). Any code merging IB + paper/Yahoo data must normalize punctuation before comparison. This is an extension of Bug #46 (flatten_position) and Bug #159 (IB STK prefix matching) — all three share the root cause of IB vs Yahoo symbol format divergence.

## 167. LSE Trailing-Dot IB Symbols in /status (v3.121.1)

- **Pattern**: IB reports some LSE stocks with a trailing dot in the symbol name (e.g., `AV.` for Aviva, `BA.` for BAE Systems, `BP.`, `NG.`, `RR.`). When `/status` builds a match prefix from the IB raw symbol, `AV.` + `.` produces `AV..` which never matches `AV.L`, causing duplicate rows (paper `AV.L` shown separately from IB `AV.`). This is distinct from Bug #166 (dot-vs-dash in multi-part names like `BT.A`) — here the dot IS the trailing character of a single-part symbol.
- **Fix**: `rstrip(".")` on IB raw symbol before constructing the match prefix, so `AV.` becomes `AV` and prefix `AV.` correctly matches `AV.L`. Affects `/status` display only — `flatten_position` and reconciler use `parse_symbol()` from the symbol registry which already handles trailing dots.
- **Rule**: Before string-matching IB raw symbols against Yahoo-format keys, always `rstrip(".")` to remove trailing dots. IB sometimes appends a dot to LSE symbols that are single-character or abbreviation tickers. This is a sibling of Bugs #46, #159, #166 — all part of the IB vs Yahoo symbol format divergence family.

## 168. IB Timeout Must Return success=False (v3.121.2)

- **Pattern**: `IBExecutor.enter()` and `flatten_position()` timeout paths returned `success=True` (entry: with fake paper price; flatten: without confirmed fill). Downstream code treated these as successful IB fills, creating ghost positions in paper state or leaving orphan IB positions that never actually closed.
- **Fix**: Both timeout paths now return `success=False`. Entry timeout returns `ExecutorResult(success=False)`. `flatten_position` returns `False` on timeout without confirmed fill.
- **Rule**: Any IB operation that waits for a fill MUST return `success=False` on timeout. Never report an unconfirmed fill as success — the cost of a false positive (phantom position, orphan) is far worse than a false negative (missed entry retried next cycle). See also Bug #45 (Inactive orders = success).

## 169. _sync_ib_exit Must Check ALL Instrument Types for Calendar Skip (v3.121.2)

- **Pattern**: `_sync_ib_exit()` had a skip-calendar-check list for instrument types that trade outside regular equity hours (futures, forex, crypto). CFD indices were missing from this list, so CFD exits were incorrectly blocked by the calendar validation check during off-hours.
- **Fix**: Added `is_cfd_index()` to the skip-calendar-check condition in `_sync_ib_exit()`.
- **Rule**: When adding a new instrument type to the trading bot, audit ALL skip-calendar and market-hours lists across the codebase (`_sync_ib_exit`, `is_market_open`, `should_close_for_eod`, scanner filters). Missing a single list creates silent off-hours blocking. See also Bug #36 (EOD check must respect overnight flag).

## 170. Time Exit Must Subtract Non-Market Hours (v3.121.2)

- **Pattern**: MAX portfolio time exit used wall-clock `timedelta` (e.g., 48h for stocks) which includes Saturday and Sunday. A Friday 3pm entry would trigger time exit Monday 3pm (48 wall-clock hours) despite only ~5 market hours elapsed. Premature Monday exits lost positions that hadn't had a chance to develop.
- **Fix**: Stock time exit subtracts weekend hours (48h per full weekend) from the elapsed duration before comparing against the time limit.
- **Rule**: Wall-clock `timedelta` != market time. Any time-based trading rule (time exits, cooldowns, hold periods) applied to instruments with limited trading hours must account for non-market periods. Crypto (24/7) is unaffected; stocks and futures need weekend/holiday subtraction. See also Bug #36 (EOD overnight flag).

## 171. IB Positions Currency Mismatch in P&L Calculation (v3.121.4)

- **Pattern**: `/positions` calculated IB P&L as `(market_price - entry_price) * shares`, but `ib_execution.fill_price` is USD (FX-converted at fill time by IB) while heartbeat `market_price` is in local currency (EUR, GBP, AUD). Subtracting USD entry from EUR market price inflated P&L by the FX rate factor (~5x for EUR stocks, ~1.3x for GBP). The `/status` command was correct because it used TWS `unrealized_pnl` directly.
- **Fix**: Pass TWS `unrealized_pnl` through as `_ib_unrealized_pnl` on the position dict and use it directly in `format_positions()` instead of computing P&L from mixed-currency prices.
- **Rule**: IB `fill_price` (from `ib_execution`) is ALWAYS in the account's base currency (USD), not the instrument's trading currency. Heartbeat `market_price` is in the instrument's local currency. Never mix them in arithmetic. For IB position P&L, use TWS `unrealized_pnl` directly — it handles currency conversion internally. See also Bug #51 (IB avg_cost includes multiplier for futures).

## 172. IB Partial Exit Must Sync to Broker (v3.122.0)

- **Pattern**: Paper partial exits reduced shares in paper state but did not close matching shares on IB. Over time, IB held 2x the intended shares (72% of IB trades affected). Reconciler saw mismatches but couldn't resolve partial differences. `flatten_position()` only supported full close (no `quantity` param). `Trade.ib_execution` was a shared dict reference — partial exit mutations corrupted the parent position's state.
- **Fix**: `flatten_position()` accepts optional `quantity` param for partial close. New `_sync_ib_partial_exit()` dispatches IB close for partial share count. `ib_execution` tracks `partial_exits[]` list + `remaining_ib_shares`. `Trade.ib_execution` is deep-copied from position (not shared reference).
- **Rule**: Every paper state change that affects share count MUST have a corresponding IB sync. Partial exits need `quantity` on the broker close call — full flatten is wrong. Always deep-copy mutable dicts (especially `ib_execution`) when creating Trade from Position to prevent cross-mutation. See also Bug #47 (_sync_ib_exit must be inside exit_position).

## 173. IB Fill Prices Are Local Currency (v3.122.0)

- **Pattern**: `ib_execution.fill_price` is in the exchange's trading currency (GBp for LSE, EUR for Euronext, JPY for TSE), NOT the account's base currency (USD). Using fill prices directly for USD P&L calculation produced absurd values (e.g., -$254K for a small position) because the currency conversion factor was missing. Paper P&L is already FX-converted at entry time.
- **Fix**: Reverted IB realized P&L to use paper P&L (already FX-converted). Long-term fix: store `fx_rate_at_fill` in `ib_execution` dict at both entry and exit time.
- **Rule**: Never use `ib_execution.fill_price` for USD-denominated P&L without FX conversion. Use paper P&L (which applies `get_fx_rate()` at entry) or TWS `unrealized_pnl` (which handles conversion internally). If building IB-native P&L, store the FX rate at fill time alongside the fill price. See also Bug #171 (IB positions currency mismatch).

## 174. IB Commission Currency Mismatch (v3.123.0)

- **Pattern**: `commissionReport.commission` from IB is denominated in the contract's trading currency, not the account's base currency (USD). For international stocks, this means commissions are in EUR, GBP, NOK, etc. Storing them directly as USD amounts inflated commission values — e.g., NOK 49 minimum commission was recorded as $49 instead of ~$4.65 (49 * 0.095).
- **Fix**: Multiply `commissionReport.commission` by the contract's fx rate (contract.currency → USD) before storing in `ib_execution`. FX rate is derived from `contract.currency` using a static mapping table (EUR 1.08, GBP 1.27, NOK 0.095, etc.).
- **Rule**: IB `commissionReport` fields (`commission`, `realizedPNL`) are in the contract's trading currency, NOT the account currency. Always FX-convert before storing or comparing with USD-denominated values. Use `contract.currency` (not symbol suffix) for the FX rate lookup — ADRs trade in USD regardless of their origin country suffix. See also Bug #173 (IB fill prices are local currency).

## 175. ADR Dual-Listing Instrument Mismatch (v3.123.0)

- **Pattern**: Yahoo local tickers (e.g., `GGAL.BA` for Buenos Aires, `MTN.JO` for Johannesburg) and IB ADR tickers (e.g., `GGAL` on NYSE) are different instruments trading in different currencies (ARS vs USD, ZAR vs USD). Using the local ticker for paper trading and the ADR for IB created currency mismatches — paper tracked ARS-denominated prices while IB executed USD-denominated ADR trades. FX conversion was wrong, P&L diverged, and reconciler saw phantom mismatches.
- **Fix**: Renamed symbols in `symbol_registry.json`, `validated_watchlist.json`, and `symbol_names.json` to use the NYSE ADR ticker directly: `GGAL.BA` → `GGAL`, `BMA.BA` → `BMA`, `MTN.JO` → `MTN`. Both paper and IB now trade the same USD-denominated instrument.
- **Rule**: When a stock is available as both a local-exchange listing and a US ADR, always use the ADR ticker for trading. Local tickers and ADRs are different instruments with different currencies, liquidity, and price levels. Mixing them causes: (1) currency mismatch in P&L, (2) reconciler false positives, (3) FX conversion errors. Verify the primary trading venue before adding international stocks to the registry. See also Bug #24 (NSE stocks restricted to Indian residents — same pattern of using the wrong listing venue).

## 176. IB GTC Order Timeout Creates Orphan Positions (v3.124.0)

- **Pattern**: `wait_for_fill()` polled for 10s then abandoned the order, returning `success=False`. But GTC (Good-Till-Cancel) orders, especially SNAP entries submitted near market close, could fill minutes later. The filled position was never tracked in paper state — creating an orphan IB position. Worse, if the scanner re-entered the same symbol, the subsequent `/close` or exit could reverse the orphan into an unintended SHORT (e.g., FMG: double-sell reversed LONG to SHORT).
- **Fix**: 4-phase verification replaces the 10s abandon pattern. Phase 1: fast poll (10s, same as before). Phase 2: extended poll (20s more, 2s intervals). Phase 3: position verification via `ib.positions()` catches fills missed by event callbacks. Phase 4: cancel unfilled order + final position verify (prevents ghost fills from late-arriving executions after cancel).
- **Rule**: Never abandon a GTC order without cancelling it first AND verifying no position was created. IB order fills can arrive minutes after submission, especially for SNAP orders and when markets are about to close. The `ib.positions()` check is the ground truth — event-based fill detection can miss fills during reconnections or high-load periods. See also Bug #21 (OrderMonitor must fire callback on fill) and Bug #45 (IB Inactive orders = success).

## 177. /close SYM IB Must Convert Yahoo to IB Symbol (v3.124.0)

- **Pattern**: `/close FMG.AX IB` failed silently because the heartbeat stores IB-format symbols (`FMG`) but the command received Yahoo-format (`FMG.AX`). The symbol lookup found no match, so no close was dispatched. User assumed the position was closed but it remained open on IB.
- **Fix**: Apply `parse_symbol()` conversion (strips suffix: `FMG.AX` → `FMG`, `GLEN.L` → `GLEN`, `ZC-FUT` → `ZC`) before matching against heartbeat IB positions.
- **Rule**: Any code that matches user-supplied symbols against IB position data must convert Yahoo→IB format first via `parse_symbol()`. IB uses raw tickers (no exchange suffix), while users and Yahoo use suffixed tickers. See also Bug #46 (flatten_position Yahoo vs IB symbol — same pattern, different code path).

## 178. IB PreSubmitted Status Is Not a Failure (v3.124.0)

- **Pattern**: Orders submitted when the market is closed enter IB `PreSubmitted` state (queued, will activate when market opens). The executor treated any non-`Filled` status after the poll timeout as a failure, returning `success=False`. This marked the entry as `FAILED` in `ib_execution`, causing the paper position to stand without IB backing. When the market opened and the order filled, it became an orphan.
- **Fix**: Detect `PreSubmitted` status and return a `QUEUED` result instead of `FAILED`. The position is tracked with `ib_execution.status = "QUEUED"`, and the order remains active on IB. Reconciler handles any fill on next startup.
- **Rule**: IB order statuses `PreSubmitted` and `Submitted` are not failures — they indicate the order is working but not yet filled. Only `Inactive` and `Cancelled` are true rejections. When checking order outcomes, distinguish between "not yet filled" (patience needed) and "rejected" (permanent failure). See also Bug #45 (IB Inactive orders = success — the inverse mistake).

## 179. TSE Board Lot Minimum (IB Error 388) (v3.124.1)

- **Pattern**: TSE (Tokyo Stock Exchange) requires 100-share board lots for all listed stocks. Submitting orders for fewer than 100 shares of `.T` symbols triggers IB Error 388 ("Order size is not a valid board lot"). The position sizer could calculate e.g. 47 shares based on risk/capital constraints, which IB rejects after a 30s order timeout — wasting scan time and blocking the entry slot.
- **Fix**: Scanner rounds `.T` shares UP to 100-lot minimum and skips if one board lot (100 shares) exceeds `max_position_value`. IB executor pre-rejects orders with <100 shares for `.T` symbols before calling `placeOrder()`, avoiding the 30s timeout waste. Pattern existed in archived `entry_executor.py` but wasn't ported to production `ib_executor.py`.
- **Rule**: Exchange-specific lot size requirements must be enforced at TWO layers: (1) the scanner/sizer (round up to lot minimum, skip if one lot exceeds budget), and (2) the executor (reject before `placeOrder()` to avoid timeout). TSE = 100 shares. Other exchanges with board lot rules: KRX (varies by price band), HKEX (varies per stock). When adding new exchanges, check their board lot rules.

## 180. IB Close Requests Not Retried After Market-Closed Failure (v3.125.0)

- **Pattern**: `flatten_position()` submits an IB close order, but the market is closed so IB cancels the order. The close request in `ib_close_requests.json` was consumed (removed) on the attempt, and never retried. Orphan ASX positions stuck for 12+ days because the paper position was already closed but the IB position remained open with no mechanism to retry the close. Same issue for any timezone-mismatched market (ASX opens 3h+ after EU business hours).
- **Fix**: When `flatten_position()` fails AND the position is still open (unchanged), auto re-queue the close request as `DEFERRED_<reason>` with a retry counter (max 5). Reconciler also auto-queues `ORPHAN_IB` positions as `DEFERRED_ORPHAN` close requests (with Yahoo→IB symbol conversion) instead of only sending a Telegram notification. Deferred requests have 24h TTL (vs 1h for manual requests) to survive overnight/weekend gaps. Deduplication prevents multiple requests for the same symbol.
- **Rule**: Any IB close mechanism that consumes the request on attempt MUST re-queue on failure if the position remains open. "Fire and forget" close requests are unsafe — IB order rejection (market closed, insufficient margin, contract expired) silently drops the close intent. Always verify position is actually closed after the attempt, and re-queue with backoff if not. See also Bug #46 (flatten_position Yahoo vs IB symbol) and Bug #47 (_sync_ib_exit must cover all exit paths).

## 181. IB Close Retry Only Matched "order cancelled" (v3.126.0)

- **Pattern**: Close retry condition was `"order cancelled" in msg.lower()` — a case-sensitive substring match. `flatten_position()` returns 5+ different failure messages: `"Order rejected: Cancelled: ..."`, `"Order Cancelled during extended wait"` (capital C), `"IB not connected"`, `"X not found in IB portfolio"`, `str(exception)`. Only `"No fill after 30s, order cancelled (was X)"` matched. All other failures silently dropped the close request.
- **Fix**: Changed retry condition to `not ok` (any failure triggers retry), gated by `retry_count < 5`. Added Telegram notification when max retries exhausted.
- **Rule**: Retry gates must match on failure STATE (`not ok`), not on specific error MESSAGE strings. Error messages are implementation details that change — the retry decision should depend on "did it work?" not "did it fail in a specific way?". If different failures need different handling, use a structured error type, not string matching.

## 182. DEFERRED TTL Expired Before Market Open (v3.126.0)

- **Pattern**: Deferred close requests had 24h TTL from creation. When re-queued because market was closed, `requested_at` was NOT updated. Sunday startup at 05:57 UTC → deferred request for ACS (BME) → market opens Monday 07:00 UTC → TTL expires 05:57 UTC Monday → request silently dropped via `logger.debug` 1 hour before market opens. Same issue for any market that opens >24h after process startup.
- **Fix**: Reset `requested_at` to `now` every time a deferred request is re-queued due to market being closed. The 24h TTL now counts from the last attempt, not the original creation.
- **Rule**: TTL for deferred/retry operations must reset on each deferral, not count from original creation. A request that was never attempted (because its market hasn't opened yet) should not expire before it gets a chance to execute. The TTL protects against stale requests, not against waiting for the right execution window.

## 183. _sync_ib_exit Live-Market Failure Created Orphan Without Retry (v3.126.0)

- **Pattern**: When `_sync_ib_exit()` calls `flatten_position()` with IB connected and market open, but the close fails (IB error, "not found", exception), the paper position is still deleted (`exit_position()` proceeds), but NO close request is queued. The IB position becomes a Type A orphan that is invisible until the next process restart (reconciliation only runs at startup).
- **Fix**: Added `_queue_ib_close_request(symbol, reason)` call in the `else` branch of `_sync_ib_exit()` so failed live-market closes are retried.
- **Rule**: Any code path that deletes a paper position while an IB counterpart exists MUST ensure the IB close is either confirmed or queued for retry. "Paper exit proceeds" is only safe if the IB close is guaranteed to eventually happen. See also Bug #47 (_sync_ib_exit must be inside exit_position for ALL exit paths).

## 184. No Runtime Orphan Detection (v3.126.0)

- **Pattern**: `reconcile_positions()` only ran at process startup. Orphans created during runtime (exit failures, connection drops, partial exit desync) accumulated invisibly until the next restart. The old `ib_live_v4.py` had `_periodic_reconciliation()` but it was not ported to `paper_trader_v4.py` during the unified executor migration (v3.103.0).
- **Fix**: Added `_periodic_ib_reconciliation()` that runs every 30 minutes during `run_cycle()`. Compares `ib.positions()` against all IB-enabled portfolio positions and auto-queues new orphans as `DEFERRED_ORPHAN` close requests with deduplication.
- **Rule**: Any system with dual-state (paper + broker) MUST have periodic runtime reconciliation, not just startup reconciliation. State drift is a runtime phenomenon — connection drops, async fills, timeout races all happen during operation. Startup-only reconciliation catches drift from the previous session but misses drift within the current session.

## 185. Manual TWS Close Not Detected at Runtime (v3.126.0)

- **Pattern**: Periodic reconciliation (v3.126.0 initial) only detected `ORPHAN_IB` (IB has, paper doesn't). The inverse — `CLOSE_PAPER` (paper has IB-backed position, IB doesn't because user closed manually in TWS) — was only detected at process startup. Positions closed manually in TWS during runtime stayed open in the paper state indefinitely, showing stale P&L in `/status` and dashboard.
- **Fix**: Extended `_periodic_ib_reconciliation()` to also handle `CLOSE_PAPER` actions: when an IB-backed paper position has no matching IB position, call `exit_position()` with reason `RECONCILE_CLOSE`. Sends Telegram notification listing which paper positions were closed.
- **Rule**: Periodic reconciliation must handle ALL reconcile actions bidirectionally, not just one direction. Both `ORPHAN_IB` (IB → paper) and `CLOSE_PAPER` (paper → IB) drift must be detected and resolved at runtime. Any manual broker action (close, reduce, transfer) should be reflected in the paper state within one reconciliation interval (30 min).

## 186. IB Close Market Hours Check Needs Yahoo Symbol (v3.126.0)

- **Pattern**: Close requests stored IB symbols (`BHP`) but `_is_market_open_for_close()` needs Yahoo symbols (`BHP.AX`). Bare IB symbols always returned `market_closed=False`, causing deferred requests to loop forever (TTL renewal prevented expiry).
- **Fix**: Use `ib_symbol_to_yahoo()` to convert IB → Yahoo before market hours check.
- **Rule**: Any function that checks market hours must receive Yahoo-format symbols. IB symbols lack exchange suffixes needed for calendar lookup.

## 187. PreSubmitted GTC Orders Must Not Be Cancelled (v3.126.0)

- **Pattern**: `flatten_position()` cancelled orders stuck in `PreSubmitted` after 30s timeout. But `PreSubmitted` means "exchange closed, order queued for next session" — cancelling forced a retry loop (5 retries every 30 min). Root cause: RIO mapped to RIO.L (LSE open) but IB position was on ASX (closed).
- **Fix**: Detect `PreSubmitted` after Phase 2 extended wait, leave GTC order active, return `QUEUED` status (no retry). Order fills automatically when exchange opens.
- **Rule**: `PreSubmitted` is NOT a failure — it's a deferred success. Never cancel a GTC order in `PreSubmitted` state. The order is accepted by IB and will execute at next session open.

## 188. Never Modify State File With Ad-Hoc Scripts (v3.127.0)

- **Pattern**: Ad-hoc Python script used `json.dump(state, f, default=str)` to reset one portfolio. The `default=str` silently converted `datetime` objects and `None` values to strings, corrupting the JSON structure. On next daemon restart, `paper_trading_v4.py` failed to parse (`'list' object has no attribute 'items'`) and initialized ALL portfolios from scratch — destroying months of trade history for SMART (+$4,236), CARVER (+$4,332), and MAX.
- **Fix**: Added daily backup snapshots (30-day retention) to `_save_state_internal()` in addition to rapid 5-save rotation. Daily backups survive corruption events and provide recovery window.
- **Rule**: NEVER modify `paper_trading_v4.json` directly. Always use: (1) `safe_write_json()` from `src/utils/file_io` (handles serialization + locks + atomic writes), (2) `paper_trader_v4.py --reset` (knows the exact schema), or (3) the daemon's own `save_state()`. The `default=str` parameter in `json.dump` is DANGEROUS — it silently converts non-serializable types instead of failing, masking corruption until the next load. If you must modify state programmatically, use `safe_read_json()` + `safe_write_json()` and NEVER `default=str`.

## 189. Main Loop Hang After TWS Server Reset (v3.128.0)

- **Pattern**: TWS nightly server reset (04:00-06:30 CET) can extend to ~07:20. The bot's nightly window ended at 07:00 (`4 <= hour < 7`), so `ensure_connected()` tried to reconnect at 07:13 during TWS instability. TWS accepted TCP connections but its server link was broken (Error 2110), causing rapid connect/disconnect cycling: connect → 1100 → reconnect → 1100 (every ~30s for 7 minutes). The main loop hung: no heartbeat, no scan cycles, no entries/exits — while IB callbacks (`updatePortfolio`) continued on the event loop thread, making the process appear alive to OS monitoring.
- **Root causes**: (1) No cooldown between reconnection attempts after Error 1100. Each scan cycle called `ensure_connected()` which triggered the full connect() retry sequence with backoff, potentially blocking the main thread for minutes. (2) `OrderManager.ib` held a stale reference to the OLD `IB()` object after reconnection created a new one. `modify_order()` calling `ib.sleep(1.0)` on a dead event loop could hang indefinitely. (3) `_sync_ib_stop()` didn't check `is_connected` before delegating to `modify_stop()`.
- **Fix**: (a) 5-minute cooldown after Error 1100 in `ensure_connected()` — returns False immediately during cooldown instead of blocking with reconnect attempts. (b) `isConnected()` guard in `modify_order()` and `modify_trailing_amount()` before `placeOrder()`/`sleep()`. (c) `is_connected` guard in `_sync_ib_stop()`.
- **Rule**: After Error 1100, NEVER reconnect immediately. TWS server resets produce 5-10 minutes of unstable connectivity. Any code that calls `ib.sleep()` or `ib.placeOrder()` must verify `ib.isConnected()` first — the ib object reference may be stale after reconnection. The main loop must never block on IB operations for more than one scan interval.

## 190. IB Close Request Dedup (v3.130.0)

- **Pattern**: `_queue_ib_close_request` appended without checking if the symbol was already queued. When multiple portfolios exit the same symbol in the same cycle, each appends a separate entry. Combined with `_process_ib_close_requests` re-queue logic that extends (not deduplicates), entries grow unbounded. Production accumulated 23 phantom AAPL entries.
- **Fix**: Dedup check `if any(r.get("symbol") == symbol for r in existing): return` in both `_queue_ib_close_request` (exit_pipeline.py) and the re-queue path (paper_trader_v4.py).
- **Rule**: Any IPC file queue that grows by appending MUST dedup against existing entries before writing. Check both the queue path AND the re-queue/retry path.

## 191. CARVER Sizing Misses max_position_pct Cap (v3.132.19 — discovered by Hypothesis, FIXED)

- **Pattern**: `calculate_carver_size(equity, entry, atr, ...)` used only `CarverConfig.max_position_pct` (default 15.0) for its final cap. When the global `PositionLimits.max_position_pct` was set LOWER (e.g. 1-5% in CPCV grid searches), CARVER sizing would produce a notional that exceeded the global cap — silently, because the cap was assumed applied downstream.
- **Discovery**: `tests/test_property_invariants.py::test_carver_size_never_exceeds_equity_cap` (hypothesis). Falsifying example: equity=1000, max_pct=1%, atr=0.5, entry=1.0 → 13.33 shares ($13.33 notional vs $10 cap). Production max_pct=15% masks this; the bug only bites at CPCV grid corners.
- **Fix (v3.132.19)**: take the min of both caps at the end of `calculate_carver_size`:
  ```python
  effective_cap_pct = min(carver.max_position_pct, config.positions.max_position_pct)
  max_value = equity * (effective_cap_pct / 100)
  max_shares = max_value / entry_price
  return min(final_shares, max_shares)
  ```
- **Rule**: ANY sizing function must clamp to the **global** `positions.max_position_pct` at the return, not just its portfolio-specific cap. Kelly/ATR/Carver formulas can produce arbitrarily large shares for low-vol or low-priced instruments.
- **Canary test**: `test_carver_size_never_exceeds_equity_cap` stays as a strict Hypothesis property test — any future regression (a new sizing path that drops the global-cap min) will surface on CI.

## 192. StateStore Migration Without Autouse Fixture → Tests Write to Production (v3.133.0 — discovered 2026-04-20)

- **Pattern**: When migrating a namespace from direct filesystem (`data/foo.json`) to `StateStore`, the test suite must get an `autouse=True` fixture that monkeypatches `_DEFAULT_ROOT` (or the specific module-level `_STORE` singleton) to `tmp_path` — **before** the migration commit lands. If the fixture lands after the first `pytest` run, tests write real module state to `data/state/<namespace>/<key>.json` in production. The daemon then reads that fixture data on next startup (or a Telegram `/signals`-style reader reads it live), producing silent staleness bugs.
- **Examples**:
  - `data/state/breakers/test_state.json` with `trip_history: [vix_halt]` at `peak_equity=10500` (fixture shape) — created 09:31:39 during a pytest run, 5 minutes BEFORE commit `683f74e` added `@pytest.fixture(autouse=True) _isolate_breakers_store`.
  - `data/state/signals/v4.json` was previously polluted by `_seed_signals()` in `test_telegram_commands_market.py` → caused the "Scan: hace 93583m" bug in Telegram `/signals` for 6h on 2026-04-20 until the daemon's next scan cycle overwrote it. Fixed by adding `_isolate_signals_store` autouse fixture.
- **Collateral pattern (logs)**: the same test-isolation hole also manifests in `logs/paper_trader_v4.log` — test runs emit literal strings like `PaperExecutor.enter(AAPL) failed: boom`, `TEST: Negative cash detected`, `State save failed: Disk full`. Not a production bug per se (the daemon's log rotation absorbs them), but it is a confound for any post-restart audit that greps `[ERROR]` for root causes.
- **Fix (canonical)**: every StateStore migration commit MUST include, in the test file touching the migrated module:
  ```python
  @pytest.fixture(autouse=True)
  def _isolate_<namespace>_store(tmp_path, monkeypatch):
      from src.persistence import store as store_mod
      monkeypatch.setattr(store_mod, "_DEFAULT_ROOT", tmp_path / "state")
      # OR, if the module caches a singleton at import:
      monkeypatch.setattr("src.<module>._<NS>_STORE", StateStore(tmp_path / "state"))
  ```
- **Rule**: **The autouse fixture is part of the migration commit, not a follow-up.** A StateStore migration without paired test isolation is a half-migration — any `pytest` run between the two commits writes real fixture state to production that will be read as authoritative by the next daemon start.
- **Audit check after any migration restart** (from `feedback_restart_audit.md`):
  ```bash
  # Files the daemon should be actively updating
  find data/state -mmin +60 -name "*.json" -type f
  ```
  Any StateStore file older than its expected write cadence (heartbeat ~60s, signals/portfolio ~5min) means either the daemon isn't writing OR a test fixture leaked in. Inspect the payload shape — literal `test_*` keys or round-number `peak_equity=10500` values are smoking-gun test artifacts.
- **Related**: bug #10 (test IPC file isolation — same shape, different vector), Golden Rule #7 (restart after changes).

## 193. TSE Japan Stocks Require lot_size=100 (IB Error 461, v3.133.1 — discovered 2026-04-21 in live paper trading)

- **Pattern**: TSE Japan exchange (TSEJ) rejects stock orders whose share count is not a multiple of 100. `position_sizer` computes shares via ATR/Kelly/CARVER math and rounds to int, but never aligns to the exchange lot size. Paper trader accepts the position (simulated), but `IBExecutor.enter()` on the real market returns IB error 461: `"Order size X is not correct; it should be a multiple of 100"`.
- **Example**: 7267.T (Honda Motor) under CARVER. Sizer → 176 shares. IB → `Error 461, reqId 45631: BUY 176 7267 TSEJ: Order size 176 is not correct; it should be a multiple of 100`. Paper position stood, IB order cancelled.
- **Root cause**: (1) `data/symbol_registry.json` had no `lot_size` field; (2) `SymbolEntry` dataclass in `src/core/symbol_registry.py` had no `lot_size` attribute; (3) `src/paper_trading/entry_pipeline.py` applied `int()` casts for stocks but no lot-size rounding. Only `calculate_forex_size` used `lot_size` (for forex-specific pip math, unrelated).
- **Fix (v3.133.1)**:
  1. Added `lot_size: int = 1` to `SymbolEntry` + `_load_registry` reads it from JSON.
  2. Populated `lot_size: 100` on all 18 TSEJ symbols (via JSON round-trip script).
  3. Added `round_shares_to_lot(shares, lot_size)` helper in `src/core/position_sizer.py` — rounds DOWN, returns 0 when `shares < lot_size`.
  4. In `entry_pipeline.py`, after cash adjustments and before `min_position_value` check, apply the round; skip entry with an explicit log when `shares == 0`.
  5. Hypothesis invariant `test_round_shares_is_multiple_of_lot`: output is always `<= shares` AND a multiple of lot_size.
- **Rule**: **Every sizing path for exchange-traded stocks must respect `SymbolEntry.lot_size`.** Non-US exchanges have surprisingly diverse lot rules (TSE=100 always, HKEX=variable by price, ASX=no lot, SGX=typically 100). If adding a new exchange to the registry, look up its lot convention and populate `lot_size` in the JSON — a missing field defaults to 1 (no-op), not a broker error.
- **Blast radius if not fixed**: 18 TSE symbols (4063, 4519, 4661, 6098, 6367, 6501, 6758, 6902, 7203, 7267, 7974, 8035, 8058, 8306, 9432, 9433, 9983, 9984) — every IB entry signal fails silently (paper is fine, IB rejected). Discovered only because the user read the Telegram `/signals` error; no structural alarm existed.

## 194. Silent Cash Clip Drains Paper Equity (discovered v3.133.2, fixed v3.135.0)

- **Pattern**: `_validate_portfolio_integrity()` in `state_manager.py` originally clipped `portfolio.cash` to `$0.00` silently when cash < 0 on state load. The clip was **permanent** — lost dollars vanished from equity with no trade record and a single `logger.error` line that rotated out within days.
- **Example (2026-04-22)**: HYBRID and MAX paper portfolios each showed a **~620€ systematic gap** between `equity` and `initial_capital + sum(trade.pnl) + unrealized - total_commissions`. CONSERVATIVE/SMART/CARVER reconciled to the cent.
- **Root cause**: During concurrent entry sequences (futures with $800-1600 cash reservation), a race between entry cash-debit and exit cash-credit could leave intermediate state with negative cash. On daemon restart `_validate_portfolio_integrity` silently clipped. Specific to HYB/MAX (trade M2K-FUT most aggressively).
- **Mitigation (v3.133.2)**: Diagnostic logging added — error log now includes exact clip amount, open positions, realized P&L, peak equity, last 5 trades. Grep `"NEGATIVE CASH CLIP"`.
- **Structural fix (v3.135.0)**: `_validate_portfolio_integrity` now **raises `ValueError`** with an audit hint instead of silently clipping. The DB `ReconcileService` (v3.134.0) deterministically detects drift every 12 scan cycles, providing a durable second line of defence. Operational: HYB/MAX manually reset post-audit (2026-04-22).
- **Rule**: **Any silent recovery from a "corrupted" state must raise an exception or write a durable audit record outside rotating logs.** Rotating logs are operational; equity-impacting adjustments belong in `data/trading.db` breaker_events or decisions tables.
- **Detection**: `ReconcileService.check_all()` surfaces cash drift within 12 cycles. For legacy JSON: if `abs(stored_equity - (initial_capital + sum(trade.pnl) - total_commissions + unrealized)) > 50` for any portfolio, suspect clip.

## 195. DB Adapter Must Preserve Trade.pnl == pnl_gross Contract (v3.135.0 — caught in review before release)

- **Pattern**: When writing a DB adapter that converts a `Trade` dataclass to a dict for storage (`_trade_row_to_dict`), it is tempting to compute net P&L (`pnl - entry_fee - exit_fee`) and store it as the primary `pnl` value for "convenience". This breaks the project-wide invariant that `Trade.pnl` is **always gross** (before fees).
- **Example (v3.135.0)**: Initial implementation of `_trade_row_to_dict` in `src/telegram/_db_helpers.py` stored `pnl_net` in the `pnl` column. Telegram `/trades` and `/metrics` started reporting net-of-fees values while all other paths (JSON state, dashboard) still report gross — causing per-portfolio P&L divergence across display surfaces.
- **Fix**: `_trade_row_to_dict` reverted to preserve `trade.pnl` as gross. Fee subtraction happens **downstream at display time** (Telegram formatters, dashboard JS), not at storage. See rule at line 1332 and `exit_pipeline.py` where `trade.pnl` is assigned.
- **Rule**: `Trade.pnl` is ALWAYS gross. When writing any serializer, adapter, or DB row converter: store raw `trade.pnl`. The single site that subtracts fees is the display formatter. Any deviation requires an explicit `pnl_net` column — never overwrite `pnl`.

## 196. VaR/CVaR Monotonicity Broken by abs() at Tail Boundary (PR #32, v3.135.0 — found by Hypothesis)

- **Pattern**: `calculate_historical_var` returned `abs(sorted_returns[index])` as the loss magnitude. When the quantile index lands on a non-negative return (a gain or zero — possible when there are few losses relative to confidence level), `abs(0.0) = 0.0` while a lower confidence level lands on a genuine loss, yielding `VaR(c_hi) = 0 < VaR(c_lo) = 0.125`. This violates the monotonicity invariant: higher confidence must produce equal-or-larger VaR.
- **Example**: Hypothesis counterexample — returns list with 1 loss in 20 values at 95% confidence. `index = floor(0.05 * 20) = 1`. Sorted ascending: `[-0.125, 0.0, ...]`. VaR(0.95) = `abs(sorted[1]) = abs(0.0) = 0.0`. VaR(0.90): `index = floor(0.10 * 20) = 2`, `abs(sorted[2]) = 0.125`. So VaR(0.95) = 0 < VaR(0.90) = 0.125 — backwards.
- **Fix (commit `37798a0`)**: Changed both `calculate_historical_var` and `calculate_cvar` from `abs(x)` to `max(0.0, -x)`. A non-negative return correctly reports VaR = 0 (no loss at that confidence level); a genuine loss `-x` produces a positive magnitude. Monotonicity preserved.
- **Rule**: VaR/CVaR implementations that floor losses to a magnitude MUST use `max(0.0, -x)` not `abs(x)`. Add a Hypothesis `@given` test asserting `VaR(c_hi) >= VaR(c_lo)` for all confidence pairs — `abs()` passes unit tests with hand-picked inputs but fails on boundary counterexamples.
- **Related**: `tests/test_property_invariants.py` — VaR/CVaR invariant tests (commit `68ec462`).

## 197. DB Signal Adapter Silent TypeError on Real Scanner Dicts (_SignalAdapter, PR #37, v3.135.0)

- **Pattern**: `_SignalAdapter(**sig_dict)` was wrapped in a broad `except Exception: pass` in `state_manager.save_signals`. The real scanner dict uses `entry_price` (not `price`) and carries extra keys (`efficiency_ratio`, `atr`, `_cache_time`, etc.) while omitting `timestamp`, `confidence`, and `recommendation`. The `**sig_dict` expansion raised `TypeError` on every call. The silent except swallowed it, leaving `db.signals` empty in production — Telegram `/signals` showed 0 signals from DB immediately after cutover.
- **Example**: `_SignalAdapter(symbol="AAPL", entry_price=183.5, score=62, efficiency_ratio=1.2, ...)` raises `TypeError: __init__() got an unexpected keyword argument 'efficiency_ratio'` AND `TypeError: __init__() missing required argument 'price'`. The `except Exception: pass` discarded both errors.
- **Fix (commit `e7c80e9`)**: Explicit field mapping in the adapter: `entry_price` → `price`; default-fill `timestamp`, `confidence`, `recommendation` when absent; pop unknown extra keys before `__init__`. Replace `except Exception: pass` with `logger.warning(..., exc_info=True)`. See `src/paper_trading/state_manager.py`.
- **Rule**: Never `except Exception: pass` around dataclass construction — it is indistinguishable from a no-op. If an adapter can encounter unknown keys, handle them explicitly (pop/filter) rather than relying on a silent catch. See bug #5 (silent exception handlers).

## 198. IB Cold-Start Race: 5-Retry Budget Exhausted Before TWS API Ready (PR #39, v3.135.1 — 2026-04-28)

- **Pattern**: After a cold restart (battery loss, Sunday TWS auto-restart), `paper_trader_v4.py` exhausts all IB connection retries before TWS's Java API listener finishes initializing. The daemon then runs the full session without IB execution, silently using paper-only mode.
- **Example (2026-04-28)**: After TWS cold-restart at 10:00, paper_trader_v4 started, made 5 quick attempts over ~2 min, logged "IB connection failed after 5 retries", and ran without IB for the session. `/close ZC IB` later in the day failed to dispatch.
- **Root cause**: TWS API server takes 2–5 minutes after a cold start before it accepts connections. The original 5-round retry cap with no exponential delay has a total budget of ~2 minutes — not enough for a cold start. Warm restarts (mid-session, TWS already running) succeed immediately and never triggered this path in testing.
- **Fix (PR #39)**: `_connect_ib_with_backoff()` helper in `paper_trader_v4.py`. Retry schedule: 5s → 10s → 20s → 40s → 60s (cap), total 10-min budget. `sleep_fn=` parameter for test injection (no `time.sleep` monkey-patching).
- **Rule**: IB connection retry logic must budget for cold-start latency (2–5 min). Exponential backoff with a 10-min total budget is the minimum safe default. Never use a fixed retry count without a time-budget cap when the upstream process (TWS) has a variable startup time.
- **Test**: `test_connect_backoff_succeeds_on_third_attempt`, `test_connect_backoff_exhausts_budget`, `test_sleep_fn_injection` (6 tests in `tests/test_ib_connect_backoff.py`).

## 199. PositionRow Nullable Fields Propagate None Through Position.from_dict, Crash Arithmetic Comparisons (PR #41, v3.135.1 — 2026-04-28)

- **Pattern**: `Position.from_dict(d)` constructs a dataclass from a dict. When a nullable field is present in the dict with value `None`, the dataclass initializer receives `None` explicitly — bypassing the field's `default` or `default_factory`. Dataclass defaults only apply when a key is *absent* from the dict, not when it is present-and-`None`. Any downstream `if pos.margin_cost > 0` then raises `TypeError: '>' not supported between NoneType and int`.
- **Example (2026-04-28)**: DB row adapter `_position_row_to_dict` returned `{"margin_cost": None, "current_price": None, ...}` for positions with unset optional DB columns. `Position.from_dict(d)` set `pos.margin_cost = None`. Entry pipeline `if pos.margin_cost > 0` crashed with `TypeError`.
- **Root cause**: DB row adapters produce dicts with explicit `None` for missing columns (SQL NULL). `Position.from_dict` passes this dict directly to the dataclass constructor. The field default (`0.0`) is never applied because the key is present.
- **Fix (PR #41)**: `_position_row_to_dict` coerces all `float | None` fields before returning: `value if value is not None else 0.0`. Affected fields: `margin_cost`, `current_price`, `signal_score`, `atr`, `mae`, `mfe`, `highest_price`, `lowest_price`.
- **Rule**: Any dict-to-dataclass adapter that sources from a database MUST coerce all nullable columns to safe defaults before passing to the constructor. Never rely on dataclass field defaults to handle dict values that are explicitly `None` — they won't.
- **Corollary**: Before adding any `is not None` guard in consuming code, check whether the source adapter should have coerced the value at the boundary instead.

## 200. Phase Wiring Incomplete in main() — DB Integration Dormant Despite Full Test Coverage (PR #42, v3.135.1 — 2026-04-28)

- **Pattern**: A new dependency is wired correctly into a class constructor, tested at the constructor level, but `main()` (the actual production entry point) is never updated to pass the dependency. The class operates in a degraded no-op mode silently: all `if self._db is not None:` guards evaluate `False`.
- **Example (2026-04-28)**: `PaperTraderV4(trading_db=mock_db)` was tested with ~130 tests in Phase 2. `main()` called `PaperTraderV4(initial_capital=args.capital)` — no `trading_db=`. `self._db = None` for ~20 hours in production after cutover. Every DB write was silently skipped.
- **Root cause**: Test coverage focused on the class interface, not the `main()` construction site. The wiring gap in `main()` was not caught by unit tests because they inject the dependency directly.
- **Fix (PR #42)**: `_open_trading_db()` helper called from both `main()` code paths. Tests updated to spy on the `PaperTraderV4` constructor call (not just the class internals) to assert `trading_db is not None`.
- **Rule**: For any class with critical dependencies, add at least one integration test that calls `main()` (or the real construction site) and asserts the dependency is correctly wired. Constructor-level tests are necessary but not sufficient.
- **Grep check**: After wiring a new dependency into a class, search `main()` and all daemon entry points for the class instantiation. If the new arg is missing, the wiring is incomplete.

## 201. save_state Writes Only Aggregate (snapshots), Breaks Event-Source Invariants (PR #43, v3.135.1 — 2026-04-28)

- **Pattern**: In an event-sourced DB schema, writing only the aggregate table (`snapshots`) while leaving the event log (`cash_events`, `position_events`) empty causes `ReconcileService` to immediately report drift. The aggregate is a cache; the event log is the ledger. Any invariant that derives expected aggregate state from the event log will fail.
- **Example (2026-04-28)**: `_save_state_to_db` wrote `snapshots` rows but no `cash_events` or `position_events`. After the first save cycle that closed ZC-FUT, `ReconcileService` reported drift of -$2,267.40 on CARVER: `cash_events sum (0.00) ≠ snapshots.cash (9,897.60)`.
- **Root cause**: The initial `_save_state_to_db` implementation was written as a "snapshot writer" without understanding that `ReconcileService` validates the event log, not the snapshot alone. The event tables exist because they are append-only and auditable — skipping them broke the invariant immediately.
- **Fix (PR #43)**: Inside the atomic transaction, `_save_state_to_db` now diffs DB open positions vs current, writes `FULL_EXIT` events + deletes closed rows, writes `ENTRY` events for new positions, and writes a `RECONCILE` cash_event setting `sum(cash_events) == snapshots.latest.cash`. "RECONCILE" added to `cash_events._VALID_REASONS`.
- **Rule**: When writing to an event-sourced schema, ALWAYS write both the event (the cause) and the aggregate (the effect) in the same atomic transaction. Writing only the aggregate is not an optimization — it is a schema violation that breaks every downstream invariant.
- **Related**: `ReconcileService.check_all()` is the canary — any save cycle that misses events will be caught within 12 scan cycles.

## 202. Cutover Migration Gap + DB-First Load Amplifies Into Destructive JSON Shadow Wipe (PR #44, v3.135.1 — 2026-04-28)

- **Pattern**: A migration that seeds the DB with a partial state (positions + cash, but not trades_history) becomes destructive when the DB is then used as the primary source of truth on load. `DB.trades.get_closed() = []` is indistinguishable from "no trades ever happened". The empty list is written back to the JSON shadow on the next save, permanently wiping historical trades.
- **Example (2026-04-28)**: `cutover_v4db.py --apply` documented deferral of `trades_history` migration. After PR #42 activated DB-first load, `_load_state_from_db` read `DB.trades = []` for all portfolios, overwrote `portfolio.trades = []`, and the next `_save_state` wrote that empty list back to JSON → 363 historical trades wiped. Recovered from `paper_trading_v4.20260428_171725.backup`.
- **Root cause**: The migration gap was documented as deferred, but no fallback was implemented for the DB-live code path. A JSON-only system loading an empty list would have been benign (the list was in the JSON). A DB-first system loading an empty list and writing it back is destructive.
- **Fix (PR #44)**: In `_load_state_from_db`, when `db.trades.get_closed()` returns empty for a portfolio, fall back to `_read_trades_from_json_for_portfolio()` and log at INFO: "DB.trades empty; loaded N trades from JSON shadow as fallback (cutover bridge)". Also un-xfailed `test_round_trip_trades_preserved`.
- **Rule**: When migrating to DB-as-source-of-truth, every data category that is NOT yet migrated must have an explicit fallback to the legacy source. "Deferred migration" + "DB-first load" without a fallback is a data loss waiting to happen. The fallback is load-bearing until the migration is complete.
- **Corollary**: Auto-backup every 2 minutes was the only reason recovery was possible. Without `daemon_watchdog.py` backup hooks, reconstruction from `v4_decisions.jsonl` would have been incomplete. See feedback_restart_audit memory entry.

## 203. Physical-Deliverable Futures roll_days Must Cover First-Notice-Day Liquidation, Not Just Expiry (PR #46, v3.135.2 — 2026-04-29)

- **Pattern**: For physical-deliverable futures (CBOT grains ZC/ZW/ZS, etc.), IB liquidates open positions ~5-7 days BEFORE first notice day (the last business day of the month preceding delivery). `roll_days` configured purely against the expiry date misses this window: TWS fires a delivery-exposure modal that blocks the API, the bot's auto-roll never triggers, and positions must be closed manually.
- **Example (2026-04-28)**: ZC-FUT May 2026 expiry = 2026-05-14. With `roll_days=15`, `roll_date=2026-04-29`. TWS warned at 17:02 on 2026-04-28 (one day before the bot's roll trigger). Operator manually closed ZC across CARVER + MAX paper portfolios and the IB live position; CARVER netted ~$897 from two ZC cycles that day. Logged as deferred Bug #4 in the stabilization day post-mortem.
- **Root cause**: `roll_days` was calibrated against expiry alone, ignoring that IB enforces an earlier "first notice day" window for physical-deliverables. Cash-settled contracts (CL, GC, ES, HG, etc.) do not have this window; the issue is specific to physical settlement.
- **Fix (PR #46)**: Bumped `roll_days` 15 → 25 for `cbot_grain` (ZC, ZW) and `cbot_soybean` (ZS) in `src/core/futures_registry.py` and the matching `data/symbol_registry.json` entries. Surgical 3-line patch on the JSON to avoid full regeneration drift (HK `ib_symbol`, TSE `lot_size` from #193). New `roll_date` for ZC May 2026 = 2026-04-19, ~10 days before first notice day.
- **Rule**: For any physical-deliverable contract, set `roll_days` to expiry minus first-notice-day minus a 5-7 day liquidation buffer. Validate against IB's known auto-liquidation window for that asset class — do NOT assume cash-settled-style timing.
- **Test**: 6 tests in `tests/test_cbot_grain_roll_days.py` lock down the expected `roll_date` for ZC/ZW/ZS across the next several contract months.
- **Scope discipline**: Only the three CBOT grain contracts were changed. Other physical futures (e.g., HE/LE livestock, KC/SB/CT softs) keep current values until evidence of a similar TWS warning surfaces.

## 204. save_state Misses Partial Exits + Pyramiding; Direction-Sign Convention Latent Bug for Shorts (PR #47, v3.135.1 — 2026-04-29)

- **Pattern**: Event-sourced save logic that diffs only "added" vs "removed" symbols misses share-count changes within a *kept* symbol. The position remains in both DB and current snapshot, share count drops, but no `PARTIAL_EXIT` event is written. Aggregate stays consistent; the event log silently drifts. `ReconcileService` then crashes the daemon at startup with "position reconciliation drift: open=0 events=N" once the symbol fully closes (because the prior partial decrement was never logged).
- **Example (2026-04-29)**: NUAI history on CARVER: ENTRY +433, partial exit to 217 (silent — no event written), FULL_EXIT -217 → net events sum = +216, but open = 0. Daemon crashed at startup. Manual reconcile required (`db.position_events.record(CARVER, NUAI, PARTIAL_EXIT, -216, ...)`); SMART/MTN drift (events=8) post-merge required an auto-fix sweep over all portfolios.
- **Root cause (primary)**: PR #43's `_save_state_to_db` had three branches: NEW symbol → ENTRY event, REMOVED symbol → FULL_EXIT event, MISSING symbol-in-both → no-op. The third branch silently dropped partial exits and pyramiding (additional ENTRY on existing symbol).
- **Root cause (latent, found while fixing primary)**: PR #43's ENTRY/FULL_EXIT writers used `direction_sign` (`+1` for long, `-1` for short) when computing `delta_shares`. But `positions.shares` is stored as a positive absolute value (direction is a separate column). The reconciler invariant compares raw sums of event `delta_shares` against the absolute shares column. Mixing signed events with absolute aggregate shares would have broken every short position. No production short positions had been opened yet, so this bug never fired — but it would have, on the first short.
- **Fix (PR #47)**:
  1. In `_save_state_to_db`, for symbols present in BOTH the DB and current portfolio, compare share counts. Decrease → `PARTIAL_EXIT` event with negative delta. Increase → additional `ENTRY` event with positive delta (pyramiding). No-change → no-op.
  2. Removed `direction_sign` multiplication from ENTRY/FULL_EXIT delta calculations. Convention: ENTRY events always store positive `delta_shares`, EXIT events always store negative `delta_shares`, regardless of long/short. The `direction` column (separate) is the single source of long-vs-short truth.
- **Rule (event-source diff)**: When diffing aggregate state into events, always handle THREE cases — added, removed, AND changed-in-place. Missing the third case is the most common silent failure mode for event-sourced schemas. Write at least one test per case (added/removed/partial-decrease/pyramiding-increase).
- **Rule (sign convention)**: When the aggregate stores absolute values and direction separately, events MUST follow the same convention. Don't multiply event deltas by direction_sign just because "it makes the math work in one place" — the reconciler invariant compares against the absolute aggregate.
- **Test**: 5 new tests in `tests/test_save_state_partial_exit.py` (partial decrease, pyramiding increase, no-op, full lifecycle round-trip, short-position invariant). All 5 PR #43 tests still pass = 10/10 round trip.
- **Recovery procedure** (for future event-source drift): `db.position_events.record(<portfolio>, <symbol>, PARTIAL_EXIT, -<missing_delta>, ts=now)` to write the missing event. The aggregate is unchanged; only the event log is patched. Auto-backup before applying.

## 205. Trading on a Closed Exchange Creates IB Orphans — Three Failure Modes Unified (PR #53, v3.136.0 — 2026-04-30)

- **Pattern**: Three distinct failure modes converge on the same symptom — the bot fires a paper close after the underlying exchange has closed, IB cannot execute on the shut exchange, and the result is an IB orphan that persists overnight (or until the next operator intervention). Each sub-bug is independently dangerous; together they amplify into queue-thrashing and stale-state divergence.
  - **Sub-A (calendar fallback)**: `should_close_for_eod` had a fallback branch returning `True` whenever `t >= close_time`. Every cycle after market close fired EOD_CLOSE. Paper executed at the stale last-session price, IB couldn't execute, orphan created.
  - **Sub-B (trail-stops on stale ticks)**: `exit_pipeline.update_position` delegated to `evaluate_exit` even when the equity exchange was closed. With the live tick stuck at the last in-session price, trails could spuriously trigger.
  - **Sub-C (queue dedup gap)**: `exit_pipeline` queued closes in Yahoo format (`SPM.MI`); `reconciler` queued orphans in IB format (`SPM`). Dedup-by-symbol treated them as distinct. Consumer tried both per cycle, one failed (IB doesn't know `.MI`), one succeeded — wasted retries, noisy Telegram, queue grew unbounded.
- **Example (2026-04-29)**: SPM/VAR European stock orphans persisted overnight on multiple portfolios. `/close` retries spammed Telegram. Six stale items (SPM.MI, SPM, VAR.OL, VAR, AAPL, NVDA) accumulated in `data/state/ipc_queue/close_ib/`.
- **Root cause**: The bot's exit decision path treated "is the exchange open" as an implicit assumption rather than an explicit gate. Three different code paths each made the assumption and three different failure modes followed. The queue-format mismatch is the registry-pattern lesson re-learned: any inter-component IPC must commit to ONE canonical key format.
- **Fix (PR #53)**:
  1. `should_close_for_eod`: removed the `t >= close_time` fallback branch. Position now holds overnight if no other reason to exit; re-evaluated on next open.
  2. `update_position`: added market-hours gate at the top — return `None` when the symbol is equity-like AND the market is shut. Crypto / futures / forex (24h-ish markets) keep evaluating.
  3. `close_queue.append_ib_close_requests`: new `_normalize_to_ib_symbol(yahoo)` helper that converts via the symbol registry before dedup. Original Yahoo form preserved as `yahoo_symbol` (consumer's market-hours check already supports it).
- **Rule (calendar correctness)**: Any "should-we-close" decision must consult the exchange-open gate explicitly. Never rely on `t >= close_time` as a sufficient condition; use `is_market_open(symbol, t)`. The corollary: equity-like symbols (stocks, ETFs, CFDs that follow underlying) must defer ALL exit evaluation when the market is shut.
- **Rule (queue identity)**: Any IPC queue keyed by symbol must commit to ONE canonical format (Yahoo or IB) and normalise at the boundary. Mixing formats across producers leads to silent dedup failures. Preserve the original form in a sibling field if downstream consumers need both.
- **Test**: 17 new tests — `tests/test_trading_calendar.py` (3 for after-close defer + window regression guard), `tests/test_exit_pipeline.py` (3 for the trail/stop gate + crypto regression + 1 CFD regression update), `tests/test_close_queue_normalization.py` (11 for per-suffix normalization + cross-format dedup).
- **Detection**: Grep `data/state/ipc_queue/close_ib/` after each cycle. If duplicate entries with the same underlying contract exist (one Yahoo, one IB), the dedup is failing. Also: any exit log line stamped after `should_close_for_eod` near close_time + 1 minute is a regression of Sub-A.

## 206. Per-Portfolio Circuit-Breaker Calibration When Sizing Strategy Diverges (PR #54, v3.136.0 — 2026-04-30)

- **Pattern**: Two portfolios share an identical entry-filter pipeline but use different sizing strategies. The CARVER-sized portfolio absorbs dollar swings ~50-67% larger per trade than the SMART-sized portfolio for equivalent signals. A single global circuit-breaker (e.g., `daily_loss_limit_pct: -3.0`) halts the larger-swing portfolio ~1.5x more often than the smaller-swing portfolio for the same underlying alpha. Result: identical filter logic produces divergent trade counts purely because the breaker fires asymmetrically.
- **Example (2026-04-30)**: HYBRID and SMART had literally identical `can_enter_*` filters. Cumulative trade count: HYBRID 53 vs SMART 117. Today: HYBRID 0 ENTERs vs SMART 5 — HYBRID sat on "Daily loss limit (-5.6% <= -3.0%)" all day while SMART traded normally. The intent of HYBRID was always "SMART best-entries × CARVER best-sizing"; it could not realise that intent because CARVER-sized losses tripped the SMART-calibrated cap.
- **Root cause**: A single global threshold treated all portfolios as equivalent risk-budget consumers. When sizing strategy varies (Half-Kelly + ATR for CARVER vs fixed-fraction for SMART), the loss-distribution-per-trade also varies, and a fixed percentage threshold has different statistical meaning per portfolio.
- **Fix (PR #54)**: New `RiskConfig.daily_loss_limit_overrides: dict[str, float]` field. Production defaults: HYBRID/CARVER/MAX → `-5.0` (proportional to their ~50-67% larger swings), CONSERVATIVE/SMART unchanged at global `-3.0`. New `TradingConfig.get_daily_loss_limit_pct(portfolio_name)` helper resolves overrides case-insensitive with global fallback. `EntryPipeline._check_daily_loss_limit` reads through the helper; reason text reflects the per-portfolio limit so `/decisions` audits remain readable. Config 4-file sync: `config.yaml` + `src/config/dataclasses.py` + `src/config/loader.py` + `src/core/trading_config.py`.
- **Rule**: When portfolios share filters but diverge on sizing, the circuit-breaker thresholds (daily-loss, drawdown, weekly-loss, heat) must be per-portfolio, not global. Otherwise the breaker becomes a covert filter that blocks the larger-sizing portfolio more often regardless of underlying alpha. Calibrate threshold proportional to expected loss magnitude per trade.
- **Test**: 5 new tests in `tests/test_entry_pipeline.py` covering HYBRID at -4% allowed, HYBRID at exactly -5% blocked with reason, CONSERVATIVE/SMART blocked at -3.5% (no override), and helper case-insensitivity + unknown-portfolio fallback.
- **Detection**: If two portfolios share `can_enter_*` filters but cumulative trade counts diverge by > 30% over a multi-week window, suspect circuit-breaker miscalibration. Grep `data/v4_decisions.jsonl` for `"reason":"Daily loss limit"` per portfolio — asymmetric activation rates surface the asymmetry.

## 207. Estimator-vs-Truth Split: Paper Estimate at Decision Time, Real Value at Record Time, Accumulator Consistency Separately (PR #55, v3.136.0 — 2026-04-30)

- **Pattern**: Cost estimators (commissions, slippage, fees) serve TWO purposes — gating decisions before execution and recording history after. These purposes have different correctness criteria. The estimator is the only source of cost AT decision time (sizing, breakeven, profit/fee filter). For trades that actually went through IB, ground truth is available AFTER fill, on `position.ib_execution.commission` / `exit_commission`. Conflating the two — using the estimator everywhere or replacing the estimator with the real value retroactively — breaks one purpose to satisfy the other.
- **Example (2026-04-30)**: Paper-side commission estimate understated real IB charges by ~8x for European stocks (~14% for US). Replacing the estimator at decision time with "predicted IB cost" would require lookups before fill — impossible. Replacing the recorded value with the real IB commission post-fill is correct for historical analytics. But naively replacing `portfolio.total_commissions += real_commission` would break cash-management consistency: `portfolio.cash` was sized assuming the paper estimate; switching to real values mid-flight creates phantom drift.
- **Root cause**: Three independent cost surfaces — decision-time estimate (sizing input), historical record (analytics truth), operating-budget accumulator (cash math) — were being conflated as "the commission". They diverge by purpose: estimates are predictions; records are observations; accumulators are budget reservations.
- **Fix (PR #55)**:
  - New `_resolve_recorded_commissions(position, paper_entry, paper_exit)` helper in `src/paper_trading/exit_pipeline.py`. Returns paper estimates when `position.ib_execution is None`; otherwise reads `ib_execution.commission` / `exit_commission` and uses each value when present (`is not None`, NOT truthy — keeps real `0.0` from being mistaken for "no data"). Used at the Trade construction site in `exit_position` (full close).
  - **Estimator still runs** at decision time for ALL gating logic: sizing, dynamic breakeven, profit/fee filter, backtests. Unchanged.
  - **`portfolio.total_commissions` and `portfolio.cash` continue tracking paper estimates** for cash-management consistency. The trade-record-vs-accumulator divergence is intentional: trade record = historical truth, accumulator = paper operating budget.
  - `/metrics IB` reads trade fields directly → numbers get more accurate immediately for IB-executed trades. `/status`'s equity-derived realised reads the paper accumulator → breakdown stays self-consistent.
  - Partial exits stay on paper estimates for now (separate handling needed for `partial_exits[]` history; deferred to follow-up).
- **Rule (estimator-vs-truth split)**: Distinguish three cost surfaces explicitly:
  1. **Decision-time estimate**: paper estimator. Used for sizing, gating, backtests. NEVER replaced with predicted-real values (impossible before fill).
  2. **Historical record**: real value when available (`ib_execution.commission`), paper estimate as fallback. Used for analytics, `/metrics`.
  3. **Operating-budget accumulator**: paper estimate (consistent with what was reserved at decision time). NOT swapped to real values mid-flight, or cash math drifts.
- **Rule (None vs 0.0)**: When a real cost might legitimately be `0.0` (commission-free promotion, internalisation), distinguish "absent" from "zero" with `is not None`, never with truthy. Treating `0.0` as "missing" wipes legitimate zeros and falls back to estimates incorrectly.
- **Test**: 4 new tests in `tests/test_exit_pipeline.py::TestExitPosition` (real entry commission used, real exit commission used, paper-only fallback, deferred-close split path). 1 updated test from PR #51 (`test_total_commissions_no_double_count_on_ib_exit`) now asserts accumulator delta against `calculate_commission(...)` paper estimate, not against `trade.exit_commission` (which since this fix reflects IB real value).
- **Related**: bug #195 (Trade.pnl == pnl_gross contract — never store `pnl_net` in the primary `pnl` field). The split here is the same pattern: distinguish gross/net (display split) and estimate/real (record split) at the boundary, not by overwriting in-place.

## 208. Calendar Correctness Must Include Exchange Holidays, Not Just Hours and Weekends (PR #56, v3.136.0 — 2026-04-30)

- **Pattern**: Market-hours infrastructure that handles weekends and intraday hours but not public holidays produces orphans on holiday dates. The bot evaluates trail-stops against stale ticks (last close), tries to issue IB orders, and IB rejects → orphan created. Same failure mode as bug #205 sub-A/B but on a foreseeable schedule, not a state machine glitch.
- **Example (2026-04-30 → 2026-05-01)**: Without holiday handling, the bot tomorrow morning would have evaluated trail-stops for IFX.DE, RWE.DE, TTE.PA, EDP.LS, NESTE.HE, NOKIA.HE on Labour Day with all those exchanges shut, exactly reproducing the SPM/VAR incident from 2026-04-29 — except predictable a day in advance.
- **Root cause**: `is_market_open` and `should_close_for_eod` consulted weekday + hours but had no holiday awareness. Markets close on dozens of dates per year per region (Labour Day, Christmas, region-specific bank holidays, religious observances). A correctness gap on these dates manifests as orphan creation, identical to the closed-exchange pattern.
- **Fix (PR #56)**: New `MARKET_HOLIDAYS_2026` constant in `src/calendar/trading_calendar.py` — a dict keyed by market code from `MARKET_HOURS` (US/UK/EU/CH/JP/SG/HK/IN/AU/ZA/AR/NORDIC + country fallbacks FI/NO/SE/DK). Each value is a `frozenset[datetime.date]` of full-day closures. Coverage: 2026-05-01 (Labour Day for every market that observes it) + remaining 2026 fixed-date holidays. New `_is_exchange_holiday(market, dt)` helper returns `False` for any market not in the dict (unknown markets stay open — no regression for symbols the dict misses). Wired into `is_market_open` (returns `False`) AND `should_close_for_eod` (returns `(False, "Holiday (MARKET)")` so EOD does NOT fire — position holds across the holiday and is re-evaluated on next open).
- **Rule (calendar correctness, holiday)**: Market-hours infrastructure is incomplete without an exchange-holiday table per market. Hours + weekends + holidays are the three minimum gates. Treat unknown markets as open (no regression) but log a warning so coverage gaps surface.
- **Rule (annual maintenance)**: Hardcoded holiday dates require yearly maintenance. When 2027 begins, add `MARKET_HOLIDAYS_2027` and update `_is_exchange_holiday` to dispatch by year. Alternative: replace with the `holidays` Python package (out of scope for this hot fix; tracked for future PR).
- **Test**: 3 new tests in `tests/test_trading_calendar.py` — `test_may_1_eu_markets_closed` (2026-05-01 09:00 UTC: EU `is_market_open=False` AND `should_close_for_eod=(False, ...)`), `test_may_1_uk_us_jp_still_open` (UK Early May Bank Holiday is Mon May 4, not May 1), `test_may_4_uk_closed_eu_open` (inverse).
- **Detection**: After each new year, grep `MARKET_HOLIDAYS_<year>` and verify the year matches `now`. If a holiday landed on a known market and the bot fired EOD or trail evaluation that date, the holiday table is incomplete for that region.

## 209. IBC AutoRestartTime Token Re-Login Is Broken for Paper Accounts (PR #57, v3.137.0 — 2026-05-02)

- **Pattern**: IBC's `AutoRestartTime` setting tells TWS to bounce itself daily and re-authenticate using a cached token. On paper accounts, that cached re-login frequently fails with an "Unrecognized Username or Password" dialog that IBC has no handler for. TWS sits on the modal indefinitely (25+ minutes is typical), the API socket is up but unresponsive, and the bot's existing reconnect logic cannot un-stick it because the dialog blocks all RPC.
- **Upstream tracking**: IbcAlpha/IBC issue [#345](https://github.com/IbcAlpha/IBC/issues/345). Reported by multiple operators on paper accounts; live accounts appear less affected (different login flow with mandatory 2FA).
- **Real-world incidents**: 2026-04-30 and 2026-05-02 both produced multi-hour outages where TWS was running, the API port was open, but every order request hung. Logs showed the auth dialog had been on screen since the auto-restart at `23:45` UTC the previous day. Recovery required manual click-through on the TWS GUI.
- **Root cause**: IBKR's auth-server reset window (~07:00 UTC daily) invalidates cached login tokens. IBC's `AutoRestartTime` mode re-uses the cached credentials assuming validity, then has no UI logic for the resulting rejection. The dialog title varies ("Unrecognized Username or Password", "Login failed", "Connection failed") so even custom dialog handlers struggle to dismiss it reliably.
- **Fix (PR #57)**: Two-pronged. First, **disable** `AutoRestartTime=` (blank) in `%USERPROFILE%\Documents\IBC\config.ini` so IBC stops attempting the broken token re-login. Second, schedule a daily `ColdRestartTime=10:00` that performs a full credential re-login (paper accounts skip 2FA at this hour). Third, add a runtime safety net: bot supervisor (`paper_trader_v4._maybe_restart_ibc_via_command_server`) sends `RESTART\n` to IBC's CommandServer (port 7462) when the disconnect duration exceeds `IBC_RESTART_AFTER_S` (300 s) outside the IBKR reset window, with a 30-min anti-spam cooldown.
- **Rule (IBC config for paper accounts)**: NEVER set `AutoRestartTime=` to a non-blank value on paper accounts. Use `ColdRestartTime` only. The supervisor in `src/utils/ibc_command.py` is the recovery path for outages between cold restarts.
- **Test**: 7 new tests in `tests/test_ibc_command.py` (CommandServer client: success, IBC `ERROR` reply, timeout, refused, OSError, empty response, custom port). 14 new tests in `tests/test_ibc_supervisor.py` (trigger conditions: idle/short-disconnect/long-disconnect/inside reset window/cooldown active/cooldown elapsed; Telegram notification on success + failure paths). 6 new tests in `tests/test_ibkr_connector.py` (`disconnect_duration_s` tracking: stays None when connected, stamps on first disconnect, no reset on flapping, clears on reconnect).
- **Detection**: Look for `Restart.bat` or `Restart-TWS` events in IBC logs (`C:\IBC\Logs\ibc-*.txt`) clustered around 23:45-23:50 UTC followed by silence (no `Login successful`). If the API has been reachable but every order hangs for >5 min, the supervisor will fire RESTART and Telegram. If it does not (e.g., supervisor not deployed), `tasklist | findstr java` shows TWS running but `data/state/heartbeat/paper_v4.json ib_executor.connected` flips to false.
- **Maintenance**: Watch IbcAlpha/IBC #345 for upstream fix. When resolved, `AutoRestartTime` can be re-enabled and the supervisor becomes a true safety net rather than a primary recovery path.

## 210. Error 1102 Must Cancel the Bug #66 5-Minute Cooldown That Error 1100 Engaged (PR #58, v3.137.1 — 2026-05-03)

- **Pattern**: Error 1100 ("Connectivity between IB and TWS has been lost") engages a 5-min cooldown in `IBKRConnector.ensure_connected()` (Bug #66, v3.128.0) to prevent rapid reconnect cycling during TWS server-reset instability. Error 1102 ("Connectivity has been restored, data MAINTAINED") arrives seconds-to-minutes later when TWS recovers — but the cooldown does not look at 1102. The cooldown timer (`_last_error_1100_time`) and reconnect flag (`_needs_reconnect`) remain set until the full 5 min elapse, even though the connection is already healthy. Result: `ensure_connected()` keeps returning False during the cooldown, downstream callers think IB is down, and false alerts fire.
- **Real-world incident (2026-05-03 06:21-06:29 UTC)**: 1100 at `06:21:51`, 1102 at `06:23:09` (78 s later). Three "IB DISCONNECTED" Telegrams sent at `06:24`, `06:26`, `06:28` while the connection was actually healthy. No "IB RECONNECTED" Telegram fired when the cooldown expired at `06:29:21` because of Bug #211 (separate but related — see below).
- **Root cause**: `_on_error` early-returns on info codes including 1102 (`info_codes = {1102, 2103, 2104, ...}`). The early return correctly skipped the critical-error reconnect path but ALSO skipped the cooldown-clearing path. 1102 was treated as informational status only, not as a recovery signal authoritative enough to override the cooldown that 1100 had set.
- **Fix (PR #58)**: When `errorCode == 1102`, also clear `_last_error_1100_time = 0.0` and `_needs_reconnect = False` (alongside the existing `_data_lost_on_reconnect = False`). 1102 is IBKR explicitly telling us "you're fine"; honouring it cancels the now-spurious cooldown.
- **Defense in depth**: `ensure_connected()` adds a fallback — if the cooldown is active but `is_connection_alive()` (heartbeat round-trip via `reqCurrentTime`) returns True, treat the cooldown as expired and return True. Race-window protection in case the 1102 event has not been delivered to `_on_error` yet (network stack timing). The heartbeat is more authoritative than waiting for the IBKR farm-status broadcast.
- **Rule (recovery-signal authority)**: When IBKR sends an explicit recovery code (1102 = data maintained, 2104 = market-data farm OK, 2106 = HMDS farm OK, 2158 = secdefil OK), the connector MUST clear all related recovery state — cooldown timers, reconnect flags, data-loss flags — even when the code is logged as informational. Recovery signals override pessimistic state set by their critical-error counterparts. Treating recovery codes as logging-only leaves stale state that produces false alerts.
- **Rule (network round-trip beats broadcast)**: When recovery state is in doubt, prefer a real network round-trip (heartbeat) over waiting for the next IBKR farm-status broadcast. The broadcast cadence is unspecified; the round-trip is deterministic.
- **Test**: 4 new tests in `tests/test_ibkr_connector.py` for 1102 clearing the cooldown timer and reconnect flag. 2 new tests for `ensure_connected()` short-circuiting via `is_connection_alive()` during cooldown. Updated `test_cooldown_blocks_reconnect_after_1100` to match the new contract (cooldown only blocks when the connection is genuinely dead).
- **Detection**: Look for clusters of "IB DISCONNECTED" Telegrams within a 5-min window with no matching "IB RECONNECTED". Cross-reference with `logs/paper_trader_v4.log | grep "1100\|1102"` — if 1100 was followed by 1102 and Telegrams kept firing, the cooldown was not cleared.

## 211. IB Connection Notifications Must Use a State-Tracker, Not the `is_connected` Status Flag (PR #58, v3.137.1 — 2026-05-03)

- **Pattern**: Notification gating logic that compares `was_connected = self._connector.is_connected()` (status-based) with `now_connected = self._ib_executor.ensure_connected()` (return-based) does not detect transitions during a 1100/1102 flap. `is_connected()` only flips on actual `disconnectedEvent` callbacks; during a flap, the connector status stays CONNECTED throughout (no event fires), even though `ensure_connected()` is returning False because of the cooldown.
- **Concrete failure mode (2026-05-03 incident, second half)**: Pre-fix code set `was_connected = True` (status never changed during the 78 s 1100/1102 flap) and `now_connected = False` (cooldown blocking) → DISCONNECTED Telegram. After cooldown expired, `was_connected = True`, `now_connected = True` → no transition → no RECONNECTED Telegram. Operator saw three DISCONNECTED alerts and silence.
- **Root cause**: Two different sources of truth for "is the connection usable" — the connector's internal state machine (`is_connected()`, flips on events) and the recovery layer's effective availability (`ensure_connected()`, accounts for cooldowns). Transition diffs need both halves to come from the SAME source.
- **Fix (PR #58)**: Replace the `(was_connected, now_connected)` pair with a state-tracker `self._ib_last_notified_state` (`"connected"` / `"disconnected"` / `None` baseline). On the first cycle, `None` means "no notification has been sent yet" — establish baseline from current `currently_usable` without notifying. On subsequent cycles, diff `last_notified` against `currently_usable` (from `ensure_connected()`). New pure helper `_ib_connection_transition(last_notified, currently_usable) -> "disconnected" | "reconnected" | None` returns the next state to notify, only when the user's mental model differs from reality.
- **Rule (notification state-machine)**: For any transition diff that drives user-visible alerts, BOTH halves of the diff must come from the same source of truth. Mixing status flags (event-driven) with return values (effect-driven) produces silent omissions or duplicated alerts. State-trackers are simpler than two-source diffs and easier to test (the helper is pure).
- **Rule (notification baseline)**: First-cycle observation must establish baseline silently, not notify. The user starts with no mental model; the first transition is from "no expectation" to "current state", which is not actionable.
- **Test**: 6 new tests in `tests/test_ibc_supervisor.py` covering all four state transitions (connected→disconnected, disconnected→connected, connected→connected, disconnected→disconnected) plus the None baseline case. Verifies the helper is pure (no I/O, no clock).
- **Detection**: Look for asymmetric Telegram alerts — a DISCONNECTED with no matching RECONNECTED, or vice versa. If the asymmetry correlates with a 1100/1102 sequence in logs, the notification gating is using `is_connected()` (status) as one half of the diff. Migrate to a state-tracker.

## 212. `day_start_equity` Seeded From `initial_capital` Traps Below-Par Portfolios in a Permanent "Daily Loss" Halt (PR TBD, v3.137.14 — 2026-05-11)

- **Pattern**: A runtime daily-reset field (`Portfolio.day_start_equity`) is seeded in `__init__` to `initial_capital` and `day_start_date` to `today`. When state is loaded mid-day with an equity that diverged from par (e.g. $8.4K on a $10K account), the reset guard in `_check_daily_loss_limit` (`if portfolio.day_start_date != today:`) is already False, so `day_start_equity` stays at $10K. The "daily" P&L then computes as `(equity - 10000) / 10000` — the **cumulative drawdown since inception**, mislabeled and compared against the *daily* loss limit (-3% / -5%).
- **Concrete failure mode (2026-05-11)**: All five V4 portfolios sat $8.4K–$9.1K (weeks of accumulated drawdown). Every scan since 11:46 UTC logged `SKIP … Daily loss limit (-10.4% <= -3.0%)` etc. — entries halted across the board despite only **-$41 of real losses that day** (3 MET-FUT TIME_EXIT closes). CARVER was above par ($11K) so it dodged this trap, but was independently halted by `Portfolio heat 7.8% >= 6.0%`.
- **Root cause**: `state_manager._load_state` defaults a missing `day_start_date` to `today` and a missing `day_start_equity` to `initial_capital`. That pair is internally contradictory — "the day started today" but "the day started at par" — and the reset guard can't distinguish it from a legitimately fresh day. The same contradiction is baked into `Portfolio.__init__`.
- **Fix (PR TBD)**: Default `day_start_date` to `""` (empty sentinel) in both `Portfolio.__init__` and `state_manager._load_state`. An empty string is `!= today` by construction, so the first scan always runs the reset branch and seeds `day_start_equity = portfolio.get_equity()` (the real equity, positions included). Hot-patch for the live incident: set `day_start_date = "<yesterday>"` in `paper_trading_v4.json` and restart — the first scan resets it correctly.
- **Rule**: A "start of period" reference value must never default to a *constant* (par, initial capital) when the live value is knowable. Default it to a sentinel that forces recomputation on first use, or compute it eagerly from current state. A constant default that happens to equal the fresh-account value is indistinguishable from "correctly initialized" and silently rots once the account moves off that value. (Cousin of #57 / Bug #13 — the peak-equity ratchet trap — same family: a mis-seeded period reference imprisoning the risk logic.)
- **Test**: `test_entry_pipeline.py` already covers the reset branch (`"2020-01-01"` → today, equity re-seeded). `test_v4_parity.py` round-trips `day_start_date` through save/load. Existing tests set the field explicitly so the default change is non-breaking; full suite green.
- **Detection**: `SKIP … Daily loss limit (X% <= Y%)` where `X ≈ (equity / initial_capital - 1) * 100` rather than `(equity / day_start_equity - 1) * 100`. Cross-check `data/paper_trading_v4.json`: if `day_start_equity == 10000.0` while `equity` is materially different and `day_start_date == today`, the trap is active.

## 213. Scanner Must Drop Signals Whose Scorer Geometry Breaks at the Live Tick (PR TBD, v3.137.15 — 2026-05-13)

- **Pattern**: The signal scorer computes `stop_loss` and `target` relative to the bar close (`signal["entry_price"]`). The scanner then overwrites `signal["price"]` with the live tick so `entry_pipeline` records the actual fill price. When the live tick drifts past the original setup between scans — e.g. a 4h-bar SHORT scored at $120 where price collapsed to $98 — the stop/target are no longer geometrically valid at the live tick. Entering at the live tick would be a guaranteed-loss setup (SHORT with target *above* entry, or LONG with stop *above* entry). The DB validator correctly refused to store these signals, but the scanner kept regenerating the same broken signals every cycle, polluting the log.
- **Concrete failure mode (2026-05-11 → 2026-05-13)**: ~500/day `[STORE_REJECT]` warnings for SHORT signals on CSL.AX, 6758.T, IBTM.L, PRX.AS, BAYN.DE, G.MI — all variants of `short but stop_loss=121 / price=98 / target=117`. Every scan regenerated the same impossible setup.
- **Root cause**: Two distinct prices flow through the signal — the bar-close used by the scorer for stop/target geometry, and the live tick used by entry_pipeline for fill recording. The scanner overwrote the second without re-validating the first. The DB validator was a downstream check; the scanner had no upstream guard.
- **Fix (PR TBD)**: In `src/paper_trading/scanner.py:673-702` (right after the live-tick overwrite), check the scorer's stop/target geometry against the new price: a LONG (`score > 0`) requires `stop_loss < price < target`; a SHORT (`score < 0`) requires `target < price < stop_loss`. If either inequality breaks, drop the signal with a `[STALE_GEOM]` debug log including symbol, side, stop, price, target. The signal never reaches `entry_pipeline` or the DB validator.
- **Rule**: When two stages of a pipeline reference prices captured at different timestamps, any stage that mutates the price must re-validate every invariant computed against the prior price. Don't rely on downstream validators to catch the divergence — that converts a one-time miss into per-scan log pollution.
- **Test**: existing scanner / entry_pipeline / state_manager suites stay green — the new path only triggers on the exact condition the DB validator was already rejecting, so storage-positive paths are unchanged.
- **Detection**: `grep '\[STORE_REJECT\]' logs/paper_trader_v4.log | grep 'stop_loss=.* / price=.* / target='` — any output is a regression. Healthy state shows `[STALE_GEOM]` (debug, suppressed by default) instead.

## 214. IBC Hard-Kill Respawn Needs BOTH Env Strip AND DEVNULL Stdio Handles (PR TBD, v3.137.17 — 2026-05-13)

- **Pattern**: The hard-kill ladder (PR #61) terminates a wedged TWS/IBC and spawns `StartTWS.bat` via `subprocess.Popen`. From a non-interactive parent (the bot daemon), the launcher silently fails through two independent paths — and either failure on its own would be plausible to misdiagnose as the other.
- **Concrete failure mode (2026-05-09 incident)**: hard-kill triggered correctly, processes died, but every relaunch failed silently 4x in a row. Bot stayed disconnected for ~36 min before manual intervention.
- **Root cause #1 (env var inheritance)**: Windows security profiles set `NoDefaultCurrentDirectoryInExePath=1`. IBC v3.23.0's `StartIBC.bat` runs `pushd %JAVA_PATH% & java.exe -XshowSettings:properties` and depends on cmd.exe searching the current directory for the binary. With the env var inherited from the Python parent, cmd.exe refuses the implicit-cwd lookup, `java.exe` returns 9009 ("not recognised"), and StartIBC bails before TWS is invoked.
- **Root cause #2 (inherited stdio handles)**: `StartIBC.bat` captures JVM properties via `for /f "delims=" %%P in ('"java.exe -XshowSettings:properties"…') do …`. Inherited stdin/stdout/stderr handles from the non-interactive parent break that pipe; even with the env var fixed the `for /f` would still mis-parse.
- **Fix (PR TBD)**: `src/utils/ibc_hardkill.py` ships two coupled changes that **must stay together** — see the `relaunch_ibc` docstring "Two safeguards must stay together" note:
  1. New helper `_build_ibc_spawn_env()` returns `{k: v for k, v in os.environ.items() if k.upper() not in {"NODEFAULTCURRENTDIRECTORYINEXEPATH"}}`. Comparison is **uppercase-folded** — `os.environ.copy()` keys are stored uppercase as Windows holds them, even though `os.environ` itself behaves case-insensitively, so a naive `env.pop("NoDefault…", None)` matches nothing.
  2. `subprocess.Popen(...)` call now sets `stdin=subprocess.DEVNULL`, `stdout=subprocess.DEVNULL`, `stderr=subprocess.DEVNULL`, `close_fds=True` alongside `env=_build_ibc_spawn_env()`.
- **Rule (Windows env-var case)**: When stripping a known Windows env var from a child process env, always compare uppercase. `os.environ.copy()` returns a plain dict with uppercase keys regardless of the case the var was written with. The `os.environ` proxy hides this; the copy exposes it.
- **Rule (subprocess stdio for batch files)**: Any Windows `.bat` launcher invoked from a non-interactive Python daemon must receive `DEVNULL` for all three stdio handles plus `close_fds=True`. Inherited handles break `for /f` pipes, `findstr` chains, and any `cmd.exe` invocation that buffers stdout for its parent.
- **Rule (coupled fixes)**: When two independent root causes converge on the same symptom, document the coupling explicitly in the fix site. The `relaunch_ibc` docstring spells out "relaxing the I/O handles alone is not enough — both the env strip AND the DEVNULL handles must be in place" so a future reader cannot revert one without the other.
- **Test**: 2 new tests in `tests/test_ibc_hardkill.py` — `_build_ibc_spawn_env()` strips the var regardless of source-case (case-insensitive match), and `relaunch_ibc()` passes DEVNULL handles + the sanitised env to `Popen`.
- **Detection**: After a hard-kill fires, grep `C:\IBC\Logs\ibc-*.txt` for `java.exe is not recognised` or `9009`. If present, the env strip regressed. If `for /f` parsing produces empty output and TWS never starts, the stdio DEVNULL settings regressed.

## 219. Deprecated Config Section Left in `expected_sections` Floods Daemon stderr (PR TBD, v3.140.10 — 2026-05-19)

- **Pattern**: ``Config.validate()`` in ``src/config/loader.py`` compares
  the actual ``config.yaml`` top-level keys against a hard-coded
  ``expected_sections`` set and emits a *warning* (``Missing config
  sections (using defaults): {...}``) for any key in the set that the
  YAML omits. When a section is later removed from ``config.yaml`` (or
  renamed during a cutover), the validator entry typically survives
  because the warning is non-fatal and the surrounding tests still
  pass on default values. The result is a permanent per-startup
  warning that gets buried in stderr but never triggers a
  user-visible failure.
- **Concrete failure mode (v3.103.0 2026-03-02 → v3.140.10 2026-05-19, ~2.5 months)**: The
  unified executor (v3.103.0) replaced the standalone
  ``ib_live_v4.py`` and migrated config to the new ``ib_executor:``
  section. ``ibkr_live`` was deleted from ``config.yaml`` but its
  entry in ``expected_sections`` (line 190 of ``loader.py``) was not.
  Every cold start of ``paper_trader_v4.py``, ``telegram_daemon.py``,
  and ``scripts/serve_dashboard.py`` emitted
  ``Missing config sections (using defaults): {'ibkr_live'}``
  forever, flooding three stderr files. No alarm fired because the
  warning text wasn't a known failure pattern.
- **Root cause**: ``expected_sections`` is a *second* place that
  encodes the YAML schema (the first is ``Config._raw``-driven
  ``__init__`` defaults). When a section moves, the schema migrator
  edits the YAML and the dataclass, but the validator's
  awareness-set is not on most authors' mental sync map. Unlike
  ``unknown_sections`` (which catches *typos in new sections* — a
  hot-loop concern), ``missing_sections`` only fires on legacy
  deletions and gets ignored.
- **Fix (PR TBD)**: Removed the one orphan entry. The corrective
  long-term move is to source ``expected_sections`` from the same
  dataclass introspection that drives the loader bridge, so renames
  propagate automatically — tracked as tech debt alongside the
  Golden Rule #3 trinity consolidation. The four-line dataclass
  field-name inspection should land with the next loader refactor.
- **Rule (`expected_sections` is a 5th sync point — for now)**: When
  you DELETE a section from ``config.yaml`` (or rename one during a
  cutover), the four sync points (yaml + dataclass + loader bridge
  + trading_config re-export) extend to **five**: also remove the
  literal section name from the ``expected_sections`` set in
  ``src/config/loader.py``. Validate by booting one daemon clean
  and grepping its stderr for ``Missing config sections``. The set
  should *only* contain sections that ``config.yaml`` actively
  declares.
- **Rule (warnings are evidence, not noise)**: A persistent
  non-fatal warning in production stderr is a regression that has
  been told to nobody. Either elevate it to an error, fix it, or
  delete it — but do not let a startup warning live for years.
- **Detection**: Grep daemon stderr files for
  ``Missing config sections``. The set inside ``{...}`` is the list
  of orphan validator entries. Cross-check each name against
  ``config.yaml`` top-level keys; absent ones are dead and should be
  removed from ``expected_sections``.
- **Test**: All 335 config-related pytest tests pass unchanged. A
  future regression test would freeze the symmetric difference
  ``set(yaml_keys) ^ expected_sections`` to the empty set, but the
  fix landed without adding new tests (net-negative policy).

## 218. Multi-Currency Sums + Phantom Baselines in IB-Aware Displays (PR TBD, v3.140.1 — 2026-05-18)

- **Pattern A — multi-currency 1:1 sums**: any aggregation over
  `unrealized_pnl` / `realized_pnl` / `cost_basis` from an
  IB-multi-currency portfolio (positions in JPY, GBP, AUD, EUR, USD
  simultaneously) must FX-normalise to USD **at the per-position
  level** before summing. The IB API reports these fields in the
  *contract's local currency*; a naive sum mixes scales and produces
  display values like "-355" for a JPY position whose USD P&L is
  -$2.38, or column totals that are off by factor 1.5x in either
  direction depending on which currencies dominate. Recurring failure:
  v3.140.1 found 3 sites in `src/telegram/commands_basic.py` doing
  this; all 3 already had the `fx_rate` field available in the
  heartbeat (populated by `IBExecutor.get_ib_positions()`) but didn't
  use it.
- **Pattern B — phantom-baseline P&L**: any display that combines
  `Eq` from a broker NLV with `Tot` from a paper-style ledger formula
  silently violates `Eq = initial + Tot`. The paper portfolios in
  this codebase all start from a known `$10K` and satisfy the
  invariant; the IB live column does not (broker funding +
  dividends + FX + interest are baked into NLV but absent from the
  trade ledger). Showing both side-by-side without a baseline
  conversion produces phantom values like `Tot_IB=-$868` for an
  account that's actually up.
- **Fix (v3.140.1) — Pattern A**: multiply every `unrealized_pnl` by
  the per-position `fx_rate` at every aggregation site. Centralise
  the conversion close to the data source if you find yourself
  repeating it more than 3 times.
- **Fix (v3.140.1) — Pattern B**: `src/utils/ib_baseline.py` persists
  the first observed NLV under StateStore namespace `ib` /
  key `baseline`. Display computes `Tot_IB = NLV_now - baseline`
  (economically meaningful: account-value delta since bot took over)
  instead of the paper-style formula. Idempotent capture in
  `paper_trader_v4._compute_ib_metrics` — first valid reading wins,
  operator can rewrite via future `/baseline reset` command.
- **Rule (FX-aware aggregation)**: any sum over a field that can be
  in different currencies per row must FX-normalise per row, not
  per sum. The cost is one multiplication per row; the cost of
  forgetting is a display number that looks plausible but is wrong
  by a factor of 50-100.
- **Rule (cross-source invariants)**: if your display side-by-sides
  two columns derived from different sources (broker live state vs
  paper trade ledger), surface the shared invariant explicitly. Two
  formulas that both look reasonable on their own can produce
  visibly inconsistent results when juxtaposed.
- **Detection**: `/status` IB column. If `Eq - Tot` doesn't match
  what you remember as account funding, baseline is wrong or
  missing. If a position's IB column value is implausibly large
  relative to its size (e.g. -355 for 1600 JPY shares), FX
  conversion is missing.

## 217. Cold-Start IB Init Failure Must Periodic-Retry, Not One-Shot (PR TBD, v3.140.0 — 2026-05-18)

- **Pattern**: `paper_trader_v4._init_ib_connection` exhausts its 10-minute
  exponential backoff at boot. The helper returns with `_ib_executor = None`
  and **no further retry path exists** until the daemon is restarted. Every
  cycle after boot trades paper-only silently; Telegram /status still shows
  "running" because the daemon itself is healthy. Recurring outage: the
  2026-05-15 ~7h paper-only stretch and the 2026-05-17 21:49-23:40 stretch
  both fit this pattern exactly. Documented in feedback memory
  `feedback_ibc_supervisor_startup_gap.md` for nine months before this fix.
- **Why the existing supervisor doesn't catch it**: the 3-tier IBC
  escalation ladder (state-tracker → soft RESTART → hard-kill) only runs
  when `_ib_executor is not None` — it lives inside the supervisor block
  that checks `self._ib_executor.ensure_connected()`. When the executor
  itself was never created, there is no object to call `ensure_connected`
  on, and the entire ladder is dead code on that code path.
- **Fix (v3.140.0)**: `PaperTraderV4._maybe_retry_ib_init(in_reset_window)`
  runs from `run_cycle` every cycle. It increments `_cycles_since_ib_retry`
  and, after `_ib_retry_interval_cycles` (default 10 ≈ 10 min on 60 s
  scans), calls `_init_ib_connection()` again. Resets counters on success
  and emits a Telegram "IB RECONNECTED (cold-start retry succeeded after
  X min)". Skipped during the 06:55-07:20 UTC IBKR reset window for the
  same reason the runtime supervisor skips it.
- **Rule (one-shot init for a stateful resource is always wrong)**: any
  resource that can fail to initialize *and* whose continued absence
  silently degrades the daemon's behaviour must have a periodic retry
  loop, not a single boot attempt with a "good luck" log line. The boot
  attempt is an optimisation, not a contract.
- **Rule (observability ≠ recovery)**: enriching the "abandoned" log
  line with `probe_summary()` (also in v3.140.0) tells you *why* the
  boot init failed, but the daemon still trades paper-only forever
  without the retry loop. Diagnostic clarity and self-healing are
  independent properties — implementing one does not satisfy the other.
- **Test**: 17 tests in `tests/test_system_probe.py` cover the probe
  itself; the retry behaviour is exercised by leaving the bot running
  without TWS, then starting TWS and confirming reconnect within ~10
  min via the new Telegram notification + heartbeat
  `ib_executor.disabled_since` going `null`.
- **Detection**: heartbeat field `ib_executor.disabled_since` non-null
  for >15 min while `ib_configured=true` indicates the retry path is
  not working. Bot log search for `IB executor disabled for N min —
  retrying init` confirms the retry counter is firing.

## 216. State-Tracking Invariants Must Exclude Non-Event-Sourced Portfolios (PR TBD, v3.138.1 — 2026-05-15)

- **Pattern**: A reconciliation invariant of the form
  `SUM(event_log.delta) == latest_snapshot.value` is correct for an
  *event-sourced* portfolio where every state change is appended to the
  event log first, then aggregated into a snapshot. It is structurally
  wrong for a *broker-sourced* portfolio whose snapshot value is fetched
  from the broker API directly and whose event log is empty by design.
  Applying the same invariant to both classes produces a drift equal to
  `-snapshot.value` on every check, the moment the first broker snapshot
  is persisted.
- **Concrete failure mode (2026-05-15 incident)**: v3.138.0 added
  `portfolio="IB_LIVE"` rows to the existing `snapshots` table so the
  dashboard could compute IB closed-equity exactly. `IB_LIVE` has no
  `cash_events` rows (its cash is broker-sourced — `net_liquidation`
  from the IB API). `ReconcileService.check_cash_invariant()` still
  iterated over `set(event_sums) | set(latest_cash)`, so the second
  daemon restart of the day hit
  `ReconciliationError: cash reconciliation drift: IB_LIVE: -8458.09`
  and blocked startup. TWS was simultaneously down (twice in one day),
  so the daemon could not self-recover.
- **Root cause**: The cash invariant conflates two distinct sources of
  truth for portfolio cash — the event-log ledger (paper portfolios) and
  the broker API snapshot (IB_LIVE). They are both legitimately written
  to the `snapshots` table by different code paths (`_save_paper_snapshot`
  vs `_save_ib_snapshot`), but only one of them backs the snapshot with
  events. The v3.138.0 changelog flagged this explicitly ("future
  reconcile checks must special-case `portfolio='IB_LIVE'`"); the gap
  shipped anyway because the invariant ran on a code path no test
  covered with an `IB_LIVE` snapshot row present.
- **Fix (PR TBD)**: `src/persistence/trading_db/reconcile.py` adds a
  module-level frozenset `_NON_EVENT_SOURCED_PORTFOLIOS = {"IB_LIVE"}`
  and subtracts it from the portfolios `check_cash_invariant()`
  iterates. `check_position_invariant()` and `check_trade_linkage()` are
  unaffected — `IB_LIVE` positions and trades are tracked through the
  same shared tables, only its **cash** is broker-sourced.
- **Rule (per-class invariants)**: When a single table holds rows from
  two classes of writers (event-sourced + broker-sourced, computed +
  imported, validated + trusted), every cross-row invariant must
  declare which class it applies to. A frozenset of exempt keys at the
  invariant site is the simplest expression of this and extends to a
  third class with one line. Do not assume "the rest of the system
  doesn't write to this table" — the v3.138.0 IB snapshot path was
  added in isolation and the invariant did not know it existed.
- **Rule (act on documented follow-ups before they bite)**: A
  changelog or docstring note saying "future reconcile checks must
  special-case X" is a deferred TODO with a fail-closed enforcement
  point waiting for it. If the enforcement point exists and the
  special case does not, the next restart that activates the path is
  the regression test. Either land the special case in the same PR
  that introduces the new writer, or wrap the invariant in a feature
  flag until it does.
- **Detection**: `ReconciliationError: cash reconciliation drift:
  IB_LIVE: -<approx-snapshot-value>` at startup, where the drift
  magnitude tracks IB account equity to the cent (it equals
  `-(latest IB_LIVE snapshot.cash)` because `event_sums.get("IB_LIVE",
  0.0)` returns 0). Any other broker-sourced portfolio added later
  produces the same signature with its own name.
- **Test**: 26 existing reconcile tests stay green. Future test
  addition (TODO): a snapshot row with `portfolio="IB_LIVE"` plus zero
  matching `cash_events` rows must NOT raise — current suite does not
  cover this because no fixture seeds an `IB_LIVE` snapshot row.

## 215. Scanner Must Drop Unsizeable Signals at Source, Not Push shares=0 to entry_pipeline (PR TBD, v3.137.18 — 2026-05-13)

- **Pattern**: Scanner computes per-symbol shares from ``max_position / price_usd`` and rounds to the exchange's board lot (TSE = 100, HKEX = 1000). If one full board lot costs more than ``max_position``, the scanner sets ``shares = 0`` and still appends the signal to the scan output. Downstream ``entry_pipeline.enter_position`` correctly rejects the signal (``src/paper_trading/entry_pipeline.py:778-780``) but logs ``Invalid shares/price for {SYM}: shares=0`` once per portfolio per scan — about 700 warnings/day on 6758.T and the rest of the TSE block, drowning real signal in noise.
- **Concrete failure mode**: Sony 6758.T trades at ~$3,400 JPY ≈ $23 USD. With $10K paper equity and ``max_position_pct = 20%``, ``max_position ≈ $2,000``. ``shares = $2,000 / $23 ≈ 87``. Rounded up to one TSE board lot = 100 shares costing $2,300 USD, which exceeds ``max_position`` → ``shares = 0``. Every TSE symbol that hits this regime emits 5 warnings per scan (one per portfolio), 12 scans/hour, 8 trading hours/day — back-of-envelope ~700/day matches observed log volume.
- **Root cause**: Bug #193 (v3.133.1) added ``lot_size`` to the registry and put the rounding logic in ``entry_pipeline``, but the scanner kept its own ad-hoc board-lot rounding that produces ``shares = 0`` and silently passes the signal through. The "I cannot size this" decision is made twice and the "abandon this signal" decision is made nowhere.
- **Fix (PR TBD)**: After ``signal["shares"]`` is set in ``Scanner.scan_for_signals``, check for ``signal["shares"] == 0`` and ``continue`` with an ``[UNSIZEABLE]`` debug log. Nothing reaches the entry pipeline; warning floodgate closes.
- **Rule (filter at source, log once)**: When a producer can locally determine that a signal/order/event is unactionable for a known structural reason (board lot too large, market closed, instrument disabled), filter it AT the producer with a single debug log. Don't push degenerate values (shares = 0, price = 0, qty = NaN) downstream "for later validation" — the validator will log once per pass per consumer, multiplying noise by `passes × consumers`.
- **Test**: Existing scanner / entry_pipeline / state_manager suites stay green (the dropped signals were already being rejected; only the log line moved earlier).
- **Detection**: Grep `paper_trader_v4.log` for ``Invalid shares/price``. Spike on 4h boundaries during the Tokyo afternoon session indicates the TSE regime. After fix, the same diagnosis lives in `[UNSIZEABLE]` DEBUG (not WARNING) — visible only at ``log_level=DEBUG``.
