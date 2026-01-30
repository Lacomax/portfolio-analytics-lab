# How-To Guides - Common Tasks

## Adding Components

### How to Add a New Portfolio

**Steps**:

1. **Define Portfolio in config.yaml**:
```yaml
# Add new section
my_new_portfolio:
  enabled: true
  min_score: 35
  quality_threshold: "GOOD"
  # ... other parameters
```

2. **Create Portfolio Class** (if complex logic):
```python
# src/portfolios/my_new_portfolio.py
class MyNewPortfolio:
    def __init__(self, config):
        self.name = "MY_NEW"
        self.min_score = config.get('min_score', 35)

    def should_enter(self, signal, state):
        """Custom entry logic"""
        if signal.score < self.min_score:
            return False, "Score too low"
        # ... custom filters
        return True, "Entry OK"
```

3. **Add to paper_trader_v3.py**:
```python
# Line ~200: Import
from src.portfolios.my_new_portfolio import MyNewPortfolio

# Line ~350: Initialize
self.my_new = MyNewPortfolio(config)

# Line ~2800: Add to _evaluate_portfolios()
# Check entry for my_new portfolio

# Line ~1200: Add to state structure
state = {
    "conservative": {...},
    "hybrid": {...},
    "smart": {...},
    "carver": {...},
    "max": {...},
    # ... add your new portfolio
    "my_new": {
        "capital": self.initial_capital,
        "equity": self.initial_capital,
        "positions": [],
        "closed_trades": [],
        "stats": {...}
    }
}
```

4. **Add to telegram_daemon.py**:
```python
# Line ~800: Add to _format_full_status()
portfolios = ['conservative', 'hybrid', 'smart', 'carver', 'max', 'my_new']

# Add 3-letter abbreviation to header
msg += f"{'':8}{'CON':>6}{'HYB':>6}{'SMT':>6}{'CVR':>6}{'MAX':>6}{'NEW':>6}\n"

# Update column extraction (add 6th column)
```

5. **Add Tests**:
```python
# tests/test_my_new_portfolio.py
def test_my_new_entry_logic():
    portfolio = MyNewPortfolio(config)
    should_enter, reason = portfolio.should_enter(signal, state)
    assert should_enter == True
```

6. **Run Tests**:
```bash
pytest tests/test_my_new_portfolio.py
pytest  # Run all tests

# If all pass, restart
python daemon_watchdog.py --restart-all
```

7. **Verify in Telegram**:
```
/status
# Should show 6 columns now (5 existing + your new one)
```

---

### How to Add a New Indicator

**Steps**:

1. **Add to src/indicators/core.py** (if general purpose):
```python
def my_new_indicator(close: np.ndarray, period: int = 14) -> np.ndarray:
    """
    Calculate My New Indicator

    Args:
        close: Close prices
        period: Lookback period

    Returns:
        Indicator values
    """
    result = np.zeros(len(close))

    for i in range(period, len(close)):
        # Your calculation here
        result[i] = np.mean(close[i-period:i])

    return result
```

2. **Add to unified_scorer.py**:
```python
# Line ~300: Calculate indicator
df['my_indicator'] = my_new_indicator(df['close'].values, period=14)

# Line ~700: Use in scoring
if not np.isnan(row['my_indicator']):
    if row['my_indicator'] > threshold:
        custom_score += 10
```

3. **Add to config.yaml**:
```yaml
indicators:
  # ... existing indicators
  my_indicator_period: 14
  my_indicator_threshold: 50.0
```

4. **Load from config**:
```python
# In unified_scorer.py __init__
_ind_cfg = _cfg._raw.get('indicators', {})
MY_INDICATOR_PERIOD = _ind_cfg.get('my_indicator_period', 14)
MY_INDICATOR_THRESHOLD = _ind_cfg.get('my_indicator_threshold', 50.0)
```

5. **Write Tests**:
```python
# tests/test_my_indicator.py
def test_my_indicator_basic():
    close = np.array([100, 102, 101, 103, 105])
    result = my_new_indicator(close, period=3)
    assert result[2] == 101.0  # Mean of [100, 102, 101]
```

6. **Document**:
```markdown
# docs/configuration.md - Add to Indicator Settings
### My New Indicator
**Purpose**: [What it measures]
**Formula**: [Mathematical formula]
**Config**: `indicators.my_indicator_period: 14`
**Range**: [Min-max values]
```

