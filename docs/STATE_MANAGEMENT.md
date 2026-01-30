# State Management - Trading Bot

## Overview

The trading bot uses **JSON files** for state persistence with **file locking** to prevent race conditions. All state is stored in `data/*.json` files with atomic write patterns.

---

## State Files

### data/paper_trading_v3.json (V3 Portfolio State)

**Purpose**: Stores state for all 4 portfolios (CON, HYBRID, SMART, CARVER)

*Note: AGGRESSIVE and REDDIT portfolios were eliminated 2026-01-22.*

**Structure**:
```json
{
  "last_update": "2026-01-20T15:30:45",
  "conservative": {
    "capital": 10000.0,
    "equity": 10150.25,
    "positions": [...],
    "closed_trades": [...],
    "stats": {...}
  },
  "hybrid": {...},
  "smart": {...},
  "carver": {...},
  "circuit_breakers": {
    "daily_loss": false,
    "vix_halt": false,
    ...
  }
}
```

**Key Fields**:
- `capital`: Initial capital ($10,000)
- `equity`: Current equity (capital + P&L)
- `positions`: Array of open positions
- `closed_trades`: Historical trades
- `stats`: Realized/unrealized P&L, win rate, etc.

**Update Frequency**: Every scan cycle (~5 minutes) + on every trade event

---

### data/paper_trading_ib_live.json (IB Live State)

**Purpose**: Independent IB trader state

**Structure**:
```json
{
  "capital": 10000.0,
  "equity": 10250.00,
  "positions": [
    {
      "symbol": "AAPL",
      "entry_price": 150.25,
      "shares": 50,
      "direction": "long",
      "entry_time": "2026-01-20T10:15:00",
      "stop_price": 148.50,
      "target_price": 154.00,
      "ib_order_id": 12345,
      "status": "OPEN",
      ...
    }
  ],
  "daily_pnl": 125.50,
  "last_update": "2026-01-20T15:30:00"
}
```

**IB-Specific Fields**:
- `ib_order_id`: IBKR order ID for tracking
- `status`: PENDING, OPEN, PARTIAL, CLOSED
- `bracket_orders`: Stop and target order IDs

---

### data/v3_signals.json (Real-time Signals)

**Purpose**: Cache of latest scanned signals for Telegram `/signals` command

**Structure**:
```json
{
  "timestamp": "2026-01-20T15:30:00",
  "signals": [
    {
      "symbol": "BTC-USD",
      "signal": 1,
      "score": 45,
      "quality": "EXCELLENT",
      "confidence": 0.85,
      "entry_price": 42500.0,
      "stop_price": 41000.0,
      "target_price": 45500.0,
      "aggressive_ok": true,
      "conservative_ok": true,
      "hybrid_ok": true,
      "smart_ok": true,
      "carver_ok": true,
      "reddit_ok": false,
      "reason": "Strong bullish momentum + volume confirmation"
    }
  ]
}
```

**Update Frequency**: Every scan cycle, file-locked

---

### data/v3_decisions.jsonl (Decision Log)

**Purpose**: Append-only log of ALL trading decisions (SIGNAL, SKIP, ENTER, EXIT)

**Format**: JSONL (JSON Lines) - one JSON object per line

**Example Entries**:
```jsonl
{"timestamp":"2026-01-20T10:15:00","type":"SIGNAL","symbol":"AAPL","score":42,"direction":"long","quality":"GOOD"}
{"timestamp":"2026-01-20T10:15:05","type":"SKIP","symbol":"AAPL","portfolio":"aggressive","reason":"Max positions (5/5)"}
{"timestamp":"2026-01-20T10:20:00","type":"ENTER","symbol":"BTC-USD","portfolio":"reddit","entry_price":42500,"shares":0.235,"reason":"ORB breakout"}
{"timestamp":"2026-01-20T14:30:00","type":"EXIT","symbol":"BTC-USD","portfolio":"reddit","exit_price":43200,"pnl":164.5,"reason":"Target hit"}
```

**Usage**:
```bash
# View all decisions
cat data/v3_decisions.jsonl

# Filter by type
grep '"type":"ENTER"' data/v3_decisions.jsonl
grep '"type":"SKIP"' data/v3_decisions.jsonl | tail -20

# Count decisions
cat data/v3_decisions.jsonl | grep -o '"type":"[^"]*"' | sort | uniq -c
```

---

### data/heartbeat_v3.json (Daemon Health)

**Purpose**: Daemon alive indicator

