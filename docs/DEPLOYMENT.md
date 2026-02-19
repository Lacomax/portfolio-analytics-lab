# Deployment Guide - Production Trading Bot

## Overview

This guide covers deploying the trading bot to **production 24/7 operation** on Windows, Linux VPS, or cloud platforms.

---

## Pre-Deployment Checklist

### 1. Code Validation

```bash
# Run all tests
pytest
# Expected: 3560 passed in 2-5 minutes

# Check for errors in logs
tail -100 logs/paper_trader_v3.log | grep ERROR
# Expected: No errors

# Verify heartbeat
cat data/heartbeat_v3.json
# Expected: Timestamp within last 60 seconds
```

### 2. Configuration Review

```bash
# Verify config.yaml
python -c "
from src.config import get_config
cfg = get_config()
print(f'Max positions: {cfg.positions.max_total}')
print(f'Daily loss limit: {cfg.circuit_breakers.daily_loss_pct}')
print(f'Data source: {cfg.data_source.primary}')
"

# Expected output:
# Max positions: 5
# Daily loss limit: -0.02
# Data source: auto (or yahoo for paper trading)
```

### 3. Environment Variables

```bash
# Windows PowerShell
$env:TELEGRAM_BOT_TOKEN = "your-token-here"
$env:TELEGRAM_CHAT_ID = "your-chat-id-here"

# Linux/Mac
export TELEGRAM_BOT_TOKEN="your-token-here"
export TELEGRAM_CHAT_ID="your-chat-id-here"

# Or use .env file (recommended)
# Create .env in project root:
TELEGRAM_BOT_TOKEN=your-token-here
TELEGRAM_CHAT_ID=your-chat-id-here
```

### 4. Data Source Selection

**Paper Trading** (Current):
```yaml
# config.yaml
data_source:
  primary: "yahoo"    # Free, 15-min delay stocks, real-time crypto
  fallback:
    enabled: false
```

**Live Trading** (Future):
```yaml
# Option A: IBKR
data_source:
  primary: "ibkr"
  ibkr:
    port: 4001        # Gateway Live (not 4002 Paper)
  fallback:
    enabled: true     # Yahoo as backup

# Option B: QuantConnect (cloud)
# No config needed - managed by QuantConnect
```

### 5. Risk Parameters

**Recommended for Production**:
```yaml
# config.yaml
positions:
  max_total: 5          # Conservative
  max_position_pct: 0.15  # 15% max (vs 20% in testing)

circuit_breakers:
  daily_loss_pct: -0.015  # -1.5% (vs -2% in testing)
  weekly_loss_pct: -0.04  # -4% (vs -5% in testing)
```

---

## Windows Production Setup

### 1. Install Dependencies

```powershell
# Python 3.10+ required
python --version

# Install packages
pip install -r requirements.txt

# Verify installation
python -c "import pandas, numpy, yfinance; print('OK')"
```

### 2. Create Directories

```powershell
# Create data and log directories
New-Item -ItemType Directory -Force -Path data
New-Item -ItemType Directory -Force -Path logs
New-Item -ItemType Directory -Force -Path backups
```

### 3. Start Daemons (Hidden)

```powershell
# Start V3 (hidden window)
Start-Process python -ArgumentList 'paper_trader_v3.py' -WindowStyle Hidden

# Start Telegram (hidden window)
Start-Process python -ArgumentList 'telegram_daemon.py' -WindowStyle Hidden

# Or use watchdog (recommended)
Start-Process python -ArgumentList 'daemon_watchdog.py' -WindowStyle Hidden
```

### 4. Configure Auto-Start on Boot

**Option A: Windows Task Scheduler**

1. Open Task Scheduler
2. Create Basic Task: "Trading Bot"
3. Trigger: "When computer starts"
4. Action: "Start a program"
   - Program: `python`
   - Arguments: `daemon_watchdog.py`
   - Start in: `C:\Users\user\...\tradebot`
5. Settings: Run whether user logged in or not

**Option B: Windows Startup Folder**

```powershell
# Create shortcut
$WshShell = New-Object -comObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut("$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\TradingBot.lnk")
$Shortcut.TargetPath = "python"
$Shortcut.Arguments = "daemon_watchdog.py"
$Shortcut.WorkingDirectory = "C:\Users\user\...\tradebot"
$Shortcut.Save()
```

