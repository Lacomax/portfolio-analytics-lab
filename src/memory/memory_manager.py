#!/usr/bin/env python3
"""
Trade Memory Manager
====================
Vector-based trade memory system inspired by Claude_Prophet's architecture.

Features:
- Store trade decisions with market conditions and reasoning
- Vector embeddings for similarity search
- Find similar historical setups before making decisions
- Track success rates by symbol/strategy
- Memory feedback loop for improved decision making

Reference: https://github.com/JakeNesler/Claude_Prophet
"""

import sqlite3
import json
import hashlib
import numpy as np
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, asdict, field
import logging

# Import semantic embeddings (optional, falls back to hash-based)
try:
    from .embeddings import SemanticEmbeddings, SENTENCE_TRANSFORMERS_AVAILABLE
    HAS_SEMANTIC_EMBEDDINGS = True
except ImportError:
    HAS_SEMANTIC_EMBEDDINGS = False
    SENTENCE_TRANSFORMERS_AVAILABLE = False

logger = logging.getLogger(__name__)


@dataclass
class MarketConditions:
    """Market conditions at time of trade decision"""
    symbol: str
    price: float
    rsi: float = 50.0
    volume_ratio: float = 1.0
    price_vs_vwap: float = 0.0
    macd: float = 0.0
    macd_signal: float = 0.0
    macd_histogram: float = 0.0
    bollinger_position: float = 0.5
    sma_20: float = 0.0
    sma_50: float = 0.0
    atr: float = 0.0
    market_sentiment: str = "NEUTRAL"

    def to_dict(self) -> Dict:
        return asdict(self)

    def to_vector(self) -> np.ndarray:
        """Convert market conditions to normalized vector for similarity search"""
        # Normalize each feature to 0-1 range
        return np.array([
            self.rsi / 100.0,  # RSI: 0-100
            min(self.volume_ratio / 3.0, 1.0),  # Volume ratio: cap at 3x
            (self.price_vs_vwap + 0.05) / 0.10,  # VWAP deviation: -5% to +5%
            (self.macd + 50) / 100.0,  # MACD: normalize around 0
            (self.macd_histogram + 20) / 40.0,  # Histogram
            self.bollinger_position,  # Already 0-1
            (self.atr / self.price) * 100 if self.price > 0 else 0.5,  # ATR as % of price
            1.0 if self.market_sentiment == "BULLISH" else (0.0 if self.market_sentiment == "BEARISH" else 0.5)
        ], dtype=np.float32)


@dataclass
class TradeDecision:
    """A trade decision with full context"""
    symbol: str
    action: str  # BUY, SELL, SHORT, COVER, SKIP
    reasoning: str
    conditions: MarketConditions
    quantity: int = 0
    price: float = 0.0
    confidence_score: float = 0.5
    expected_outcome: str = ""
    strategy_used: str = ""
    session_id: str = ""
    portfolio_value: float = 0.0
    position_size_pct: float = 0.0


@dataclass
class TradeOutcome:
    """Outcome of a completed trade"""
    trade_id: int
    exit_price: float
    actual_pnl: float
    actual_return_pct: float
    exit_reason: str  # TAKE_PROFIT, STOP_LOSS, TIME_STOP, SIGNAL, MANUAL
    success: bool


@dataclass
class SimilarSetup:
    """A similar historical setup found in memory"""
    trade_id: int
    timestamp: datetime
    symbol: str
    action: str
    reasoning: str
    similarity_score: float
    actual_pnl: Optional[float]
    actual_return_pct: Optional[float]
    success: Optional[bool]
    conditions: Dict


@dataclass
class SuccessStats:
    """Success statistics for a symbol/strategy combination"""
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    profit_factor: float = 0.0
    total_pnl: float = 0.0
    avg_return_pct: float = 0.0


