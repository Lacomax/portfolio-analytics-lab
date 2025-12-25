#!/usr/bin/env python3
"""
Trading MCP Server v2.0
=======================
Complete MCP server with 40+ trading tools.

Based on Claude_Prophet architecture for autonomous trading.

Tool Categories:
1. Trading Operations (6 tools)
2. Market Data (10 tools)
3. Options Trading (6 tools)
4. Intelligence & Analysis (8 tools)
5. Vector Memory (4 tools)
6. Position Management (4 tools)
7. Logging & Utilities (6 tools)

Total: 44 tools

Reference: https://github.com/JakeNesler/Claude_Prophet
"""

import asyncio
import json
import logging
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, asdict
import numpy as np

# Internal imports
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.memory import TradeMemoryManager, MarketConditions, TradeDecision, TradeOutcome
from src.options import OptionsChainAnalyzer, GreeksCalculator, LEAPS, Scalp, ProtectivePut
from src.options.chain_analyzer import OptionType
from src.news import NewsAggregator, NewsAnalyzer
from src.position_manager import PositionManager, PositionManagerConfig, PositionSide

logger = logging.getLogger(__name__)


@dataclass
class RiskLimits:
    """Risk management limits - Claude_Prophet style"""
    max_position_pct: float = 0.15  # 15% max per position
    max_deployment_pct: float = 0.50  # 50% max deployed
    max_daily_loss_pct: float = 0.05  # 5% daily loss limit
    stop_loss_pct: float = 0.15  # 15% stop loss
    take_profit_pct: float = 0.25  # 25% take profit
    aggressive_tp_pct: float = 0.50  # 50% aggressive take profit