---

### How to Add a New Symbol

**Steps**:

1. **Validate Symbol**:
```bash
python scripts/weekly_symbol_validator.py --symbol TSLA
```

2. **If Passes**, add to appropriate watchlist:
```python
# Edit data/validated_watchlist.json
{
  "validated_us_stocks_5m": [
    "AAPL",
    "TSLA"  # ← Add here
  ]
}
```

3. **Determine Classification**:
- US stock (5m): `validated_us_stocks_5m`
- Crypto (4h): `validated_crypto_4h`
- European (4h): `validated_european_4h`
- Asian (1h): `validated_asian_1h`
- Emerging market (1h): `validated_emerging_1h`

4. **Verify Symbol Utils**:
```python
from src.utils.symbol_utils import is_crypto, is_leveraged_etf, get_region

print(f"TSLA crypto: {is_crypto('TSLA')}")  # False
print(f"TSLA region: {get_region('TSLA')}")  # US
```

5. **Restart Bot**:
```bash
python daemon_watchdog.py --restart paper_trader_v3
```

6. **Check Signals**:
```
/signals
# TSLA should appear if signal generated
```

---

### How to Modify Config Values Safely

**Steps**:

1. **Backup Current Config**:
```bash
cp config.yaml config.yaml.bak
```

2. **Edit config.yaml**:
```bash
nano config.yaml

# Or Windows:
notepad config.yaml
```

3. **Validate YAML Syntax**:
```python
python -c "
import yaml
with open('config.yaml') as f:
    config = yaml.safe_load(f)
print('YAML valid')
"
```

4. **Test Config Loading**:
```python
python -c "
from src.config import get_config
cfg = get_config()
print(f'Max positions: {cfg.positions.max_total}')
print('Config loaded successfully')
"
```

5. **Restart to Apply**:
```bash
# Config is loaded at startup
python daemon_watchdog.py --restart-all
```

6. **Verify Changes Applied**:
```bash
# Check logs for new value
grep "Max positions" logs/paper_trader_v3.log | tail -1

# Or check via Telegram
/status
```

**Caution**: Some values require code changes (e.g., adding new portfolio). Config-only changes are limited to existing parameters.

---

## Analysis & Debugging

### How to Interpret /status Output

**Sample**:
```
              AGG    CON    HYB    SMT    CVR    RDT
────────────────────────────────────────────────────
Equity    $10,125 $9,950 $10,230 $10,450 $9,875 $10,350
Realized  $   +85 $  -25 $  +150 $  +325 $  -50 $  +275
Unrealzd  $   +40 $  -25 $   +80 $  +125 $  -75 $   +75
Fees      $    -0 $   -0 $    -0 $    -0 $   -0 $    -0
```

**Interpretation**:

**AGG (Aggressive)**:
- Equity: $10,125 → **UP 1.25%** from $10,000 initial
- Realized: +$85 → Made $85 on closed trades (GROSS)
- Unrealized: +$40 → Open positions up $40 (GROSS)
- Fees: -$0 → Paid $0 in fees (rounded, actually ~$3)
- **Total P&L**: $85 + $40 - $0 = **+$125 NET**

**CON (Conservative)**:
- Equity: $9,950 → **DOWN 0.5%**
- Realized: -$25 → Lost $25 on closed trades
- Unrealized: -$25 → Open positions down $25
- **Total P&L**: -$25 + (-$25) - $0 = **-$50 NET**

**Equity vs Realized**:
- Equity = capital + realized + unrealized - fees
- Realized = Only closed trades
- Unrealized = Only open positions

---

### How to Debug "No Entries" Issue

**Flowchart**:

