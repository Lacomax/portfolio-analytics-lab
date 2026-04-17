# Security Audit Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Comprehensive security audit of all 7 attack surface areas, producing a prioritized findings report with concrete fixes.

**Architecture:** 7 parallel read-only agents (one per security domain) + 1 pip-audit command + 1 synthesis step. Each agent reads all files in its domain, traces data flows, checks edge cases, and reports findings. No code modifications during audit — findings only.

**Tech Stack:** Claude Code agents (read-only), pip-audit (dependency CVEs), markdown reports

---

### Task 1: Run pip-audit for Dependency CVEs

**Step 1: Install pip-audit**

Run: `pip install pip-audit`

**Step 2: Run pip-audit scan**

Run: `pip-audit --format=markdown --desc 2>nul || pip-audit`
Expected: Table of vulnerabilities (or "No known vulnerabilities found")

**Step 3: Save output**

Save pip-audit output to `findings/SECURITY_AUDIT_DEPS.md` with header:
```markdown
# Security Audit — Dependency CVEs (pip-audit)
Date: 2026-02-22
```

---

### Task 2: Launch 7 Parallel Security Agents

Launch ALL 7 agents simultaneously using the Task tool. Each agent is read-only (Explore type). Each agent saves its findings to `findings/SECURITY_AUDIT_S{N}.md`.

**IMPORTANT**: All 7 agents run in parallel in a single message. Each agent writes its own findings file.

---

#### Agent S1: IBKR Integration Security

**Files to read (ALL of these, full content):**
- `ib_live_v4.py`
- `src/ib_live/connection_manager.py`
- `src/ib_live/entry_executor.py`
- `src/ib_live/exit_executor.py`
- `src/ib_live/helpers.py`
- `src/ib_live/ib_data_fetcher.py`
- `src/ib_live/notifications.py`
- `src/ib_live/reconciliation.py`
- `src/ib_live/scanner.py`
- `src/ib_live/state_manager.py`
- `src/ib_live/status_printer.py`
- `src/ib_live/trader_state.py`
- `src/ib_live/contract_mapper.py`
- `src/ib_live/constants.py`
- `.env` (check permissions and content)

**Audit checklist:**
1. How are IB credentials handled? Are they hardcoded anywhere?
2. Does `connection_manager.py` use fixed or random client_id? (Fixed=10 per MEMORY.md)
3. Can IB session tokens leak into log files? Check every `logger.*()` call
4. Can IB error messages expose account info to Telegram notifications?
5. Is `wait_for_fill()` called before EVERY state write? (entry, exit, partial exit, bracket modify)
6. Can `placeOrder()` be called with negative quantity, zero price, or NaN?
7. What happens if IB connection drops mid-order? Is there a dangling state?
8. Check `reconciliation.py` — can phantom position import create fake P&L?
9. Are bracket orders validated before submission (stop price > 0, limit > 0)?
10. Check for generic `except Exception` blocks that silently hide order failures

**Report format:** Save to `findings/SECURITY_AUDIT_S1.md`
```markdown
# S1: IBKR Integration Security
| Severity | File:Line | Finding | Proposed Fix |
```

---

#### Agent S2: Telegram Bot Security

**Files to read (ALL of these, full content):**
- `telegram_daemon.py`
- `src/telegram/commands_actions.py`
- `src/telegram/commands_analytics.py`
- `src/telegram/commands_basic.py`
- `src/telegram/commands_market.py`
- `src/telegram/formatters.py`
- `src/telegram/scheduler.py`

**Audit checklist:**
1. Is `_is_authorized()` called on EVERY command handler? Check each `@handler` registration
2. Can a group chat member (not the owner) send commands?
3. Input sanitization on `/close SYMBOL` — is symbol validated? Max length? Character set?
4. Input sanitization on `/close SYMBOL PORTFOLIO` — is portfolio whitelisted?
5. Can `/pause` or `/resume` be sent by unauthorized users?
6. Does any command handler log or send the bot token, chat_id, or account info?
7. Can malformed callback data crash the bot? (inline keyboard callbacks)
8. Are there command injection vectors via f-string formatting of user input?
9. Rate limiting — can an attacker flood the bot with commands?
10. Does `_safe_reply()` sanitize output, or could a crafted symbol name inject HTML/markdown?
11. Check `scheduler.py` — can scheduled messages leak portfolio P&L to wrong chat?
12. Check `.env` loading — what if TELEGRAM_BOT_TOKEN contains shell metacharacters?

**Report format:** Save to `findings/SECURITY_AUDIT_S2.md`

---

#### Agent S3: Dashboard & Network Security

**Files to read (ALL of these, full content):**
- `scripts/serve_dashboard.py`
- `scripts/dashboard_static/index.html`
- `scripts/dashboard_static/app.js`
- `scripts/dashboard_static/style.css` (if exists)