class TradingMCPServerV2:
    """
    MCP Server with 40+ trading tools for autonomous operation.

    All responses are compact JSON for token efficiency.
    """

    def __init__(
        self,
        broker_client: Any = None,
        memory_db_path: str = "data/trade_memory.db",
        risk_limits: Optional[RiskLimits] = None,
        paper_trading: bool = True
    ):
        self.broker_client = broker_client
        self.memory_manager = TradeMemoryManager(memory_db_path)
        self.risk_limits = risk_limits or RiskLimits()
        self.paper_trading = paper_trading

        # Initialize components
        self.options_analyzer = OptionsChainAnalyzer(broker_client)
        self.greeks_calc = GreeksCalculator()
        self.news_aggregator = NewsAggregator()
        self.news_analyzer = NewsAnalyzer(self.news_aggregator)
        self.position_manager = PositionManager(
            config=PositionManagerConfig(
                default_stop_loss_pct=risk_limits.stop_loss_pct if risk_limits else 0.15,
                default_take_profit_pct=risk_limits.take_profit_pct if risk_limits else 0.25
            )
        )

        # Trading state
        self.session_id: Optional[str] = None
        self.portfolio_value: float = 100000.0
        self.cash: float = 100000.0
        self.positions: Dict[str, Dict] = {}
        self.options_positions: Dict[str, Dict] = {}
        self.orders: List[Dict] = []
        self.daily_pnl: float = 0.0
        self.trade_count: int = 0
        self.activity_log: List[Dict] = []

        # Market data cache
        self._market_cache: Dict[str, Dict] = {}
        self._cache_time: Optional[datetime] = None

        logger.info(f"TradingMCPServerV2 initialized with 44 tools (paper={paper_trading})")

    def get_tools(self) -> List[Dict]:
        """Get all 44 tool definitions"""
        return [
            # =====================================================================
            # TRADING OPERATIONS (6 tools)
            # =====================================================================
            {
                "name": "place_stock_order",
                "description": "Execute a stock trade with risk checks. Returns order confirmation.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "action": {"type": "string", "enum": ["BUY", "SELL", "SHORT", "COVER"]},
                        "quantity": {"type": "integer", "minimum": 1},
                        "reasoning": {"type": "string"},
                        "order_type": {"type": "string", "enum": ["MARKET", "LIMIT"], "default": "MARKET"},
                        "limit_price": {"type": "number"}
                    },
                    "required": ["symbol", "action", "quantity", "reasoning"]
                }
            },
            {
                "name": "place_options_order",
                "description": "Execute an options trade. Supports calls, puts, and spreads.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string", "description": "Option symbol or underlying"},
                        "action": {"type": "string", "enum": ["BUY_TO_OPEN", "SELL_TO_CLOSE", "SELL_TO_OPEN", "BUY_TO_CLOSE"]},
                        "contracts": {"type": "integer", "minimum": 1},
                        "strike": {"type": "number"},
                        "expiration": {"type": "string", "description": "YYYY-MM-DD"},
                        "option_type": {"type": "string", "enum": ["CALL", "PUT"]},
                        "reasoning": {"type": "string"}
                    },
                    "required": ["symbol", "action", "contracts", "strike", "expiration", "option_type", "reasoning"]
                }
            },
            {
                "name": "place_managed_position",
                "description": "Create position with automated stop-loss and take-profit monitoring.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "side": {"type": "string", "enum": ["LONG", "SHORT"]},
                        "quantity": {"type": "integer"},
                        "entry_price": {"type": "number"},
                        "stop_loss_pct": {"type": "number", "default": 0.15},
                        "take_profit_pct": {"type": "number", "default": 0.25},
                        "thesis": {"type": "string"}
                    },
                    "required": ["symbol", "side", "quantity", "entry_price", "thesis"]
                }
            },
            {
                "name": "close_managed_position",
                "description": "Exit a managed position at market price.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "reason": {"type": "string"}
                    },
                    "required": ["symbol"]
                }
            },
            {
                "name": "cancel_order",
                "description": "Cancel a pending order by ID.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "order_id": {"type": "string"}
                    },
                    "required": ["order_id"]
                }
            },
            {
                "name": "close_position",
                "description": "Close an existing position completely.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "reasoning": {"type": "string"}
                    },
                    "required": ["symbol", "reasoning"]
                }
            },

            # =====================================================================
            # MARKET DATA (10 tools)
            # =====================================================================
            {
                "name": "get_account",
                "description": "Get account metrics: equity, cash, buying power, margin.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "get_positions",
                "description": "Get all stock positions with P&L.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "get_options_positions",
                "description": "Get all options positions with Greeks.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "get_managed_positions",
                "description": "Get positions being monitored by position manager.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "get_options_chain",
                "description": "Get options chain for underlying with liquidity metrics.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "expiration": {"type": "string", "description": "YYYY-MM-DD (optional)"}
                    },
                    "required": ["symbol"]
                }
            },
            {
                "name": "get_quote",
                "description": "Get real-time quote for a symbol.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"}
                    },
                    "required": ["symbol"]
                }
            },
            {
                "name": "get_market_snapshot",
                "description": "Get compact market data for multiple symbols with signals.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {"type": "array", "items": {"type": "string"}}
                    },
                    "required": ["symbols"]
                }
            },
            {
                "name": "get_latest_bar",
                "description": "Get most recent OHLCV candle for a symbol.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "timeframe": {"type": "string", "enum": ["1m", "5m", "15m", "1h", "1d"], "default": "1d"}
                    },
                    "required": ["symbol"]
                }
            },
            {
                "name": "get_historical_bars",
                "description": "Get historical OHLCV data for analysis.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "timeframe": {"type": "string", "enum": ["1m", "5m", "15m", "1h", "1d"]},
                        "limit": {"type": "integer", "default": 100}
                    },
                    "required": ["symbol", "timeframe"]
                }
            },
            {
                "name": "get_orders",
                "description": "Get order history with status.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string", "enum": ["open", "closed", "all"], "default": "all"},
                        "limit": {"type": "integer", "default": 20}
                    }
                }
            },

            # =====================================================================
            # OPTIONS TRADING (6 tools)
            # =====================================================================
            {
                "name": "find_leaps",
                "description": "Find optimal LEAPS contracts (60-180 DTE, high delta).",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "direction": {"type": "string", "enum": ["BULLISH", "BEARISH"]},
                        "max_cost": {"type": "number", "default": 10000},
                        "target_delta": {"type": "number", "default": 0.7}
                    },
                    "required": ["symbol", "direction"]
                }
            },
            {
                "name": "find_scalp_options",
                "description": "Find options for scalping (0-5 DTE, high gamma).",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "direction": {"type": "string", "enum": ["BULLISH", "BEARISH"]},
                        "max_cost_per_contract": {"type": "number", "default": 500}
                    },
                    "required": ["symbol", "direction"]
                }
            },
            {
                "name": "find_protective_put",
                "description": "Find optimal protective put for existing long position.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "shares": {"type": "integer"},
                        "cost_basis": {"type": "number"},
                        "max_insurance_cost_pct": {"type": "number", "default": 0.05}
                    },
                    "required": ["symbol", "shares", "cost_basis"]
                }
            },
            {
                "name": "analyze_spread",
                "description": "Analyze vertical spread opportunities.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "spread_type": {"type": "string", "enum": ["BULL_CALL", "BEAR_PUT", "BULL_PUT", "BEAR_CALL"]},
                        "expiration": {"type": "string"},
                        "width": {"type": "number", "default": 5}
                    },
                    "required": ["symbol", "spread_type", "expiration"]
                }
            },
            {
                "name": "calculate_greeks",
                "description": "Calculate option Greeks for a contract.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "option_type": {"type": "string", "enum": ["CALL", "PUT"]},
                        "spot_price": {"type": "number"},
                        "strike": {"type": "number"},
                        "days_to_expiry": {"type": "integer"},
                        "volatility": {"type": "number"}
                    },
                    "required": ["option_type", "spot_price", "strike", "days_to_expiry", "volatility"]
                }
            },
            {
                "name": "analyze_position_greeks",
                "description": "Analyze total Greeks for all options positions.",
                "input_schema": {"type": "object", "properties": {}}
            },

            # =====================================================================
            # INTELLIGENCE & ANALYSIS (8 tools)
            # =====================================================================
            {
                "name": "get_quick_market_intelligence",
                "description": "Get AI-cleaned market intelligence (token-efficient).",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {"type": "array", "items": {"type": "string"}}
                    }
                }
            },
            {
                "name": "analyze_stocks",
                "description": "Technical analysis with news context for symbols.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {"type": "array", "items": {"type": "string"}}
                    },
                    "required": ["symbols"]
                }
            },
            {
                "name": "search_news",
                "description": "Search news by keyword.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "default": 10}
                    },
                    "required": ["query"]
                }
            },
            {
                "name": "get_cleaned_news",
                "description": "Get multi-source aggregated news intelligence.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {"type": "array", "items": {"type": "string"}},
                        "max_age_hours": {"type": "integer", "default": 24}
                    }
                }
            },
            {
                "name": "get_top_stories",
                "description": "Get top market-moving stories.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer", "default": 10}
                    }
                }
            },
            {
                "name": "get_sector_performance",
                "description": "Get performance by market sector.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "analyze_symbol",
                "description": "Deep analysis of a specific symbol with news.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"}
                    },
                    "required": ["symbol"]
                }
            },
            {
                "name": "get_trading_catalysts",
                "description": "Get upcoming catalysts that could move stocks.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbols": {"type": "array", "items": {"type": "string"}}
                    }
                }
            },

            # =====================================================================
            # VECTOR MEMORY (4 tools)
            # =====================================================================
            {
                "name": "find_similar_setups",
                "description": "Query trade memory for similar historical setups.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "conditions": {"type": "object"},
                        "reasoning": {"type": "string"},
                        "limit": {"type": "integer", "default": 5}
                    },
                    "required": ["conditions", "reasoning"]
                }
            },
            {
                "name": "store_trade_setup",
                "description": "Save trade decision to memory for learning.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "action": {"type": "string"},
                        "reasoning": {"type": "string"},
                        "conditions": {"type": "object"},
                        "confidence": {"type": "number"}
                    },
                    "required": ["symbol", "action", "reasoning"]
                }
            },
            {
                "name": "get_trade_stats",
                "description": "Get win rate and profit factor by filters.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "strategy": {"type": "string"},
                        "days": {"type": "integer", "default": 30}
                    }
                }
            },
            {
                "name": "get_learning_insights",
                "description": "Get insights from past trades for improvement.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "focus": {"type": "string", "enum": ["winners", "losers", "all"], "default": "all"}
                    }
                }
            },

            # =====================================================================
            # POSITION MANAGEMENT (4 tools)
            # =====================================================================
            {
                "name": "start_position_monitor",
                "description": "Start automated position monitoring.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "stop_position_monitor",
                "description": "Stop automated position monitoring.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "update_stop_loss",
                "description": "Update stop loss for a managed position.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string"},
                        "new_stop_price": {"type": "number"}
                    },
                    "required": ["symbol", "new_stop_price"]
                }
            },
            {
                "name": "get_position_manager_status",
                "description": "Get position manager status and stats.",
                "input_schema": {"type": "object", "properties": {}}
            },

            # =====================================================================
            # LOGGING & UTILITIES (6 tools)
            # =====================================================================
            {
                "name": "wait",
                "description": "Pause execution and return market status. Use to conserve tokens.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "seconds": {"type": "integer", "minimum": 1, "maximum": 300}
                    },
                    "required": ["seconds"]
                }
            },
            {
                "name": "get_datetime",
                "description": "Get current datetime in US Eastern timezone.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "log_decision",
                "description": "Log a trading decision with full reasoning.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "decision": {"type": "string"},
                        "reasoning": {"type": "string"},
                        "confidence": {"type": "number"}
                    },
                    "required": ["decision", "reasoning"]
                }
            },
            {
                "name": "log_activity",
                "description": "Add entry to daily activity journal.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "activity": {"type": "string"},
                        "details": {"type": "string"}
                    },
                    "required": ["activity"]
                }
            },
            {
                "name": "get_activity_log",
                "description": "Get today's activity journal.",
                "input_schema": {"type": "object", "properties": {}}
            },
            {
                "name": "get_market_calendar",
                "description": "Get market calendar with trading hours.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "days": {"type": "integer", "default": 7}
                    }
                }
            }
        ]

    # =========================================================================
    # TOOL IMPLEMENTATIONS
    # =========================================================================

    async def execute_tool(self, tool_name: str, tool_input: Dict) -> Dict:
        """Execute a tool by name"""
        tool_map = {
            # Trading Operations
            "place_stock_order": self._place_stock_order,
            "place_options_order": self._place_options_order,
            "place_managed_position": self._place_managed_position,
            "close_managed_position": self._close_managed_position,
            "cancel_order": self._cancel_order,
            "close_position": self._close_position,

            # Market Data
            "get_account": self._get_account,
            "get_positions": self._get_positions,
            "get_options_positions": self._get_options_positions,
            "get_managed_positions": self._get_managed_positions,
            "get_options_chain": self._get_options_chain,
            "get_quote": self._get_quote,
            "get_market_snapshot": self._get_market_snapshot,
            "get_latest_bar": self._get_latest_bar,
            "get_historical_bars": self._get_historical_bars,
            "get_orders": self._get_orders,

            # Options Trading
            "find_leaps": self._find_leaps,
            "find_scalp_options": self._find_scalp_options,
            "find_protective_put": self._find_protective_put,
            "analyze_spread": self._analyze_spread,
            "calculate_greeks": self._calculate_greeks,
            "analyze_position_greeks": self._analyze_position_greeks,

            # Intelligence
            "get_quick_market_intelligence": self._get_quick_market_intelligence,
            "analyze_stocks": self._analyze_stocks,
            "search_news": self._search_news,
            "get_cleaned_news": self._get_cleaned_news,
            "get_top_stories": self._get_top_stories,
            "get_sector_performance": self._get_sector_performance,
            "analyze_symbol": self._analyze_symbol,
            "get_trading_catalysts": self._get_trading_catalysts,

            # Vector Memory
            "find_similar_setups": self._find_similar_setups,
            "store_trade_setup": self._store_trade_setup,
            "get_trade_stats": self._get_trade_stats,
            "get_learning_insights": self._get_learning_insights,

            # Position Management
            "start_position_monitor": self._start_position_monitor,
            "stop_position_monitor": self._stop_position_monitor,
            "update_stop_loss": self._update_stop_loss,
            "get_position_manager_status": self._get_position_manager_status,

            # Logging & Utilities
            "wait": self._wait,
            "get_datetime": self._get_datetime,
            "log_decision": self._log_decision,
            "log_activity": self._log_activity,
            "get_activity_log": self._get_activity_log,
            "get_market_calendar": self._get_market_calendar,
        }

        if tool_name not in tool_map:
            return {"error": f"Unknown tool: {tool_name}"}

        try:
            result = await tool_map[tool_name](**tool_input)
            return result
        except Exception as e:
            logger.error(f"Error executing {tool_name}: {e}")
            return {"error": str(e)}

    # =========================================================================
    # TRADING OPERATIONS
    # =========================================================================

    async def _place_stock_order(
        self,
        symbol: str,
        action: str,
        quantity: int,
        reasoning: str,
        order_type: str = "MARKET",
        limit_price: float = None
    ) -> Dict:
        """Execute stock trade with risk checks"""
        # Risk check
        risk_check = self._check_risk_limits(symbol, action, quantity)
        if not risk_check["passed"]:
            return {"status": "REJECTED", "reason": risk_check["reason"]}

        # Get price
        data = self._generate_market_data(symbol)
        price = limit_price or data["price"]

        # Simulate execution
        order_id = f"ORD_{datetime.now().strftime('%Y%m%d%H%M%S')}_{symbol}"
        fill_price = price * (1 + np.random.uniform(-0.001, 0.001))

        # Update portfolio
        self._update_portfolio(symbol, action, quantity, fill_price)

        # Save to memory
        conditions = MarketConditions(symbol=symbol, price=price, rsi=data["rsi"])
        decision = TradeDecision(
            symbol=symbol, action=action, reasoning=reasoning,
            conditions=conditions, quantity=quantity, price=fill_price,
            confidence_score=0.7
        )
        trade_id = self.memory_manager.store_trade_decision(decision)

        self.orders.append({
            "id": order_id, "symbol": symbol, "action": action,
            "qty": quantity, "price": fill_price, "status": "FILLED"
        })

        return {
            "status": "FILLED",
            "order_id": order_id,
            "trade_id": trade_id,
            "symbol": symbol,
            "action": action,
            "qty": quantity,
            "fill_price": round(fill_price, 2)
        }

    async def _place_options_order(
        self,
        symbol: str,
        action: str,
        contracts: int,
        strike: float,
        expiration: str,
        option_type: str,
        reasoning: str
    ) -> Dict:
        """Execute options trade"""
        # Simulate options execution
        order_id = f"OPT_{datetime.now().strftime('%Y%m%d%H%M%S')}"

        # Get simulated option price
        exp_date = datetime.strptime(expiration, "%Y-%m-%d").date()
        dte = (exp_date - date.today()).days

        opt_type = OptionType(option_type)
        data = self._generate_market_data(symbol)
        greeks = self.greeks_calc.calculate_greeks(
            opt_type, data["price"], strike, dte/365, 0.25
        )
        option_price = self.greeks_calc.calculate_price(
            opt_type, data["price"], strike, dte/365, 0.25
        )

        fill_price = round(option_price, 2)
        total_cost = fill_price * contracts * 100

        return {
            "status": "FILLED",
            "order_id": order_id,
            "symbol": f"{symbol}{expiration.replace('-', '')}{option_type[0]}{int(strike*1000)}",
            "action": action,
            "contracts": contracts,
            "strike": strike,
            "expiration": expiration,
            "type": option_type,
            "fill_price": fill_price,
            "total_cost": round(total_cost, 2),
            "greeks": greeks.to_dict()
        }

    async def _place_managed_position(
        self,
        symbol: str,
        side: str,
        quantity: int,
        entry_price: float,
        thesis: str,
        stop_loss_pct: float = 0.15,
        take_profit_pct: float = 0.25
    ) -> Dict:
        """Create managed position with auto stop/take-profit"""
        pos = self.position_manager.add_position(
            symbol=symbol,
            side=side,
            quantity=quantity,
            entry_price=entry_price,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            thesis=thesis
        )
        return pos.to_dict()

    async def _close_managed_position(self, symbol: str, reason: str = "") -> Dict:
        """Close managed position"""
        if symbol not in self.position_manager.positions:
            return {"error": f"No managed position for {symbol}"}

        pos = self.position_manager.positions[symbol]
        self.position_manager.remove_position(symbol)

        return {
            "status": "CLOSED",
            "symbol": symbol,
            "pnl": round(pos.unrealized_pnl, 2),
            "reason": reason
        }

    async def _cancel_order(self, order_id: str) -> Dict:
        """Cancel pending order"""
        for order in self.orders:
            if order["id"] == order_id and order["status"] == "PENDING":
                order["status"] = "CANCELLED"
                return {"status": "CANCELLED", "order_id": order_id}
        return {"error": f"Order {order_id} not found or not cancellable"}

    async def _close_position(self, symbol: str, reasoning: str) -> Dict:
        """Close existing position"""
        if symbol not in self.positions:
            return {"error": f"No position in {symbol}"}

        pos = self.positions[symbol]
        action = "SELL" if pos["side"] == "LONG" else "COVER"

        return await self._place_stock_order(
            symbol=symbol,
            action=action,
            quantity=pos["qty"],
            reasoning=reasoning
        )

    # =========================================================================
    # MARKET DATA
    # =========================================================================

    async def _get_account(self) -> Dict:
        """Get account metrics"""
        positions_value = sum(
            p["qty"] * p.get("current_price", p["avg_cost"])
            for p in self.positions.values()
        )
        return {
            "equity": round(self.cash + positions_value, 2),
            "cash": round(self.cash, 2),
            "positions_value": round(positions_value, 2),
            "buying_power": round(self.cash * 2, 2),  # 2x margin
            "day_pnl": round(self.daily_pnl, 2)
        }

    async def _get_positions(self) -> Dict:
        """Get all stock positions"""
        return {
            "count": len(self.positions),
            "positions": list(self.positions.values())
        }

    async def _get_options_positions(self) -> Dict:
        """Get all options positions"""
        return {
            "count": len(self.options_positions),
            "positions": list(self.options_positions.values())
        }

    async def _get_managed_positions(self) -> Dict:
        """Get positions from position manager"""
        return self.position_manager.get_status()

    async def _get_options_chain(self, symbol: str, expiration: str = None) -> Dict:
        """Get options chain"""
        chain = await self.options_analyzer.get_chain(symbol)

        # Get ATM strike
        atm = chain.get_atm_strike()

        # Get nearest expiration
        exp = chain.expirations[0] if chain.expirations else date.today()

        # Get calls and puts around ATM
        calls = []
        puts = []

        for strike in [atm - 10, atm - 5, atm, atm + 5, atm + 10]:
            key = (exp, float(strike))
            if key in chain.calls:
                calls.append(chain.calls[key].to_dict())
            if key in chain.puts:
                puts.append(chain.puts[key].to_dict())

        return {
            "underlying": symbol,
            "price": chain.underlying_price,
            "atm_strike": atm,
            "expiration": exp.isoformat(),
            "calls": calls[:5],
            "puts": puts[:5]
        }

    async def _get_quote(self, symbol: str) -> Dict:
        """Get real-time quote"""
        data = self._generate_market_data(symbol)
        return {
            "symbol": symbol,
            "price": data["price"],
            "change_pct": data["change_pct"],
            "volume": int(50000000 * np.random.uniform(0.5, 2)),
            "bid": round(data["price"] * 0.999, 2),
            "ask": round(data["price"] * 1.001, 2)
        }

    async def _get_market_snapshot(self, symbols: List[str]) -> Dict:
        """Get compact market data for symbols"""
        snapshots = {}
        for symbol in symbols:
            data = self._generate_market_data(symbol)
            snapshots[symbol] = data
        return {"timestamp": datetime.now().strftime("%H:%M:%S"), "data": snapshots}

    async def _get_latest_bar(self, symbol: str, timeframe: str = "1d") -> Dict:
        """Get latest OHLCV bar"""
        data = self._generate_market_data(symbol)
        price = data["price"]
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "open": round(price * 0.998, 2),
            "high": round(price * 1.005, 2),
            "low": round(price * 0.995, 2),
            "close": round(price, 2),
            "volume": int(50000000 * np.random.uniform(0.5, 2))
        }

    async def _get_historical_bars(self, symbol: str, timeframe: str, limit: int = 100) -> Dict:
        """Get historical bars"""
        # Generate simulated historical data
        data = self._generate_market_data(symbol)
        base_price = data["price"]

        bars = []
        for i in range(limit):
            factor = 1 + np.random.normal(0, 0.01)
            price = base_price * factor * (1 - i * 0.001)  # Slight trend
            bars.append({
                "open": round(price * 0.998, 2),
                "high": round(price * 1.005, 2),
                "low": round(price * 0.995, 2),
                "close": round(price, 2),
                "volume": int(50000000 * np.random.uniform(0.5, 2))
            })

        return {"symbol": symbol, "timeframe": timeframe, "bars": bars[:10]}  # Truncate for token efficiency

    async def _get_orders(self, status: str = "all", limit: int = 20) -> Dict:
        """Get order history"""
        orders = self.orders
        if status != "all":
            orders = [o for o in orders if o["status"].lower() == status]
        return {"orders": orders[-limit:]}

    # =========================================================================
    # OPTIONS TRADING
    # =========================================================================

    async def _find_leaps(
        self,
        symbol: str,
        direction: str,
        max_cost: float = 10000,
        target_delta: float = 0.7
    ) -> Dict:
        """Find optimal LEAPS contracts"""
        leaps = LEAPS(self.options_analyzer)
        strategy = await leaps.find_optimal(symbol, direction, max_cost, target_delta)

        if not strategy:
            return {"error": "No suitable LEAPS found"}

        return strategy.to_dict()

    async def _find_scalp_options(
        self,
        symbol: str,
        direction: str,
        max_cost_per_contract: float = 500
    ) -> Dict:
        """Find scalping options"""
        scalp = Scalp(self.options_analyzer)
        strategy = await scalp.find_optimal(symbol, direction, max_cost_per_contract)

        if not strategy:
            return {"error": "No suitable scalping options found"}

        return strategy.to_dict()

    async def _find_protective_put(
        self,
        symbol: str,
        shares: int,
        cost_basis: float,
        max_insurance_cost_pct: float = 0.05
    ) -> Dict:
        """Find protective put for position"""
        protective = ProtectivePut(self.options_analyzer)
        strategy = await protective.find_optimal(
            symbol, shares, cost_basis, max_insurance_cost_pct
        )

        if not strategy:
            return {"error": "No suitable protective put found"}

        return strategy.to_dict()

    async def _analyze_spread(
        self,
        symbol: str,
        spread_type: str,
        expiration: str,
        width: float = 5
    ) -> Dict:
        """Analyze spread opportunities"""
        chain = await self.options_analyzer.get_chain(symbol)
        exp_date = datetime.strptime(expiration, "%Y-%m-%d").date()

        spreads = self.options_analyzer.analyze_spread(chain, spread_type, exp_date, width)
        return {"spreads": spreads[:5]}

    async def _calculate_greeks(
        self,
        option_type: str,
        spot_price: float,
        strike: float,
        days_to_expiry: int,
        volatility: float
    ) -> Dict:
        """Calculate option Greeks"""
        opt_type = OptionType(option_type)
        greeks = self.greeks_calc.calculate_greeks(
            opt_type, spot_price, strike, days_to_expiry/365, volatility
        )
        return greeks.to_dict()

    async def _analyze_position_greeks(self) -> Dict:
        """Analyze portfolio Greeks"""
        if not self.options_positions:
            return {"message": "No options positions"}

        positions = []
        for pos in self.options_positions.values():
            positions.append({
                "type": pos.get("option_type", "CALL"),
                "strike": pos.get("strike", 100),
                "dte": pos.get("dte", 30),
                "quantity": pos.get("contracts", 1)
            })

        # Get spot price
        spot = 100  # Default
        return self.greeks_calc.analyze_position_greeks(positions, spot)

    # =========================================================================
    # INTELLIGENCE & ANALYSIS
    # =========================================================================

    async def _get_quick_market_intelligence(self, symbols: List[str] = None) -> Dict:
        """Get AI-cleaned market intelligence"""
        intel = await self.news_analyzer.get_quick_intelligence(symbols)
        return intel.to_dict()

    async def _analyze_stocks(self, symbols: List[str]) -> Dict:
        """Technical analysis with news context"""
        results = {}
        for symbol in symbols[:5]:  # Limit for token efficiency
            data = self._generate_market_data(symbol)
            news = await self.news_analyzer.analyze_symbol(symbol)

            results[symbol] = {
                "price": data["price"],
                "rsi": data["rsi"],
                "signal": data["signal"],
                "news_sentiment": news.get("sentiment", "neutral"),
                "recommendation": news.get("recommendation", "HOLD")
            }

        return {"analysis": results}

    async def _search_news(self, query: str, limit: int = 10) -> Dict:
        """Search news by keyword"""
        news = await self.news_aggregator.search(query, limit)
        return {"results": [n.to_dict() for n in news]}

    async def _get_cleaned_news(self, symbols: List[str] = None, max_age_hours: int = 24) -> Dict:
        """Get aggregated news"""
        news = await self.news_aggregator.fetch_all(symbols, max_age_hours, limit=20)
        return {"news": [n.to_dict() for n in news]}

    async def _get_top_stories(self, limit: int = 10) -> Dict:
        """Get top market stories"""
        stories = await self.news_aggregator.get_top_stories(limit)
        return {"stories": [s.to_dict() for s in stories]}

    async def _get_sector_performance(self) -> Dict:
        """Get sector performance"""
        sectors = {
            "Technology": np.random.uniform(-2, 2),
            "Healthcare": np.random.uniform(-2, 2),
            "Finance": np.random.uniform(-2, 2),
            "Energy": np.random.uniform(-2, 2),
            "Consumer": np.random.uniform(-2, 2),
            "Industrials": np.random.uniform(-2, 2)
        }
        return {"sectors": {k: round(v, 2) for k, v in sorted(sectors.items(), key=lambda x: x[1], reverse=True)}}

    async def _analyze_symbol(self, symbol: str) -> Dict:
        """Deep symbol analysis"""
        return await self.news_analyzer.analyze_symbol(symbol)

    async def _get_trading_catalysts(self, symbols: List[str] = None) -> Dict:
        """Get trading catalysts"""
        intel = await self.news_analyzer.get_quick_intelligence(symbols)
        return {"catalysts": [
            {"symbol": c.symbol, "type": c.catalyst_type, "impact": c.expected_impact.value}
            for c in intel.catalysts[:5]
        ]}

    # =========================================================================
    # VECTOR MEMORY
    # =========================================================================

    async def _find_similar_setups(self, conditions: Dict, reasoning: str, limit: int = 5) -> Dict:
        """Find similar historical setups"""
        market_conditions = MarketConditions(
            symbol=conditions.get("symbol", ""),
            price=conditions.get("price", 0),
            rsi=conditions.get("rsi", 50)
        )

        result = self.memory_manager.get_similar_setup_recommendation(market_conditions, reasoning)
        return {
            "recommendation": result["recommendation"],
            "message": result["message"],
            "similar_count": result["similar_count"],
            "success_rate": result.get("success_rate")
        }

    async def _store_trade_setup(
        self,
        symbol: str,
        action: str,
        reasoning: str,
        conditions: Dict = None,
        confidence: float = 0.5
    ) -> Dict:
        """Store trade decision to memory"""
        market_conditions = MarketConditions(
            symbol=symbol,
            price=conditions.get("price", 0) if conditions else 0,
            rsi=conditions.get("rsi", 50) if conditions else 50
        )

        decision = TradeDecision(
            symbol=symbol,
            action=action,
            reasoning=reasoning,
            conditions=market_conditions,
            confidence_score=confidence
        )

        trade_id = self.memory_manager.store_trade_decision(decision)
        return {"status": "SAVED", "trade_id": trade_id}

    async def _get_trade_stats(self, symbol: str = None, strategy: str = None, days: int = 30) -> Dict:
        """Get trade statistics"""
        stats = self.memory_manager.get_success_rate(symbol, strategy)
        return {
            "total_trades": stats.total_trades,
            "winning": stats.winning_trades,
            "losing": stats.losing_trades,
            "win_rate": round(stats.win_rate, 2) if stats.win_rate else None,
            "avg_win": round(stats.avg_win_pct, 2) if stats.avg_win_pct else None,
            "avg_loss": round(stats.avg_loss_pct, 2) if stats.avg_loss_pct else None,
            "profit_factor": round(stats.profit_factor, 2) if stats.profit_factor else None
        }

    async def _get_learning_insights(self, focus: str = "all") -> Dict:
        """Get learning insights from past trades"""
        stats = self.memory_manager.get_success_rate()

        insights = []
        if stats.win_rate and stats.win_rate < 0.5:
            insights.append("Win rate below 50% - review entry criteria")
        if stats.avg_loss_pct and stats.avg_win_pct:
            if abs(stats.avg_loss_pct) > stats.avg_win_pct:
                insights.append("Average loss exceeds average win - tighten stops")
        if stats.total_trades < 20:
            insights.append("Limited trade history - continue building data")

        return {"insights": insights, "stats": self._format_stats(stats)}

    def _format_stats(self, stats) -> Dict:
        """Format stats for output"""
        return {
            "trades": stats.total_trades,
            "win_rate": round(stats.win_rate, 2) if stats.win_rate else None
        }

    # =========================================================================
    # POSITION MANAGEMENT
    # =========================================================================

    async def _start_position_monitor(self) -> Dict:
        """Start position monitoring"""
        await self.position_manager.start()
        return {"status": "STARTED", "message": "Position monitoring active"}

    async def _stop_position_monitor(self) -> Dict:
        """Stop position monitoring"""
        await self.position_manager.stop()
        return {"status": "STOPPED"}

    async def _update_stop_loss(self, symbol: str, new_stop_price: float) -> Dict:
        """Update stop loss for position"""
        self.position_manager.update_stop_loss(symbol, new_stop_price)
        return {"status": "UPDATED", "symbol": symbol, "new_stop": new_stop_price}

    async def _get_position_manager_status(self) -> Dict:
        """Get position manager status"""
        return self.position_manager.get_status()

    # =========================================================================
    # LOGGING & UTILITIES
    # =========================================================================

    async def _wait(self, seconds: int) -> Dict:
        """Wait and return market status"""
        await asyncio.sleep(min(seconds, 300))  # Max 5 min

        now = datetime.now()
        market_status = self._get_market_status(now)

        return {
            "waited": seconds,
            "time": now.strftime("%H:%M:%S"),
            "market_status": market_status,
            "minutes_to_close": self._minutes_until_close(now)
        }

    async def _get_datetime(self) -> Dict:
        """Get current datetime"""
        now = datetime.now()
        return {
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "weekday": now.strftime("%A"),
            "market_status": self._get_market_status(now)
        }

    async def _log_decision(self, decision: str, reasoning: str, confidence: float = 0.5) -> Dict:
        """Log trading decision"""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "type": "DECISION",
            "decision": decision,
            "reasoning": reasoning,
            "confidence": confidence
        }
        self.activity_log.append(entry)
        return {"status": "LOGGED"}

    async def _log_activity(self, activity: str, details: str = "") -> Dict:
        """Log activity"""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "type": "ACTIVITY",
            "activity": activity,
            "details": details
        }
        self.activity_log.append(entry)
        return {"status": "LOGGED"}

    async def _get_activity_log(self) -> Dict:
        """Get today's activity log"""
        today = datetime.now().strftime("%Y-%m-%d")
        today_log = [
            e for e in self.activity_log
            if e["timestamp"].startswith(today)
        ]
        return {"entries": today_log[-20:]}  # Last 20 entries

    async def _get_market_calendar(self, days: int = 7) -> Dict:
        """Get market calendar"""
        calendar = []
        today = date.today()

        for i in range(days):
            d = today + timedelta(days=i)
            is_weekend = d.weekday() >= 5
            calendar.append({
                "date": d.isoformat(),
                "weekday": d.strftime("%A"),
                "is_trading_day": not is_weekend,
                "hours": "09:30-16:00 ET" if not is_weekend else "CLOSED"
            })

        return {"calendar": calendar}

    # =========================================================================
    # HELPER METHODS
    # =========================================================================

    def _generate_market_data(self, symbol: str) -> Dict:
        """Generate simulated market data"""
        np.random.seed(hash(symbol + datetime.now().strftime("%H%M")) % (2**32))

        base_prices = {
            "SPY": 480.0, "QQQ": 420.0, "IWM": 220.0,
            "AAPL": 190.0, "MSFT": 380.0, "NVDA": 500.0,
            "TSLA": 250.0, "AMD": 140.0, "META": 350.0,
            "GOOGL": 140.0, "AMZN": 180.0
        }
        base = base_prices.get(symbol, 100.0)
        price = base * (1 + np.random.normal(0, 0.01))

        rsi = np.random.uniform(30, 70)
        macd = np.random.uniform(-2, 2)

        signal = "BUY" if rsi < 35 else "SELL" if rsi > 65 else "HOLD"

        return {
            "price": round(price, 2),
            "change_pct": round(np.random.normal(0, 0.5), 2),
            "rsi": round(rsi, 1),
            "macd": round(macd, 2),
            "volume_ratio": round(np.random.uniform(0.5, 2), 2),
            "signal": signal
        }

    def _check_risk_limits(self, symbol: str, action: str, quantity: int) -> Dict:
        """Check risk limits"""
        data = self._generate_market_data(symbol)
        position_value = data["price"] * quantity
        position_pct = position_value / self.portfolio_value

        if position_pct > self.risk_limits.max_position_pct:
            return {"passed": False, "reason": f"Position size {position_pct*100:.1f}% exceeds {self.risk_limits.max_position_pct*100:.0f}% limit"}

        if len(self.positions) >= 3 and action in ["BUY", "SHORT"]:
            return {"passed": False, "reason": "Max 3 concurrent positions"}

        daily_loss_pct = abs(self.daily_pnl) / self.portfolio_value if self.daily_pnl < 0 else 0
        if daily_loss_pct >= self.risk_limits.max_daily_loss_pct:
            return {"passed": False, "reason": "Daily loss limit reached - HALT"}

        return {"passed": True, "reason": None}

    def _update_portfolio(self, symbol: str, action: str, quantity: int, price: float):
        """Update portfolio after trade"""
        if action == "BUY":
            if symbol in self.positions:
                pos = self.positions[symbol]
                total_qty = pos["qty"] + quantity
                pos["avg_cost"] = (pos["avg_cost"] * pos["qty"] + price * quantity) / total_qty
                pos["qty"] = total_qty
            else:
                self.positions[symbol] = {"symbol": symbol, "side": "LONG", "qty": quantity, "avg_cost": price}
            self.cash -= price * quantity

        elif action == "SELL":
            if symbol in self.positions:
                pos = self.positions[symbol]
                pnl = (price - pos["avg_cost"]) * quantity
                self.daily_pnl += pnl
                self.cash += price * quantity
                if quantity >= pos["qty"]:
                    del self.positions[symbol]
                else:
                    pos["qty"] -= quantity

        self.trade_count += 1

    def _get_market_status(self, now: datetime) -> str:
        """Get market status"""
        if now.weekday() >= 5:
            return "CLOSED_WEEKEND"
        if now.hour < 9 or (now.hour == 9 and now.minute < 30):
            return "PRE_MARKET"
        if now.hour >= 16:
            return "POST_MARKET"
        if now.hour == 9 and now.minute < 45:
            return "OPEN_CAUTION"
        if now.hour == 15 and now.minute >= 45:
            return "CLOSE_CAUTION"
        return "OPEN"

    def _minutes_until_close(self, now: datetime) -> int:
        """Calculate minutes until market close"""
        close = now.replace(hour=16, minute=0, second=0)
        if now >= close:
            return 0
        return int((close - now).total_seconds() / 60)


if __name__ == "__main__":
    import asyncio
    logging.basicConfig(level=logging.INFO)

    async def test():
        server = TradingMCPServerV2()
        print(f"Tools available: {len(server.get_tools())}")

        # Test a few tools
        result = await server.execute_tool("get_market_snapshot", {"symbols": ["SPY", "QQQ"]})
        print(f"Market snapshot: {json.dumps(result, indent=2)}")

        result = await server.execute_tool("get_quick_market_intelligence", {"symbols": ["NVDA", "AAPL"]})
        print(f"Intelligence: {json.dumps(result, indent=2)}")

    asyncio.run(test())
