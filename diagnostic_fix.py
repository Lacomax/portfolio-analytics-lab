# diagnostic_and_fix.py - DAX Trading System Diagnostic and Repair
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

class SystemDiagnostic:
    """Comprehensive system diagnostic and repair toolkit"""
    
    def __init__(self):
        self.issues_found = []
        self.fixes_applied = []
        
    def run_complete_diagnostic(self, file_path):
        """Run complete system diagnostic"""
        print("="*80)
        print("DAX TRADING SYSTEM DIAGNOSTIC")
        print("="*80)
        
        # Step 1: Load and analyze raw data
        print("\n1. DATA QUALITY ANALYSIS")
        print("-"*50)
        df = self.load_and_analyze_data(file_path)
        if df is None:
            return None
            
        # Step 2: Test feature engineering
        print("\n2. FEATURE ENGINEERING DIAGNOSTIC")
        print("-"*50)
        df_fixed = self.diagnose_and_fix_features(df)
        
        # Step 3: Test individual strategies with debugging
        print("\n3. STRATEGY DIAGNOSTIC")
        print("-"*50)
        self.diagnose_strategies(df_fixed)
        
        # Step 4: Provide corrected simple strategy
        print("\n4. WORKING STRATEGY IMPLEMENTATION")
        print("-"*50)
        working_result = self.implement_working_strategy(df_fixed)
        
        return working_result
    
    def load_and_analyze_data(self, file_path):
        """Load data and perform quality analysis"""
        try:
            df = pd.read_csv(file_path)
            
            # Auto-detect columns
            column_mapping = {}
            for col in df.columns:
                col_lower = col.lower()
                if col_lower in ['t', 'time', 'datetime', 'timestamp']:
                    column_mapping[col] = 'Datetime'
                elif col_lower in ['o', 'open']:
                    column_mapping[col] = 'O'
                elif col_lower in ['h', 'high']:
                    column_mapping[col] = 'H'
                elif col_lower in ['l', 'low']:
                    column_mapping[col] = 'L'
                elif col_lower in ['c', 'close']:
                    column_mapping[col] = 'C'
                elif col_lower in ['v', 'volume']:
                    column_mapping[col] = 'V'
            
            df = df.rename(columns=column_mapping)
            
            print(f"Raw data loaded: {len(df)} rows")
            print(f"Columns detected: {list(df.columns)}")
            
            # Convert datetime
            df['Datetime'] = pd.to_datetime(df['Datetime'])
            
            # Create volume if missing
            if 'V' not in df.columns:
                print("Volume missing - creating proxy volume")
                df['V'] = ((df['H'] - df['L']) * df['C']).rolling(20).mean().fillna(1000)
            
            # Data quality checks
            print(f"\nDATA QUALITY REPORT:")
            print(f"  Date range: {df['Datetime'].min()} to {df['Datetime'].max()}")
            print(f"  Trading days: {df['Datetime'].dt.date.nunique()}")
            print(f"  Avg bars per day: {len(df) / df['Datetime'].dt.date.nunique():.1f}")
            
            # Check for issues
            missing_data = df[['O', 'H', 'L', 'C']].isnull().sum()
            if missing_data.any():
                print(f"  Missing values: {missing_data.to_dict()}")
                self.issues_found.append("Missing OHLC data")
            
            invalid_bars = (df['H'] < df['L']).sum()
            if invalid_bars > 0:
                print(f"  Invalid bars (H<L): {invalid_bars}")
                self.issues_found.append("Invalid price bars")
            
            zero_prices = (df[['O', 'H', 'L', 'C']] <= 0).any(axis=1).sum()
            if zero_prices > 0:
                print(f"  Zero/negative prices: {zero_prices}")
                self.issues_found.append("Invalid price values")
            
            # Check price consistency
            price_changes = df['C'].pct_change().abs()
            extreme_moves = (price_changes > 0.1).sum()  # >10% moves
            if extreme_moves > 0:
                print(f"  Extreme price moves (>10%): {extreme_moves}")
                self.issues_found.append("Extreme price movements")
            
            # Fix obvious data issues
            df = self.clean_data_issues(df)
            
            return df
            
        except Exception as e:
            print(f"Error loading data: {e}")
            return None
    
    def clean_data_issues(self, df):
        """Clean obvious data quality issues"""
        df = df.copy()
        
        # Fix invalid bars
        invalid_mask = df['H'] < df['L']
        if invalid_mask.any():
            print(f"Fixing {invalid_mask.sum()} invalid bars (swapping H/L)")
            df.loc[invalid_mask, ['H', 'L']] = df.loc[invalid_mask, ['L', 'H']].values
            self.fixes_applied.append("Fixed H<L bars")
        
        # Remove zero/negative prices
        positive_mask = (df[['O', 'H', 'L', 'C']] > 0).all(axis=1)
        if not positive_mask.all():
            removed = (~positive_mask).sum()
            print(f"Removing {removed} bars with zero/negative prices")
            df = df[positive_mask]
            self.fixes_applied.append(f"Removed {removed} invalid price bars")
        
        # Cap extreme price movements (likely data errors)
        returns = df['C'].pct_change()
        extreme_mask = abs(returns) > 0.1  # >10% moves
        if extreme_mask.any():
            print(f"Capping {extreme_mask.sum()} extreme price movements")
            df.loc[extreme_mask, 'C'] = df['C'].shift(1)[extreme_mask]  # Use previous close
            self.fixes_applied.append("Capped extreme price movements")
        
        return df.reset_index(drop=True)
    
    def diagnose_and_fix_features(self, df):
        """Diagnose and fix feature engineering issues"""
        df = df.copy()
        
        # Safe technical indicators that handle edge cases
        df = self.add_safe_technical_indicators(df)
        
        # Check for infinity and NaN values
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        
        for col in numeric_cols:
            # Check for infinity
            inf_count = np.isinf(df[col]).sum()
            if inf_count > 0:
                print(f"  Infinity values in {col}: {inf_count}")
                df[col] = df[col].replace([np.inf, -np.inf], np.nan)
                self.issues_found.append(f"Infinity in {col}")
            
            # Check for NaN
            nan_count = df[col].isnull().sum()
            if nan_count > 0:
                print(f"  NaN values in {col}: {nan_count}")
                # Forward fill then backward fill
                df[col] = df[col].fillna(method='ffill').fillna(method='bfill').fillna(0)
                self.fixes_applied.append(f"Fixed NaN in {col}")
        
        # Verify no problematic values remain
        problematic = 0
        for col in numeric_cols:
            problematic += np.isinf(df[col]).sum() + np.isnan(df[col]).sum()
        
        if problematic == 0:
            print("✅ All feature engineering issues resolved")
        else:
            print(f"❌ Still have {problematic} problematic values")
        
        return df
    
    def add_safe_technical_indicators(self, df):
        """Add technical indicators with proper error handling"""
        df = df.copy()
        
        try:
            # Safe returns calculation
            df['Returns'] = df['C'].pct_change().fillna(0)
            df['Returns'] = np.clip(df['Returns'], -0.1, 0.1)  # Cap at +/-10%
            
            # Safe momentum calculations
            for period in [5, 20]:
                momentum = df['C'].pct_change(period).fillna(0)
                momentum = np.clip(momentum, -0.2, 0.2)  # Cap at +/-20%
                df[f'Momentum_{period}'] = momentum
            
            # Safe volatility calculation
            for period in [5, 20]:
                vol = df['Returns'].rolling(period).std().fillna(0)
                vol = np.clip(vol, 0, 0.1)  # Cap volatility
                df[f'Volatility_{period}'] = vol
            
            # Safe RSI calculation
            df['RSI'] = self.calculate_safe_rsi(df['C'].values)
            
            # Safe ATR calculation
            df['ATR'] = self.calculate_safe_atr(df['H'].values, df['L'].values, df['C'].values)
            
            # Simple moving averages
            for period in [10, 20]:
                df[f'SMA_{period}'] = df['C'].rolling(period).mean().fillna(df['C'])
            
            # Price position features
            df['HL2'] = (df['H'] + df['L']) / 2
            df['HLC3'] = (df['H'] + df['L'] + df['C']) / 3
            
            # Session indicators
            df['Hour'] = df['Datetime'].dt.hour
            df['Minute'] = df['Datetime'].dt.minute
            df['IsOpening'] = ((df['Hour'] == 9) & (df['Minute'] < 30)).astype(int)
            df['IsLunch'] = ((df['Hour'] >= 12) & (df['Hour'] < 14)).astype(int)
            df['IsAfternoon'] = ((df['Hour'] >= 14) & (df['Hour'] < 17)).astype(int)
            
            # Gap detection (safe)
            df['PrevClose'] = df['C'].shift(1)
            df['Gap'] = df['O'] - df['PrevClose']
            df['GapPercent'] = np.where(
                df['PrevClose'] > 0, 
                df['Gap'] / df['PrevClose'], 
                0
            )
            df['GapPercent'] = np.clip(df['GapPercent'], -0.1, 0.1)  # Cap gaps
            
            print("✅ Safe technical indicators added")
            return df
            
        except Exception as e:
            print(f"Error in technical indicators: {e}")
            return df
    
    def calculate_safe_rsi(self, prices, period=14):
        """RSI calculation with proper error handling"""
        if len(prices) < period + 1:
            return np.full(len(prices), 50.0)
        
        deltas = np.diff(prices)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        
        rsi = np.full(len(prices), 50.0)
        
        for i in range(period, len(prices)):
            avg_gain = np.mean(gains[i-period:i])
            avg_loss = np.mean(losses[i-period:i])
            
            if avg_loss == 0:
                rsi[i] = 100.0
            else:
                rs = avg_gain / avg_loss
                rsi[i] = 100.0 - (100.0 / (1.0 + rs))
        
        return rsi
    
    def calculate_safe_atr(self, high, low, close, period=14):
        """ATR calculation with proper error handling"""
        if len(high) < period + 1:
            return np.zeros(len(high))
        
        tr = np.maximum(
            high - low,
            np.maximum(
                abs(high - np.roll(close, 1)),
                abs(low - np.roll(close, 1))
            )
        )
        tr[0] = high[0] - low[0]  # First bar
        
        atr = np.zeros(len(high))
        atr[period] = np.mean(tr[1:period+1])
        
        for i in range(period+1, len(high)):
            atr[i] = (atr[i-1] * (period-1) + tr[i]) / period
        
        # Forward fill
        for i in range(period):
            atr[i] = atr[period]
        
        return atr
    
    def diagnose_strategies(self, df):
        """Diagnose why strategies are failing"""
        print("STRATEGY-SPECIFIC DIAGNOSIS:")
        
        # 1. Gap Strategy Analysis
        print("\n📊 Gap Strategy Analysis:")
        gap_data = df[df['GapPercent'].abs() > 0.001]  # Gaps > 0.1%
        print(f"  Detected gaps: {len(gap_data)}")
        if len(gap_data) > 0:
            print(f"  Avg gap size: {gap_data['GapPercent'].abs().mean():.4f}")
            print(f"  Max gap size: {gap_data['GapPercent'].abs().max():.4f}")
        else:
            print("  ❌ No significant gaps detected - strategy cannot work")
            self.issues_found.append("No gaps in data")
        
        # 2. VWAP Strategy Analysis
        print("\n📊 VWAP Strategy Analysis:")
        lunch_data = df[df['IsLunch'] == 1]
        print(f"  Lunch session bars: {len(lunch_data)}")
        if 'VolumeWeightedPrice' in df.columns:
            vwap_dev = abs(df['HLC3'] - df['VolumeWeightedPrice']) / df['VolumeWeightedPrice']
            significant_dev = (vwap_dev > 0.003).sum()
            print(f"  VWAP deviations >0.3%: {significant_dev}")
        
        # 3. Momentum Strategy Analysis  
        print("\n📊 Momentum Strategy Analysis:")
        if 'Momentum_20' in df.columns:
            strong_momentum = (abs(df['Momentum_20']) > 0.002).sum()
            print(f"  Strong momentum periods: {strong_momentum}")
            print(f"  Avg momentum: {df['Momentum_20'].mean():.6f}")
            print(f"  Momentum std: {df['Momentum_20'].std():.6f}")
        
        # 4. Opening Range Analysis
        print("\n📊 Opening Range Analysis:")
        opening_bars = df[df['IsOpening'] == 1]
        print(f"  Opening session bars: {len(opening_bars)}")
        if len(opening_bars) > 0:
            avg_range = opening_bars['RangePercent'].mean() if 'RangePercent' in df.columns else 0
            print(f"  Avg opening range: {avg_range:.4f}")
    
    def implement_working_strategy(self, df):
        """Implement a simple, working strategy for validation"""
        print("Implementing simple working strategy...")
        
        # Simple momentum strategy that should work
        signals = np.zeros(len(df))
        
        # Calculate simple 20-period momentum
        momentum_20 = df['C'].pct_change(20).fillna(0)
        
        # Calculate 14-period RSI
        rsi = self.calculate_safe_rsi(df['C'].values, 14)
        
        # Calculate volume ratio
        volume_ma = df['V'].rolling(20).mean()
        volume_ratio = df['V'] / volume_ma
        volume_ratio = volume_ratio.fillna(1.0)
        
        # Simple signal generation
        for i in range(20, len(df)):
            mom = momentum_20.iloc[i]
            rsi_val = rsi[i]
            vol_ratio = volume_ratio.iloc[i]
            
            # Long conditions
            if (mom > 0.003 and rsi_val < 70 and vol_ratio > 1.1):
                signals[i] = 1
            
            # Short conditions  
            elif (mom < -0.003 and rsi_val > 30 and vol_ratio > 1.1):
                signals[i] = -1
        
        # Run simple backtest
        result = self.run_simple_backtest(df, signals)
        
        if result and len(result['trades']) > 0:
            total_return = (result['final_capital'] - 100000) / 100000
            sharpe = self.calculate_simple_sharpe(result['equity_curve'])
            
            print(f"\n✅ WORKING STRATEGY RESULTS:")
            print(f"   Return: {total_return:.2%}")
            print(f"   Sharpe: {sharpe:.2f}")
            print(f"   Trades: {len(result['trades'])}")
            print(f"   Win Rate: {(result['trades']['pnl'] > 0).mean():.1%}")
        else:
            print("❌ Even simple strategy failed")
        
        return result
    
    def run_simple_backtest(self, df, signals, initial_capital=100000):
        """Simple, robust backtesting engine"""
        trades = []
        equity = [initial_capital]
        current_capital = initial_capital
        position = 0
        entry_price = 0
        entry_index = 0
        
        for i in range(1, len(df)):
            current_price = df.iloc[i]['C']
            
            # Exit logic
            if position != 0:
                # Simple 2% stop loss and 4% take profit
                if position > 0:  # Long
                    stop_price = entry_price * 0.98
                    target_price = entry_price * 1.04
                    
                    if current_price <= stop_price:
                        pnl = (stop_price - entry_price) * abs(position)
                        trades.append({
                            'entry_index': entry_index,
                            'exit_index': i,
                            'side': 'LONG',
                            'entry_price': entry_price,
                            'exit_price': stop_price,
                            'pnl': pnl,
                            'exit_reason': 'SL'
                        })
                        current_capital += pnl
                        position = 0
                    elif current_price >= target_price:
                        pnl = (target_price - entry_price) * abs(position)
                        trades.append({
                            'entry_index': entry_index,
                            'exit_index': i,
                            'side': 'LONG', 
                            'entry_price': entry_price,
                            'exit_price': target_price,
                            'pnl': pnl,
                            'exit_reason': 'TP'
                        })
                        current_capital += pnl
                        position = 0
                else:  # Short
                    stop_price = entry_price * 1.02
                    target_price = entry_price * 0.96
                    
                    if current_price >= stop_price:
                        pnl = (entry_price - stop_price) * abs(position)
                        trades.append({
                            'entry_index': entry_index,
                            'exit_index': i,
                            'side': 'SHORT',
                            'entry_price': entry_price,
                            'exit_price': stop_price,
                            'pnl': pnl,
                            'exit_reason': 'SL'
                        })
                        current_capital += pnl
                        position = 0
                    elif current_price <= target_price:
                        pnl = (entry_price - target_price) * abs(position)
                        trades.append({
                            'entry_index': entry_index,
                            'exit_index': i,
                            'side': 'SHORT',
                            'entry_price': entry_price,
                            'exit_price': target_price,
                            'pnl': pnl,
                            'exit_reason': 'TP'
                        })
                        current_capital += pnl
                        position = 0
            
            # Entry logic
            if position == 0 and signals[i] != 0:
                entry_price = current_price
                entry_index = i
                position = 1000  # Fixed position size for simplicity
                
            # Update equity
            equity.append(current_capital)
        
        return {
            'trades': pd.DataFrame(trades),
            'equity_curve': equity,
            'final_capital': current_capital
        }
    
    def calculate_simple_sharpe(self, equity_curve):
        """Calculate simple Sharpe ratio"""
        if len(equity_curve) < 2:
            return 0
        
        returns = np.diff(equity_curve) / np.array(equity_curve[:-1])
        returns = returns[np.isfinite(returns)]
        
        if len(returns) == 0 or np.std(returns) == 0:
            return 0
        
        return np.mean(returns) / np.std(returns) * np.sqrt(252 * 390)
    
    def generate_diagnostic_report(self):
        """Generate comprehensive diagnostic report"""
        print("\n" + "="*80)
        print("DIAGNOSTIC SUMMARY REPORT")
        print("="*80)
        
        print(f"\n🔍 ISSUES IDENTIFIED ({len(self.issues_found)}):")
        if self.issues_found:
            for i, issue in enumerate(self.issues_found, 1):
                print(f"  {i}. {issue}")
        else:
            print("  No critical issues found")
        
        print(f"\n🔧 FIXES APPLIED ({len(self.fixes_applied)}):")
        if self.fixes_applied:
            for i, fix in enumerate(self.fixes_applied, 1):
                print(f"  {i}. {fix}")
        else:
            print("  No fixes needed")
        
        print(f"\n💡 RECOMMENDATIONS:")
        print("  1. The original complex strategies may be over-engineered")
        print("  2. Start with simple momentum + RSI + volume confirmation")
        print("  3. Focus on data quality before complex features")
        print("  4. Use walk-forward analysis to prevent overfitting")
        print("  5. Consider that your data period may not be optimal for these strategies")

def main():
    """Run diagnostic on DAX trading system"""
    
    DATA_FILE = "../OHLC_data.csv"  # Update path as needed
    
    diagnostic = SystemDiagnostic()
    result = diagnostic.run_complete_diagnostic(DATA_FILE)
    
    if result:
        diagnostic.generate_diagnostic_report()
    
    return result

if __name__ == "__main__":
    main()