### 5. Monitor Health

```powershell
# Add to Task Scheduler (daily health check)
# Trigger: Daily at 22:00
# Action: python daemon_watchdog.py --health-check
```

---

## Linux VPS Setup (DigitalOcean, AWS, etc.)

### 1. Provision Server

**Recommended Specs**:
- OS: Ubuntu 22.04 LTS
- RAM: 1 GB minimum (2 GB recommended)
- CPU: 1 vCPU
- Disk: 25 GB SSD
- Cost: $5-6/month

**Providers**:
- DigitalOcean: $6/month (1GB RAM, 1 vCPU)
- AWS Lightsail: $5/month (512MB RAM)
- Contabo: $4.99/month (4GB RAM)

### 2. Initial Setup

```bash
# SSH into server
ssh root@<server-ip>

# Update system
apt update && apt upgrade -y

# Install Python 3.10+
apt install -y python3.10 python3-pip git

# Create non-root user
adduser trader
usermod -aG sudo trader
su - trader
```

### 3. Clone Repository

```bash
cd ~
git clone https://github.com/Lacomax/tradebot.git
cd tradebot

# Install dependencies
pip3 install -r requirements.txt
```

### 4. Configure Environment

```bash
# Create .env file
nano .env

# Add:
TELEGRAM_BOT_TOKEN=your-token
TELEGRAM_CHAT_ID=your-chat-id

# Save: Ctrl+O, Enter, Ctrl+X
```

### 5. Setup systemd Service (Auto-Start)

```bash
# Create service file
sudo nano /etc/systemd/system/trading-bot.service
```

**Service File Content**:
```ini
[Unit]
Description=Trading Bot V3 - 6 Portfolio Daemon
After=network.target

[Service]
Type=simple
User=trader
WorkingDirectory=/home/trader/tradebot
Environment="PATH=/home/trader/.local/bin:/usr/bin"
ExecStart=/usr/bin/python3 daemon_watchdog.py
Restart=always
RestartSec=10
StandardOutput=append:/home/trader/tradebot/logs/systemd.log
StandardError=append:/home/trader/tradebot/logs/systemd_error.log

[Install]
WantedBy=multi-user.target
```

**Activate Service**:
```bash
# Reload systemd
sudo systemctl daemon-reload

# Enable auto-start
sudo systemctl enable trading-bot

# Start now
sudo systemctl start trading-bot

# Check status
sudo systemctl status trading-bot

# Expected:
# ● trading-bot.service - Trading Bot V3
#    Active: active (running) since ...
```

### 6. Monitor Service

```bash
# View real-time logs
sudo journalctl -u trading-bot -f

# Check last 50 lines
sudo journalctl -u trading-bot -n 50

# Restart service
sudo systemctl restart trading-bot

# Stop service
sudo systemctl stop trading-bot
```

---

## Cloud Platform Deployment

### DigitalOcean Droplet ($6/month) - RECOMMENDED

**Step-by-Step**:

1. **Create Droplet**:
   - Login to DigitalOcean
   - Create → Droplets
   - Image: Ubuntu 22.04 LTS
   - Plan: Basic ($6/month, 1GB RAM)
   - Region: Frankfurt (Europe, low latency)
   - Authentication: SSH key (generate if needed)

2. **Initial Access**:
```bash
# SSH into droplet
ssh root@<droplet-ip>

# Follow "Linux VPS Setup" above
```

3. **Configure Firewall**:
```bash
# Allow SSH only (bot doesn't need inbound)
ufw allow 22/tcp
ufw enable

# Verify
ufw status
```

4. **Setup Automated Backups**:
```bash
# Create backup script
nano ~/backup_to_local.sh
```

```bash
#!/bin/bash
# Sync state to local machine (from VPS)
rsync -avz ~/tradebot/data/*.json user@local-ip:~/backups/vps/
rsync -avz ~/tradebot/logs/*.log user@local-ip:~/backups/vps/
```

```bash
# Make executable
chmod +x ~/backup_to_local.sh

# Add to crontab (every 6 hours)
crontab -e
0 */6 * * * ~/backup_to_local.sh
```