```
No entries happening?
  ↓
1. Check signals exist → /signals
  ├─ No signals? → Market quiet or strategy not finding setups
  └─ Signals exist? → Continue to step 2
  ↓
2. Check decision log → tail -20 data/v3_decisions.jsonl
  ├─ Type "SKIP"? → Check reason field
  └─ No SKIP decisions? → Bot not scanning
  ↓
3. Check daemon status → python daemon_watchdog.py --status
  ├─ [DEAD]? → Restart daemons
  └─ [OK]? → Continue to step 4
  ↓
4. Check specific skip reasons:
  ├─ "Max positions (5/5)" → Portfolio full, wait for exit
  ├─ "Correlation > 0.70" → B1 filter, wait for position close
  ├─ "Cooling period" → 3 losses, wait 2 hours
  ├─ "Cash < required" → Not enough capital for 20% position
  ├─ "Daily loss limit" → Circuit breaker, wait until next day
  ├─ "VIX halt" → VIX > 35, wait for market to calm
  ├─ "Sector regime veto" → CON only, sector BEAR blocks LONG
  └─ "Quality POOR" → Signal quality below threshold
  ↓
5. Check for kill switch → cat STOP_TRADING
  └─ File exists? → Delete file: rm STOP_TRADING
  ↓
6. Check /pause status → /status
  └─ Paused? → /resume
```

**Quick Diagnostic Script**:
```bash
# Create check_no_entries.sh
echo '#!/bin/bash
echo "=== Checking why no entries ==="

echo "1. Daemon status:"
python daemon_watchdog.py --status

echo -e "\n2. Recent skip reasons:"
grep "\"type\":\"SKIP\"" data/v3_decisions.jsonl | tail -5 | grep -o "\"reason\":\"[^\"]*\""

echo -e "\n3. Circuit breakers:"
cat data/paper_trading_v3.json | python -c "import json,sys; print(json.load(sys.stdin)[\"circuit_breakers\"])"

echo -e "\n4. Open positions:"
cat data/paper_trading_v3.json | python -c "
import json,sys
state = json.load(sys.stdin)
for p in [\"aggressive\",\"conservative\",\"hybrid\",\"smart\",\"carver\",\"reddit\"]:
    print(f\"{p:12} {len(state[p][\"positions\"])}/5 positions\")
"

echo -e "\n5. Recent signals:"
cat data/v3_signals.json | python -m json.tool | grep -c "\"signal\": 1"
echo " signals found"
' > check_no_entries.sh

chmod +x check_no_entries.sh
./check_no_entries.sh
```

---

### How to Backup and Restore State

**Manual Backup**:
```bash
# Backup all state files
python scripts/backup_state.py

# Or manually
mkdir -p backups/manual
cp data/paper_trading_v3.json backups/manual/v3_$(date +%Y%m%d_%H%M%S).json
cp data/validated_watchlist.json backups/manual/
cp config.yaml backups/manual/
cp .env backups/manual/
```

**Automated Backup** (Linux):
```bash
# Create backup script
nano ~/backup_trading_bot.sh
```

```bash
#!/bin/bash
# Backup script for trading bot

BACKUP_DIR="$HOME/tradebot_backups"
DATE=$(date +%Y%m%d_%H%M%S)

# Create backup directory
mkdir -p "$BACKUP_DIR"

# Backup state files
cp ~/tradebot/data/*.json "$BACKUP_DIR/state_$DATE/"
cp ~/tradebot/config.yaml "$BACKUP_DIR/state_$DATE/"

# Compress
tar -czf "$BACKUP_DIR/backup_$DATE.tar.gz" "$BACKUP_DIR/state_$DATE/"
rm -rf "$BACKUP_DIR/state_$DATE/"

# Keep only last 30 days
find "$BACKUP_DIR" -name "backup_*.tar.gz" -mtime +30 -delete

echo "Backup completed: backup_$DATE.tar.gz"
```

```bash
chmod +x ~/backup_trading_bot.sh

# Add to crontab (daily at 2 AM)
crontab -e
0 2 * * * ~/backup_trading_bot.sh
```

**Restore from Backup**:
```bash
# 1. Stop daemons
python daemon_watchdog.py --stop-all

# 2. Extract backup
tar -xzf backups/backup_20260120_020000.tar.gz

# 3. Restore files
cp backup_*/paper_trading_v3.json data/
cp backup_*/config.yaml .

# 4. Verify JSON valid
cat data/paper_trading_v3.json | python -m json.tool > /dev/null

# 5. Restart
python daemon_watchdog.py --restart-all
```

---

## Monitoring & Analysis

### How to Monitor Alpha Decay

**Weekly Check**:
```bash
# Run alpha decay monitor
/alpha

# Expected output:
# ✅ NO DEGRADATION - Sharpe ratio 88% (>70%)
# ⚠️ WARNING - Sharpe ratio 65% (<70%)
# 🔴 CRITICAL - Sharpe ratio 45% (<50%)
```

**Interpretation**:

