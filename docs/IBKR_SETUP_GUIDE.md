# IBKR Setup Guide (Consolidated)

Complete guide for setting up Interactive Brokers connectivity with this trading bot.

---

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Installing TWS/Gateway](#installing-twsgateway)
3. [Configuration](#configuration)
4. [Port Reference](#port-reference)
5. [Testing Connection](#testing-connection)
6. [Running the Bot](#running-the-bot)
7. [Free Testing (Without Subscriptions)](#free-testing-without-subscriptions)
8. [Market Data Subscriptions](#market-data-subscriptions)
9. [Troubleshooting](#troubleshooting)

---

## Prerequisites

1. **IB Gateway** or **TWS (Trader Workstation)** installed
2. IBKR account (paper or live)
3. Python dependencies: `pip install ib-async`
4. (Optional) Telegram bot for notifications

---

## Installing TWS/Gateway

### Option A: TWS (Trader Workstation) - Recommended for Beginners

1. Download: https://www.interactivebrokers.com/en/trading/tws.php
2. Install (Next, Next, Finish)
3. Execute TWS

**Pros**: Full GUI, ideal for development, debugging, manual trading

### Option B: IB Gateway - Lightweight, API Only

1. Download: https://www.interactivebrokers.com/en/trading/ibgateway-stable.php
2. Install
3. Execute Gateway

**Pros**: Lightweight, no GUI, ideal for servers and 24/7 bots

---

## Configuration

### Step 1: Login

1. Open TWS or Gateway
2. Enter your credentials
3. **Select mode: "Paper Trading"** (important for testing!)
4. Accept disclaimers

### Step 2: Enable API

In TWS/Gateway, go to: **File > Global Configuration > API > Settings**

Enable these settings:

```
[x] Enable ActiveX and Socket Clients
[x] Allow connections from localhost only
[ ] Read-Only API  (UNCHECK for trading)
Socket port: 7497 (TWS paper) or 4002 (Gateway paper)
Master API client ID: 0
```

### Step 3: API Logging (Recommended)

```
[x] Create API message log file
[x] Include market data in API message log file
```

### Step 4: Trusted IPs

If not using "localhost only", add your IP to trusted list.

---

## Port Reference

| Port | Application | Mode | When to Use |
|------|-------------|------|-------------|
| 4001 | IB Gateway | LIVE | Production headless (servers, 24/7 bots) |
| 4002 | IB Gateway | PAPER | Paper trading headless |
| 7496 | TWS | LIVE | Production with GUI |
| 7497 | TWS | PAPER | Paper trading with GUI, development |

**This project default:**
- Development: TWS port 7497 (paper)
- Production: Gateway port 4002 (paper) or 4001 (live)

---

## Testing Connection

### Quick Port Test

```bash
python -c "import socket; s=socket.socket(); s.settimeout(3); print('OPEN' if s.connect_ex(('127.0.0.1',7497))==0 else 'CLOSED')"
```

### API Connection Test

```python
from ib_async import IB

ib = IB()
ib.connect('127.0.0.1', 7497, clientId=1, timeout=10)
print(f'Connected: {ib.isConnected()}')
print(f'Accounts: {ib.managedAccounts()}')
ib.disconnect()
```

### Full Test Suite

```bash
python test_ib_fdax.py
```

Tests: Connection, Account info, Contract, Market data, Orders, Historical data

---

## Running the Bot

### Show Status

```bash
python paper_trader_ib_live.py --status
```

### Run Live Trader (Auto Mode)

```bash
python paper_trader_ib_live.py
```

### With Custom Settings

```bash
python paper_trader_ib_live.py --port 4002 --scan-interval 300 --trailing-interval 60
```

### Dry Run (Log Without Executing)

```bash
python paper_trader_ib_live.py --dry-run
```

---

## Free Testing (Without Subscriptions)

### What You Can Test FREE

- **US Stocks** (14 symbols with delayed data)
- **IB connectivity** (port 4002, paper account)
- **Bracket orders** (entry + SL + TP)
- **Trailing stops** (modify SL order)

### US Symbols with FREE Data

These symbols have delayed data (15-20 min) available without subscriptions:

| Symbol | Name | Type |
|--------|------|------|
| SOXL, SOXS | Semiconductors 3x | Leveraged ETF |
| LABU, LABD | Biotech 3x | Leveraged ETF |
| TZA | Russell 2000 3x Bear | Leveraged ETF |
| HOOD | Robinhood | Fintech |
| IONQ, RGTI, QUBT, QBTS, ARQQ | Quantum Computing | Tech |
| SPCE | Virgin Galactic | Space |
| BBAI | BigBear.ai | AI/Defense |
| UPST | Upstart | Fintech |

**Sufficient for**: Testing IB connectivity + order execution

### Test Procedure

1. **Dry Run First**:
   ```bash
   python paper_trader_ib_live.py --dry-run
   ```

2. **Real Orders (Paper Account)**:
   ```bash
   python paper_trader_ib_live.py
   tail -f logs/paper_trader_ib_live.log
   ```

---

## Market Data Subscriptions

### What Requires Subscriptions

| Market | Subscription | Cost |
|--------|--------------|------|
| European Stocks (LSE) | LSE Level 1 | ~$4/month |
| European Stocks (Euronext) | Euronext Level 1 | ~$2/month |
| Spanish Stocks (BME) | BME Real-time | ~$2/month |
| Crypto (BTC, ETH, LTC) | PAXOS Crypto | ~$1/month |
| Crypto (DOGE, SOL, etc.) | ZEROHASH Crypto | ~$1/month |

**Exception**: German stocks (XETRA) sometimes free - try first.

### Recommended Setup

For full trading capability (~$12/month):
- US Stocks: FREE (delayed data)
- LSE Level 1: ~$4/month
- PAXOS + ZEROHASH: ~$2/month
- Euronext + BME: ~$4/month

---

## Environment Variables

Create `.env` file (not committed):

```bash
IB_HOST=127.0.0.1
IB_PORT=7497           # Paper trading (TWS)
IB_PORT_PAPER=4002     # Paper trading (Gateway)
IB_PORT_LIVE=4001      # Live trading (Gateway)
IB_CLIENT_ID=1
```

---

## Troubleshooting

### "Connection refused"

**Cause**: Can't connect to IB

**Solutions**:
1. Verify TWS/Gateway is running
2. Verify you're logged in
3. Verify API is enabled
4. Verify correct port (7497 paper TWS, 4002 paper Gateway)
5. Check firewall allows localhost connections

### "Timeout" During Connection

**Cause**: API not responding

**Solutions**:
1. API not enabled in settings
2. "Read-Only API" checked but trying to trade
3. Socket port mismatch

### "Not authorized"

**Cause**: Account issue

**Solutions**:
1. Account not logged in
2. Paper/Live mismatch (paper account on live port)

### "No market data permissions" (Error 162)

**Cause**: Missing data subscription

**Solutions**:
1. Check market hours (European: 08:00-22:00 CET)
2. Paper trading data may be delayed
3. Accept "Market Data Subscriptions" in TWS
4. Purchase required subscriptions

### "Cannot qualify contract"

**Cause**: Contract specification issue

**Solutions**:
1. Check contract expiration date
2. Use nearest contract (e.g., 202412 for Dec 2024)
3. Verify trading permissions: Account > Trading Permissions

### "Insufficient margin"

**Cause**: Not enough buying power

**Solutions**:
1. Verify paper trading capital allocation
2. Reduce position size
3. Check margin requirements for instrument

---

## Trading Hours Reference

### EUREX (DAX Futures)
- **Trading**: Monday-Friday 08:00-22:00 CET/CEST
- **Pre-trading**: 07:00-08:00 CET/CEST
- **Closed**: Weekends and holidays

### US Markets
- **Regular**: 09:30-16:00 ET
- **Pre-market**: 04:00-09:30 ET
- **After-hours**: 16:00-20:00 ET

### Crypto
- **24/7** (exchanges vary)

**Note**: Outside market hours, market data may be unavailable and orders may be rejected.

---

## Resources

- **IB API Docs**: https://interactivebrokers.github.io/tws-api/
- **ib_async Docs**: https://ib-insync.readthedocs.io/
- **EUREX FDAX**: https://www.eurex.com/ex-en/markets/idx/dax/DAX-Futures-174618

---

## Final Checklist

Before trading:

- [ ] TWS/Gateway running
- [ ] Logged in with correct mode (Paper/Live)
- [ ] API enabled (correct port)
- [ ] Connection test passed
- [ ] Market hours verified
- [ ] (Optional) Telegram configured
- [ ] Backtest completed
- [ ] Risk management configured
