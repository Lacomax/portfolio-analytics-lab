# IB Gateway Setup Guide

## Prerequisites

1. **IB Gateway** or **TWS** installed
2. IBKR account (paper or live)
3. `ib-async` installed: `pip install ib-async`

## IB Gateway Configuration

### 1. Enable API Connections

In IB Gateway, go to: **Configure > Settings > API > Settings**

Enable these settings:

```
[x] Enable ActiveX and Socket Clients
[x] Allow connections from localhost only
[ ] Read-Only API  (UNCHECK for trading)
Socket port: 4002 (paper) or 4001 (live)
Master API client ID: 0
```

### 2. Trusted IPs

If not using "localhost only", add your IP to trusted list.

### 3. API Precautions

Enable for safety:
```
[x] Create API message log file
[x] Include market data in API message log file
```

## Port Reference

| Puerto | Aplicación | Modo | Cuándo usar |
|--------|------------|------|-------------|
| 4001 | IB Gateway | LIVE | Producción headless (servidores, bots 24/7) |
| 4002 | IB Gateway | PAPER | Paper trading headless |
| 7496 | TWS (Workstation) | LIVE | Producción con GUI |
| 7497 | TWS (Workstation) | PAPER | Paper trading con GUI, desarrollo |

**¿Gateway o TWS?**
- **IB Gateway**: Ligero, sin GUI, ideal para servidores y bots 24/7
- **TWS**: GUI completa, ideal para desarrollo, debugging, y trading manual

**Este proyecto usa por defecto:**
- Desarrollo: TWS en puerto 7497 (paper) - ver QUICK_START_IB.md
- Producción: Gateway en puerto 4002 (paper) o 4001 (live)

## Testing Connection

```bash
# Test port is open
python -c "import socket; s=socket.socket(); s.settimeout(3); print('OPEN' if s.connect_ex(('127.0.0.1',4002))==0 else 'CLOSED')"

# Test API connection
python -c "
from ib_async import IB
ib = IB()
ib.connect('127.0.0.1', 4002, clientId=1, timeout=10)
print(f'Connected: {ib.isConnected()}')
print(f'Accounts: {ib.managedAccounts()}')
ib.disconnect()
"
```

## Running IBKR Live Trader

```bash
# Show status
python paper_trader_ib_live.py --status

# Run the live trader (auto mode)
python paper_trader_ib_live.py

# With custom settings
python paper_trader_ib_live.py --port 4002 --scan-interval 300 --trailing-interval 60
```

## Troubleshooting

### "Connection refused"
- IB Gateway not running
- Wrong port number
- Firewall blocking

### "Timeout" during connection
- API not enabled in IB Gateway settings
- "Read-Only API" checked but trying to trade
- Socket port mismatch

### "Not authorized"
- Account not logged in
- Paper/Live mismatch (paper account on live port)

## Environment Variables

In `.env`:

```bash
IB_HOST=127.0.0.1
IB_PORT=4002           # Paper trading
IB_PORT_PAPER=4002
IB_PORT_LIVE=4001
IB_CLIENT_ID=1
```
