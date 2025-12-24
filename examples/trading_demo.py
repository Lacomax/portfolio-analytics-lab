#!/usr/bin/env python3
"""
Trading Bot Demo
================
Demonstrates the complete trading system in action.

This script shows how all components work together:
1. Market snapshot analysis
2. Trade memory search
3. Options Greeks calculation
4. Position management
5. News sentiment

Run: python examples/trading_demo.py
"""

import sys
import asyncio
from pathlib import Path
from datetime import datetime

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.memory import TradeMemoryManager, MarketConditions, TradeDecision, TradeOutcome
from src.memory.embeddings import SemanticEmbeddings, SENTENCE_TRANSFORMERS_AVAILABLE
from src.options.greeks import GreeksCalculator, OptionType
from src.position_manager import PositionManager, PositionManagerConfig


def print_section(title: str):
    """Print section header"""
    print(f"\n{'='*60}")
    print(f"  {title}")
    print('='*60)


def demo_market_conditions():
    """Demonstrate market conditions analysis"""
    print_section("1. MARKET CONDITIONS ANALYSIS")

    # Create market conditions
    conditions = MarketConditions(
        symbol="SPY",
        price=480.50,
        rsi=28.5,
        volume_ratio=1.8,
        price_vs_vwap=-0.015,
        macd=-2.3,
        macd_signal=-1.5,
        macd_histogram=-0.8,
        bollinger_position=0.12,
        sma_20=485.0,
        sma_50=478.0,
        atr=5.2,
        market_sentiment="BEARISH"
    )

    print(f"\nSymbol: {conditions.symbol}")
    print(f"Price:  ${conditions.price:.2f}")
    print(f"RSI:    {conditions.rsi:.1f} {'(OVERSOLD)' if conditions.rsi < 30 else ''}")
    print(f"Volume: {conditions.volume_ratio:.1f}x average")
    print(f"MACD:   {conditions.macd:.2f} (Signal: {conditions.macd_signal:.2f})")
    print(f"BB Pos: {conditions.bollinger_position:.2f} {'(Near lower band)' if conditions.bollinger_position < 0.2 else ''}")

    # Generate vector
    vector = conditions.to_vector()
    print(f"\n8-dim feature vector: {vector[:4]}... (normalized)")

    return conditions


def demo_trade_memory():
    """Demonstrate trade memory system"""
    print_section("2. TRADE MEMORY SYSTEM")

    import tempfile
    import os

    # Create memory manager with temp file
    temp_db = tempfile.mktemp(suffix='.db')
    manager = TradeMemoryManager(temp_db, use_semantic_embeddings=False)

    # Add some historical trades
    print("\nRecording historical trades...")

    for i, (rsi, success, pnl) in enumerate([
        (25, True, 850),
        (28, True, 620),
        (30, False, -320),
        (27, True, 1100),
        (32, False, -450),
    ]):
        conditions = MarketConditions(
            symbol="SPY",
            price=480.0 - i,
            rsi=rsi,
            volume_ratio=1.5,
            bollinger_position=0.15
        )
        decision = TradeDecision(
            symbol="SPY",
            action="BUY",
            reasoning=f"RSI oversold at {rsi}, mean reversion play",
            conditions=conditions,
            quantity=100,
            price=480.0 - i,
            confidence_score=0.75
        )
        trade_id = manager.store_trade_decision(decision)
        manager.update_trade_outcome(trade_id, TradeOutcome(
            trade_id=trade_id,
            exit_price=480.0 - i + (10 if success else -5),
            actual_pnl=pnl,
            actual_return_pct=pnl / 4800 * 100,
            exit_reason="TAKE_PROFIT" if success else "STOP_LOSS",
            success=success
        ))
        print(f"  Trade {i+1}: RSI={rsi}, {'WIN' if success else 'LOSS'}, P&L=${pnl:+}")

    # Get success rate
    stats = manager.get_success_rate(symbol="SPY")
    print(f"\nSPY Statistics:")
    print(f"  Total trades: {stats.total_trades}")
    print(f"  Win rate:     {stats.win_rate*100:.1f}%")
    print(f"  Avg win:      ${stats.avg_win:.2f}")
    print(f"  Avg loss:     ${stats.avg_loss:.2f}")

    # Find similar setups
    query = MarketConditions(
        symbol="SPY",
        price=480.0,
        rsi=29,
        volume_ratio=1.6,
        bollinger_position=0.14
    )
    similar = manager.find_similar_setups(query, "RSI oversold bounce", limit=3)
    print(f"\nFound {len(similar)} similar historical setups")
    for s in similar:
        print(f"  - Similarity: {s.similarity_score:.2f}, Success: {s.success}, P&L: ${s.actual_pnl:.0f}")

    return manager


