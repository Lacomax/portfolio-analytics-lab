#!/usr/bin/env python3
"""
Symbol-specific trading parameters.
Each symbol can have custom stop loss, target, and other settings.
"""

import json
from pathlib import Path

PARAMS_FILE = Path(__file__).parent / "data" / "symbol_params.json"

# Default parameters (used if symbol not configured)
DEFAULT_PARAMS = {
    'stop_loss_pct': 2.0,      # 2% stop loss (was ~0.5%)
    'target_pct': 2.0,          # 2% target
    'min_score': 25,            # Minimum signal score (lowered from 40)
    'max_position_pct': 20,     # Max 20% of portfolio
    'enabled': True,            # Can trade this symbol
    'notes': ''                 # Notes about this symbol
}

# Initial symbol-specific overrides based on analysis
SYMBOL_OVERRIDES = {
    # Crypto - higher volatility, need wider stops
    'BTC-USD': {
        'stop_loss_pct': 2.5,
        'target_pct': 3.0,
        'notes': 'High volatility, wider stops needed'
    },
    'ETH-USD': {
        'stop_loss_pct': 2.5,
        'target_pct': 3.0,
        'notes': 'High volatility'
    },
    'SOL-USD': {
        'stop_loss_pct': 3.0,
        'target_pct': 3.0,
        'notes': 'Very volatile, needs wide stops - analysis showed 0.33% too tight'
    },
    'XRP-USD': {
        'stop_loss_pct': 2.0,
        'target_pct': 2.0,
        'min_score': 60,
        'notes': 'Good performer at score 86.6, target 2% optimal'
    },
    'DOGE-USD': {
        'stop_loss_pct': 3.0,
        'target_pct': 2.5,
        'notes': 'High volatility meme coin'
    },
    'AVAX-USD': {
        'stop_loss_pct': 3.0,
        'target_pct': 3.0,
        'notes': 'Volatile altcoin'
    },
    'LINK-USD': {
        'stop_loss_pct': 2.5,
        'target_pct': 2.5,
        'enabled': True,
        'notes': '0 wins so far - monitor closely'
    },
    'AAVE-USD': {
        'stop_loss_pct': 3.0,
        'target_pct': 3.0,
        'min_score': 60,
        'notes': '0 wins, -$48 P&L - require higher score'
    },
    'ADA-USD': {
        'stop_loss_pct': 2.5,
        'target_pct': 2.5,
        'min_score': 60,
        'notes': '0 wins - require higher score'
    },
    'DOT-USD': {
        'stop_loss_pct': 2.5,
        'target_pct': 2.5,
        'notes': 'Lost on first trade'
    },
    'LTC-USD': {
        'stop_loss_pct': 2.0,
        'target_pct': 2.0,
        'notes': 'Mixed results'
    },
    'ATOM-USD': {
        'stop_loss_pct': 2.5,
        'target_pct': 2.5,
        'notes': 'Layer 1'
    },
    'SHIB-USD': {
        'stop_loss_pct': 3.5,
        'target_pct': 3.0,
        'notes': 'Meme coin, very volatile'
    },

    # US Stocks - generally less volatile
    'NVDA': {
        'stop_loss_pct': 2.0,
        'target_pct': 2.5,
        'notes': 'High momentum tech stock'
    },
    'TSLA': {
        'stop_loss_pct': 2.5,
        'target_pct': 3.0,
        'notes': 'Very volatile stock'
    },
    'AAPL': {
        'stop_loss_pct': 1.5,
        'target_pct': 2.0,
        'notes': 'Blue chip, lower volatility'
    },
    'MSFT': {
        'stop_loss_pct': 1.5,
        'target_pct': 2.0,
        'notes': 'Blue chip, lower volatility'
    },

    # ETFs
    'SPY': {
        'stop_loss_pct': 1.0,
        'target_pct': 1.5,
        'notes': 'Index ETF, low volatility'
    },
    'QQQ': {
        'stop_loss_pct': 1.5,
        'target_pct': 2.0,
        'notes': 'Tech heavy index'
    },
    'TQQQ': {
        'stop_loss_pct': 3.0,
        'target_pct': 4.0,
        'notes': '3x leveraged - very volatile'
    },
    'SQQQ': {
        'stop_loss_pct': 3.0,
        'target_pct': 4.0,
        'notes': '3x inverse leveraged'
    },
    'SOXL': {
        'stop_loss_pct': 3.5,
        'target_pct': 4.0,
        'notes': '3x semiconductor - extremely volatile'
    },
}