**Audit checklist:**
1. What address does the server bind to? (Should be 127.0.0.1, NOT 0.0.0.0)
2. Is there any authentication on `/api/data`? Could someone on the network access it?
3. Path traversal: Can `GET /../../etc/passwd` bypass the static file checks?
4. Test the path traversal filter: Does it check `..` AFTER URL decoding? (`%2e%2e` bypass)
5. CSP header: What values? Does it use `unsafe-inline` or `unsafe-eval`?
6. CORS: Are there CORS headers? What origins are allowed?
7. X-Content-Type-Options, X-Frame-Options headers present?
8. Does `/api/data` expose sensitive data (account numbers, credentials, exact equity)?
9. Can a crafted JSON response from the API cause XSS in `app.js`? (DOM injection via symbol names)
10. Are CDN scripts loaded with integrity hashes (SRI)?
11. Does the server handle large requests? (DoS via oversized GET/POST)
12. Check if `--port` flag allows binding to privileged ports without warning

**Report format:** Save to `findings/SECURITY_AUDIT_S3.md`

---

#### Agent S4: Data Flow & Validation Security

**Files to read (ALL of these, full content):**
- `src/market_data/hybrid_fetcher.py`
- `src/market_data/live_fetcher.py`
- `src/market_data/ohlcv_cache.py`
- `src/indicators/core.py`
- `src/signals/unified_scorer.py`
- `src/signals/validation.py`
- `src/signals/macro_scorer.py`
- `src/core/symbol_registry.py` (data validation on load)

**Audit checklist:**
1. What happens if Yahoo returns NaN for Close price? Trace the full path: fetch → indicator → scorer → entry
2. What happens if Yahoo returns 0 for Close price? Does ATR become 0? Does position size → infinity?
3. What happens if Yahoo returns negative prices?
4. What happens if yfinance returns an empty DataFrame (no data)?
5. What happens if yfinance returns fewer bars than expected (e.g., 5 bars instead of 200)?
6. Can a MITM attack inject crafted OHLCV data via yfinance? (HTTPS only?)
7. Does `ohlcv_cache.py` validate cached data before using it? Can corrupt cache cause bad trades?
8. In `unified_scorer.py`: are there division-by-zero risks in RSI, MACD, or Bollinger calculations?
9. In `macro_scorer.py`: what happens if BHP/copper/VIX data is unavailable? Does it return 0 or crash?
10. Can a crafted symbol name in `symbol_registry.json` cause path traversal or injection?
11. Does `hybrid_fetcher.py` validate IBKR data differently from Yahoo data?
12. Check for pandas `SettingWithCopyWarning` patterns that could cause silent data corruption

**Report format:** Save to `findings/SECURITY_AUDIT_S4.md`

---

#### Agent S5: Financial Logic Bugs

**Files to read (ALL of these, full content):**
- `src/core/position_sizer.py`
- `src/core/entry_filters.py`
- `src/core/exit_engine.py`
- `src/core/constants.py`
- `src/core/types.py`
- `src/paper_trading/constants.py`
- `src/paper_trading/entry_pipeline.py`
- `src/paper_trading/exit_pipeline.py`
- `src/paper_trading/portfolio.py`
- `src/paper_trading/scanner.py`
- `src/core/trading_config.py`
- `src/config/dataclasses.py`
- `config.yaml` (position limits section)

**Audit checklist:**
1. Position sizing: Can `max_position_pct` (stored as 20.0) ever be used WITHOUT dividing by 100? Search for every usage
2. Can `calculate_position_size()` return a negative number? What happens downstream?
3. Can a position be opened with 0 shares? What happens to P&L calculation?
4. Circuit breaker bypass: If daily_loss check raises an exception caught by generic `except`, do entries continue?
5. Cooldown bypass: Can `smart_cooldown` be reset by a daemon restart? (State persistence check)
6. Correlation filter bypass: If `check_correlation()` fails with exception, does the entry proceed?
7. MAX_POSITIONS = 10 — is this enforced in ALL entry paths (paper, IB, every portfolio)?
8. Per-asset limits (stocks 9, crypto 0, futures 4, forex 3, CFDs 3) — enforced everywhere?
9. Partial exit in CARVER: Does `check_smart_partial_exit()` correctly calculate remaining shares? Edge case: 1 share position
10. What happens if `equity <= 0`? Can negative equity cause position sizer to open short positions?
11. Time exit: Can `time_exit_hours` be bypassed if system clock is wrong?
12. Trailing stop: Can tier2 trailing (0.85x ATR) be tighter than the current price spread? (Immediate exit)
13. Entry filter chain: If ANY filter raises exception, does the entry proceed or halt?
14. Can `min_position_value = 200` be bypassed? What if price drops between sizing and entry?
15. R:R check: Can a signal with R:R < 1.2 bypass the filter via floating point comparison?

**Report format:** Save to `findings/SECURITY_AUDIT_S5.md`

