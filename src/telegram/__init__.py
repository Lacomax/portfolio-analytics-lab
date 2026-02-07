"""
Telegram Bot Package
====================
Extracted formatting helpers and utilities for the Telegram trading bot.

Modules:
- formatters: Pure formatting functions (no I/O, no state)
- commands_basic: /status, /positions, /trades, /help (Phase 2)
- commands_analytics: /metrics, /daily, /analyze (Phase 3)
- commands_market: /signals, /regime, /calendar (Phase 4)
- commands_ib: /ib (Phase 5)
- commands_actions: /close, /pause, /resume (Phase 6)
- scheduler: Scheduled jobs (startup, drawdown, notifications, daily summary) (Phase 7)
"""