def ensure_params_file():
    """Ensure params file exists with initial data."""
    PARAMS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not PARAMS_FILE.exists():
        save_all_params(SYMBOL_OVERRIDES)


def load_all_params() -> dict:
    """Load all symbol parameters from file."""
    ensure_params_file()
    try:
        with open(PARAMS_FILE, 'r') as f:
            return json.load(f)
    except Exception:
        return SYMBOL_OVERRIDES.copy()


def save_all_params(params: dict):
    """Save all parameters to file."""
    PARAMS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(PARAMS_FILE, 'w') as f:
        json.dump(params, f, indent=2)


def get_params(symbol: str) -> dict:
    """
    Get parameters for a specific symbol.
    Returns default params merged with symbol-specific overrides.
    """
    all_params = load_all_params()

    # Start with defaults
    params = DEFAULT_PARAMS.copy()

    # Merge symbol-specific overrides
    if symbol in all_params:
        params.update(all_params[symbol])

    return params


def set_params(symbol: str, **kwargs):
    """
    Set parameters for a specific symbol.

    Example:
        set_params('BTC-USD', stop_loss_pct=2.5, target_pct=3.0)
    """
    all_params = load_all_params()

    if symbol not in all_params:
        all_params[symbol] = {}

    all_params[symbol].update(kwargs)
    save_all_params(all_params)

    print(f"Updated params for {symbol}: {kwargs}")


def update_from_analysis(symbol: str, analysis: dict):
    """
    Update symbol parameters based on trade analysis.
    Called after trades to learn optimal parameters.
    """
    all_params = load_all_params()

    if symbol not in all_params:
        all_params[symbol] = {}

    # Check if wider stop would have helped
    what_if = analysis.get('what_if', {})
    stop_analysis = what_if.get('stop_loss', {})

    if stop_analysis.get('recommendation') == 'WIDER_STOP_NEEDED':
        # Find the minimum stop that would have worked
        for scenario in stop_analysis.get('wider_stop_scenarios', []):
            if not scenario['would_have_stopped']:
                suggested_stop = scenario['stop_pct']
                current_stop = all_params.get(symbol, {}).get('stop_loss_pct', DEFAULT_PARAMS['stop_loss_pct'])

                if suggested_stop > current_stop:
                    all_params[symbol]['stop_loss_pct'] = suggested_stop
                    all_params[symbol]['notes'] = f"Auto-adjusted: stop widened to {suggested_stop}% based on analysis"
                    print(f"[LEARN] {symbol}: Widened stop to {suggested_stop}%")
                break

    save_all_params(all_params)


def show_params(symbol: str = None):
    """Display parameters for one or all symbols."""
    all_params = load_all_params()

    if symbol:
        params = get_params(symbol)
        print(f"\n{symbol}:")
        for k, v in params.items():
            print(f"  {k}: {v}")
    else:
        print("\n=== ALL SYMBOL PARAMETERS ===\n")
        for sym in sorted(all_params.keys()):
            params = get_params(sym)
            print(f"{sym}:")
            print(f"  SL: {params['stop_loss_pct']}% | TP: {params['target_pct']}% | Min Score: {params.get('min_score', 40)}")
            if params.get('notes'):
                print(f"  Notes: {params['notes']}")
            print()


if __name__ == "__main__":
    # Initialize params file
    ensure_params_file()

    # Show all params
    show_params()