**Structure**:
```json
{
  "timestamp": "2026-01-20T15:30:45",
  "status": "running",
  "scan_count": 1523,
  "last_scan": "2026-01-20T15:30:40",
  "errors": 0
}
```

**Monitoring**:
```bash
# Check if daemon is alive
python daemon_watchdog.py --status

# Manual check
cat data/heartbeat_v3.json
# If timestamp is > 5 minutes old, daemon is likely dead
```

---

## File Locking Pattern

### Why File Locking?

**Problem**: Race conditions when multiple processes read/write JSON files:
1. `paper_trader_v3.py` writes state every 5 minutes
2. `telegram_daemon.py` reads state when user runs `/status`
3. Without locking: Telegram could read partial JSON → crash

**Solution**: Use `filelock` library for atomic operations

### Implementation (src/utils/file_io.py)

```python
from filelock import FileLock
import json

def safe_read_json(file_path):
    """Thread-safe JSON read with file locking"""
    lock_path = file_path.with_suffix('.lock')

    with FileLock(lock_path, timeout=10):
        if not file_path.exists():
            return None
        with open(file_path, 'r') as f:
            return json.load(f)

def safe_write_json(file_path, data, backup=True):
    """Thread-safe JSON write with atomic rename"""
    lock_path = file_path.with_suffix('.lock')
    temp_path = file_path.with_suffix('.tmp')

    with FileLock(lock_path, timeout=10):
        # Optional backup
        if backup and file_path.exists():
            backup_path = file_path.with_suffix('.bak')
            file_path.replace(backup_path)

        # Write to temp file
        with open(temp_path, 'w') as f:
            json.dump(data, f, indent=2)

        # Atomic rename (POSIX guarantees atomicity)
        temp_path.replace(file_path)
```

### Atomic Write Pattern

**Temp File + Rename**:
1. Write data to `file.json.tmp`
2. Rename `file.json.tmp` → `file.json` (atomic on POSIX)
3. Old `file.json` is replaced atomically

**Benefits**:
- No partial JSON files (either old or new, never corrupted)
- Readers never see partial writes
- Filesystem handles race conditions

---

## State Recovery

### Scenario 1: Corrupted State File

**Symptoms**:
- Bot crashes with "JSON decode error"
- `/status` command fails

**Recovery**:
```bash
# Check if backup exists
ls -la data/paper_trading_v3.json.bak

# Restore from backup
cp data/paper_trading_v3.json.bak data/paper_trading_v3.json

# Or reset to initial state
python paper_trader_v3.py --reset
```

### Scenario 2: Battery Loss / Unexpected Shutdown

**Symptoms**:
- Zombie processes remain
- State file might be stale

**Recovery**:
```bash
# Kill all zombie trading processes
python daemon_watchdog.py --kill-zombies

# Check state file timestamp
ls -la data/paper_trading_v3.json
# If old, consider resetting or restoring from backup

# Restart daemons
python daemon_watchdog.py --restart-all
```

### Scenario 3: State Drift (V3 vs Reality)

**Symptoms**:
- Positions in state don't match reality
- Telegram shows wrong P&L

**Recovery** (if live trading):
```bash
# For IB Live: Close all positions and resync
python scripts/close_ib_positions.py

# Reset state
python paper_trader_ib_live.py --reset
```

**Recovery** (if paper trading):
```bash
# Paper trading has no "reality" - just reset
python paper_trader_v3.py --reset
```

---

## Backup Strategy

### Manual Backup

```bash
# Using provided script
python scripts/backup_state.py

# Manual copy
cp data/paper_trading_v3.json backups/v3_$(date +%Y%m%d_%H%M%S).json
```

### Automated Backup

**Cron job** (if on Linux VPS):
```bash
# Add to crontab
crontab -e

# Backup every 6 hours
0 */6 * * * cd /path/to/tradebot && python scripts/backup_state.py
```

**Windows Task Scheduler**:
- Create task: Run `python scripts/backup_state.py` every 6 hours
- Working directory: `C:\...\tradebot`

### Backup Rotation

`scripts/backup_state.py` automatically:
- Creates timestamped backups
- Keeps last 7 days
- Deletes older backups

---

## Cache Invalidation

### Signal Cache (v3_signals.json)

**TTL**: 5 minutes (one scan cycle)

**Invalidation**:
- Regenerated every scan cycle
- No manual invalidation needed

### Market Data Cache (SQLite)

**TTL**: Varies by timeframe
- 5m bars: 30 seconds
- 1h bars: 5 minutes
- 4h bars: 15 minutes

