#!/usr/bin/env python3
"""
EXAMPLE 3: Live Trading Setup
==============================
Configure and run live trading with automatic execution or notifications only
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from engine import TradingEngine, TradingConfig, TradingMode, ExecutionMode


def main():
    print("="*70)
    print("EXAMPLE 3: Live Trading Setup")
    print("="*70)

    # Option 1: Paper trading with manual approval
    config_paper = TradingConfig(
        mode="paper",
        execution_mode="manual_approval",  # Require Telegram approval
        initial_capital=100000.0,
        max_position_size=0.3,  # 30% max per position
        max_positions=3,
        risk_per_trade=0.015,  # 1.5% risk per trade

        # Interactive Brokers
        ib_host="127.0.0.1",
        ib_port=7497,  # 7497 = TWS paper trading
        ib_client_id=1,

        # Telegram (configure with your credentials)
        telegram_enabled=False,  # Set to True with real token
        # telegram_token="YOUR_BOT_TOKEN",
        # telegram_chat_id="YOUR_CHAT_ID",

        # Logging
        log_dir="logs",
        log_level="INFO",

        # Trading hours
        trading_start_time="08:00",
        trading_end_time="22:00",
        timezone="Europe/Berlin"
    )

    # Option 2: Notification-only mode (no execution)
    config_notify = TradingConfig(
        mode="notify_only",
        execution_mode="notify_only",
        initial_capital=100000.0,
        ib_host="127.0.0.1",
        ib_port=7497,
        telegram_enabled=False,
        log_dir="logs"
    )

    # Option 3: Live trading with automatic execution (CAUTION!)
    config_live = TradingConfig(
        mode="live",
        execution_mode="automatic",  # AUTO EXECUTE!
        initial_capital=100000.0,
        max_position_size=0.2,  # More conservative for live
        max_positions=2,
        risk_per_trade=0.01,  # 1% risk per trade
        ib_host="127.0.0.1",
        ib_port=7496,  # 7496 = TWS live trading
        telegram_enabled=False,
        log_dir="logs"
    )

    print("\n⚠️ TRADING MODE OPTIONS:")
    print("\n1. Paper Trading + Manual Approval")
    print("   - Mode: paper")
    print("   - Execution: manual_approval")
    print("   - Safe for testing")
    print("   - Requires Telegram approval before each trade")

    print("\n2. Notification Only")
    print("   - Mode: notify_only")
    print("   - Execution: notify_only")
    print("   - No execution, only signals")
    print("   - Good for signal generation and analysis")

    print("\n3. Live Trading + Automatic Execution")
    print("   - Mode: live")
    print("   - Execution: automatic")
    print("   - ⚠️ USES REAL MONEY!")
    print("   - Only use with tested strategies")

    # Example: Create engine (paper trading with manual approval)
    print("\n" + "="*70)
    print("Creating engine with PAPER TRADING + MANUAL APPROVAL")
    print("="*70)

    engine = TradingEngine(config_paper)

    # Get status
    status = engine.get_status()
    print(f"\n📊 Engine Status:")
    for key, value in status.items():
        print(f"   {key:20} {value}")

    print("\n✅ Engine initialized")
    print("\n⚡ To start trading, call: engine.start()")
    print("🛑 To stop trading, call: engine.stop()")
    print("\n📝 Note: This example doesn't actually start trading")
    print("   Uncomment engine.start() to run live")

    # Uncomment to actually start trading:
    # try:
    #     engine.start()
    # except KeyboardInterrupt:
    #     print("\n\nStopping engine...")
    #     engine.stop()


if __name__ == "__main__":
    main()
