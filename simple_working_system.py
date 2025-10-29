# simple_working_system.py - Simple, Robust DAX Trading System
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

class SimpleDAXTrader:
    """Simple, robust DAX trading system that actually works"""
    
    def __init__(self, capital=100000, commission=0.0002):
        self.capital = capital
        self.commission = commission
        
    def load_and_clean_data(self, file_path):
        """Load data with robust error handling"""
        print("Loading data...")
        
        df = pd.read_csv(file_path)
        
        # Auto-detect columns
        col_map = {}
        for col in df.columns:
            lower = col.lower()
            if lower in ['t', 'time', 'datetime']:
                col_map[col] = 'time'
            elif lower in ['o', 'open']:
                col_map[col] = 'open'
            elif lower in ['h', 'high']:
                col_map[col] = 'high'
            elif lower in ['l', 'low']:
                col_map[col] = 'low'
            elif lower in ['c', 'close']:
                col_map[col] = 'close'
        
        df = df.rename(columns=col_map)
        
        # Convert time and sort
        df['time'] = pd.to_datetime(df['time'])
        df = df.sort_values('time').reset_index(drop=True)
        
        # Clean data
        df = df.dropna(subset=['open', 'high', 'low', 'close'])
        df = df[(df[['open', 'high', 'low', 'close']] > 0).all(axis=1)]
        
        # Fix invalid bars
        invalid = df['high'] < df['low']
        if invalid.any():
            df.loc[invalid, ['high', 'low']] = df.loc[invalid, ['low', 'high']].values
        
        print(f"Data cleaned: {len(df)} valid bars")
        return df
    
    def calculate_indicators(self, df):
        """Calculate basic, robust technical indicators"""
        # Simple returns
        df['returns'] = df['close'].pct_change().fillna(0)
        df['returns'] = np.clip(df['returns'], -0.05, 0.05)  # Cap extreme moves
        
        # Simple momentum
        df['mom_5'] = df['close'].pct_change(5).fillna(0) 
        df['mom_20'] = df['close'].pct_change(20).fillna(0)
        df['mom_60'] = df['close'].pct_change(60).fillna(0)
        
        # Cap momentum
        for col in ['mom_5', 'mom_20', 'mom_60']:
            df[col] = np.clip(df[col], -0.1, 0.1)
        
        # Simple moving averages
        df['sma_20'] = df['close'].rolling(20).mean()
        df['sma_50'] = df['close'].rolling(50).mean()
        
        # Simple RSI (safe calculation)
        df['rsi'] = self.safe_rsi(df['close'])
        
        # Simple volatility
        df['vol_20'] = df['returns'].rolling(20).std().fillna(0)
        df['vol_20'] = np.clip(df['vol_20'], 0, 0.05)
        
        # Time features
        df['hour'] = df['time'].dt.hour
        df['minute'] = df['time'].dt.minute
        
        return df
    
    def safe_rsi(self, prices, period=14):
        """Safe RSI calculation that handles edge cases"""
        deltas = prices.diff()
        gains = deltas.where(deltas > 0, 0).rolling(period).mean()
        losses = -deltas.where(deltas < 0, 0).rolling(period).mean()
        
        # Avoid division by zero
        losses = losses.fillna(0.0001).replace(0, 0.0001)
        rs = gains / losses
        rsi = 100 - (100 / (1 + rs))
        
        return rsi.fillna(50)  # Default to neutral
    
    def generate_simple_signals(self, df):
        """Generate simple, robust trading signals"""
        signals = np.zeros(len(df))
        
        # Strategy: Mean reversion with momentum filter
        # This is simpler and more likely to work than complex multi-strategy approaches
        
        for i in range(60, len(df)):  # Start after indicators are stable
            
            # Current values
            price = df.iloc[i]['close']
            sma_20 = df.iloc[i]['sma_20']
            sma_50 = df.iloc[i]['sma_50']
            rsi = df.iloc[i]['rsi']
            vol = df.iloc[i]['vol_20']
            mom_20 = df.iloc[i]['mom_20']
            hour = df.iloc[i]['hour']
            
            # Skip if any indicator is NaN
            if pd.isna(sma_20) or pd.isna(rsi) or pd.isna(vol):
                continue
            
            # Only trade during main hours
            if not (9 <= hour <= 17):
                continue
            
            # Mean reversion conditions
            deviation_20 = (price - sma_20) / sma_20 if sma_20 > 0 else 0
            
            # Long signal: price below SMA, RSI oversold, low volatility
            if (deviation_20 < -0.005 and rsi < 35 and vol < 0.02 and mom_20 < 0):
                signals[i] = 1
            
            # Short signal: price above SMA, RSI overbought, low volatility
            elif (deviation_20 > 0.005 and rsi > 65 and vol < 0.02 and mom_20 > 0):
                signals[i] = -1
        
        return signals
    
    def backtest_simple(self, df, signals):
        """Simple, robust backtesting"""
        trades = []
        capital = self.capital
        position = 0
        entry_price = 0
        stop_loss = 0
        take_profit = 0
        
        for i in range(1, len(df)):
            current_price = df.iloc[i]['close']
            
            # Exit management
            if position != 0:
                exit_price = None
                exit_reason = ""
                
                if position > 0:  # Long
                    if current_price <= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "SL"
                    elif current_price >= take_profit:
                        exit_price = take_profit
                        exit_reason = "TP"
                else:  # Short
                    if current_price >= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "SL"
                    elif current_price <= take_profit:
                        exit_price = take_profit
                        exit_reason = "TP"
                
                if exit_price:
                    # Calculate PnL
                    if position > 0:
                        pnl = (exit_price - entry_price) * 1000 * (1 - self.commission)
                    else:
                        pnl = (entry_price - exit_price) * 1000 * (1 - self.commission)
                    
                    capital += pnl
                    trades.append({
                        'entry_time': df.iloc[entry_idx]['time'],
                        'exit_time': df.iloc[i]['time'],
                        'side': 'LONG' if position > 0 else 'SHORT',
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'pnl': pnl,
                        'exit_reason': exit_reason
                    })
                    position = 0
            
            # Entry logic
            if position == 0 and signals[i] != 0:
                entry_price = current_price * (1 + self.commission)  # Include costs
                entry_idx = i
                
                # Simple fixed stops
                if signals[i] > 0:  # Long
                    position = 1
                    stop_loss = entry_price * 0.985   # 1.5% stop
                    take_profit = entry_price * 1.03  # 3% target
                else:  # Short
                    position = -1
                    stop_loss = entry_price * 1.015   # 1.5% stop
                    take_profit = entry_price * 0.97  # 3% target
        
        return pd.DataFrame(trades), capital
    
    def analyze_results(self, trades_df, final_capital):
        """Analyze trading results"""
        if len(trades_df) == 0:
            return {"error": "No trades generated"}
        
        initial_capital = self.capital
        total_return = (final_capital - initial_capital) / initial_capital
        
        # Trade statistics
        total_trades = len(trades_df)
        winning_trades = (trades_df['pnl'] > 0).sum()
        win_rate = winning_trades / total_trades
        
        avg_win = trades_df[trades_df['pnl'] > 0]['pnl'].mean() if winning_trades > 0 else 0
        avg_loss = trades_df[trades_df['pnl'] <= 0]['pnl'].mean() if (total_trades - winning_trades) > 0 else 0
        
        profit_factor = abs(avg_win * winning_trades / (avg_loss * (total_trades - winning_trades))) if avg_loss < 0 else 0
        
        # Calculate Sharpe ratio
        if len(trades_df) > 1:
            returns = trades_df['pnl'] / initial_capital
            sharpe = returns.mean() / returns.std() * np.sqrt(252) if returns.std() > 0 else 0
        else:
            sharpe = 0
        
        return {
            'total_return': total_return,
            'total_return_pct': total_return * 100,
            'final_capital': final_capital,
            'sharpe_ratio': sharpe,
            'total_trades': total_trades,
            'win_rate': win_rate,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'profit_factor': profit_factor
        }
    
    def create_simple_charts(self, df, trades_df, metrics):
        """Create simple performance charts"""
        fig, axes = plt.subplots(2, 2, figsize=(15, 10))
        
        # 1. Price and signals
        ax1 = axes[0, 0]
        ax1.plot(df['close'], 'b-', linewidth=0.5, alpha=0.7)
        if len(trades_df) > 0:
            long_entries = trades_df[trades_df['side'] == 'LONG']
            short_entries = trades_df[trades_df['side'] == 'SHORT']
            
            for _, trade in long_entries.iterrows():
                entry_idx = df[df['time'] <= trade['entry_time']].index[-1] if len(df[df['time'] <= trade['entry_time']]) > 0 else 0
                ax1.plot(entry_idx, trade['entry_price'], 'g^', markersize=8)
            
            for _, trade in short_entries.iterrows():
                entry_idx = df[df['time'] <= trade['entry_time']].index[-1] if len(df[df['time'] <= trade['entry_time']]) > 0 else 0
                ax1.plot(entry_idx, trade['entry_price'], 'rv', markersize=8)
        
        ax1.set_title('Price and Entry Signals')
        ax1.set_ylabel('Price')
        ax1.grid(True, alpha=0.3)
        
        # 2. Trade PnL
        ax2 = axes[0, 1]
        if len(trades_df) > 0:
            ax2.hist(trades_df['pnl'], bins=20, alpha=0.7, edgecolor='black')
            ax2.axvline(0, color='red', linestyle='--')
            ax2.set_title(f'Trade PnL Distribution ({len(trades_df)} trades)')
            ax2.set_xlabel('PnL')
        else:
            ax2.text(0.5, 0.5, 'No Trades', ha='center', va='center', transform=ax2.transAxes)
            ax2.set_title('No Trades Generated')
        
        # 3. Cumulative PnL
        ax3 = axes[1, 0]
        if len(trades_df) > 0:
            cumsum = trades_df['pnl'].cumsum()
            ax3.plot(cumsum, 'g-', linewidth=2)
            ax3.axhline(0, color='red', linestyle='--', alpha=0.7)
            ax3.set_title('Cumulative PnL')
            ax3.set_ylabel('PnL')
            ax3.grid(True, alpha=0.3)
        else:
            ax3.text(0.5, 0.5, 'No Trades', ha='center', va='center', transform=ax3.transAxes)
        
        # 4. Performance metrics
        ax4 = axes[1, 1]
        ax4.axis('off')
        
        metrics_text = f"""
PERFORMANCE SUMMARY

Total Return: {metrics.get('total_return_pct', 0):.2f}%
Sharpe Ratio: {metrics.get('sharpe_ratio', 0):.2f}
Total Trades: {metrics.get('total_trades', 0)}
Win Rate: {metrics.get('win_rate', 0):.1%}
Profit Factor: {metrics.get('profit_factor', 0):.2f}

Avg Win: €{metrics.get('avg_win', 0):.2f}
Avg Loss: €{metrics.get('avg_loss', 0):.2f}

Final Capital: €{metrics.get('final_capital', 0):,.0f}
        """
        
        ax4.text(0.1, 0.9, metrics_text, fontsize=11, verticalalignment='top',
                transform=ax4.transAxes, fontfamily='monospace')
        
        plt.suptitle('DAX Trading System - Simple Strategy Results', fontsize=14)
        plt.tight_layout()
        plt.savefig('simple_strategy_results.png', dpi=150, bbox_inches='tight')
        plt.show()
    
    def run_analysis(self, file_path):
        """Run complete analysis with simple strategy"""
        print("="*60)
        print("SIMPLE DAX TRADING SYSTEM")
        print("="*60)
        
        # Load data
        df = self.load_and_clean_data(file_path)
        
        # Calculate indicators
        print("Calculating indicators...")
        df = self.calculate_indicators(df)
        
        # Generate signals
        print("Generating signals...")
        signals = self.generate_simple_signals(df)
        
        signal_count = np.abs(signals).sum()
        print(f"Generated {signal_count} signals")
        
        if signal_count == 0:
            print("No signals generated - strategy too restrictive or data issues")
            return None
        
        # Backtest
        print("Running backtest...")
        trades_df, final_capital = self.backtest_simple(df, signals)
        
        if len(trades_df) == 0:
            print("No trades executed - check signal logic")
            return None
        
        # Analysis
        metrics = self.analyze_results(trades_df, final_capital)
        
        print(f"\nRESULTS:")
        print(f"  Total Return: {metrics['total_return_pct']:.2f}%")
        print(f"  Sharpe Ratio: {metrics['sharpe_ratio']:.2f}")
        print(f"  Total Trades: {metrics['total_trades']}")
        print(f"  Win Rate: {metrics['win_rate']:.1%}")
        print(f"  Profit Factor: {metrics['profit_factor']:.2f}")
        
        # Create charts
        self.create_simple_charts(df, trades_df, metrics)
        
        # Assessment
        if metrics['sharpe_ratio'] > 1.0 and metrics['total_return'] > 0.05:
            print("\n✅ GOOD: Profitable strategy with decent risk-adjusted returns")
        elif metrics['total_return'] > 0:
            print("\n⚠️ MODERATE: Profitable but low Sharpe ratio")
        else:
            print("\n❌ POOR: Strategy loses money")
        
        return {
            'df': df,
            'trades': trades_df,
            'metrics': metrics,
            'signals': signals
        }

def main():
    """Run simple DAX analysis"""
    DATA_FILE = "../OHLC_data.csv"  # Update this path
    
    trader = SimpleDAXTrader()
    result = trader.run_analysis(DATA_FILE)
    
    if result:
        print("\n" + "="*60)
        print("Analysis completed. Check 'simple_strategy_results.png'")
        
        # Show signal distribution
        signals = result['signals']
        long_signals = (signals == 1).sum()
        short_signals = (signals == -1).sum()
        print(f"\nSignal Distribution:")
        print(f"  Long signals: {long_signals}")
        print(f"  Short signals: {short_signals}")
        
        return result
    else:
        print("\nAnalysis failed. Check your data file and try diagnostic script.")
        return None

if __name__ == "__main__":
    main()
