# main.py - DAX Trading System Launcher
import sys
import os
import warnings
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import matplotlib.pyplot as plt

# Import system components
from config import DAXConfig
from data_manager import DataManager
from advanced_strategies import AdvancedStrategyManager
from backtesting_engine import OptimizedBacktester
from performance_analytics import PerformanceAnalytics
from risk_management import AdvancedRiskManager
from ml_components import MLSignalGenerator

class DAXTradingSystem:
    def __init__(self, config_path=None):
        self.config = DAXConfig()
        self.data_manager = DataManager()
        self.strategy_manager = AdvancedStrategyManager()
        self.backtester = OptimizedBacktester()
        self.risk_manager = AdvancedRiskManager()
        self.performance_analytics = PerformanceAnalytics()
        self.ml_generator = MLSignalGenerator()
        
        print("=" * 80)
        print("DAX INTRADAY TRADING SYSTEM v2.0 - ADVANCED EDITION")
        print("=" * 80)
        print(f"✅ System initialized with {self.config.INITIAL_CAPITAL:,}€ capital")
        print(f"✅ Commission: {self.config.COMMISSION*100:.3f}%")
        print(f"✅ Risk per trade: {self.config.RISK_PER_TRADE*100:.1f}%")
    
    def load_and_prepare_data(self, file_path):
        """Load and prepare market data"""
        print(f"\n📊 Loading market data from: {file_path}")
        
        if not os.path.exists(file_path):
            print(f"❌ Error: File not found - {file_path}")
            return None
        
        try:
            df = self.data_manager.load_data(file_path)
            df = self.data_manager.prepare_features(df)
            
            print(f"✅ Data loaded successfully:")
            print(f"   📈 Period: {df['Datetime'].min()} to {df['Datetime'].max()}")
            print(f"   📊 Total bars: {len(df):,}")
            print(f"   🕒 Timeframe: 1-minute data")
            
            return df
            
        except Exception as e:
            print(f"❌ Error loading data: {e}")
            return None
    
    def run_strategy_optimization(self, df):
        """Run comprehensive strategy optimization"""
        print(f"\n🔧 STRATEGY OPTIMIZATION PHASE")
        print("=" * 50)
        
        # Test individual strategies
        strategies = ['gap_fade', 'vwap_reversion', 'momentum_breakout', 'opening_range']
        strategy_results = {}
        
        for strategy_name in strategies:
            print(f"\n🧪 Testing {strategy_name.replace('_', ' ').title()} Strategy...")
            
            signals = self.strategy_manager.generate_strategy_signals(df, strategy_name)
            result = self.backtester.run_backtest(df, signals, self.config)
            
            if result and len(result.get('trades', [])) > 0:
                metrics = self.performance_analytics.calculate_metrics(result)
                strategy_results[strategy_name] = {
                    'result': result,
                    'metrics': metrics
                }
                
                print(f"   📈 Return: {metrics['total_return']:.2%}")
                print(f"   📊 Sharpe: {metrics['sharpe_ratio']:.2f}")
                print(f"   📉 Max DD: {metrics['max_drawdown']:.2%}")
                print(f"   🎯 Trades: {len(result['trades'])}")
            else:
                print(f"   ❌ No valid trades generated")
        
        # Find best individual strategy
        if strategy_results:
            best_strategy = max(strategy_results.items(), 
                              key=lambda x: x[1]['metrics']['sharpe_ratio'])
            print(f"\n🏆 Best Individual Strategy: {best_strategy[0]} (Sharpe: {best_strategy[1]['metrics']['sharpe_ratio']:.2f})")
        
        return strategy_results
    
    def run_ensemble_strategy(self, df):
        """Run ensemble strategy with all components"""
        print(f"\n🚀 ENSEMBLE STRATEGY TESTING")
        print("=" * 50)
        
        # Generate ensemble signals
        print("🔮 Generating ensemble signals...")
        ensemble_signals = self.strategy_manager.generate_ensemble_signals(df)
        
        # Add ML signals if enabled
        if self.config.ENABLE_ML_SIGNALS:
            print("🤖 Adding ML-enhanced signals...")
            ml_signals = self.ml_generator.generate_ml_signals(df)
            ensemble_signals = self.strategy_manager.combine_with_ml_signals(
                ensemble_signals, ml_signals
            )
        
        # Apply advanced risk management
        print("🛡️ Applying advanced risk management...")
        final_signals = self.risk_manager.filter_signals_with_risk_management(
            df, ensemble_signals
        )
        
        # Run comprehensive backtest
        print("⚡ Running ensemble backtest...")
        ensemble_result = self.backtester.run_backtest(df, final_signals, self.config)
        
        if ensemble_result and len(ensemble_result.get('trades', [])) > 0:
            metrics = self.performance_analytics.calculate_metrics(ensemble_result)
            
            print(f"\n🎯 ENSEMBLE RESULTS:")
            print(f"   💰 Total Return: {metrics['total_return']:.2%}")
            print(f"   💎 Sharpe Ratio: {metrics['sharpe_ratio']:.2f}")
            print(f"   📉 Max Drawdown: {metrics['max_drawdown']:.2%}")
            print(f"   🎯 Win Rate: {metrics['win_rate']:.2%}")
            print(f"   📊 Total Trades: {len(ensemble_result['trades'])}")
            print(f"   💡 Profit Factor: {metrics['profit_factor']:.2f}")
            
            return ensemble_result, metrics
        else:
            print("❌ No trades generated in ensemble strategy")
            return None, None
    
    def run_walk_forward_analysis(self, df):
        """Run walk-forward validation"""
        print(f"\n📊 WALK-FORWARD VALIDATION")
        print("=" * 50)
        
        try:
            wf_results = self.performance_analytics.walk_forward_analysis(
                df, self.strategy_manager, self.backtester, self.config
            )
            
            if wf_results:
                returns = [r['total_return'] for r in wf_results if 'total_return' in r]
                sharpe_ratios = [r['sharpe_ratio'] for r in wf_results if 'sharpe_ratio' in r]
                
                print(f"✅ Walk-Forward Analysis Complete:")
                print(f"   📊 Periods tested: {len(wf_results)}")
                print(f"   📈 Avg return per period: {np.mean(returns):.2%}")
                print(f"   💎 Avg Sharpe ratio: {np.mean(sharpe_ratios):.2f}")
                print(f"   🏆 Profitable periods: {sum(1 for r in returns if r > 0)}/{len(returns)}")
                
                return wf_results
            else:
                print("❌ Walk-forward analysis failed")
                return None
                
        except Exception as e:
            print(f"❌ Walk-forward error: {e}")
            return None
    
    def create_performance_dashboard(self, result, metrics, output_path="dax_results.png"):
        """Create comprehensive performance dashboard"""
        print(f"\n📊 CREATING PERFORMANCE DASHBOARD")
        print("=" * 50)
        
        try:
            self.performance_analytics.create_comprehensive_dashboard(
                result, metrics, output_path
            )
            print(f"✅ Dashboard saved: {output_path}")
        except Exception as e:
            print(f"❌ Dashboard creation error: {e}")
    
    def save_results(self, result, metrics):
        """Save trading results"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Save trades
        if result and 'trades' in result and len(result['trades']) > 0:
            trades_file = f"dax_trades_{timestamp}.csv"
            result['trades'].to_csv(trades_file, index=False)
            print(f"✅ Trades saved: {trades_file}")
        
        # Save metrics
        metrics_file = f"dax_metrics_{timestamp}.json"
        import json
        with open(metrics_file, 'w') as f:
            json.dump(metrics, f, indent=2, default=str)
        print(f"✅ Metrics saved: {metrics_file}")

def main():
    """Main execution function"""
    print("Starting DAX Trading System...")
    
    # Configuration
    DATA_FILE = "../OHLC_data.csv"  # Update this path
    
    # Initialize system
    dax_system = DAXTradingSystem()
    
    # Load data
    df = dax_system.load_and_prepare_data(DATA_FILE)
    if df is None:
        print("❌ Cannot proceed without data. Please check file path.")
        return 1
    
    # Phase 1: Individual Strategy Testing
    print(f"\n" + "=" * 80)
    print("PHASE 1: INDIVIDUAL STRATEGY ANALYSIS")
    print("=" * 80)
    
    strategy_results = dax_system.run_strategy_optimization(df)
    
    # Phase 2: Ensemble Strategy
    print(f"\n" + "=" * 80)
    print("PHASE 2: ENSEMBLE STRATEGY TESTING")
    print("=" * 80)
    
    ensemble_result, ensemble_metrics = dax_system.run_ensemble_strategy(df)
    
    if ensemble_result is None:
        print("❌ Ensemble strategy failed. Exiting.")
        return 1
    
    # Phase 3: Walk-Forward Validation
    print(f"\n" + "=" * 80)
    print("PHASE 3: WALK-FORWARD VALIDATION")
    print("=" * 80)
    
    wf_results = dax_system.run_walk_forward_analysis(df)
    
    # Phase 4: Results and Visualization
    print(f"\n" + "=" * 80)
    print("PHASE 4: RESULTS AND VISUALIZATION")
    print("=" * 80)
    
    dax_system.create_performance_dashboard(ensemble_result, ensemble_metrics)
    dax_system.save_results(ensemble_result, ensemble_metrics)
    
    # Final Summary
    print(f"\n" + "=" * 80)
    print("FINAL SUMMARY")
    print("=" * 80)
    
    print(f"🎯 STRATEGY PERFORMANCE:")
    print(f"   💰 Total Return: {ensemble_metrics['total_return']:.2%}")
    print(f"   💎 Sharpe Ratio: {ensemble_metrics['sharpe_ratio']:.2f}")
    print(f"   📉 Max Drawdown: {ensemble_metrics['max_drawdown']:.2%}")
    print(f"   🎯 Win Rate: {ensemble_metrics['win_rate']:.2%}")
    print(f"   📊 Total Trades: {len(ensemble_result['trades'])}")
    
    # Performance Assessment
    if ensemble_metrics['sharpe_ratio'] > 1.5 and ensemble_metrics['max_drawdown'] < 0.15:
        assessment = "🏆 EXCELLENT - Ready for live trading consideration"
    elif ensemble_metrics['sharpe_ratio'] > 1.0 and ensemble_metrics['max_drawdown'] < 0.25:
        assessment = "✅ GOOD - Promising strategy with acceptable risk"
    elif ensemble_metrics['total_return'] > 0.1:
        assessment = "⚠️ MODERATE - Profitable but needs optimization"
    else:
        assessment = "❌ POOR - Strategy requires major improvements"
    
    print(f"\n🔍 ASSESSMENT: {assessment}")
    
    if wf_results:
        profitable_periods = sum(1 for r in wf_results if r.get('total_return', 0) > 0)
        consistency_score = profitable_periods / len(wf_results)
        print(f"🔄 CONSISTENCY: {profitable_periods}/{len(wf_results)} periods profitable ({consistency_score:.1%})")
    
    print(f"\n📊 Charts and detailed results saved to current directory.")
    print(f"🚀 DAX Trading System analysis complete!")
    
    return 0

if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n\n⚠️ Analysis interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