---

### AWS Lightsail ($5/month) - Alternative

**Similar to DigitalOcean**:
- Create instance: Ubuntu 22.04, $5/month (512MB RAM)
- Static IP: Assign to instance
- Follow same setup as DigitalOcean

**Note**: 512MB RAM might be tight for 6 portfolios. Monitor memory:
```bash
htop
# If memory usage > 80%, upgrade to $10/month plan (1GB)
```

---

### Raspberry Pi 4 (One-time $140) - Best Long-term

**Hardware**:
- Raspberry Pi 4 (8GB RAM): $75
- 32GB microSD (Class 10): $15
- Power supply (official): $10
- Case + fan: $15
- UPS battery backup: $50 (optional but recommended)

**Setup**:

1. **Install Raspberry Pi OS**:
   - Download Raspberry Pi Imager
   - Install: Raspberry Pi OS (64-bit)
   - Enable SSH during setup

2. **Initial Configuration**:
```bash
# SSH into Pi
ssh pi@raspberrypi.local

# Update system
sudo apt update && sudo apt upgrade -y

# Install Python 3.10+
sudo apt install -y python3-full python3-pip git
```

3. **Clone and Setup**:
```bash
cd ~
git clone https://github.com/Lacomax/tradebot.git
cd tradebot
pip3 install -r requirements.txt
```

4. **Configure Auto-Start** (same systemd service as Linux VPS)

5. **Monitor Resource Usage**:
```bash
# CPU and memory
htop

# Disk usage
df -h

# Expected:
# CPU: 10-20% average
# RAM: 400-600 MB
# Disk: ~2 GB used
```

**UPS Setup** (Critical for Pi):
- Connect Pi to UPS
- Configure graceful shutdown on battery low
- Prevents state corruption during power loss

---

## QuantConnect Deployment (Future Live Trading)

**When**: After selecting best portfolio from 1-3 months monitoring

**Prerequisites**:
1. QuantConnect account ($40/month Professional tier)
2. IBKR account (live trading)
3. Selected portfolio (likely REDDIT or SMART)

**Migration Steps**:

1. **Create QuantConnect Project**:
   - Language: Python
   - Algorithm: Custom

2. **Convert Code** (requires re-architecture):
   - QC uses `QCAlgorithm` base class
   - `Initialize()` → Setup method
   - `OnData()` → Main loop
   - No daemon architecture (QC manages lifecycle)

3. **Data Source**:
```python
# Use QuantConnect data (included in subscription)
self.AddEquity("AAPL", Resolution.Minute)
self.AddCrypto("BTCUSD", Resolution.Hour)
```

4. **Order Execution**:
```python
# Replace paper trading with real orders
self.MarketOrder("AAPL", 100)
self.StopMarketOrder("AAPL", -100, stop_price)
```

5. **Deploy Live**:
   - Test in QC paper trading first
   - Deploy to live with small capital ($1,000-5,000)
   - Monitor for 1 week before scaling

**Note**: This is a **major re-architecture**. Estimate: 20-40 hours work.

---

## Production Checklist

### Before Going Live

- [ ] All tests passing (`pytest`)
- [ ] Config reviewed (`config.yaml`)
- [ ] Environment variables set (`.env`)
- [ ] Data source configured (Yahoo or IBKR)
- [ ] Risk parameters conservative (15% max position, -1.5% daily loss)
- [ ] Circuit breakers enabled
- [ ] Telegram bot tested (`/status`, `/signals`)
- [ ] Backup strategy configured (automated every 6h)
- [ ] Monitoring setup (daily health checks)
- [ ] Alert thresholds set (Telegram notifications)
- [ ] Kill switch tested (`/pause`, `/resume`)
- [ ] Recovery procedures documented (see below)
- [ ] Emergency contacts ready (if team)

### Week 1: Close Monitoring

- [ ] Check `/status` 3x daily (morning, midday, evening)
- [ ] Review logs daily (`grep ERROR logs/*.log`)
- [ ] Monitor heartbeat (`cat data/heartbeat_v3.json`)
- [ ] Verify backups working (`ls -la backups/`)
- [ ] Run `/alpha` weekly (check for degradation)
- [ ] Compare with backtest expectations
- [ ] Document any issues in `production_log.md`