def demo_options_greeks():
    """Demonstrate options Greeks calculation"""
    print_section("3. OPTIONS GREEKS CALCULATION")

    calc = GreeksCalculator(risk_free_rate=0.05)

    # Example: SPY 485 Call expiring in 30 days
    spot = 480.50
    strike = 485.0
    time_to_expiry = 30/365
    volatility = 0.18

    print(f"\nOption: SPY {strike} Call")
    print(f"Spot:   ${spot:.2f}")
    print(f"Strike: ${strike:.2f}")
    print(f"DTE:    30 days")
    print(f"IV:     {volatility*100:.0f}%")

    # Calculate price
    price = calc.calculate_price(OptionType.CALL, spot, strike, time_to_expiry, volatility)
    print(f"\nTheoretical Price: ${price:.2f}")

    # Calculate Greeks
    greeks = calc.calculate_greeks(OptionType.CALL, spot, strike, time_to_expiry, volatility)
    print(f"\nGreeks:")
    print(f"  Delta: {greeks.delta:.4f} (${greeks.delta * 100:.0f} per $1 move)")
    print(f"  Gamma: {greeks.gamma:.4f} (Delta change per $1)")
    print(f"  Theta: ${greeks.theta:.4f}/day (Time decay)")
    print(f"  Vega:  ${greeks.vega:.4f} (Per 1% IV change)")
    print(f"  Rho:   ${greeks.rho:.4f} (Per 1% rate change)")

    # Portfolio Greeks example
    print(f"\n--- Portfolio Example: Long Straddle ---")
    straddle = [
        {"type": "CALL", "strike": 480, "dte": 30, "quantity": 2},
        {"type": "PUT", "strike": 480, "dte": 30, "quantity": 2}
    ]
    portfolio = calc.analyze_position_greeks(straddle, spot=480.50, volatility=0.18)
    print(f"  Total Delta:  {portfolio['total_delta']:.0f} shares equivalent")
    print(f"  Total Gamma:  {portfolio['total_gamma']:.4f}")
    print(f"  Total Theta:  ${portfolio['total_theta']:.2f}/day")
    print(f"  Total Vega:   ${portfolio['total_vega']:.2f}")

    return calc