| Status | Sharpe Ratio | Win Rate Change | Action |
|--------|--------------|-----------------|--------|
| ✅ OK | > 70% | Any | Continue monitoring |
| ⚠️ WARNING | 50-70% | Declining > 10pp | Investigate, consider adjustments |
| 🔴 CRITICAL | < 50% | Declining > 15pp | HALT strategy, re-backtest |

**If Degradation Detected**:

1. **Run Fresh Backtest**:
```bash
python backtests/backtest_production_v2.py
# Compare with original results
```

2. **Check for Market Regime Change**:
```bash
/regime
# Has SPY regime changed? (BULL → BEAR?)
```

3. **Review Recent Trades**:
```bash
/analytics
# Check: Are losses concentrated in specific symbols/hours?
```

4. **Adjust or Halt**:
- Minor degradation (70% → 65%): Adjust parameters
- Major degradation (70% → 45%): Halt strategy, redesign

---

### How to Analyze Trade Patterns

**Run Pattern Analysis**:
```bash
python scripts/analyze_trade_patterns.py

# Output shows:
# - Win rate by hour (which hours are best?)
# - Win rate by day (Monday vs Friday?)
# - Win rate by asset type (crypto vs stocks?)
# - Win rate by portfolio
# - Average hold time
# - Exit reason distribution
```

**Example Output**:
```
Win Rate by Hour (ET):
  09:00-10:00: 45% (choppy open)
  10:00-12:00: 72% ✅ BEST
  12:00-14:00: 60%
  14:00-16:00: 50%

Recommendation: Consider avoiding 09:00-10:00 trades
```

**Apply Findings**:
```yaml
# config.yaml
timing:
  opening_volatility_minutes: 30  # Skip first 30 min
```

---

### How to Optimize Parameters

**Run Parameter Optimization**:
```bash
python scripts/optimize_parameters.py

# Tests multiple values for:
# - Score thresholds (30, 35, 40, 45)
# - Trailing stop multipliers (1.0x, 1.5x, 2.0x, 2.5x)
# - R:R ratios (1.0, 1.2, 1.5, 2.0)
# - Position sizes (10%, 15%, 20%, 25%)
```

**Example Output**:
```
Optimization Results (100 backtests):

Best Score Threshold: 40
  - Win Rate: 65%
  - P&L: +$1,850
  - Max DD: -6.2%

Best Trailing Stop: 1.5x ATR (stocks)
  - Win Rate: 58%
  - P&L: +$1,680
  - Avg hold time: 12 hours

Recommendations:
  ✅ Keep score threshold at 40 (current)
  ✅ Keep trailing at 1.5x for stocks
  ⚠️ Consider increasing position size to 25% (from 20%)
```

**Apply Optimizations**:
```yaml
# config.yaml
positions:
  max_position_pct: 0.25  # Was 0.20
```

---

## Maintenance Tasks

### How to Archive Old Decision Logs

**Manual Archive**:
```bash
# Create archive directory
mkdir -p archive/decisions

# Move old decisions (keep last month)
# Find decisions older than 30 days
# (Manual filtering needed - parse timestamps)

# Compress
gzip data/v3_decisions_old.jsonl
mv data/v3_decisions_old.jsonl.gz archive/decisions/

# Verify current log size
ls -lh data/v3_decisions.jsonl
```

**Automated Archive**:
```bash
# Create monthly archive script
nano scripts/archive_decisions.sh
```

```bash
#!/bin/bash
# Archive decisions older than 30 days

ARCHIVE_DIR="archive/decisions"
mkdir -p "$ARCHIVE_DIR"

MONTH=$(date -d "30 days ago" +%Y%m)
LOG_FILE="data/v3_decisions.jsonl"

# Extract old decisions (simplified - assumes chronological)
head -n 10000 "$LOG_FILE" > "$ARCHIVE_DIR/v3_decisions_$MONTH.jsonl"

# Keep recent decisions
tail -n +10001 "$LOG_FILE" > "$LOG_FILE.tmp"
mv "$LOG_FILE.tmp" "$LOG_FILE"

# Compress archive
gzip "$ARCHIVE_DIR/v3_decisions_$MONTH.jsonl"

echo "Archived to: $ARCHIVE_DIR/v3_decisions_$MONTH.jsonl.gz"
```

---

### How to Update the Bot (Pull New Code)

