# data_visualizer.py - Simple CSV Data Visualization Tool
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

class DataVisualizer:
    """Simple tool to visualize CSV financial data"""
    
    def __init__(self, file_path):
        self.file_path = file_path
        self.df = None
        
    def load_data(self):
        """Load and auto-detect CSV structure"""
        print(f"Loading data from: {self.file_path}")
        
        try:
            # Load CSV
            df = pd.read_csv(self.file_path)
            print(f"Raw CSV loaded: {len(df)} rows, {len(df.columns)} columns")
            print(f"Columns: {list(df.columns)}")
            
            # Auto-detect column mapping
            column_mapping = {}
            for col in df.columns:
                col_lower = col.lower().strip()
                if col_lower in ['t', 'time', 'datetime', 'timestamp', 'date']:
                    column_mapping[col] = 'Time'
                elif col_lower in ['o', 'open']:
                    column_mapping[col] = 'Open'
                elif col_lower in ['h', 'high']:
                    column_mapping[col] = 'High'
                elif col_lower in ['l', 'low']:
                    column_mapping[col] = 'Low'
                elif col_lower in ['c', 'close']:
                    column_mapping[col] = 'Close'
                elif col_lower in ['v', 'volume', 'vol']:
                    column_mapping[col] = 'Volume'
            
            print(f"Detected columns: {column_mapping}")
            
            # Rename columns
            df = df.rename(columns=column_mapping)
            
            # Convert time column
            if 'Time' in df.columns:
                df['Time'] = pd.to_datetime(df['Time'])
                df = df.sort_values('Time').reset_index(drop=True)
                print(f"Time range: {df['Time'].min()} to {df['Time'].max()}")
            else:
                print("No time column detected - using row numbers for x-axis")
                df['Time'] = pd.date_range('2024-01-01', periods=len(df), freq='min')
            
            # Basic data info
            if 'Close' in df.columns:
                print(f"Price range: {df['Close'].min():.2f} to {df['Close'].max():.2f}")
                print(f"Price mean: {df['Close'].mean():.2f}")
                print(f"First 5 close prices: {df['Close'].head().values}")
                print(f"Last 5 close prices: {df['Close'].tail().values}")
            
            self.df = df
            return True
            
        except Exception as e:
            print(f"Error loading data: {e}")
            return False
    
    def show_raw_data_sample(self):
        """Show sample of raw data"""
        if self.df is None:
            return
            
        print("\n" + "="*60)
        print("RAW DATA SAMPLE")
        print("="*60)
        print("First 10 rows:")
        print(self.df.head(10))
        print("\nLast 10 rows:")
        print(self.df.tail(10))
        
        print(f"\nData types:")
        print(self.df.dtypes)
        
        print(f"\nBasic statistics:")
        print(self.df.describe())
    
    def create_comprehensive_charts(self):
        """Create comprehensive data visualization"""
        if self.df is None:
            print("No data loaded")
            return
        
        # Create figure with subplots
        fig = plt.figure(figsize=(16, 12))
        
        # 1. Price Chart (Main)
        ax1 = plt.subplot(3, 2, (1, 2))  # Span 2 columns
        if 'Close' in self.df.columns:
            ax1.plot(self.df['Time'], self.df['Close'], 'b-', linewidth=0.8, label='Close')
            
            if 'High' in self.df.columns and 'Low' in self.df.columns:
                # Show high/low as shaded area
                ax1.fill_between(self.df['Time'], self.df['Low'], self.df['High'], 
                               alpha=0.2, color='gray', label='High-Low Range')
            
            ax1.set_title(f'Price Chart - {len(self.df)} Data Points')
            ax1.set_ylabel('Price')
            ax1.legend()
            ax1.grid(True, alpha=0.3)
            
            # Format x-axis for dates
            if len(self.df) > 1000:
                ax1.xaxis.set_major_locator(mdates.WeekdayLocator())
                ax1.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d'))
        else:
            ax1.text(0.5, 0.5, 'No Close price data found', ha='center', va='center')
            ax1.set_title('Price Data Not Available')
        
        # 2. Price Distribution
        ax2 = plt.subplot(3, 2, 3)
        if 'Close' in self.df.columns:
            ax2.hist(self.df['Close'], bins=50, alpha=0.7, edgecolor='black')
            ax2.set_title('Price Distribution')
            ax2.set_xlabel('Price')
            ax2.set_ylabel('Frequency')
            ax2.grid(True, alpha=0.3)
        
        # 3. Price Changes
        ax3 = plt.subplot(3, 2, 4)
        if 'Close' in self.df.columns:
            returns = self.df['Close'].pct_change().dropna()
            ax3.hist(returns, bins=50, alpha=0.7, edgecolor='black')
            ax3.set_title(f'Price Returns Distribution\nMean: {returns.mean():.6f}, Std: {returns.std():.6f}')
            ax3.set_xlabel('Returns')
            ax3.set_ylabel('Frequency')
            ax3.grid(True, alpha=0.3)
        
        # 4. Volume (if available)
        ax4 = plt.subplot(3, 2, 5)
        if 'Volume' in self.df.columns:
            ax4.plot(self.df['Time'], self.df['Volume'], 'g-', linewidth=0.8)
            ax4.set_title('Volume Over Time')
            ax4.set_ylabel('Volume')
            ax4.grid(True, alpha=0.3)
        else:
            ax4.text(0.5, 0.5, 'No Volume data found', ha='center', va='center')
            ax4.set_title('Volume Not Available')
        
        # 5. Data Quality Check
        ax5 = plt.subplot(3, 2, 6)
        ax5.axis('off')
        
        # Calculate data quality metrics
        quality_text = self.get_data_quality_report()
        ax5.text(0.05, 0.95, quality_text, fontsize=10, verticalalignment='top',
                transform=ax5.transAxes, fontfamily='monospace')
        
        plt.suptitle(f'Data Visualization: {self.file_path}', fontsize=14)
        plt.tight_layout()
        plt.savefig('data_visualization.png', dpi=150, bbox_inches='tight')
        plt.show()
    
    def get_data_quality_report(self):
        """Generate data quality report"""
        if self.df is None:
            return "No data loaded"
        
        report = "DATA QUALITY REPORT\n"
        report += "="*25 + "\n\n"
        
        # Basic info
        report += f"Total rows: {len(self.df):,}\n"
        report += f"Date range: {(self.df['Time'].max() - self.df['Time'].min()).days} days\n"
        
        if 'Close' in self.df.columns:
            close_prices = self.df['Close']
            
            # Price analysis
            report += f"Price range: {close_prices.min():.2f} - {close_prices.max():.2f}\n"
            report += f"Price change: {((close_prices.iloc[-1] / close_prices.iloc[0]) - 1) * 100:.2f}%\n"
            
            # Check for straight line (corruption indicator)
            price_changes = close_prices.diff().abs()
            very_small_changes = (price_changes < close_prices.mean() * 0.0001).sum()
            report += f"Tiny price moves: {very_small_changes}/{len(close_prices)} ({very_small_changes/len(close_prices)*100:.1f}%)\n"
            
            # Check for missing data
            missing = self.df.isnull().sum().sum()
            report += f"Missing values: {missing}\n"
            
            # Check for duplicates
            duplicates = self.df.duplicated().sum()
            report += f"Duplicate rows: {duplicates}\n"
            
            # Volatility check
            returns = close_prices.pct_change().dropna()
            if len(returns) > 0:
                daily_vol = returns.std() * np.sqrt(1440)  # Assuming minute data
                report += f"Daily volatility: {daily_vol:.4f} ({daily_vol*100:.2f}%)\n"
                
                # Check if volatility is unusually low (corruption indicator)
                if daily_vol < 0.005:  # Less than 0.5% daily vol
                    report += "⚠️ VERY LOW VOLATILITY\n"
                    report += "   May indicate artificial data\n"
            
            # Check for straight line pattern
            correlation_with_time = close_prices.corr(pd.Series(range(len(close_prices))))
            report += f"Time correlation: {correlation_with_time:.4f}\n"
            
            if abs(correlation_with_time) > 0.95:
                report += "⚠️ STRAIGHT LINE PATTERN\n"
                report += "   Highly correlated with time\n"
                report += "   Likely artificial data\n"
        
        return report
    
    def create_detailed_price_analysis(self):
        """Create detailed price movement analysis"""
        if self.df is None or 'Close' not in self.df.columns:
            return
        
        fig, axes = plt.subplots(2, 2, figsize=(14, 10))
        
        # 1. Price with moving average
        ax1 = axes[0, 0]
        close_prices = self.df['Close']
        ax1.plot(self.df['Time'], close_prices, 'b-', linewidth=0.8, label='Close')
        
        # Add simple moving average
        if len(close_prices) >= 100:
            ma100 = close_prices.rolling(100).mean()
            ax1.plot(self.df['Time'], ma100, 'r-', linewidth=1.5, label='100-period MA')
        
        ax1.set_title('Price with Moving Average')
        ax1.legend()
        ax1.grid(True, alpha=0.3)
        
        # 2. Price changes over time
        ax2 = axes[0, 1]
        returns = close_prices.pct_change().dropna()
        ax2.plot(self.df['Time'][1:], returns, 'g-', linewidth=0.5, alpha=0.7)
        ax2.axhline(y=0, color='red', linestyle='--', alpha=0.7)
        ax2.set_title('Price Returns Over Time')
        ax2.set_ylabel('Returns')
        ax2.grid(True, alpha=0.3)
        
        # 3. Cumulative returns
        ax3 = axes[1, 0]
        cum_returns = (1 + returns).cumprod()
        ax3.plot(self.df['Time'][1:], cum_returns, 'purple', linewidth=1.5)
        ax3.set_title('Cumulative Returns')
        ax3.set_ylabel('Cumulative Return Factor')
        ax3.grid(True, alpha=0.3)
        
        # 4. Price differences (absolute)
        ax4 = axes[1, 1]
        price_diffs = close_prices.diff().abs()
        ax4.hist(price_diffs.dropna(), bins=50, alpha=0.7, edgecolor='black')
        ax4.set_title('Price Change Magnitudes')
        ax4.set_xlabel('Absolute Price Change')
        ax4.set_ylabel('Frequency')
        ax4.grid(True, alpha=0.3)
        
        plt.suptitle('Detailed Price Analysis', fontsize=14)
        plt.tight_layout()
        plt.savefig('detailed_price_analysis.png', dpi=150, bbox_inches='tight')
        plt.show()
    
    def run_complete_analysis(self):
        """Run complete data analysis"""
        print("Starting comprehensive data analysis...")
        
        # Load data
        if not self.load_data():
            return
        
        # Show raw data sample
        self.show_raw_data_sample()
        
        # Create visualizations
        print("\nCreating comprehensive charts...")
        self.create_comprehensive_charts()
        
        print("\nCreating detailed price analysis...")
        self.create_detailed_price_analysis()
        
        print("\nAnalysis complete!")
        print("Generated files:")
        print("  - data_visualization.png")
        print("  - detailed_price_analysis.png")
        
        # Final assessment
        self.provide_final_assessment()
    
    def provide_final_assessment(self):
        """Provide final assessment of data quality"""
        if self.df is None or 'Close' not in self.df.columns:
            return
        
        print("\n" + "="*60)
        print("FINAL DATA ASSESSMENT")
        print("="*60)
        
        close_prices = self.df['Close']
        returns = close_prices.pct_change().dropna()
        
        # Check for artificial data indicators
        issues = []
        
        # 1. Check correlation with time (straight line)
        time_corr = close_prices.corr(pd.Series(range(len(close_prices))))
        if abs(time_corr) > 0.95:
            issues.append(f"Extremely high time correlation ({time_corr:.4f}) - suggests artificial data")
        
        # 2. Check volatility
        if len(returns) > 0:
            daily_vol = returns.std() * np.sqrt(1440)
            if daily_vol < 0.005:
                issues.append(f"Unusually low volatility ({daily_vol*100:.2f}%) - may be artificial")
        
        # 3. Check for repeated patterns
        price_diffs = close_prices.diff()
        if len(price_diffs.unique()) < len(price_diffs) * 0.1:
            issues.append("Too many repeated price changes - suggests artificial generation")
        
        # 4. Check for missing gaps
        trading_days = self.df['Time'].dt.date.nunique()
        expected_gaps = trading_days * 0.1  # Expect some gaps in real data
        if trading_days > 30 and len(close_prices) / trading_days > 1000:
            issues.append("No gaps in high-frequency data over long period - unusual for real markets")
        
        if issues:
            print("POTENTIAL DATA QUALITY ISSUES DETECTED:")
            for i, issue in enumerate(issues, 1):
                print(f"  {i}. {issue}")
            print("\nRecommendation: Verify data source and obtain real market data")
        else:
            print("No obvious data quality issues detected")
            print("Data appears suitable for analysis")

def main():
    """Main function"""
    # Update this path to your CSV file
    CSV_PATH = "../OHLC_data.csv"
    
    visualizer = DataVisualizer(CSV_PATH)
    visualizer.run_complete_analysis()

if __name__ == "__main__":
    main()