class TradeMemoryManager:
    """
    Manages trade memory with vector similarity search.

    Key features:
    - Store trade decisions with market conditions
    - Create embeddings for similarity search
    - Find similar historical setups
    - Track success rates
    - Memory feedback loop for better decisions
    """

    def __init__(self, db_path: str = "data/trade_memory.db", use_semantic_embeddings: bool = True):
        """
        Initialize the trade memory manager.

        Args:
            db_path: Path to SQLite database file
            use_semantic_embeddings: Use 384-dim semantic embeddings if available
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # Initialize semantic embeddings if available and requested
        self._semantic_embeddings = None
        if use_semantic_embeddings and HAS_SEMANTIC_EMBEDDINGS:
            self._semantic_embeddings = SemanticEmbeddings()
            if SENTENCE_TRANSFORMERS_AVAILABLE:
                logger.info("Using 384-dim semantic embeddings (sentence-transformers)")
            else:
                logger.info("Using fallback hash-based embeddings")
        else:
            logger.info("Using legacy hash-based embeddings")

        self._init_database()
        logger.info(f"TradeMemoryManager initialized with database: {self.db_path}")

    def _init_database(self):
        """Initialize database schema"""
        schema_path = Path(__file__).parent / "schema.sql"

        with sqlite3.connect(self.db_path) as conn:
            if schema_path.exists():
                with open(schema_path, 'r') as f:
                    conn.executescript(f.read())
            else:
                # Inline schema if file not found
                self._create_inline_schema(conn)
            conn.commit()

    def _create_inline_schema(self, conn: sqlite3.Connection):
        """Create schema inline if schema.sql not found"""
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS trade_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                symbol VARCHAR(20) NOT NULL,
                action VARCHAR(10) NOT NULL,
                quantity INTEGER,
                price FLOAT,
                rsi FLOAT,
                volume_ratio FLOAT,
                price_vs_vwap FLOAT,
                macd FLOAT,
                macd_signal FLOAT,
                macd_histogram FLOAT,
                bollinger_position FLOAT,
                sma_20 FLOAT,
                sma_50 FLOAT,
                atr FLOAT,
                market_sentiment VARCHAR(20),
                reasoning TEXT NOT NULL,
                expected_outcome TEXT,
                confidence_score FLOAT,
                actual_pnl FLOAT,
                actual_return_pct FLOAT,
                exit_timestamp DATETIME,
                exit_price FLOAT,
                exit_reason VARCHAR(50),
                success BOOLEAN,
                embedding_vector BLOB,
                strategy_used VARCHAR(50),
                model_version VARCHAR(50) DEFAULT 'claude-opus-4-5-20251101',
                session_id VARCHAR(50),
                portfolio_value_at_entry FLOAT,
                position_size_pct FLOAT,
                risk_amount FLOAT
            );

            CREATE TABLE IF NOT EXISTS market_conditions_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                symbol VARCHAR(20) NOT NULL,
                data_json TEXT NOT NULL,
                price FLOAT,
                rsi FLOAT,
                volume_ratio FLOAT
            );

            CREATE TABLE IF NOT EXISTS trading_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id VARCHAR(50) UNIQUE NOT NULL,
                start_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                end_time DATETIME,
                strategy VARCHAR(50),
                symbols TEXT,
                initial_portfolio_value FLOAT,
                final_portfolio_value FLOAT,
                total_pnl FLOAT,
                total_trades INTEGER DEFAULT 0,
                winning_trades INTEGER DEFAULT 0,
                losing_trades INTEGER DEFAULT 0,
                status VARCHAR(20) DEFAULT 'ACTIVE',
                stop_reason TEXT,
                model_version VARCHAR(50)
            );

            CREATE INDEX IF NOT EXISTS idx_trade_symbol ON trade_memory(symbol);
            CREATE INDEX IF NOT EXISTS idx_trade_success ON trade_memory(success);
            CREATE INDEX IF NOT EXISTS idx_trade_timestamp ON trade_memory(timestamp);
        """)

    def store_trade_decision(self, decision: TradeDecision) -> int:
        """
        Store a trade decision in memory.

        Args:
            decision: TradeDecision object with full context

        Returns:
            Trade ID in database
        """
        conditions = decision.conditions

        # Create embedding vector
        embedding = self._create_embedding(conditions, decision.reasoning)

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                INSERT INTO trade_memory (
                    symbol, action, quantity, price,
                    rsi, volume_ratio, price_vs_vwap,
                    macd, macd_signal, macd_histogram,
                    bollinger_position, sma_20, sma_50, atr,
                    market_sentiment, reasoning, expected_outcome,
                    confidence_score, embedding_vector, strategy_used,
                    session_id, portfolio_value_at_entry, position_size_pct
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                conditions.symbol, decision.action, decision.quantity, decision.price,
                conditions.rsi, conditions.volume_ratio, conditions.price_vs_vwap,
                conditions.macd, conditions.macd_signal, conditions.macd_histogram,
                conditions.bollinger_position, conditions.sma_20, conditions.sma_50, conditions.atr,
                conditions.market_sentiment, decision.reasoning, decision.expected_outcome,
                decision.confidence_score, embedding.tobytes(), decision.strategy_used,
                decision.session_id, decision.portfolio_value, decision.position_size_pct
            ))
            conn.commit()
            trade_id = cursor.lastrowid

        logger.info(f"Stored trade decision #{trade_id}: {decision.action} {decision.symbol}")
        return trade_id

    def update_trade_outcome(self, trade_id: int, outcome: TradeOutcome):
        """
        Update a trade with its actual outcome.

        Args:
            trade_id: ID of the trade to update
            outcome: TradeOutcome with results
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                UPDATE trade_memory SET
                    actual_pnl = ?,
                    actual_return_pct = ?,
                    exit_timestamp = ?,
                    exit_price = ?,
                    exit_reason = ?,
                    success = ?
                WHERE id = ?
            """, (
                outcome.actual_pnl, outcome.actual_return_pct,
                datetime.now().isoformat(), outcome.exit_price,
                outcome.exit_reason, outcome.success, trade_id
            ))
            conn.commit()

        logger.info(f"Updated trade #{trade_id} outcome: PnL={outcome.actual_pnl:.2f}, Success={outcome.success}")

    def find_similar_setups(
        self,
        conditions: MarketConditions,
        reasoning: str,
        limit: int = 10,
        min_similarity: float = 0.5,
        symbol_filter: Optional[str] = None,
        completed_only: bool = True
    ) -> List[SimilarSetup]:
        """
        Find similar historical setups using vector similarity.

        Args:
            conditions: Current market conditions
            reasoning: Current reasoning for the trade
            limit: Maximum number of results
            min_similarity: Minimum similarity score (0-1)
            symbol_filter: Filter by specific symbol
            completed_only: Only return trades with outcomes

        Returns:
            List of SimilarSetup objects sorted by similarity
        """
        # Create embedding for current setup
        query_embedding = self._create_embedding(conditions, reasoning)

        # Fetch candidates from database
        query = """
            SELECT id, timestamp, symbol, action, reasoning,
                   embedding_vector, actual_pnl, actual_return_pct, success,
                   rsi, volume_ratio, price_vs_vwap, macd, bollinger_position,
                   market_sentiment, price
            FROM trade_memory
            WHERE embedding_vector IS NOT NULL
        """
        params = []

        if symbol_filter:
            query += " AND symbol = ?"
            params.append(symbol_filter)

        if completed_only:
            query += " AND actual_pnl IS NOT NULL"

        query += " ORDER BY timestamp DESC LIMIT 1000"

        similar_setups = []

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(query, params)

            for row in cursor.fetchall():
                # Reconstruct embedding
                stored_embedding = np.frombuffer(row['embedding_vector'], dtype=np.float32)

                # Calculate similarity
                similarity = self._cosine_similarity(query_embedding, stored_embedding)

                if similarity >= min_similarity:
                    similar_setups.append(SimilarSetup(
                        trade_id=row['id'],
                        timestamp=datetime.fromisoformat(row['timestamp']) if row['timestamp'] else None,
                        symbol=row['symbol'],
                        action=row['action'],
                        reasoning=row['reasoning'],
                        similarity_score=similarity,
                        actual_pnl=row['actual_pnl'],
                        actual_return_pct=row['actual_return_pct'],
                        success=bool(row['success']) if row['success'] is not None else None,
                        conditions={
                            'rsi': row['rsi'],
                            'volume_ratio': row['volume_ratio'],
                            'price_vs_vwap': row['price_vs_vwap'],
                            'macd': row['macd'],
                            'bollinger_position': row['bollinger_position'],
                            'market_sentiment': row['market_sentiment'],
                            'price': row['price']
                        }
                    ))

        # Sort by similarity and return top results
        similar_setups.sort(key=lambda x: x.similarity_score, reverse=True)
        return similar_setups[:limit]

    def get_success_rate(
        self,
        symbol: Optional[str] = None,
        strategy: Optional[str] = None,
        days_lookback: int = 30
    ) -> SuccessStats:
        """
        Get success rate statistics for a symbol/strategy.

        Args:
            symbol: Filter by symbol (None for all)
            strategy: Filter by strategy (None for all)
            days_lookback: Number of days to look back

        Returns:
            SuccessStats object with statistics
        """
        query = """
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) as losses,
                AVG(CASE WHEN success = 1 THEN actual_pnl END) as avg_win,
                AVG(CASE WHEN success = 0 THEN actual_pnl END) as avg_loss,
                SUM(actual_pnl) as total_pnl,
                AVG(actual_return_pct) as avg_return_pct
            FROM trade_memory
            WHERE actual_pnl IS NOT NULL
              AND timestamp >= datetime('now', ?)
        """
        params = [f'-{days_lookback} days']

        if symbol:
            query += " AND symbol = ?"
            params.append(symbol)

        if strategy:
            query += " AND strategy_used = ?"
            params.append(strategy)

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(query, params).fetchone()

        if not row or row['total'] == 0:
            return SuccessStats()

        total = row['total']
        wins = row['wins'] or 0
        losses = row['losses'] or 0
        avg_win = row['avg_win'] or 0
        avg_loss = abs(row['avg_loss'] or 0)
        total_pnl = row['total_pnl'] or 0
        avg_return = row['avg_return_pct'] or 0

        # Calculate profit factor
        total_wins = wins * avg_win if wins > 0 else 0
        total_losses = losses * avg_loss if losses > 0 else 1
        profit_factor = total_wins / total_losses if total_losses > 0 else 0

        return SuccessStats(
            total_trades=total,
            winning_trades=wins,
            losing_trades=losses,
            win_rate=wins / total if total > 0 else 0,
            avg_win=avg_win,
            avg_loss=avg_loss,
            profit_factor=profit_factor,
            total_pnl=total_pnl,
            avg_return_pct=avg_return
        )

    def get_similar_setup_recommendation(
        self,
        conditions: MarketConditions,
        reasoning: str
    ) -> Dict[str, Any]:
        """
        Get recommendation based on similar historical setups.

        Args:
            conditions: Current market conditions
            reasoning: Current reasoning

        Returns:
            Dict with recommendation: PROCEED, CAUTION, or AVOID
        """
        similar = self.find_similar_setups(conditions, reasoning, limit=20)

        if len(similar) < 3:
            return {
                'recommendation': 'INSUFFICIENT_DATA',
                'message': f'Only {len(similar)} similar setups found (need 3+)',
                'similar_count': len(similar),
                'success_rate': None,
                'avg_return': None,
                'similar_setups': similar
            }

        # Calculate success rate from similar setups
        completed = [s for s in similar if s.success is not None]
        if not completed:
            return {
                'recommendation': 'INSUFFICIENT_DATA',
                'message': 'No completed similar trades found',
                'similar_count': len(similar),
                'success_rate': None,
                'avg_return': None,
                'similar_setups': similar
            }

        success_count = sum(1 for s in completed if s.success)
        success_rate = success_count / len(completed)
        avg_return = np.mean([s.actual_return_pct for s in completed if s.actual_return_pct is not None])

        # Determine recommendation
        if success_rate >= 0.6 and avg_return > 0:
            recommendation = 'PROCEED'
            message = f'Similar setups have {success_rate:.0%} success rate with {avg_return:.1f}% avg return'
        elif success_rate >= 0.4:
            recommendation = 'CAUTION'
            message = f'Mixed results: {success_rate:.0%} success rate, proceed with smaller position'
        else:
            recommendation = 'AVOID'
            message = f'Poor historical performance: only {success_rate:.0%} success rate'

        return {
            'recommendation': recommendation,
            'message': message,
            'similar_count': len(completed),
            'success_rate': success_rate,
            'avg_return': avg_return,
            'most_similar': similar[0] if similar else None,
            'similar_setups': similar[:5]  # Return top 5
        }

    def log_market_conditions(self, conditions: MarketConditions):
        """
        Log market conditions for historical reference.

        Args:
            conditions: Market conditions to log
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO market_conditions_log (symbol, data_json, price, rsi, volume_ratio)
                VALUES (?, ?, ?, ?, ?)
            """, (
                conditions.symbol,
                json.dumps(conditions.to_dict()),
                conditions.price,
                conditions.rsi,
                conditions.volume_ratio
            ))
            conn.commit()

    def start_session(
        self,
        session_id: str,
        strategy: str,
        symbols: List[str],
        portfolio_value: float,
        model_version: str = "claude-opus-4-5-20251101"
    ):
        """Start a new trading session"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO trading_sessions (
                    session_id, strategy, symbols,
                    initial_portfolio_value, model_version
                ) VALUES (?, ?, ?, ?, ?)
            """, (
                session_id, strategy, json.dumps(symbols),
                portfolio_value, model_version
            ))
            conn.commit()

        logger.info(f"Started trading session: {session_id}")

    def end_session(
        self,
        session_id: str,
        final_value: float,
        status: str = "COMPLETED",
        stop_reason: str = None
    ):
        """End a trading session"""
        with sqlite3.connect(self.db_path) as conn:
            # Get initial value
            row = conn.execute(
                "SELECT initial_portfolio_value FROM trading_sessions WHERE session_id = ?",
                (session_id,)
            ).fetchone()

            initial_value = row[0] if row else final_value
            total_pnl = final_value - initial_value

            # Count trades
            trades = conn.execute("""
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as wins,
                    SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) as losses
                FROM trade_memory WHERE session_id = ?
            """, (session_id,)).fetchone()

            conn.execute("""
                UPDATE trading_sessions SET
                    end_time = ?,
                    final_portfolio_value = ?,
                    total_pnl = ?,
                    total_trades = ?,
                    winning_trades = ?,
                    losing_trades = ?,
                    status = ?,
                    stop_reason = ?
                WHERE session_id = ?
            """, (
                datetime.now().isoformat(), final_value, total_pnl,
                trades[0] or 0, trades[1] or 0, trades[2] or 0,
                status, stop_reason, session_id
            ))
            conn.commit()

        logger.info(f"Ended session {session_id}: PnL={total_pnl:.2f}, Status={status}")

    def _create_embedding(
        self,
        conditions: MarketConditions,
        reasoning: str
    ) -> np.ndarray:
        """
        Create embedding vector from conditions and reasoning.

        Uses semantic embeddings (384-dim) if available, otherwise falls back
        to a combination of:
        1. Normalized market condition features
        2. Simple text hash for reasoning

        Args:
            conditions: Market conditions
            reasoning: Trade reasoning text

        Returns:
            Numpy array of embedding (384-dim if semantic, 16-dim if legacy)
        """
        # Use semantic embeddings if available
        if self._semantic_embeddings is not None:
            return self._semantic_embeddings.embed_trade_decision(
                symbol=conditions.symbol,
                action="",  # Action is typically in reasoning
                reasoning=reasoning,
                conditions=conditions.to_dict()
            )

        # Legacy hash-based embedding (16 features)
        # Market conditions vector (8 features)
        conditions_vec = conditions.to_vector()

        # Create simple text embedding from reasoning
        # Using hash-based approach for token efficiency
        text_hash = hashlib.md5(reasoning.lower().encode()).hexdigest()

        # Convert hash to 8 float values
        text_vec = np.array([
            int(text_hash[i:i+4], 16) / 65535.0
            for i in range(0, 32, 4)
        ], dtype=np.float32)

        # Combine vectors (16 total features)
        embedding = np.concatenate([conditions_vec, text_vec])

        # Normalize to unit vector
        norm = np.linalg.norm(embedding)
        if norm > 0:
            embedding = embedding / norm

        return embedding

    def _cosine_similarity(
        self,
        vec1: np.ndarray,
        vec2: np.ndarray
    ) -> float:
        """
        Calculate cosine similarity between two vectors.

        Args:
            vec1: First vector
            vec2: Second vector

        Returns:
            Similarity score between -1 and 1
        """
        # Use semantic embeddings similarity if available
        if self._semantic_embeddings is not None:
            return self._semantic_embeddings.cosine_similarity(vec1, vec2)

        # Legacy similarity calculation
        if len(vec1) != len(vec2):
            # Handle dimension mismatch by padding or truncating
            min_len = min(len(vec1), len(vec2))
            vec1 = vec1[:min_len]
            vec2 = vec2[:min_len]

        dot_product = np.dot(vec1, vec2)
        norm1 = np.linalg.norm(vec1)
        norm2 = np.linalg.norm(vec2)

        if norm1 == 0 or norm2 == 0:
            return 0.0

        return float(dot_product / (norm1 * norm2))

    def get_trade_by_id(self, trade_id: int) -> Optional[Dict]:
        """Get a trade by its ID"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM trade_memory WHERE id = ?",
                (trade_id,)
            ).fetchone()

            if row:
                return dict(row)
            return None

    def get_recent_trades(
        self,
        limit: int = 20,
        symbol: Optional[str] = None
    ) -> List[Dict]:
        """Get recent trades"""
        query = "SELECT * FROM trade_memory"
        params = []

        if symbol:
            query += " WHERE symbol = ?"
            params.append(symbol)

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def get_open_trades(self, session_id: Optional[str] = None) -> List[Dict]:
        """Get trades that haven't been closed yet"""
        query = """
            SELECT * FROM trade_memory
            WHERE actual_pnl IS NULL AND action != 'SKIP'
        """
        params = []

        if session_id:
            query += " AND session_id = ?"
            params.append(session_id)

        query += " ORDER BY timestamp DESC"

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]