**Safe Update Procedure**:

```bash
# 1. Check current version
git log --oneline -1

# 2. Pause trading
/pause

# 3. Close all positions (or wait for natural exits)
/close ALL aggressive
/close ALL conservative
/close ALL hybrid
/close ALL smart
/close ALL carver
/close ALL reddit

# 4. Stop daemons
python daemon_watchdog.py --stop-all

# 5. Backup state
python scripts/backup_state.py

# 6. Pull updates
git pull origin main

# 7. Check what changed
git log --oneline -5
git diff HEAD~1

# 8. Install new dependencies (if requirements.txt changed)
pip install -r requirements.txt

# 9. Run tests
pytest

# 10. If tests pass, restart
python daemon_watchdog.py --restart-all

# 11. Resume trading
/resume

# 12. Monitor for 1 hour
tail -f logs/paper_trader_v3.log
```

**Rollback if Issues**:
```bash
# Stop daemons
python daemon_watchdog.py --stop-all

# Rollback code
git checkout HEAD~1

# Restore state (if corrupted)
cp backups/latest.json data/paper_trading_v3.json

# Restart
python daemon_watchdog.py --restart-all
```

---

### How to Close Positions Manually

**Via Telegram** (Recommended):
```
# Close specific position
/close BTC-USD reddit

# Close all positions in portfolio
/close ALL aggressive

# Close all positions across ALL portfolios
/close ALL aggressive
/close ALL conservative
/close ALL hybrid
/close ALL smart
/close ALL carver
/close ALL reddit
```

**Via Script** (Emergency):
```bash
# For IB Live only
python scripts/close_ib_positions.py

# Confirms before closing:
# Close ALL 5 IB positions? (yes/no):
```

**Manual State Edit** (Last Resort):
```python
# DANGEROUS - only if Telegram unavailable
import json
from pathlib import Path

state_file = Path('data/paper_trading_v3.json')
state = json.loads(state_file.read_text())

# Close all REDDIT positions
state['reddit']['positions'] = []

state_file.write_text(json.dumps(state, indent=2))

# Restart
# python daemon_watchdog.py --restart paper_trader_v3
```

---

## Advanced Tasks

### How to Add a New Parametric Backtest

**Steps**:

1. **Edit backtests/backtest_parametric.py**:
```python
# Add new test configuration
TEST_G_VARIATIONS = {
    'baseline': {
        'my_new_param': 10,
        'description': 'Baseline (param=10)'
    },
    'variant1': {
        'my_new_param': 20,
        'description': 'Test higher value (param=20)'
    }
}
```

2. **Add to test mapping**:
```python
PARAMETRIC_TESTS = {
    'A': (TEST_A_VARIATIONS, "Score Threshold"),
    'B': (TEST_B_VARIATIONS, "Trailing Stop"),
    # ... existing tests
    'G': (TEST_G_VARIATIONS, "My New Parameter"),
}
```

3. **Run new test**:
```bash
python backtests/backtest_parametric.py --test G
```

4. **Document results**:
```markdown
# docs/portfolios.md or CHANGELOG.md
### Test G: My New Parameter (10 vs 20)
- Result: 20 wins (+$X vs +$Y)
- Recommendation: Use 20
```

---

### How to Add Custom Telegram Command

**Steps**:

1. **Add command handler**:
```python
# telegram_daemon.py - Line ~3500 (near other cmd_* functions)
async def cmd_custom(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /custom command"""
    chat_id = update.effective_chat.id

    # Your custom logic
    result = do_custom_analysis()

    # Send response
    await context.bot.send_message(
        chat_id=chat_id,
        text=result,
        parse_mode='HTML'
    )
```

2. **Register command**:
```python
# Line ~3800: Add to command handlers
application.add_handler(CommandHandler('custom', self.cmd_custom))
```

3. **Add to help**:
```python
# Line ~1200: _format_help_message()
help_text += "/custom - Custom analysis\n"
```

4. **Test**:
```bash
# Restart Telegram daemon
python daemon_watchdog.py --restart telegram_daemon

# Test command
/custom
```

---

## Related Documentation

- `docs/STATE_MANAGEMENT.md` - State files explained
- `docs/TROUBLESHOOTING.md` - Common issues
- `docs/EXAMPLES.md` - Real output samples
- `CLAUDE.md` - Quick command reference