### Month 1: Performance Review

- [ ] Run full backtest on recent data (compare with live)
- [ ] Analyze trade patterns (`scripts/analyze_trade_patterns.py`)
- [ ] Review win rate by portfolio (`/analytics`)
- [ ] Check alpha decay (`/alpha`)
- [ ] Optimize parameters if needed (`scripts/optimize_parameters.py`)
- [ ] Update ROADMAP.md with findings
- [ ] Decide: Continue, adjust, or halt

---

## Deployment Scenarios

### Scenario A: Local Windows (Current)

**Pros**:
- Free (no hosting cost)
- Full control
- Easy debugging

**Cons**:
- Requires laptop always on
- Vulnerable to battery loss, ISP outages
- No redundancy

**Setup**:
```powershell
# Create startup task (see Windows section above)
# Or run manually:
python daemon_watchdog.py
```

**Monitoring**:
- Telegram `/status` hourly
- Check logs before sleep/leaving house
- Setup battery alerts

---

### Scenario B: Linux VPS (DigitalOcean $6/month)

**Pros**:
- 24/7 uptime (99.99% SLA)
- No battery/power issues
- Remote access from anywhere

**Cons**:
- $72/year cost
- Requires SSH knowledge
- You manage updates

**Setup**: See "Linux VPS Setup" above

**Monitoring**:
```bash
# SSH into VPS daily
ssh trader@<vps-ip>

# Check status
sudo systemctl status trading-bot

# View logs
tail -50 logs/paper_trader_v3.log

# Health check
python daemon_watchdog.py --health-check
```

---

### Scenario C: Raspberry Pi + DigitalOcean Backup (Hybrid)

**Pros**:
- $0/month after initial $140 investment
- Local control (Pi at home)
- VPS backup for redundancy

**Cons**:
- Depends on home internet
- Requires UPS for power protection
- More complex setup

**Architecture**:
```
Primary: Raspberry Pi (local)
  ├─ paper_trader_v3.py (all 6 portfolios)
  ├─ telegram_daemon.py
  └─ State sync to VPS every 5 min

Backup: DigitalOcean VPS ($6/month)
  ├─ Receives state sync
  ├─ Monitors Pi heartbeat
  └─ Auto-activates if Pi dead > 10 min
```

**Failover Script** (on VPS):
```bash
#!/bin/bash
# /home/trader/failover_monitor.sh

while true; do
  # Check Pi heartbeat (via rsync or HTTP)
  if ! timeout 30 ssh pi@home-ip "cat ~/tradebot/data/heartbeat_v3.json"; then
    # Pi unreachable, activate VPS backup
    sudo systemctl start trading-bot
    echo "Failover activated: $(date)" >> failover.log
  fi

  sleep 300  # Check every 5 min
done
```

---

### Scenario D: QuantConnect Live (Future)

**When**: After 1-3 months paper trading, select best portfolio

**Pros**:
- Professional platform ($45B/month volume)
- IBKR integration battle-tested
- Market data included
- No server management

**Cons**:
- $40/month (Professional tier)
- Requires code re-architecture
- 1 portfolio per project

**Migration Path**:
```
Month 1-3: Paper trading (6 portfolios) → Select winner
Month 4: QuantConnect setup → Convert 1 portfolio
Month 5: QuantConnect paper → Test with $1K
Month 6: QuantConnect live → Deploy with $10K
```

---

## Health Monitoring

### Daily Checks

```bash
# 1. Daemon status
python daemon_watchdog.py --status

# 2. Recent errors
tail -100 logs/paper_trader_v3.log | grep ERROR

# 3. Circuit breakers
/status  # Via Telegram

# 4. Performance
/analytics

# 5. Heartbeat age
cat data/heartbeat_v3.json
# timestamp should be < 5 minutes old
```

### Weekly Checks

```bash
# 1. Alpha decay
/alpha

# 2. Symbol validation
python scripts/weekly_symbol_validator.py --notify

# 3. Backup verification
ls -la backups/ | tail -10
# Should have recent backups

# 4. Log rotation
ls -lh logs/
# If logs > 50 MB, consider archiving

# 5. Disk space
df -h
# Should have > 1 GB free
```