if __name__ == "__main__":
    # Example usage
    logging.basicConfig(level=logging.INFO)

    print("=" * 70)
    print("Trade Memory Manager - Test")
    print("=" * 70)

    # Initialize manager
    manager = TradeMemoryManager("test_memory.db")

    # Create sample market conditions
    conditions = MarketConditions(
        symbol="SPY",
        price=450.0,
        rsi=35.0,
        volume_ratio=1.5,
        price_vs_vwap=-0.02,
        macd=-2.5,
        bollinger_position=0.15,
        market_sentiment="BEARISH"
    )

    # Store a trade decision
    decision = TradeDecision(
        symbol="SPY",
        action="BUY",
        reasoning="RSI oversold at 35, price below VWAP, expecting mean reversion bounce",
        conditions=conditions,
        quantity=100,
        price=450.0,
        confidence_score=0.75,
        expected_outcome="Target +2% gain within 2 hours",
        strategy_used="mean_reversion",
        session_id="test_session_001"
    )

    trade_id = manager.store_trade_decision(decision)
    print(f"\nStored trade decision #{trade_id}")

    # Update with outcome
    outcome = TradeOutcome(
        trade_id=trade_id,
        exit_price=459.0,
        actual_pnl=900.0,
        actual_return_pct=2.0,
        exit_reason="TAKE_PROFIT",
        success=True
    )
    manager.update_trade_outcome(trade_id, outcome)
    print(f"Updated trade #{trade_id} with outcome")

    # Find similar setups
    new_conditions = MarketConditions(
        symbol="QQQ",
        price=380.0,
        rsi=32.0,
        volume_ratio=1.8,
        price_vs_vwap=-0.025,
        macd=-3.0,
        bollinger_position=0.12,
        market_sentiment="BEARISH"
    )

    similar = manager.find_similar_setups(
        new_conditions,
        "RSI extremely oversold, expecting bounce",
        limit=5
    )
    print(f"\nFound {len(similar)} similar setups")
    for s in similar:
        print(f"  - Trade #{s.trade_id}: {s.symbol} {s.action}, "
              f"similarity={s.similarity_score:.2f}, success={s.success}")

    # Get recommendation
    rec = manager.get_similar_setup_recommendation(new_conditions, "RSI oversold bounce play")
    print(f"\nRecommendation: {rec['recommendation']}")
    print(f"Message: {rec['message']}")

    # Get success rate
    stats = manager.get_success_rate()
    print(f"\nOverall Statistics:")
    print(f"  Total trades: {stats.total_trades}")
    print(f"  Win rate: {stats.win_rate:.1%}")
    print(f"  Profit factor: {stats.profit_factor:.2f}")

    print("\n" + "=" * 70)
