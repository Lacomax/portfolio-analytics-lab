# Security Audit Design — 2026-02-22

## Objective

Comprehensive deep security audit of the entire trading bot codebase.
All 7 areas inspected with parallel agents + automated dependency scan.

## Approach

**Parallel Multi-Agent Audit** (same pattern as Deep Audit v6, v3.77.0)

- 7 specialized agents, each focused on one security domain
- 1 automated `pip-audit` scan for dependency CVEs
- 1 synthesis step: dedup, prioritize, produce actionable report

## Agent Assignments

| Agent | Domain | Key Files |
|-------|--------|-----------|
| S1 | IBKR Integration | `ib_live_v4.py`, `src/ib_live/` (11 modules), `.env` |
| S2 | Telegram Security | `telegram_daemon.py`, `src/telegram/` (7 modules) |
| S3 | Dashboard & Network | `scripts/serve_dashboard.py`, `scripts/dashboard_static/` |
| S4 | Data Flow & Validation | `src/market_data/`, `src/indicators/`, `src/signals/` |
| S5 | Financial Logic Bugs | `src/core/position_sizer.py`, `entry_filters.py`, `exit_engine.py`, `src/paper_trading/` |
| S6 | File System & State | `src/utils/file_io.py`, `data/`, `logs/`, config files |
| S7 | Race Conditions | `paper_trader_v4.py`, `src/paper_trading/scanner.py`, `daemon_watchdog.py` |
| CMD | Dependency CVEs | `pyproject.toml`, installed packages via `pip-audit` |

## Threat Model

| Threat Actor | Capability | Risk Areas |
|-------------|-----------|------------|
| External attacker | Network access to open ports | Dashboard, Telegram relay |
| Malicious market data | Crafted Yahoo/IBKR responses | NaN/zero/negative → bad trades |
| Local user/malware | Filesystem read access | `.env`, state files, logs |
| Race condition | Concurrent daemon execution | State corruption, duplicates |
| Logic bug | Code bypasses safety checks | Oversized positions, cooldown skip |

## Methodology

Each agent:
1. Full file reads (no skimming)
2. Trace data flow input → output
3. Check edge cases: zero, negative, None, NaN, max int, empty
4. Check bypass paths: generic `except` hiding guard failures
5. Check TOCTOU concurrency gaps
6. Report: `SEVERITY | file:line | description | fix`

## Severity Criteria

| Severity | Definition |
|----------|-----------|
| CRITICAL | Loses money, leaks credentials, or corrupts state without user action |
| HIGH | Incorrect trading behavior or exposes sensitive data |
| MEDIUM | Defense-in-depth gap requiring another failure to exploit |
| LOW | Best practice deviation with minimal real-world impact |

## Deliverables

1. Per-agent findings: `findings/SECURITY_AUDIT_S1.md` through `S7.md`
2. Synthesis report: `findings/SECURITY_AUDIT_2026-02-22.md`
3. `pip-audit` output included in synthesis
4. Action items ranked by severity with concrete fixes

## Initial Scan Summary (Pre-Audit)

Quick exploration found:
- 1 CRITICAL: `.env` file permissions (world-readable)
- 0 HIGH
- 2 MEDIUM: CSP `unsafe-inline`, state file permissions
- Most areas well-protected from prior audits (v6, v3.77.0)

The deep audit will verify these findings and uncover anything the quick scan missed.