### Monthly Checks

```bash
# 1. Full backtest
python backtests/backtest_production_v2.py

# 2. Parameter optimization
python scripts/optimize_parameters.py

# 3. Config review
nano config.yaml
# Review risk parameters, thresholds

# 4. Code updates
git pull origin main
pytest  # Verify tests pass
python daemon_watchdog.py --restart-all

# 5. Update ROADMAP.md
nano ROADMAP.md
# Update progress, metrics
```

---

## Emergency Procedures

### Emergency: Bot Losing Money Rapidly

**Immediate Actions**:
```bash
# 1. PAUSE TRADING (kill switch)
/pause

# 2. Close all positions
/close ALL aggressive
/close ALL conservative
/close ALL hybrid
/close ALL smart
/close ALL carver
/close ALL reddit

# 3. Stop daemons
python daemon_watchdog.py --stop-all

# 4. Review what happened
tail -200 logs/paper_trader_v3.log
grep '"type":"EXIT"' data/v3_decisions.jsonl | tail -50
```

**Investigation**:
```bash
# Check for:
# - Unusual market conditions (VIX spike?)
# - Data quality issues (bad ticks?)
# - Logic bugs (new code deployed?)
# - Parameter changes (config.yaml modified?)

# Review recent changes
git log --oneline -10
git diff HEAD~1
```

---

### Emergency: VPS Unresponsive

**Symptoms**:
- Can't SSH into VPS
- Telegram bot not responding
- Heartbeat timestamp old

**Actions**:

1. **Check Provider Dashboard**:
   - DigitalOcean → Droplets → Check status
   - If "Off", power on
   - If "Active" but unresponsive, reboot

2. **Access Console** (if SSH fails):
   - DigitalOcean → Access → Launch Droplet Console
   - Login as root
   - Check logs: `journalctl -u trading-bot -n 100`

3. **Reboot VPS**:
   - Last resort if console unresponsive
   - DigitalOcean → Power → Reboot
   - Wait 2-3 minutes for boot

4. **After Reboot**:
```bash
# SSH back in
ssh trader@<vps-ip>

# Check service auto-started
sudo systemctl status trading-bot

# Verify state file
cat data/heartbeat_v3.json
```

---

### Emergency: State Corruption After Power Loss

**Symptoms**:
```
ERROR - Failed to load state: Expecting property name
ERROR - json.decoder.JSONDecodeError
```

**Recovery**:
```bash
# 1. Stop all daemons
python daemon_watchdog.py --stop-all

# 2. Check for backups
ls -la data/*.bak
ls -la backups/

# 3. Restore from most recent backup
cp backups/v3_$(ls -t backups/ | head -1) data/paper_trading_v3.json

# 4. Verify JSON valid
cat data/paper_trading_v3.json | python -m json.tool > /dev/null
echo $?  # Should be 0

# 5. Restart
python daemon_watchdog.py --restart-all

# 6. Verify positions restored
/positions
```

**If No Backups Available**:
```bash
# Last resort: Reset to initial state
python paper_trader_v3.py --reset
# WARNING: Loses all trade history
```

---

## Rollback Procedures

### Rollback to Previous Code Version

```bash
# 1. Stop daemons
python daemon_watchdog.py --stop-all

# 2. Check recent commits
git log --oneline -10

# 3. Rollback to previous commit
git checkout HEAD~1

# 4. Verify tests pass
pytest

# 5. Restart
python daemon_watchdog.py --restart-all

# 6. Monitor for 10 minutes
tail -f logs/paper_trader_v3.log
```

### Rollback Config Changes

```bash
# 1. View config history
git log -p config.yaml | head -100

# 2. Restore previous version
git checkout HEAD~1 -- config.yaml

# 3. Restart to apply
python daemon_watchdog.py --restart-all
```

---

## Post-Deployment Monitoring

### First 24 Hours

- [ ] Check `/status` every 2 hours
- [ ] Monitor logs continuously (`tail -f logs/*.log`)
- [ ] Verify entries happening (if signals available)
- [ ] Check exit logic (stops, targets working?)
- [ ] Verify Telegram notifications arriving
- [ ] Test kill switch (`/pause`, `/resume`)
- [ ] Backup state manually