**Manual Invalidation**:
```bash
# Delete entire cache (will rebuild)
rm data/market_data_cache.db

# Or use cache management script
python scripts/manage_cache.py --clear
```

---

## State File Locations

| File | Purpose | Size (approx) | Update Frequency |
|------|---------|---------------|------------------|
| `data/paper_trading_v3.json` | V3 portfolio state | 50-200 KB | Every 5 min |
| `data/paper_trading_ib_live.json` | IB Live state | 10-50 KB | Every 5 min |
| `data/v3_signals.json` | Real-time signals | 20-100 KB | Every 5 min |
| `data/v3_decisions.jsonl` | Decision log | Growing (5-10 MB/month) | Every decision |
| `data/heartbeat_v3.json` | Daemon health | 1 KB | Every 60 sec |
| `data/heartbeat_ib_live.json` | IB Live health | 1 KB | Every 60 sec |
| `data/validated_watchlist.json` | Symbol validation | 100-200 KB | Weekly |
| `data/telegram_notifications.json` | Notification queue | 5-20 KB | On events |
| `data/market_data_cache.db` | SQLite cache | 50-500 MB | On fetches |

---

## Best Practices

### DO:
✅ Always use `src/utils/file_io.py` functions for JSON I/O
✅ Backup state before major changes
✅ Monitor heartbeat files for daemon health
✅ Review decision log to debug entry issues
✅ Rotate decision log monthly (archive old JSONL)

### DON'T:
❌ Don't edit JSON files manually while bot is running
❌ Don't delete state files without backup
❌ Don't bypass file locking (use raw `json.dump`)
❌ Don't ignore corrupted JSON errors (restore from backup immediately)
❌ Don't let decision log grow unbounded (archive monthly)

---

## Troubleshooting

### "Permission denied" on state file

**Cause**: File lock held by another process

**Fix**:
```bash
# Check for zombie processes
python daemon_watchdog.py --kill-zombies

# Remove stale lock files
rm data/*.lock
```

### "JSON decode error"

**Cause**: Corrupted JSON file

**Fix**:
```bash
# Restore from backup
cp data/paper_trading_v3.json.bak data/paper_trading_v3.json

# Or reset
python paper_trader_v3.py --reset
```

### State changes not reflected in Telegram

**Cause**: Cache or daemon not updating

**Fix**:
```bash
# Restart Telegram daemon
python daemon_watchdog.py --restart telegram_daemon

# Check heartbeat timestamp
cat data/heartbeat_v3.json
```

### Decision log too large

**Cause**: JSONL grows ~5-10 MB/month

**Fix**:
```bash
# Archive old decisions
mv data/v3_decisions.jsonl archive/v3_decisions_$(date +%Y%m).jsonl

# Or compress
gzip data/v3_decisions.jsonl
mv data/v3_decisions.jsonl.gz archive/
```

---

## State Inspection Tools

### Quick State Check
```python
import json
from pathlib import Path

# Load V3 state
state = json.loads(Path('data/paper_trading_v3.json').read_text())

# Check equity for each portfolio
for portfolio in ['aggressive', 'conservative', 'hybrid', 'smart', 'carver', 'reddit']:
    equity = state[portfolio]['equity']
    print(f"{portfolio:12} ${equity:,.2f}")

# Check open positions
for portfolio in ['aggressive', 'conservative', 'hybrid', 'smart', 'carver', 'reddit']:
    positions = state[portfolio].get('positions', [])
    print(f"{portfolio:12} {len(positions)} positions")
```

### Decision Log Analysis
```bash
# Entries today
grep '"type":"ENTER"' data/v3_decisions.jsonl | grep "$(date +%Y-%m-%d)" | wc -l

# Skip reasons (most common)
grep '"type":"SKIP"' data/v3_decisions.jsonl | grep -o '"reason":"[^"]*"' | sort | uniq -c | sort -rn | head -10

# Win rate by portfolio
for p in aggressive conservative hybrid smart carver reddit; do
  echo -n "$p: "
  grep "\"portfolio\":\"$p\"" data/v3_decisions.jsonl | grep '"type":"EXIT"' | grep -o '"pnl":[^,]*' | awk '{sum+=$2; count++; if($2>0) wins++} END {print wins/count*100 "%"}'
done
```

---

## Related Documentation

- `docs/TROUBLESHOOTING.md` - Common state issues
- `docs/DEPLOYMENT.md` - Production state management
- `scripts/backup_state.py` - Automated backups
- `src/utils/file_io.py` - File I/O utilities