def demo_position_manager():
    """Demonstrate position management"""
    print_section("4. POSITION MANAGEMENT")

    config = PositionManagerConfig(
        default_stop_loss_pct=0.08,     # 8% stop loss
        default_take_profit_pct=0.15,   # 15% take profit
        trailing_stop_pct=0.05          # 5% trailing stop
    )

    manager = PositionManager(config=config)

    # Add a position
    pos = manager.add_position(
        symbol="SPY",
        side="LONG",
        quantity=100,
        entry_price=480.50,
        thesis="RSI oversold bounce"
    )

    print(f"\nPosition Added:")
    print(f"  Symbol:      {pos.symbol}")
    print(f"  Side:        {pos.side.value}")
    print(f"  Quantity:    {pos.quantity}")
    print(f"  Entry:       ${pos.entry_price:.2f}")
    print(f"  Stop Loss:   ${pos.stop_loss_price:.2f} ({config.default_stop_loss_pct*100:.0f}%)")
    print(f"  Take Profit: ${pos.take_profit_price:.2f} ({config.default_take_profit_pct*100:.0f}%)")

    # Simulate price movements
    print(f"\n--- Price Movement Simulation ---")

    scenarios = [
        (485.0, "Price rises to $485"),
        (492.0, "Price rises to $492 (+2.4%, trailing stop activates)"),
        (505.0, "Price rises to $505 (+5.1%)"),
        (495.0, "Price pulls back to $495"),
    ]

    for price, description in scenarios:
        pos.update_price(price)
        should_exit, reason = pos.should_exit()

        print(f"\n  {description}")
        print(f"    Current P&L:      ${pos.unrealized_pnl:.2f} ({pos.unrealized_pnl_pct:+.1f}%)")
        print(f"    Trailing Active:  {pos.trailing_stop_activated}")
        print(f"    Highest Price:    ${pos.highest_price:.2f}")
        if should_exit:
            print(f"    >>> EXIT SIGNAL: {reason.value}")

    # Status report
    status = manager.get_status()
    print(f"\n--- Position Manager Status ---")
    print(f"  Active Positions: {status['active_positions']}")
    print(f"  Daily P&L:        ${status['daily_pnl']:.2f}")

    return manager


def demo_embeddings():
    """Demonstrate semantic embeddings"""
    print_section("5. SEMANTIC EMBEDDINGS")

    embeddings = SemanticEmbeddings()

    if SENTENCE_TRANSFORMERS_AVAILABLE:
        print("\nUsing sentence-transformers (384-dim semantic embeddings)")
    else:
        print("\nUsing fallback hash-based embeddings (384-dim)")
        print("Install sentence-transformers for better similarity search")

    # Create embeddings for similar trades
    trades = [
        ("BUY SPY", "RSI oversold at 28, expecting mean reversion bounce"),
        ("BUY QQQ", "RSI oversold at 30, mean reversion play"),
        ("SELL AAPL", "Breaking down through support, bearish trend"),
    ]

    vectors = []
    for action, reasoning in trades:
        vec = embeddings.embed_text(f"{action}. {reasoning}")
        vectors.append(vec)
        print(f"\n  \"{action}: {reasoning[:40]}...\"")
        print(f"  Vector shape: {vec.shape}, L2 norm: {embeddings.cosine_similarity(vec, vec):.4f}")

    # Calculate similarities
    print(f"\n--- Similarity Matrix ---")
    print(f"{'':40} Trade 1   Trade 2   Trade 3")
    for i, (action, _) in enumerate(trades):
        sims = [embeddings.cosine_similarity(vectors[i], vectors[j]) for j in range(3)]
        print(f"  Trade {i+1} ({action:8}):     {sims[0]:.3f}     {sims[1]:.3f}     {sims[2]:.3f}")

    return embeddings


def main():
    """Run all demos"""
    print("\n" + "="*60)
    print("        TRADEBOT - Complete System Demo")
    print("        Claude_Prophet Implementation")
    print("="*60)

    # Run demos
    conditions = demo_market_conditions()
    memory = demo_trade_memory()
    greeks = demo_options_greeks()
    positions = demo_position_manager()
    embeddings = demo_embeddings()

    # Summary
    print_section("SUMMARY")
    print("""
This demo showed the complete trading system:

1. MARKET CONDITIONS - Normalized 8-dim feature vectors for similarity search
2. TRADE MEMORY - Historical trade storage with outcome tracking
3. OPTIONS GREEKS - Full Black-Scholes pricing and risk analysis
4. POSITION MANAGER - Automated stop-loss, take-profit, and trailing stops
5. EMBEDDINGS - 384-dim semantic search for finding similar setups

To run autonomously with Claude:
  1. Set ANTHROPIC_API_KEY
  2. Run: python -m src.autonomous_trader

Dependencies for full features:
  pip install sentence-transformers  # Semantic embeddings
  pip install google-generativeai    # AI news analysis
  pip install aiohttp feedparser     # Real news sources
""")


if __name__ == "__main__":
    main()