### First Week

- [ ] Daily `/status` check (3x: morning, midday, evening)
- [ ] Daily log review (`grep ERROR logs/*.log`)
- [ ] Verify backups running (check `backups/` directory)
- [ ] Run `/alpha` mid-week (Thursday)
- [ ] Symbol validation (`scripts/weekly_symbol_validator.py`)
- [ ] Compare with backtest expectations

### First Month

- [ ] Weekly `/analytics` review
- [ ] Weekly `/alpha` degradation check
- [ ] Full backtest with recent data (compare live vs backtest)
- [ ] Parameter optimization if needed
- [ ] Review and update risk parameters
- [ ] Document lessons learned

---

## Performance Optimization

### If Scans Are Slow (>30 seconds)

**Profile First**:
```bash
python scripts/profile_performance.py
```

**Common Bottlenecks**:

1. **HybridFetcher Slow**:
   - Enable caching: `market_data_cache.enabled: true`
   - Use Yahoo only: `data_source.primary: "yahoo"`
   - Reduce symbols in watchlist

2. **UnifiedScorer Slow**:
   - Disable expensive indicators
   - Profile shows which indicators take longest

3. **File I/O Slow**:
   - Archive large decision log
   - Use SSD if on HDD
   - Check disk space

### If Memory Usage High (>1 GB)

**Diagnostic**:
```bash
# Linux/Mac
ps aux | grep python

# Windows PowerShell
Get-Process python | Select-Object PM
```

**Solutions**:
- Reduce symbols scanned
- Archive old decision log (frees memory)
- Restart daemons weekly (clears cache)

---

## Security Best Practices

### 1. Protect Environment Variables

```bash
# Never commit .env to git
echo ".env" >> .gitignore

# Set restrictive permissions
chmod 600 .env
```

### 2. Secure VPS Access

```bash
# Disable password auth (SSH key only)
sudo nano /etc/ssh/sshd_config
# Set: PasswordAuthentication no

# Restart SSH
sudo systemctl restart ssh

# Use fail2ban to block brute force
sudo apt install fail2ban
```

### 3. Limit API Access

```yaml
# config.yaml
api:
  enabled: false  # Disable REST API if not needed
```

### 4. Firewall Configuration

```bash
# Only allow SSH (VPS)
ufw allow 22/tcp
ufw enable

# No inbound needed for trading bot
```

---

## Maintenance Windows

### Safe Update Procedure

```bash
# 1. Pause trading
/pause

# 2. Wait for positions to close naturally (or close manually)
/close ALL aggressive
# ... (repeat for all portfolios)

# 3. Stop daemons
python daemon_watchdog.py --stop-all

# 4. Backup state
python scripts/backup_state.py

# 5. Pull updates
git pull origin main

# 6. Run tests
pytest

# 7. If tests pass, restart
python daemon_watchdog.py --restart-all

# 8. Resume trading
/resume

# 9. Monitor for 1 hour
tail -f logs/paper_trader_v3.log
```

---

## Disaster Recovery

### Total System Failure

**Scenario**: VPS destroyed, no state backups

**Recovery**:
1. **Provision new VPS** (follow setup guide)
2. **Clone repository** (code is in GitHub)
3. **Restore config** (`.env`, `config.yaml` if modified)
4. **Reset state** (no trade history recovery possible):
```bash
python paper_trader_v3.py --reset
```
5. **Resume trading** with clean slate

**Prevention**: Automated offsite backups to local machine or cloud storage

---

### Data Center Outage

**Scenario**: DigitalOcean Frankfurt datacenter down

**If Using Backup Strategy**:
1. **Activate Raspberry Pi** (local backup)
2. **Or deploy to different region**:
   - Create droplet in Amsterdam/London
   - Restore state from backup
   - Resume trading

**If No Backup**:
- Wait for datacenter recovery (typically <4 hours)
- Close any open positions via IBKR directly (if live trading)

---

## Related Documentation

- `docs/STATE_MANAGEMENT.md` - State file recovery
- `docs/EXAMPLES.md` - Command outputs
- `CLAUDE.md` - Quick commands
- `ROADMAP.md` - Deployment timeline