---

#### Agent S6: File System & State Security

**Files to read (ALL of these, full content):**
- `src/utils/file_io.py`
- `src/utils/notification_queue.py`
- `src/paper_trading/state_manager.py`
- `src/ib_live/state_manager.py`
- `daemon_watchdog.py`
- `.gitignore`
- `.env` (permissions check)

**Audit checklist:**
1. Does `safe_write_json()` use atomic writes (write to temp file, then rename)?
2. What happens if disk is full during state write? Is old state preserved?
3. Are log files rotated? What if logs fill the disk?
4. Can `data/paper_trading_v4.json` be corrupted by concurrent daemon access?
5. Does FileLock properly handle stale lock files (e.g., after crash)?
6. Are any sensitive values (credentials, account numbers) written to state files?
7. Does `.gitignore` exclude ALL sensitive files? (.env, data/*.json, logs/)
8. Can `daemon_watchdog.py` be tricked into running arbitrary commands? (Process spawning)
9. Is `notification_queue.py` file-based IPC safe from injection? (Daemon writes, Telegram reads)
10. What happens if `data/` directory doesn't exist? Silent failure or crash?
11. Are backup/temp files cleaned up? (`.json.tmp`, `.json.bak`)
12. Can symlinks in `data/` directory be followed to read arbitrary files?

**Report format:** Save to `findings/SECURITY_AUDIT_S6.md`

---

#### Agent S7: Race Conditions & Concurrency

**Files to read (ALL of these, full content):**
- `paper_trader_v4.py`
- `src/paper_trading/scanner.py`
- `src/paper_trading/entry_pipeline.py`
- `src/paper_trading/exit_pipeline.py`
- `src/paper_trading/state_manager.py`
- `src/core/circuit_breaker.py` (if exists, or find circuit breaker logic)
- `daemon_watchdog.py`

**Audit checklist:**
1. Can two scanner cycles overlap? (Scan takes longer than 5-minute interval)
2. Can exit pipeline and entry pipeline run concurrently on the same portfolio?
3. If paper_trader_v4.py crashes mid-cycle, is state consistent? (Partial writes)
4. Can `daemon_watchdog.py` restart a daemon while it's still writing state?
5. TOCTOU in position limits: Check limit → open position. Can two entries pass the check simultaneously?
6. TOCTOU in correlation: Check correlation → enter. Can two correlated entries both pass?
7. Can two daemon instances run simultaneously? (PID file check)
8. What happens if system clock changes (DST, NTP adjustment) during a scan cycle?
9. Can close_requests.json be written by Telegram while paper_trader reads it? (File-based IPC race)
10. Does the heartbeat mechanism detect zombie processes correctly?
11. Can `--reset` and normal operation race? (User resets while daemon is scanning)
12. EU/US/Asia/Crypto markets scanned sequentially or in parallel? Can one block others?

**Report format:** Save to `findings/SECURITY_AUDIT_S7.md`

---

### Task 3: Synthesis — Merge and Prioritize All Findings

After ALL agents complete and pip-audit finishes:

**Step 1: Read all 8 findings files**

Read:
- `findings/SECURITY_AUDIT_S1.md` through `S7.md`
- `findings/SECURITY_AUDIT_DEPS.md`

**Step 2: Create synthesis report**

Save to `findings/SECURITY_AUDIT_2026-02-22.md`:

```markdown
# Security Audit Report — 2026-02-22

## Executive Summary
- Total findings: N
- CRITICAL: N | HIGH: N | MEDIUM: N | LOW: N
- Top 3 risks: ...

## CRITICAL Findings
(merged from all agents, deduplicated)

## HIGH Findings
(merged from all agents, deduplicated)

## MEDIUM Findings
(merged from all agents, deduplicated)

## LOW Findings
(brief list, no details needed)

## Dependency CVEs
(from pip-audit)

## Positive Security Findings
(what's working well — important for confidence)

## Recommended Action Plan
1. Immediate (fix today): ...
2. Short-term (this week): ...
3. Medium-term (this month): ...

## Comparison with Prior Audits
- Deep Audit v6 (2026-02-21): X findings remain, Y new
- Initial scan (pre-audit): validated/invalidated findings
```

**Step 3: Commit findings**

```bash
git add findings/SECURITY_AUDIT_*.md
git commit -m "docs: security audit 2026-02-22 — comprehensive 7-domain audit"
```

---

### Task 4: Present Results and Propose Fixes

**Step 1: Summarize for user**

Present:
- CRITICAL/HIGH count with one-line descriptions
- Top 3 action items
- Ask: "Want me to fix the CRITICAL/HIGH issues now?"

**Step 2: If user approves fixes, create fix plan**

For each CRITICAL/HIGH finding, create a fix task with:
- Exact file and line to modify
- The fix (code change)
- Test to verify the fix
- Commit message
