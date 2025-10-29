# utils.py - Utility Functions and Data Processing
import os
import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo
from config import *

def load_csv(path):
    """Load and process OHLC CSV data"""
    if not os.path.exists(path):
        raise FileNotFoundError(f"CSV file not found: {path}")
    
    df = pd.read_csv(path)
    cols = {c.lower(): c for c in df.columns}
    need = ['t', 'o', 'h', 'l', 'c']
    
    missing = [k for k in need if k not in {x.lower() for x in df.columns}]
    if missing:
        raise ValueError(f"CSV must have columns: T,O,H,L,C. Missing: {missing}")
    
    # Rename columns
    df = df.rename(columns={
        cols['t']: 'Datetime',
        cols['o']: 'O',
        cols['h']: 'H', 
        cols['l']: 'L',
        cols['c']: 'C'
    })
    
    # Add dummy volume column
    df['V'] = 1000
    
    # Process datetime
    dt = pd.to_datetime(df['Datetime'], utc=True, errors='coerce')
    if dt.dt.tz is None:
        dt = dt.dt.tz_localize('UTC')
    df['Datetime'] = dt.dt.tz_convert(ZoneInfo(SESSION_TZ))
    
    # Sort by time
    df = df.sort_values('Datetime').reset_index(drop=True)
    
    # Apply session filter
    s_from = SESSION_FROM[0] * 60 + SESSION_FROM[1]
    s_to = SESSION_TO[0] * 60 + SESSION_TO[1]
    m = df['Datetime'].dt.hour * 60 + df['Datetime'].dt.minute
    df = df[(m >= s_from) & (m <= s_to)].reset_index(drop=True)
    
    return df[['Datetime', 'O', 'H', 'L', 'C', 'V']]

def validate_data(df):
    """Validate loaded data quality"""
    if len(df) == 0:
        raise ValueError("Dataset is empty")
    
    if len(df) < 1000:
        print(f"⚠️ Warning: Small dataset ({len(df)} rows)")
    
    # Check for missing values
    missing_counts = df[['O', 'H', 'L', 'C']].isnull().sum()
    if missing_counts.any():
        print(f"⚠️ Warning: Missing values found: {missing_counts.to_dict()}")
    
    # Check for invalid prices
    invalid_prices = (df['H'] < df['L']).sum()
    if invalid_prices > 0:
        print(f"⚠️ Warning: {invalid_prices} bars with High < Low")
    
    zero_prices = (df[['O', 'H', 'L', 'C']] <= 0).any(axis=1).sum()
    if zero_prices > 0:
        print(f"⚠️ Warning: {zero_prices} bars with zero/negative prices")
    
    return True

def format_number(num, decimals=2):
    """Format number for display"""
    if abs(num) >= 1000000:
        return f"{num/1000000:.1f}M"
    elif abs(num) >= 1000:
        return f"{num/1000:.1f}K"
    else:
        return f"{num:.{decimals}f}"

def calculate_time_elapsed(start_time):
    """Calculate elapsed time in human readable format"""
    elapsed = (datetime.now() - start_time).total_seconds()
    if elapsed < 60:
        return f"{elapsed:.1f} seconds"
    elif elapsed < 3600:
        return f"{elapsed/60:.1f} minutes"
    else:
        return f"{elapsed/3600:.1f} hours"

def print_progress_bar(current, total, prefix='Progress', suffix='Complete', length=50):
    """Print a progress bar"""
    percent = f"{100 * (current / float(total)):.1f}"
    filled_length = int(length * current // total)
    bar = '█' * filled_length + '-' * (length - filled_length)
    print(f'\r{prefix} |{bar}| {percent}% {suffix}', end='', flush=True)
    if current == total:
        print()  # New line on completion