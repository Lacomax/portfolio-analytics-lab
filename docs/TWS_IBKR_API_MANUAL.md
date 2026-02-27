# TWS IBKR API — Complete Reference Manual

> **Purpose**: Context document for Claude Code to write correct TWS API code.
> **Covers**: Native `ibapi` + `ib_insync` / `ib_async` with comparisons.
> **Last updated**: February 2026

---

## Table of Contents

1. [Architecture & Connection](#1-architecture--connection)
2. [Native ibapi Deep Dive](#2-native-ibapi-deep-dive)
3. [ib_insync / ib_async Deep Dive](#3-ib_insync--ib_async-deep-dive)
4. [Comparative Analysis](#4-comparative-analysis-ibapi-vs-ib_insync)
5. [Contracts](#5-contracts)
6. [Market Data](#6-market-data)
7. [Orders](#7-orders)
8. [Account & Portfolio](#8-account--portfolio)
9. [Scanner](#9-scanner)
10. [News](#10-news)
11. [Options & Greeks](#11-options--greeks)
12. [Advanced Features](#12-advanced-features)
13. [Error Handling & Codes](#13-error-handling--codes)
14. [Trading Bot Patterns](#14-trading-bot-patterns)

---

## 1. Architecture & Connection

### 1.1 TWS vs IB Gateway

| Feature | TWS (Trader Workstation) | IB Gateway |
|---|---|---|
| GUI | Full trading GUI | Minimal login window |
| Resource usage | Heavy (~1-2 GB RAM) | Light (~256 MB RAM) |
| Visual confirmation | Yes (see orders, data in UI) | No |
| Best for | Development, debugging | Production, headless servers |
| Auto-restart | Manual config needed | Built-in auto-restart |
| Configuration | Many UI settings affect API | Minimal config needed |

### 1.2 Connection Ports

| Environment | TWS Port | IB Gateway Port |
|---|---|---|
| **Live Trading** | 7496 | 4001 |
| **Paper Trading** | 7497 | 4002 |

### 1.3 Connection Setup

**TWS Configuration Required:**
- Edit → Global Configuration → API → Settings
- Enable "Enable ActiveX and Socket Clients"
- Set Socket Port (default 7496 live, 7497 paper)
- Check "Download open orders on connection" (required for ib_insync)
- Optional: Add trusted IPs for remote connections
- Set "Master API client ID" if needed

**Client IDs:**
- Up to 32 simultaneous API connections per TWS session
- Each must use a unique `clientId` (integer)
- `clientId=0` is special: receives TWS-placed orders via `reqAutoOpenOrders`
- Use different clientIds for different bot instances

### 1.4 Connection — ibapi

```python
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
import threading

class IBApp(EWrapper, EClient):
    def __init__(self):
        EClient.__init__(self, self)

    def nextValidId(self, orderId: int):
        """Called on connection success. First callback received."""
        self.nextOrderId = orderId
        print(f"Connected. Next valid order ID: {orderId}")

    def error(self, reqId, errorCode, errorString, advancedOrderReject=""):
        print(f"Error {reqId} {errorCode}: {errorString}")

app = IBApp()
app.connect('127.0.0.1', 7497, clientId=1)

# Start message processing thread
api_thread = threading.Thread(target=app.run, daemon=True)
api_thread.start()

# Wait for connection
import time
time.sleep(1)  # or better: use an Event() to wait for nextValidId
```

### 1.5 Connection — ib_insync

```python
from ib_insync import *

ib = IB()
ib.connect('127.0.0.1', 7497, clientId=1)

# That's it. Connection is synchronous and blocking until ready.
# ib_insync handles threading internally via asyncio event loop.

# Disconnect when done
ib.disconnect()
```

### 1.6 Connection — ib_async (modern fork)

```python
from ib_async import *

ib = IB()
ib.connect('127.0.0.1', 7497, clientId=1)
# Same API as ib_insync, but maintained and updated
```

### 1.7 Threading Model

**ibapi (Native):**
- Uses `EReader` thread for reading socket messages
- `EClient.run()` processes the message queue (blocking)
- Typically run `app.run()` in a separate daemon thread
- All EWrapper callbacks execute in the `run()` thread
- Thread-safety is YOUR responsibility

```python
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.reader import EReader
import threading

class IBApp(EWrapper, EClient):
    def __init__(self):
        EClient.__init__(self, self)

app = IBApp()
app.connect('127.0.0.1', 7497, clientId=1)

# Manual EReader setup (alternative to app.run())
reader = EReader(app.conn, app.msg_queue)
reader.daemon = True
reader.start()

# Process messages in main thread or another thread
while app.isConnected():
    app.conn.lock.acquire()
    if not app.msg_queue.empty():
        text = app.msg_queue.get()
        app.decoder.interpret(text)  # triggers EWrapper callbacks
    app.conn.lock.release()
```

**ib_insync / ib_async:**
- Built on `asyncio` event loop
- Single-threaded by default (event loop)
- Supports both sync and async patterns
- `ib.sleep(seconds)` — yields to event loop (DO NOT use `time.sleep()`)
- `util.startLoop()` — patches event loop for Jupyter notebooks
- All callbacks via `Event` objects from `eventkit`

### 1.8 Reconnection Handling

**ibapi:** Manual. You must detect disconnection and reconnect yourself.

```python
def error(self, reqId, errorCode, errorString, advancedOrderReject=""):
    if errorCode in (1100, 1101, 1102):
        # 1100: Connectivity lost
        # 1101: Connectivity restored, data lost
        # 1102: Connectivity restored, data maintained
        if errorCode == 1100:
            self.handle_disconnect()
        elif errorCode in (1101, 1102):
            self.resubscribe_data()
```

**ib_insync:**

```python
def onDisconnected():
    print("Disconnected! Reconnecting...")
    ib.sleep(5)
    ib.connect('127.0.0.1', 7497, clientId=1)

ib.disconnectedEvent += onDisconnected
```

---

## 2. Native ibapi Deep Dive

### 2.1 Architecture

The native API uses two core classes:

- **`EClient`** — Sends requests TO TWS (all `req*` and `place*` methods)
- **`EWrapper`** — Receives responses FROM TWS (all callback methods)

Standard pattern: Create a class that inherits from BOTH:

```python
from ibapi.client import EClient
from ibapi.wrapper import EWrapper

class TradingApp(EWrapper, EClient):
    def __init__(self):
        EClient.__init__(self, self)
```

### 2.2 Request/Response Pattern

All requests use a `reqId` (integer) to match responses:

```python
# Send request with reqId=1
app.reqContractDetails(1, contract)

# Response arrives in callback with same reqId
def contractDetails(self, reqId: int, contractDetails):
    if reqId == 1:
        print(contractDetails.contract.conId)

def contractDetailsEnd(self, reqId: int):
    print(f"Request {reqId} complete")
```

### 2.3 Key EClient Methods (Requests)

**Connection:**
- `connect(host, port, clientId)` — Establish connection
- `disconnect()` — Close connection
- `isConnected()` — Check connection status
- `reqCurrentTime()` — Request server time
- `setServerLogLevel(level)` — 1=SYSTEM, 2=ERROR, 3=WARNING, 4=INFO, 5=DETAIL

**Market Data:**
- `reqMktData(reqId, contract, genericTickList, snapshot, regulatorySnapshot, mktDataOptions)`
- `cancelMktData(reqId)`
- `reqMktDepth(reqId, contract, numRows, isSmartDepth, mktDepthOptions)`
- `cancelMktDepth(reqId, isSmartDepth)`
- `reqHistoricalData(reqId, contract, endDateTime, durationStr, barSizeSetting, whatToShow, useRTH, formatDate, keepUpToDate, chartOptions)`
- `cancelHistoricalData(reqId)`
- `reqRealTimeBars(reqId, contract, barSize, whatToShow, useRTH, realTimeBarsOptions)` — barSize must be 5
- `cancelRealTimeBars(reqId)`
- `reqTickByTickData(reqId, contract, tickType, numberOfTicks, ignoreSize)`
- `cancelTickByTickData(reqId)`
- `reqHeadTimeStamp(reqId, contract, whatToShow, useRTH, formatDate)`
- `reqHistogramData(reqId, contract, useRTH, timePeriod)`
- `reqHistoricalTicks(reqId, contract, startDateTime, endDateTime, numberOfTicks, whatToShow, useRTH, ignoreSize, miscOptions)`
- `reqMarketDataType(marketDataType)` — 1=LIVE, 2=FROZEN, 3=DELAYED, 4=DELAYED_FROZEN

**Orders:**
- `placeOrder(orderId, contract, order)`
- `cancelOrder(orderId, manualCancelOrderTime)`
- `reqGlobalCancel()`
- `reqOpenOrders()`
- `reqAllOpenOrders()`
- `reqAutoOpenOrders(bAutoBind)` — clientId=0 only
- `reqCompletedOrders(apiOnly)`
- `reqIds(numIds)` — Request next valid order ID

**Account:**
- `reqAccountSummary(reqId, groupName, tags)`
- `cancelAccountSummary(reqId)`
- `reqAccountUpdates(subscribe, acctCode)`
- `reqAccountUpdatesMulti(reqId, acctCode, modelCode, ledgerAndNLV)`
- `reqPositions()`
- `cancelPositions()`
- `reqPositionsMulti(reqId, account, modelCode)`
- `reqPnL(reqId, account, modelCode)`
- `cancelPnL(reqId)`
- `reqPnLSingle(reqId, account, modelCode, conId)`
- `cancelPnLSingle(reqId)`
- `reqManagedAccts()` — Returns list of managed accounts

**Contracts:**
- `reqContractDetails(reqId, contract)`
- `reqMatchingSymbols(reqId, pattern)`
- `reqSecDefOptParams(reqId, underlyingSymbol, futFopExchange, underlyingSecType, underlyingConId)`
- `reqMarketRule(marketRuleId)`

**Scanner:**
- `reqScannerParameters()` — Returns XML of all scanner params
- `reqScannerSubscription(reqId, subscription, scannerSubscriptionOptions, scannerSubscriptionFilterOptions)`
- `cancelScannerSubscription(reqId)`

**News:**
- `reqNewsProviders()`
- `reqNewsArticle(reqId, providerCode, articleId, newsArticleOptions)`
- `reqHistoricalNews(reqId, conId, providerCodes, startDateTime, endDateTime, totalResults, historicalNewsOptions)`
- `reqNewsBulletins(allMsgs)`
- `cancelNewsBulletins()`

**Options:**
- `calculateImpliedVolatility(reqId, contract, optionPrice, underPrice, impVolOptions)`
- `calculateOptionPrice(reqId, contract, volatility, underPrice, optPrcOptions)`
- `exerciseOptions(reqId, contract, exerciseAction, exerciseQuantity, account, override)`

**Other:**
- `reqFundamentalData(reqId, contract, reportType, fundamentalDataOptions)`
- `reqSmartComponents(reqId, bboExchange)`
- `reqSoftDollarTiers(reqId)`
- `reqWshMetaData(reqId)`
- `reqWshEventData(reqId, wshEventData)`

### 2.4 Key EWrapper Callbacks (Responses)

**Connection:**
- `nextValidId(orderId)` — FIRST callback on connection. Provides starting order ID.
- `managedAccounts(accountsList)` — Comma-separated list of managed accounts
- `currentTime(time)` — Server time in epoch seconds
- `connectAck()` — Connection acknowledged
- `connectionClosed()` — Connection lost

**Market Data:**
- `tickPrice(reqId, tickType, price, attrib)` — Price ticks
- `tickSize(reqId, tickType, size)` — Size ticks
- `tickString(reqId, tickType, value)` — String ticks (e.g., last trade time)
- `tickGeneric(reqId, tickType, value)` — Generic numeric ticks
- `tickOptionComputation(reqId, tickType, tickAttrib, impliedVol, delta, optPrice, pvDividend, gamma, vega, theta, undPrice)` — Greeks
- `tickSnapshotEnd(reqId)` — Snapshot request complete
- `marketDataType(reqId, marketDataType)` — Data type notification
- `tickReqParams(tickerId, minTick, bboExchange, snapshotPermissions)`
- `historicalData(reqId, bar)` — Historical bar data
- `historicalDataEnd(reqId, start, end)` — Historical request complete
- `historicalDataUpdate(reqId, bar)` — Live bar update (keepUpToDate=True)
- `realtimeBar(reqId, time, open, high, low, close, volume, wap, count)` — 5-sec bars
- `updateMktDepth(reqId, position, operation, side, price, size)` — L2 data
- `updateMktDepthL2(reqId, position, marketMaker, operation, side, price, size, isSmartDepth)`
- `tickByTickAllLast(reqId, tickType, time, price, size, tickAttribLast, exchange, specialConditions)`
- `tickByTickBidAsk(reqId, time, bidPrice, askPrice, bidSize, askSize, tickAttribBidAsk)`
- `tickByTickMidPoint(reqId, time, midPoint)`
- `headTimestamp(reqId, headTimestamp)`
- `histogramData(reqId, items)`

**Orders:**
- `openOrder(orderId, contract, order, orderState)` — Order details
- `orderStatus(orderId, status, filled, remaining, avgFillPrice, permId, parentId, lastFillPrice, clientId, whyHeld, mktCapPrice)` — Status update
- `execDetails(reqId, contract, execution)` — Execution report
- `commissionReport(commissionReport)` — Commission details
- `completedOrder(contract, order, orderState)` — Completed orders
- `completedOrdersEnd()` — End of completed orders

**Order Status Values:** `ApiPending`, `PendingSubmit`, `PendingCancel`, `PreSubmitted`, `Submitted`, `ApiCancelled`, `Cancelled`, `Filled`, `Inactive`

**Account:**
- `updateAccountValue(key, val, currency, accountName)` — Account data
- `updatePortfolio(contract, position, marketPrice, marketValue, averageCost, unrealizedPNL, realizedPNL, accountName)` — Portfolio data
- `updateAccountTime(timeStamp)` — Last update time
- `accountDownloadEnd(accountName)` — Account download complete
- `accountSummary(reqId, account, tag, value, currency)` — Summary data
- `accountSummaryEnd(reqId)` — Summary complete
- `position(account, contract, position, avgCost)` — Position data
- `positionEnd()` — Position download complete
- `pnl(reqId, dailyPnL, unrealizedPnL, realizedPnL)` — PnL update
- `pnlSingle(reqId, pos, dailyPnL, unrealizedPnL, realizedPnL, value)` — Single PnL

**Contracts:**
- `contractDetails(reqId, contractDetails)` — Contract info
- `contractDetailsEnd(reqId)` — Contract details complete
- `symbolSamples(reqId, contractDescriptions)` — Matching symbols
- `securityDefinitionOptionParameter(reqId, exchange, underlyingConId, tradingClass, multiplier, expirations, strikes)` — Option chain params
- `securityDefinitionOptionParameterEnd(reqId)` — Option params complete
- `marketRule(marketRuleId, priceIncrements)` — Price increment rules

**Error:**
- `error(reqId, errorCode, errorString, advancedOrderReject)` — Errors AND notifications

### 2.5 Tick Types Reference

| ID | Name | Description |
|---|---|---|
| 0 | BID_SIZE | Bid size |
| 1 | BID | Bid price |
| 2 | ASK | Ask price |
| 3 | ASK_SIZE | Ask size |
| 4 | LAST | Last trade price |
| 5 | LAST_SIZE | Last trade size |
| 6 | HIGH | Day high |
| 7 | LOW | Day low |
| 8 | VOLUME | Total volume |
| 9 | CLOSE | Previous close |
| 14 | OPEN | Opening price |
| 21 | AVG_VOLUME | Average volume (generic 165) |
| 22 | OPEN_INTEREST | Open interest |
| 23 | OPTION_HISTORICAL_VOL | Historical vol (generic 104) |
| 24 | OPTION_IMPLIED_VOL | Implied vol (generic 106) |
| 27 | OPTION_CALL_OPEN_INT | Call OI (generic 101) |
| 28 | OPTION_PUT_OPEN_INT | Put OI (generic 101) |
| 29 | OPTION_CALL_VOLUME | Call vol (generic 100) |
| 30 | OPTION_PUT_VOLUME | Put vol (generic 100) |
| 31 | INDEX_FUTURE_PREMIUM | Index future premium (generic 162) |
| 33 | BID_EXCH | Bid exchange |
| 34 | ASK_EXCH | Ask exchange |
| 37 | MARK_PRICE | Mark price (generic 221) |
| 45 | LAST_TIMESTAMP | Last trade timestamp |
| 46 | SHORTABLE | Shortable shares (generic 236) |
| 49 | HALTED | 0=not halted, 1=halted, 2=volatility halt |
| 54 | TRADE_COUNT | Trade count |
| 55 | TRADE_RATE | Trades/min |
| 56 | VOLUME_RATE | Volume/min |
| 58 | RT_HISTORICAL_VOL | Real-time hist vol |
| 66-68 | DELAYED_BID/ASK/LAST | Delayed equivalents |
| 73-75 | DELAYED_HIGH/LOW/VOLUME | Delayed equivalents |
| 76 | DELAYED_CLOSE | Delayed close |
| 78 | DELAYED_OPEN | Delayed open |
| 84 | LAST_EXCH | Last exchange |
| 86 | FUTURES_OPEN_INTEREST | Futures OI |
| 87 | AVG_OPT_VOLUME | Average option volume (generic 105) |
| 89 | DELAYED_LAST_TIMESTAMP | Delayed last timestamp |

### 2.6 Generic Tick List

Pass as comma-separated string to `reqMktData` genericTickList parameter:

| ID | Fields Populated |
|---|---|
| 100 | putVolume, callVolume (options) |
| 101 | putOpenInterest, callOpenInterest (options) |
| 104 | histVolatility (options) |
| 105 | avOptionVolume (options) |
| 106 | impliedVolatility (options) |
| 162 | indexFuturePremium |
| 165 | low13week, high13week, low26week, high26week, low52week, high52week, avVolume |
| 221 | markPrice |
| 225 | auctionVolume, auctionPrice, auctionImbalance |
| 233 | last, lastSize, rtVolume, rtTime, vwap (Time & Sales) |
| 236 | shortableShares |
| 258 | fundamentalRatios |
| 293 | tradeCount, tradeRate, volumeRate |
| 375 | rtTradeVolume, rtHistVolatility |
| 411 | realTimeHistoricalVolatility |
| 456 | IBDividends |
| 460 | Bond factor multiplier |
| 588 | Creditman (slow) mark price |

Example: `app.reqMktData(1, contract, "233,221,236", False, False, [])`

---

## 3. ib_insync / ib_async Deep Dive

### 3.1 Library Status (Important!)

- **ib_insync** (by Ewald de Wit, `erdewit/ib_insync`): Original library, v0.9.86. Author passed away in early 2024. No longer updated. Uses its own bundled TWS API client internally (does NOT need ibapi installed separately).
- **ib_async** (`ib-api-reloaded/ib_async`): Community fork, v2.1.0+. Actively maintained. Updated for latest TWS API. Drop-in replacement — just change `from ib_insync import *` to `from ib_async import *`.
- **IB's stance**: They don't officially support either, but acknowledge ib_async as the modernized version. They always recommend native ibapi.
- **pip install**: `pip install ib_insync` (legacy, v0.9.86) or `pip install ib_async` (recommended, actively maintained)
- **Requires TWS/Gateway**: version 1023+ for ib_insync, latest recommended for ib_async
- **Neither library requires** the ibapi package to be installed separately — they bundle their own client.
- **Flask/Django warning**: These libraries use asyncio. Standard sync web frameworks (Flask, Django) are NOT compatible. Use Quart, FastAPI, or Sanic instead.

### 3.2 Core Object Model

```python
from ib_insync import *  # or: from ib_async import *

# IB class — the main interface
ib = IB()

# Contract types (convenience classes)
stock = Stock('AAPL', 'SMART', 'USD')
forex = Forex('EURUSD')
future = Future('ES', '20251219', 'CME')
option = Option('SPY', '20250321', 500, 'C', 'SMART')
cfd = CFD('IBUS30')
bond = Bond(secIdType='ISIN', secId='US03076KAA60')
crypto = Crypto('BTC', 'PAXOS', 'USD')
index = Index('SPX', 'CBOE')
combo = Bag()  # for combo/spread orders

# Order helper classes
mkt = MarketOrder('BUY', 100)
lmt = LimitOrder('BUY', 100, 150.00)
stp = StopOrder('SELL', 100, 140.00)
bracket = ib.bracketOrder('BUY', 100, 150.00, 160.00, 140.00)

# Data objects (returned by API)
# Ticker — live market data container
# BarDataList — list of historical bars
# Trade — order + execution info
# Position — position info
# AccountValue — account data
# PortfolioItem — portfolio entry
# Fill — execution fill
# Execution — execution details
# CommissionReport — commissions
# PnL, PnLSingle — P&L data
# ContractDetails — full contract info
# OptionChain — option chain data
# ScanDataList — scanner results
# NewsArticle, NewsTick — news data
```

### 3.3 IB Class — Key Methods

**Connection:**
```python
ib.connect(host, port, clientId, timeout=4, readonly=False, account='')
ib.disconnect()
ib.isConnected()
ib.sleep(seconds)  # ALWAYS use instead of time.sleep()
ib.waitOnUpdate(timeout=0)  # Wait for any update
ib.setTimeout(timeout=60)  # Set data timeout (triggers timeoutEvent)
```

**Contract Qualification:**
```python
# CRITICAL: Always qualify contracts before use
contracts = ib.qualifyContracts(stock)  # fills conId, exchange, etc.

# Get full contract details
details = ib.reqContractDetails(stock)

# Search for contracts by pattern
matches = ib.reqMatchingSymbols('AAPL')
```

**Market Data:**
```python
# Live streaming data
ticker = ib.reqMktData(contract, genericTickList='', snapshot=False,
                        regulatorySnapshot=False)
# ticker is a Ticker object that updates in real-time
# Access: ticker.bid, ticker.ask, ticker.last, ticker.volume, etc.

# Snapshot (one-time)
tickers = ib.reqTickers(contract1, contract2, contract3)

# Cancel
ib.cancelMktData(contract)

# Historical data
bars = ib.reqHistoricalData(
    contract,
    endDateTime='',           # '' = now
    durationStr='30 D',
    barSizeSetting='1 hour',
    whatToShow='TRADES',
    useRTH=True,
    formatDate=1,
    keepUpToDate=False
)
# Returns BarDataList — convert with: df = util.df(bars)

# Real-time 5-second bars
bars = ib.reqRealTimeBars(contract, 5, 'TRADES', useRTH=False)
# bars is a RealTimeBarList that updates live

# Market depth (Level 2)
ticker = ib.reqMktDepth(contract, numRows=5)
# Access: ticker.domBids, ticker.domAsks

# Tick-by-tick
ticker = ib.reqTickByTickData(contract, 'Last')  # 'Last', 'AllLast', 'BidAsk', 'MidPoint'

# Head timestamp
ts = ib.reqHeadTimeStamp(contract, whatToShow='TRADES', useRTH=False)

# Set market data type
ib.reqMarketDataType(3)  # 1=Live, 2=Frozen, 3=Delayed, 4=Delayed+Frozen
```

**Orders:**
```python
# Place order
trade = ib.placeOrder(contract, order)
# trade is a Trade object: trade.order, trade.orderStatus, trade.log, trade.fills

# Modify order (change order object, then re-place)
order.lmtPrice = 151.00
trade = ib.placeOrder(contract, order)

# Cancel order
ib.cancelOrder(order)

# Cancel all
ib.reqGlobalCancel()

# Get all open orders
trades = ib.openTrades()
orders = ib.openOrders()

# Get all open + completed
trades = ib.trades()

# Bracket order helper
bracket = ib.bracketOrder('BUY', 100, limitPrice=150, takeProfitPrice=160, stopLossPrice=140)
# Returns (parent, takeProfit, stopLoss) — place all three:
for o in bracket:
    ib.placeOrder(contract, o)

# What-if order (margin/commission preview)
state = ib.whatIfOrder(contract, order)
# state.initMarginChange, state.commission, etc.
```

**Account & Portfolio:**
```python
# Account values
ib.accountValues()  # returns list of AccountValue

# Account summary
ib.accountSummary()  # returns list of AccountValue

# Portfolio
ib.portfolio()  # returns list of PortfolioItem

# Positions
ib.positions()  # returns list of Position

# PnL
ib.reqPnL(account)
pnl_items = ib.pnl()  # returns list of PnL

ib.reqPnLSingle(account, '', conId)
pnl_single = ib.pnlSingle()  # returns list of PnLSingle

# Managed accounts
ib.managedAccounts()  # returns list of account strings
```

**Scanner:**
```python
# Get scanner parameters XML
xml = ib.reqScannerParameters()

# Create and run scanner
sub = ScannerSubscription(
    instrument='STK',
    locationCode='STK.US.MAJOR',
    scanCode='TOP_PERC_GAIN'
)
results = ib.reqScannerSubscription(sub)
# Returns ScanDataList
```

**News:**
```python
providers = ib.reqNewsProviders()
article = ib.reqNewsArticle(providerCode, articleId)
headlines = ib.reqHistoricalNews(conId, providerCodes, startDateTime, endDateTime, totalResults)
ib.reqNewsBulletins(allMsgs=True)
news_ticks = ib.newsTicks()
news_bulletins = ib.newsBulletins()
```

### 3.4 Event System

ib_insync uses events from the `eventkit` library:

```python
# Subscribe to events with += operator
def onPendingTickers(tickers):
    for t in tickers:
        print(f"{t.contract.symbol}: bid={t.bid}, ask={t.ask}")

ib.pendingTickersEvent += onPendingTickers

# All available events on IB:
# connectedEvent()
# disconnectedEvent()
# updateEvent()
# pendingTickersEvent(tickers)       — tickers with new data
# barUpdateEvent(bars, hasNewBar)    — live bar updates
# newOrderEvent(trade)               — new order placed
# orderModifyEvent(trade)            — order modified
# cancelOrderEvent(trade)            — order cancelled
# openOrderEvent(trade)              — open order received
# orderStatusEvent(trade)            — order status changed
# execDetailsEvent(trade, fill)      — execution received
# commissionReportEvent(trade, fill, report)
# updatePortfolioEvent(item)         — portfolio update
# positionEvent(position)            — position update
# accountValueEvent(value)           — account value update
# accountSummaryEvent(value)         — account summary update
# pnlEvent(entry)                    — PnL update
# pnlSingleEvent(entry)             — single PnL update
# scannerDataEvent(data)             — scanner update
# tickNewsEvent(news)                — news tick
# newsBulletinEvent(bulletin)        — news bulletin
# wshMetaEvent(data)                 — WSH meta
# wshEvent(data)                     — WSH event
# errorEvent(reqId, errorCode, errorString, contract)
# timeoutEvent(idlePeriod)           — no data timeout

# Ticker-level events
ticker.updateEvent += lambda t: print(f"Updated: {t.last}")

# Unsubscribe
ib.pendingTickersEvent -= onPendingTickers
```

### 3.5 Async/Await Pattern

```python
import asyncio
from ib_insync import *

async def main():
    ib = IB()
    await ib.connectAsync('127.0.0.1', 7497, clientId=1)

    contract = Stock('AAPL', 'SMART', 'USD')
    await ib.qualifyContractsAsync(contract)

    # Async versions of all blocking methods
    bars = await ib.reqHistoricalDataAsync(
        contract, '', '30 D', '1 hour', 'TRADES', True)

    ticker = ib.reqMktData(contract, '', False, False)
    await asyncio.sleep(2)
    print(f"Last: {ticker.last}")

    ib.disconnect()

asyncio.run(main())
# Or in Jupyter: util.startLoop(); then just use ib.connect(), etc.
```

### 3.6 util Module Helpers

```python
from ib_insync import util

# Convert to pandas DataFrame
df = util.df(bars)          # BarDataList → DataFrame
df = util.df(tickers)       # list of Ticker → DataFrame
df = util.df(positions)     # list of Position → DataFrame

# Jupyter support
util.startLoop()            # patch asyncio for notebooks

# Logging
util.logToConsole(level=logging.INFO)
util.logToFile('ib.log', level=logging.DEBUG)

# Date/time helpers
util.formatIBDatetime(dt)   # datetime → IB format string

# Misc
util.isNan(value)           # check for NaN/infinity
util.tree(obj)              # pretty-print object tree
```

---

## 4. Comparative Analysis: ibapi vs ib_insync

### 4.1 Same Task Comparison — Get Historical Data

**ibapi (Native) — ~50 lines:**

```python
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract
import threading
import time

class App(EWrapper, EClient):
    def __init__(self):
        EClient.__init__(self, self)
        self.data = []

    def nextValidId(self, orderId):
        contract = Contract()
        contract.symbol = 'AAPL'
        contract.secType = 'STK'
        contract.exchange = 'SMART'
        contract.currency = 'USD'
        self.reqHistoricalData(
            1, contract, '', '30 D', '1 hour', 'TRADES', 1, 1, False, [])

    def historicalData(self, reqId, bar):
        self.data.append({
            'date': bar.date, 'open': bar.open, 'high': bar.high,
            'low': bar.low, 'close': bar.close, 'volume': bar.volume
        })

    def historicalDataEnd(self, reqId, start, end):
        print(f"Got {len(self.data)} bars")
        self.disconnect()

app = App()
app.connect('127.0.0.1', 7497, 1)
threading.Thread(target=app.run, daemon=True).start()
time.sleep(10)  # wait for data
```

**ib_insync — ~10 lines:**

```python
from ib_insync import *

ib = IB()
ib.connect('127.0.0.1', 7497, clientId=1)

contract = Stock('AAPL', 'SMART', 'USD')
bars = ib.reqHistoricalData(contract, '', '30 D', '1 hour', 'TRADES', True)
df = util.df(bars)
print(f"Got {len(df)} bars")
ib.disconnect()
```

### 4.2 Comparison Table

| Aspect | ibapi (Native) | ib_insync / ib_async |
|---|---|---|
| **Code complexity** | High (callbacks, threading) | Low (synchronous-looking) |
| **Lines of code** | ~3-5x more | Minimal |
| **Learning curve** | Steep | Gentle |
| **Threading model** | Manual thread management | asyncio (managed) |
| **Request/response** | Callback-based, manual reqId tracking | Blocking calls return data directly |
| **Contract handling** | Manual field population | Helper classes (Stock, Forex, etc.) |
| **Order tracking** | Manual state tracking via callbacks | Trade objects auto-update |
| **Performance** | Slightly lower latency (less overhead) | Negligible overhead for most use cases |
| **Official support** | Yes (IB supports it) | No (community maintained) |
| **Flexibility** | Full control over everything | Abstracts some edge cases |
| **Error handling** | Raw error codes in callback | Error events + exceptions |
| **Pandas integration** | Manual conversion | Built-in util.df() |
| **Jupyter support** | Poor | Excellent (util.startLoop()) |
| **Maintenance** | Updated by IB with TWS releases | ib_async actively maintained |

### 4.3 When to Use Which

**Use ibapi when:**
- Ultra-low latency matters (milliseconds count)
- You need full control over threading/async
- You need official IB support
- Building a complex multi-connection system
- You want zero third-party dependencies

**Use ib_insync/ib_async when:**
- Rapid development / prototyping
- Simpler codebase is priority
- Working in Jupyter notebooks
- Standard trading bot scenarios
- You want pandas integration out of the box
- Multi-portfolio management (your use case)

**Recommendation for trading bots**: Use `ib_async` (the maintained fork). The code simplicity advantage is massive with negligible performance cost.

---

## 5. Contracts

### 5.1 Contract Types

Every request requires a Contract object specifying what instrument you want.

**ibapi:**
```python
from ibapi.contract import Contract

# Stock
contract = Contract()
contract.symbol = 'AAPL'
contract.secType = 'STK'
contract.exchange = 'SMART'
contract.currency = 'USD'
contract.primaryExchange = 'NASDAQ'  # disambiguate for SMART routing

# Forex
contract = Contract()
contract.symbol = 'EUR'
contract.secType = 'CASH'
contract.exchange = 'IDEALPRO'
contract.currency = 'USD'

# Futures
contract = Contract()
contract.symbol = 'ES'
contract.secType = 'FUT'
contract.exchange = 'CME'
contract.lastTradeDateOrContractMonth = '202512'  # YYYYMM or YYYYMMDD
contract.currency = 'USD'

# Continuous Futures
contract = Contract()
contract.symbol = 'ES'
contract.secType = 'CONTFUT'
contract.exchange = 'CME'

# Options
contract = Contract()
contract.symbol = 'AAPL'
contract.secType = 'OPT'
contract.exchange = 'SMART'
contract.lastTradeDateOrContractMonth = '20250321'
contract.strike = 200
contract.right = 'C'  # 'C' for Call, 'P' for Put
contract.multiplier = '100'
contract.currency = 'USD'

# CFD
contract = Contract()
contract.symbol = 'IBUS30'
contract.secType = 'CFD'
contract.exchange = 'SMART'
contract.currency = 'USD'

# Bond
contract = Contract()
contract.secIdType = 'ISIN'
contract.secId = 'US03076KAA60'
contract.exchange = 'SMART'

# Crypto
contract = Contract()
contract.symbol = 'BTC'
contract.secType = 'CRYPTO'
contract.exchange = 'PAXOS'
contract.currency = 'USD'

# Index
contract = Contract()
contract.symbol = 'SPX'
contract.secType = 'IND'
contract.exchange = 'CBOE'
contract.currency = 'USD'

# By ConId (most reliable)
contract = Contract()
contract.conId = 265598  # AAPL
contract.exchange = 'SMART'
```

**ib_insync (convenience classes):**
```python
stock = Stock('AAPL', 'SMART', 'USD')
stock_specific = Stock('AAPL', 'SMART', 'USD', primaryExchange='NASDAQ')
forex = Forex('EURUSD')
future = Future('ES', '202512', 'CME')
cont_future = ContFuture('ES', 'CME')
option = Option('AAPL', '20250321', 200, 'C', 'SMART')
cfd = CFD('IBUS30')
bond = Bond(secIdType='ISIN', secId='US03076KAA60')
crypto = Crypto('BTC', 'PAXOS', 'USD')
index = Index('SPX', 'CBOE')
by_conid = Contract(conId=265598, exchange='SMART')
```

### 5.2 Contract Qualification

Always qualify contracts before using them for data/orders:

```python
# ib_insync
contracts = ib.qualifyContracts(stock)
# Fills in conId, primaryExchange, tradingClass, etc.
# Returns list of successfully qualified contracts

# ibapi — use reqContractDetails
app.reqContractDetails(1, contract)
# Receive in contractDetails callback
```

**Timeout guard** — default `RequestTimeout=0` means infinite wait. During secdefil downtime (error 2157), `qualifyContracts()` will block forever. Use a scoped override:

```python
saved = ib.RequestTimeout
ib.RequestTimeout = 10
try:
    qualified = ib.qualifyContracts(contract)
except TimeoutError:
    qualified = []
finally:
    ib.RequestTimeout = saved
```

### 5.3 Exchanges

| Exchange | Description | Usage |
|---|---|---|
| SMART | IB Smart Routing (auto-routes) | Default for US stocks |
| ISLAND | NASDAQ | US stocks (IB Gateway may need ISLAND instead of NASDAQ) |
| NYSE | New York Stock Exchange | US stocks |
| ARCA | NYSE Arca | US stocks, ETFs |
| BATS | Cboe BZX | US stocks |
| IDEALPRO | IB Forex ECN | Forex (large lot) |
| CME | Chicago Mercantile Exchange | US futures |
| CBOT | Chicago Board of Trade | US futures (grains, bonds) |
| NYMEX | NY Mercantile Exchange | Energy futures |
| COMEX | Commodity Exchange | Metals futures |
| GLOBEX | CME Globex (electronic) | ES, NQ, etc. |
| CBOE | Chicago Board Options Exchange | Options, VIX |
| PAXOS | Paxos | Crypto |
| IBKRATS | IB internal ATS | Dark pool |

**Important**: When using IB Gateway, NASDAQ exchange may cause errors. Use ISLAND instead.

### 5.4 Combo/Spread Contracts

```python
# ib_insync
from ib_insync import *

# Stock spread (pairs trade)
contract = Contract()
contract.symbol = 'SPY'
contract.secType = 'BAG'
contract.exchange = 'SMART'
contract.currency = 'USD'

leg1 = ComboLeg()
leg1.conId = spy_conid
leg1.ratio = 1
leg1.action = 'BUY'
leg1.exchange = 'SMART'

leg2 = ComboLeg()
leg2.conId = qqq_conid
leg2.ratio = 1
leg2.action = 'SELL'
leg2.exchange = 'SMART'

contract.comboLegs = [leg1, leg2]
```

---

## 6. Market Data

### 6.1 Market Data Types

Set before requesting data:

```python
# ibapi
app.reqMarketDataType(1)  # 1=Live (default), 2=Frozen, 3=Delayed, 4=Delayed_Frozen

# ib_insync
ib.reqMarketDataType(3)  # Switch to delayed if no live subscription
```

| Type | Value | Description |
|---|---|---|
| REALTIME | 1 | Live streaming (requires subscription) |
| FROZEN | 2 | Last available price when market closed |
| DELAYED | 3 | 15-20 min delayed (free, no subscription needed) |
| DELAYED_FROZEN | 4 | Delayed + frozen combination |

### 6.2 Streaming Market Data (reqMktData)

**ib_insync:**
```python
contract = Stock('AAPL', 'SMART', 'USD')
ib.qualifyContracts(contract)

ticker = ib.reqMktData(contract, '233,236', False, False)

# Wait for data to populate
ib.sleep(2)

# Access live data
print(f"Bid: {ticker.bid}")
print(f"Ask: {ticker.ask}")
print(f"Last: {ticker.last}")
print(f"Volume: {ticker.volume}")
print(f"High: {ticker.high}")
print(f"Low: {ticker.low}")
print(f"Close: {ticker.close}")
print(f"VWAP: {ticker.vwap}")
print(f"Mark: {ticker.markPrice}")

# Snapshot (one-time, blocking)
tickers = ib.reqTickers(contract1, contract2, contract3)

# Cancel
ib.cancelMktData(contract)
```

**ibapi:**
```python
# reqMktData(reqId, contract, genericTickList, snapshot, regulatorySnapshot, mktDataOptions)
app.reqMktData(1, contract, '233,236', False, False, [])

# Callbacks:
def tickPrice(self, reqId, tickType, price, attrib):
    # tickType: 1=BID, 2=ASK, 4=LAST, 6=HIGH, 7=LOW, 9=CLOSE, 14=OPEN
    pass

def tickSize(self, reqId, tickType, size):
    # tickType: 0=BID_SIZE, 3=ASK_SIZE, 5=LAST_SIZE, 8=VOLUME
    pass

# Cancel
app.cancelMktData(1)
```

### 6.3 Historical Data (reqHistoricalData)

**Valid Bar Sizes:**
`1 secs`, `5 secs`, `10 secs`, `15 secs`, `30 secs`, `1 min`, `2 mins`, `3 mins`, `5 mins`, `10 mins`, `15 mins`, `20 mins`, `30 mins`, `1 hour`, `2 hours`, `3 hours`, `4 hours`, `8 hours`, `1 day`, `1 week`, `1 month`

**Valid Duration Strings:**
| Unit | Format | Max |
|---|---|---|
| Seconds | `S` | `86400 S` (1 day) |
| Days | `D` | `365 D` |
| Weeks | `W` | `52 W` |
| Months | `M` | `12 M` |
| Years | `Y` | `1 Y` |

**whatToShow Values:**
| Value | Description | Available For |
|---|---|---|
| TRADES | Trade data | Stocks, Futures, Options |
| MIDPOINT | Bid/ask midpoint | All |
| BID | Bid prices | All |
| ASK | Ask prices | All |
| BID_ASK | Bid/ask (counts as 2 requests) | All |
| ADJUSTED_LAST | Split/dividend adjusted | Stocks |
| HISTORICAL_VOLATILITY | Historical vol | Stocks, Indices |
| OPTION_IMPLIED_VOLATILITY | Implied vol | Stocks, Indices |
| YIELD | Yield | Bonds |
| SCHEDULE | Trading schedule only | All (1 day bars only) |
| AGGTRADES | Aggregated trades | Crypto only |
| FEE_RATE | Short borrow fee rate | Stocks |
| YIELD_BID | Bid yield | Corporate bonds |
| YIELD_ASK | Ask yield | Corporate bonds |
| YIELD_BID_ASK | Bid/ask yield | Corporate bonds |
| YIELD_LAST | Last yield | Corporate bonds |

**Data Availability by Product Type:**

| Product | TRADES | MIDPOINT | BID | ASK | BID_ASK | HIST_VOL | IV | YIELD_* | SCHEDULE | AGGTRADES |
|---|---|---|---|---|---|---|---|---|---|---|
| Stocks | Y | Y | Y | Y | Y | Y | Y | N | Y | N |
| Forex | N | Y | Y | Y | Y | N | N | N | Y | N |
| Futures | Y | Y | Y | Y | Y | N | N | N | Y | N |
| Options | Y | Y | Y | Y | Y | N | N | N | N | N |
| ETFs | Y | Y | Y | Y | Y | Y | Y | N | Y | N |
| Indices | Y | N | N | N | N | Y | Y | N | Y | N |
| Bonds | Y | Y | Y | Y | Y | N | N | Y | Y | N |
| CFDs | N | Y | Y | Y | Y | N | N | N | Y | N |
| Crypto | Y | Y | Y | Y | Y | N | N | N | Y | Y |
| Funds | N | Y | Y | Y | Y | N | N | N | Y | N |
| Metals | Y | Y | Y | Y | Y | N | N | N | Y | N |
| Warrants | Y | Y | Y | Y | Y | N | N | N | Y | N |
| FOPs | Y | Y | Y | Y | Y | N | N | N | N | N |

**Notes**: TRADES adjusted for splits (not dividends). ADJUSTED_LAST adjusted for splits AND dividends (TWS 967+). SCHEDULE returns only trading schedule, no OHLCV, only 1 day bars (API 10.12+). AGGTRADES only for Crypto.

**ib_insync:**
```python
bars = ib.reqHistoricalData(
    contract,
    endDateTime='',           # '' = current time
    durationStr='30 D',       # how far back
    barSizeSetting='1 hour',  # bar granularity
    whatToShow='TRADES',
    useRTH=True,              # Regular Trading Hours only
    formatDate=1,             # 1=yyyyMMdd HH:mm:ss, 2=epoch
    keepUpToDate=False         # True = subscribe to live updates
)

df = util.df(bars)
# Columns: date, open, high, low, close, volume, average, barCount
```

**ibapi:**
```python
app.reqHistoricalData(
    reqId=1,
    contract=contract,
    endDateTime='',
    durationStr='30 D',
    barSizeSetting='1 hour',
    whatToShow='TRADES',
    useRTH=1,
    formatDate=1,
    keepUpToDate=False,
    chartOptions=[]
)

def historicalData(self, reqId, bar):
    # bar.date, bar.open, bar.high, bar.low, bar.close, bar.volume,
    # bar.wap, bar.barCount
    pass

def historicalDataEnd(self, reqId, start, end):
    pass

# If keepUpToDate=True:
def historicalDataUpdate(self, reqId, bar):
    # Live partial bar updates
    pass
```

### 6.4 Pacing Violations & Rate Limits

**Historical Data:**
- No identical requests within **15 seconds**
- Max **6 requests** for same contract/exchange/tick type within **2 seconds**
- Max **60 requests** in any **10-minute period**
- BID_ASK counts as **2 requests**
- For bars >= 1 min, pacing has been relaxed (but still be careful)
- For bars < 30 sec, data older than 6 months unavailable

**Market Data Lines:**
- Default: **100 concurrent streaming lines**
- Can purchase Quote Booster packs for more
- Real-time bars count against this limit
- Each reqMktData = 1 line, each reqMktDepth = 1 line

**Order Efficiency Ratio (OER):**
- IB monitors ratio of orders submitted vs executed
- Excessive unexecuted orders may trigger restrictions
- Affects high-frequency order modification strategies

### 6.5 Real-Time Bars

Only 5-second bars available via API:

```python
# ib_insync
bars = ib.reqRealTimeBars(contract, 5, 'TRADES', useRTH=False)
# bars is a RealTimeBarList that auto-updates

bars.updateEvent += lambda bars, hasNewBar: print(bars[-1])

# ibapi
app.reqRealTimeBars(1, contract, 5, 'TRADES', False, [])
# barSize param must be 5

def realtimeBar(self, reqId, time, open_, high, low, close, volume, wap, count):
    pass
```

### 6.6 Tick-by-Tick Data

```python
# ib_insync
ticker = ib.reqTickByTickData(contract, 'AllLast')
# tickTypes: 'Last', 'AllLast', 'BidAsk', 'MidPoint'

# ibapi
app.reqTickByTickData(1, contract, 'AllLast', 0, False)

def tickByTickAllLast(self, reqId, tickType, time, price, size,
                       tickAttribLast, exchange, specialConditions):
    pass

def tickByTickBidAsk(self, reqId, time, bidPrice, askPrice,
                      bidSize, askSize, tickAttribBidAsk):
    pass
```

### 6.7 Market Depth (Level 2)

```python
# ib_insync
ticker = ib.reqMktDepth(contract, numRows=5, isSmartDepth=True)
# Access: ticker.domBids (list of DOMLevel), ticker.domAsks

# ibapi
app.reqMktDepth(1, contract, 5, True, [])

def updateMktDepth(self, reqId, position, operation, side, price, size):
    # operation: 0=insert, 1=update, 2=delete
    # side: 0=ask, 1=bid
    pass
```

---

## 7. Orders

### 7.1 Basic Order Types

**ib_insync helper classes:**
```python
# Market Order
order = MarketOrder('BUY', 100)

# Limit Order
order = LimitOrder('BUY', 100, 150.00)

# Stop Order
order = StopOrder('SELL', 100, 140.00)

# Stop Limit
order = Order()
order.action = 'SELL'
order.totalQuantity = 100
order.orderType = 'STP LMT'
order.lmtPrice = 139.50
order.auxPrice = 140.00  # trigger/stop price
```

**ibapi Order object:**
```python
from ibapi.order import Order

order = Order()
order.action = 'BUY'         # 'BUY' or 'SELL'
order.totalQuantity = 100     # number of shares/contracts
order.orderType = 'LMT'      # order type string
order.lmtPrice = 150.00      # limit price
order.auxPrice = 0.0          # stop price (for STP orders)
order.tif = 'GTC'             # time in force
order.outsideRth = True       # allow outside regular hours
order.transmit = True         # transmit immediately
```

### 7.2 Order Type Strings

| orderType | Description | Key Fields |
|---|---|---|
| `MKT` | Market | — |
| `LMT` | Limit | lmtPrice |
| `STP` | Stop | auxPrice (trigger) |
| `STP LMT` | Stop Limit | auxPrice (trigger), lmtPrice |
| `TRAIL` | Trailing Stop | auxPrice (trail amount) OR trailingPercent |
| `TRAIL LIMIT` | Trailing Stop Limit | auxPrice (trail), lmtPriceOffset |
| `MOC` | Market on Close | — |
| `LOC` | Limit on Close | lmtPrice |
| `MOO` | Market on Open | tif='OPG' |
| `LOO` | Limit on Open | lmtPrice, tif='OPG' |
| `MIT` | Market if Touched | auxPrice (trigger) |
| `LIT` | Limit if Touched | auxPrice (trigger), lmtPrice |
| `MKT PRT` | Market to Limit | — (fills at market, rest becomes limit) |
| `REL` | Relative/Pegged | auxPrice (offset) |
| `MIDPRICE` | Midprice | lmtPrice (price cap) |
| `ADAPTIVE` | IB Adaptive Algo | algoStrategy='Adaptive' |
| `SNAP MKT` | Snap to Market | — |
| `SNAP MID` | Snap to Midpoint | — |
| `SNAP PRIM` | Snap to Primary | — |

### 7.3 Time in Force (TIF)

| TIF | Description |
|---|---|
| `DAY` | Good for the day (default) |
| `GTC` | Good 'til cancelled (max ~180 days) |
| `IOC` | Immediate or Cancel |
| `FOK` | Fill or Kill (all or nothing, immediately) |
| `GTD` | Good 'til date (use goodTillDate) |
| `OPG` | At the opening |
| `DTC` | Day 'til cancelled |
| `Minutes` | Valid for specified minutes |

### 7.4 Bracket Orders

```python
# ib_insync
bracket = ib.bracketOrder(
    action='BUY',
    quantity=100,
    limitPrice=150.00,
    takeProfitPrice=160.00,
    stopLossPrice=140.00
)
# Returns (parent, takeProfit, stopLoss)

for o in bracket:
    ib.placeOrder(contract, o)
```

**ibapi — Manual bracket:**
```python
# Parent order
parent = Order()
parent.orderId = app.nextOrderId
parent.action = 'BUY'
parent.totalQuantity = 100
parent.orderType = 'LMT'
parent.lmtPrice = 150.00
parent.transmit = False  # DON'T transmit yet

# Take profit
tp = Order()
tp.orderId = parent.orderId + 1
tp.action = 'SELL'
tp.totalQuantity = 100
tp.orderType = 'LMT'
tp.lmtPrice = 160.00
tp.parentId = parent.orderId
tp.transmit = False  # DON'T transmit yet

# Stop loss (LAST child → transmit=True triggers all)
sl = Order()
sl.orderId = parent.orderId + 2
sl.action = 'SELL'
sl.totalQuantity = 100
sl.orderType = 'STP'
sl.auxPrice = 140.00
sl.parentId = parent.orderId
sl.transmit = True  # This triggers transmission of ALL bracket orders

app.placeOrder(parent.orderId, contract, parent)
app.placeOrder(tp.orderId, contract, tp)
app.placeOrder(sl.orderId, contract, sl)
```

**CRITICAL**: Set `transmit=False` on parent and all children EXCEPT the last child. The last child's `transmit=True` sends the entire bracket atomically.

### 7.5 OCA (One Cancels All) Groups

```python
order1 = LimitOrder('BUY', 100, 148.00)
order1.ocaGroup = 'my_oca_group_1'
order1.ocaType = 1  # 1=Cancel with Block, 2=Reduce with Block, 3=Reduce without Block

order2 = LimitOrder('BUY', 100, 147.00)
order2.ocaGroup = 'my_oca_group_1'
order2.ocaType = 1
```

### 7.6 Conditional Orders

```python
from ibapi.order_condition import (
    PriceCondition, TimeCondition, MarginCondition,
    ExecutionCondition, VolumeCondition, PercentChangeCondition
)

order = Order()
order.action = 'BUY'
order.totalQuantity = 100
order.orderType = 'MKT'

# Price condition: trigger when SPY > 500
price_cond = PriceCondition()
price_cond.conId = 756733  # SPY conId
price_cond.exchange = 'SMART'
price_cond.isMore = True
price_cond.price = 500.0
price_cond.triggerMethod = 0  # 0=default, 1=double bid/ask, 2=last, 3=double last

# Time condition
time_cond = TimeCondition()
time_cond.isMore = True
time_cond.time = '20250301 10:00:00 US/Eastern'

order.conditions = [price_cond]
order.conditionsIgnoreRth = True   # Check conditions outside RTH
order.conditionsCancelOrder = False  # Cancel if condition not met
```

### 7.7 Algo Orders

```python
from ibapi.tag_value import TagValue

# Adaptive algo
order = Order()
order.action = 'BUY'
order.totalQuantity = 100
order.orderType = 'LMT'
order.lmtPrice = 150.00
order.algoStrategy = 'Adaptive'
order.algoParams = [TagValue('adaptivePriority', 'Normal')]
# adaptivePriority: 'Patient', 'Normal', 'Urgent'

# TWAP algo
order = Order()
order.action = 'BUY'
order.totalQuantity = 1000
order.orderType = 'LMT'
order.lmtPrice = 150.00
order.algoStrategy = 'Twap'
order.algoParams = [
    TagValue('strategyType', 'MarketTime'),
    TagValue('startTime', '09:30:00 US/Eastern'),
    TagValue('endTime', '16:00:00 US/Eastern'),
    TagValue('allowPastEndTime', '1')
]

# VWAP algo
order = Order()
order.action = 'BUY'
order.totalQuantity = 1000
order.orderType = 'LMT'
order.lmtPrice = 150.00
order.algoStrategy = 'Vwap'
order.algoParams = [
    TagValue('maxPctVol', '0.1'),
    TagValue('startTime', '09:30:00 US/Eastern'),
    TagValue('endTime', '16:00:00 US/Eastern'),
    TagValue('allowPastEndTime', '1'),
    TagValue('noTakeLiq', '1')
]

# Common IB algos: 'Adaptive', 'Twap', 'Vwap', 'ArrivalPx',
# 'DarkIce', 'AD' (Accumulate/Distribute), 'BalanceImpactRisk',
# 'MinImpact', 'PctVol', 'ClosePx', 'PctVolTm' (Time Variant),
# 'PctVolSz' (Size Variant), 'PctVolPx' (Price Variant)
```

**Complete IB Algo Reference:**

| algoStrategy | Name | Description | Key Params |
|---|---|---|---|
| `Adaptive` | Adaptive | Trades between the spread for better avg cost | `adaptivePriority`: Patient/Normal/Urgent |
| `ArrivalPx` | Arrival Price | Targets price at time of order submission | `maxPctVol`, `riskAversion`, `startTime`, `endTime`, `forceCompletion`, `allowPastEndTime` |
| `ClosePx` | Close Price | Targets closing price | `maxPctVol`, `riskAversion`, `startTime`, `forceCompletion` |
| `DarkIce` | Dark Ice | Hidden algo, works dark pools | `displaySize`, `startTime`, `endTime`, `allowPastEndTime` |
| `PctVol` | Pct of Volume | Trades as % of volume | `pctVol`, `startTime`, `endTime`, `noTakeLiq`, `monetaryValue` |
| `PctVolTm` | Time Variant PctVol | PctVol with time-varying rate | `pctVol`, `startTime`, `endTime`, `noTakeLiq`, `monetaryValue` |
| `PctVolSz` | Size Variant PctVol | PctVol with size-varying rate | `pctVol`, `startTime`, `endTime`, `noTakeLiq`, `monetaryValue` |
| `PctVolPx` | Price Variant PctVol | PctVol with price-varying rate | `pctVol`, `startTime`, `endTime`, `noTakeLiq`, `monetaryValue` |
| `Twap` | TWAP | Time-weighted average price | `strategyType`, `startTime`, `endTime`, `allowPastEndTime` |
| `Vwap` | VWAP | Volume-weighted average price | `maxPctVol`, `startTime`, `endTime`, `allowPastEndTime`, `noTakeLiq`, `speedUp` |
| `AD` | Accumulate/Distribute | Large orders in random increments | Complex — use TWS to configure |
| `MinImpact` | Minimize Impact | Options only, minimizes market impact | `maxPctVol` |
| `BalanceImpactRisk` | Balance Impact/Risk | Options only, balances impact vs risk | `maxPctVol`, `riskAversion` |

Also available: **Jefferies algos** (`JefferiesVWAP`, etc.) and **CSFB algos** for institutional accounts.

### 7.8 What-If Orders (Preview)

```python
# ib_insync
order = LimitOrder('BUY', 100, 150.00)
order.whatIf = True
trade = ib.placeOrder(contract, order)
# trade.orderState contains: initMarginBefore, initMarginChange,
# initMarginAfter, maintMarginBefore, maintMarginChange,
# commission, minCommission, maxCommission, etc.

# Or use the helper:
state = ib.whatIfOrder(contract, order)
```

### 7.9 Order Management

```python
# ib_insync — Track order status
trade = ib.placeOrder(contract, order)
print(trade.orderStatus.status)  # PendingSubmit, Submitted, Filled, etc.
print(trade.orderStatus.filled)
print(trade.orderStatus.remaining)
print(trade.orderStatus.avgFillPrice)
print(trade.fills)  # list of Fill objects
print(trade.log)    # list of TradeLogEntry

# Wait for fill
while not trade.isDone():
    ib.waitOnUpdate()

# Modify order
order.lmtPrice = 151.00
trade = ib.placeOrder(contract, order)  # same orderId = modify

# Cancel
ib.cancelOrder(order)
```

---

## 8. Account & Portfolio

### 8.1 Account Summary

```python
# ib_insync
summary = ib.accountSummary()
# Returns list of AccountValue(account, tag, value, currency, modelCode)

# Filter specific tags
for av in summary:
    if av.tag in ('NetLiquidation', 'TotalCashValue', 'BuyingPower'):
        print(f"{av.tag}: {av.value} {av.currency}")
```

**Available Tags (subset):**
`AccountType`, `NetLiquidation`, `TotalCashValue`, `SettledCash`, `AccruedCash`, `BuyingPower`, `EquityWithLoanValue`, `PreviousDayEquityWithLoanValue`, `GrossPositionValue`, `RegTEquity`, `RegTMargin`, `SMA`, `InitMarginReq`, `MaintMarginReq`, `AvailableFunds`, `ExcessLiquidity`, `Cushion`, `FullInitMarginReq`, `FullMaintMarginReq`, `FullAvailableFunds`, `FullExcessLiquidity`, `LookAheadInitMarginReq`, `LookAheadMaintMarginReq`, `LookAheadAvailableFunds`, `LookAheadExcessLiquidity`, `HighestSeverity`, `DayTradesRemaining`, `Leverage`

### 8.2 Account Updates

```python
# ib_insync
values = ib.accountValues()
# Returns list of AccountValue

# ibapi
app.reqAccountUpdates(True, 'DU123456')  # True=subscribe, account code
# Callbacks:
# updateAccountValue(key, val, currency, accountName)
# updatePortfolio(contract, position, marketPrice, marketValue,
#                  averageCost, unrealizedPNL, realizedPNL, accountName)
# accountDownloadEnd(accountName)

# Cancel:
app.reqAccountUpdates(False, 'DU123456')
```

**Important**: Only ONE account can be subscribed at a time via reqAccountUpdates. For multiple accounts, use reqPositions or reqAccountUpdatesMulti.

### 8.3 Positions

```python
# ib_insync
positions = ib.positions()
# Returns list of Position(account, contract, position, avgCost)

for p in positions:
    print(f"{p.contract.symbol}: {p.position} @ {p.avgCost}")

# ibapi
app.reqPositions()
def position(self, account, contract, position, avgCost):
    print(f"{contract.symbol}: {position} @ {avgCost}")
def positionEnd(self):
    print("All positions received")
```

### 8.4 PnL Tracking

```python
# ib_insync
# Account-level PnL
ib.reqPnL('DU123456', '')
ib.sleep(1)
pnl_list = ib.pnl()
# PnL(account, modelCode, dailyPnL, unrealizedPnL, realizedPnL)

# Per-position PnL
ib.reqPnLSingle('DU123456', '', conId=265598)
ib.sleep(1)
singles = ib.pnlSingle()
# PnLSingle(account, modelCode, conId, dailyPnL, unrealizedPnL, realizedPnL, position, value)

# ibapi
app.reqPnL(1, 'DU123456', '')
def pnl(self, reqId, dailyPnL, unrealizedPnL, realizedPnL):
    pass

app.reqPnLSingle(2, 'DU123456', '', 265598)
def pnlSingle(self, reqId, pos, dailyPnL, unrealizedPnL, realizedPnL, value):
    pass
```

---

## 9. Scanner

### 9.1 Scanner Parameters

```python
# Get all available scanner parameters (returns XML)
xml = ib.reqScannerParameters()  # ib_insync
# or
app.reqScannerParameters()  # ibapi → received in scannerParameters(xml) callback
```

### 9.2 Scanner Subscription

```python
# ib_insync
from ib_insync import ScannerSubscription

sub = ScannerSubscription(
    instrument='STK',
    locationCode='STK.US.MAJOR',
    scanCode='TOP_PERC_GAIN'
)
# Optional filters:
sub.abovePrice = 5.0
sub.belowPrice = 50.0
sub.aboveVolume = 100000
sub.marketCapAbove = 1e8

results = ib.reqScannerSubscription(sub)
# Returns ScanDataList of ScanData(rank, contractDetails, distance, benchmark, projection, legsStr)
```

**One-shot variant (recommended for periodic bot scans):**
`ib.reqScannerData(sub)` submits the subscription, waits for the first batch, cancels, and returns data in one call. No `cancelScannerSubscription()` needed. Preferred over streaming to avoid subscription leaks.

```python
results = ib.reqScannerData(sub)
symbols = [sd.contractDetails.contract.symbol for sd in results]
print(f"Top {len(symbols)} symbols: {symbols[:5]}")
```

**Common scanCodes:**
`TOP_PERC_GAIN`, `TOP_PERC_LOSE`, `MOST_ACTIVE`, `HOT_BY_VOLUME`, `HOT_BY_PRICE`, `TOP_OPEN_PERC_GAIN`, `TOP_OPEN_PERC_LOSE`, `HIGH_VS_13W_HL`, `LOW_VS_13W_HL`, `HIGH_VS_52W_HL`, `LOW_VS_52W_HL`, `TOP_TRADE_COUNT`, `TOP_TRADE_RATE`, `TOP_PRICE_RANGE`, `HOT_BY_PRICE_RANGE`, `TOP_VOLUME_RATE`, `HIGH_DIVIDEND_YIELD_IB`, `OPT_VOLUME_MOST_ACTIVE`, `OPT_OPEN_INTEREST_MOST_ACTIVE`

**locationCodes:**
`STK.US.MAJOR`, `STK.US`, `STK.US.MINOR`, `STK.EU`, `STK.AMEX`, `STK.NYSE`, `STK.NASDAQ`, `FUT.US`, `IND.US`, etc.

---

## 10. News

```python
# ib_insync

# Get available providers
providers = ib.reqNewsProviders()
# Returns list of NewsProvider(code, name)
# Common: 'BZ' (Benzinga), 'FLY' (Fly On The Wall), 'DJ' (Dow Jones)

# Historical headlines
headlines = ib.reqHistoricalNews(
    conId=265598,  # AAPL
    providerCodes='BZ+FLY',
    startDateTime='',
    endDateTime='',
    totalResults=10
)
# Returns list of HistoricalNews

# Full article
article = ib.reqNewsArticle('BZ', 'BZ$12345678')
# Returns NewsArticle(articleType, articleText)

# Live news feed
ib.reqNewsBulletins(allMsgs=True)
bulletins = ib.newsBulletins()

# Subscribe to news ticks (via reqMktData)
ticker = ib.reqMktData(contract, 'mdoff,292', False, False)
# 'mdoff' = no standard market data, just news
# Generic tick 292 = broad tape news
```

---

## 11. Options & Greeks

### 11.1 Option Chains

```python
# ib_insync
chains = ib.reqSecDefOptParams(
    underlyingSymbol='AAPL',
    futFopExchange='',
    underlyingSecType='STK',
    underlyingConId=265598  # get from qualifyContracts
)
# Returns list of OptionChain(exchange, underlyingConId, tradingClass,
#   multiplier, expirations, strikes)

for chain in chains:
    print(f"Exchange: {chain.exchange}")
    print(f"Expirations: {chain.expirations}")  # frozenset of 'YYYYMMDD'
    print(f"Strikes: {chain.strikes}")            # frozenset of floats
    print(f"Multiplier: {chain.multiplier}")
```

### 11.2 Greeks (via Market Data)

```python
# Greeks come automatically via reqMktData for options
option = Option('AAPL', '20250321', 200, 'C', 'SMART')
ib.qualifyContracts(option)

ticker = ib.reqMktData(option, '', False, False)
ib.sleep(2)

# Access Greeks from ticker
greeks = ticker.modelGreeks  # or ticker.lastGreeks, ticker.bidGreeks, ticker.askGreeks
if greeks:
    print(f"Delta: {greeks.delta}")
    print(f"Gamma: {greeks.gamma}")
    print(f"Theta: {greeks.theta}")
    print(f"Vega: {greeks.vega}")
    print(f"ImpliedVol: {greeks.impliedVol}")
    print(f"OptPrice: {greeks.optPrice}")
    print(f"UndPrice: {greeks.undPrice}")
```

### 11.3 Calculate IV & Option Price

```python
# ibapi
app.calculateImpliedVolatility(1, option_contract, optionPrice=5.50, underPrice=200.00, [])
# Response: tickOptionComputation callback with tickType 53 (MODEL_OPTION)

app.calculateOptionPrice(2, option_contract, volatility=0.25, underPrice=200.00, [])
# Response: tickOptionComputation callback with tickType 53

# ib_insync
iv = ib.calculateImpliedVolatility(option, optionPrice=5.50, underPrice=200.00)
price = ib.calculateOptionPrice(option, volatility=0.25, underPrice=200.00)
```

### 11.4 Exercise Options

```python
# ibapi
app.exerciseOptions(
    reqId=1,
    contract=option_contract,
    exerciseAction=1,     # 1=exercise, 2=lapse
    exerciseQuantity=1,   # number of contracts
    account='DU123456',
    override=0            # 0=no override, 1=override (exercise out of money)
)
```

---

## 12. Advanced Features

### 12.1 Financial Advisor (FA) Accounts

```python
# FA Methods for order allocation
order.faGroup = 'MyGroup'       # FA group name
order.faMethod = 'EqualQuantity'  # allocation method
order.faPercentage = ''

# FA Allocation Methods:
# 'EqualQuantity' — equal shares across accounts
# 'NetLiq' — proportional to net liquidation
# 'AvailableEquity' — proportional to available equity
# 'PctChange' — based on percentage

# List managed accounts
accounts = ib.managedAccounts()  # ib_insync
```

### 12.2 Fundamental Data

```python
# ibapi
app.reqFundamentalData(1, contract, 'ReportSnapshot', [])
# reportType: 'ReportSnapshot', 'ReportsFinSummary', 'ReportRatios',
#             'ReportsFinStatements', 'RESC' (analyst estimates)

# ib_insync
data = ib.reqFundamentalData(contract, 'ReportSnapshot')
# Returns XML string
```

### 12.3 Matching Symbols

```python
# Search for symbols
matches = ib.reqMatchingSymbols('AAPL')
# Returns list of ContractDescription

# ibapi
app.reqMatchingSymbols(1, 'AAPL')
def symbolSamples(self, reqId, contractDescriptions):
    for desc in contractDescriptions:
        print(f"{desc.contract.symbol} ({desc.contract.secType})")
```

### 12.4 Market Rules (Price Increments)

```python
# Get marketRuleIds from contractDetails first
details = ib.reqContractDetails(contract)
rule_ids = details[0].marketRuleIds  # comma-separated string

# Then get the rule
rules = ib.reqMarketRule(int(rule_ids.split(',')[0]))
# Returns list of PriceIncrement(lowEdge, increment)
```

### 12.5 Smart Components

```python
# Get smart routing details
components = ib.reqSmartComponents(1, 'a6')  # bboExchange from tickReqParams
# Returns list of SmartComponent(bitNumber, exchange, exchangeLetter)
```

---

## 13. Error Handling & Codes

### 13.1 Error Categories

**System Messages (informational, NOT errors):**
| Code | Message | Action |
|---|---|---|
| 2104 | Market data farm connection is OK | None (successful connection) |
| 2106 | HMDS data farm connection is OK | None (historical data ready) |
| 2108 | Market data farm connection is inactive | Wait for reconnect |
| 2158 | Sec-def data farm connection is OK | None (security definitions ready) |

**Connection Errors:**
| Code | Message | Action |
|---|---|---|
| 501 | Already connected | Disconnect first or reuse connection |
| 502 | Couldn't connect to TWS | Check TWS running, API enabled, port correct |
| 503 | TWS is out of date | Upgrade TWS |
| 504 | Not connected | Reconnect |
| 1100 | Connectivity between IB and TWS lost | Wait for 1101/1102 |
| 1101 | Connectivity restored, data lost | Resubscribe all market data |
| 1102 | Connectivity restored, data maintained | Resume normally |
| 1300 | Socket port reset, connection dropped | Reconnect on new port |

**Warning Messages (NOT errors):**
| Code | Message | Action |
|---|---|---|
| 2100 | New account data requested, previous unsubscribed | Expected if switching accounts |
| 2101 | Unable to subscribe, different client has subscription | Use different client or cancel other |
| 2102 | Unable to modify order, still processing | Wait and retry |
| 2103 | Market data farm disconnected | Wait for reconnect |
| 2104 | Market data farm connection is OK | None (successful) |
| 2105 | Historical data farm disconnected | Wait for reconnect |
| 2106 | Historical data farm connected | None (successful) |
| 2107 | Historical data farm inactive (on demand) | Normal — activates on request |
| 2108 | Market data farm inactive (on demand) | Normal — activates on request |
| 2109 | outsideRth ignored for this order type | Informational |
| 2110 | Connectivity broken, will restore automatically | Wait |
| 2137 | Cross Side Warning | Order flips position long↔short |
| 2157 | Sec-def data farm connection is broken/inactive | `qualifyContracts()` will hang or timeout; trigger re-qualification of failed contracts once 2158 received |
| 2158 | Sec-def data farm connection is OK | None (successful); after 2157: trigger re-qualification of failed contracts |
| 2168 | EtradeOnly not supported | Remove eTradeOnly attribute (TWS 983+) |
| 2169 | FirmQuoteOnly not supported | Remove firmQuoteOnly attribute (TWS 983+) |

**Market Data Errors:**
| Code | Message | Action |
|---|---|---|
| 100 | Max rate of messages/sec exceeded | Slow down (50 msg/s limit, may disconnect) |
| 101 | Max number of tickers reached | Reduce active subscriptions |
| 102 | Duplicate ticker ID | Use unique reqId |
| 162 | Historical market data error | Check request params, pacing |
| 165 | Historical query: no items retrieved | No data for that request |
| 166 | HMDS expired contract violation | No historical data for expired contract |
| 200 | No security definition found | Check contract specification |
| 300 | Can't find EId with ticker ID | Ticker not subscribed |
| 309 | Max 3 market depth requests reached | Cancel existing depth subscriptions |
| 354 | Not subscribed to requested market data | Subscribe or use delayed data (type 3) |
| 366 | No historical data query found | Wrong request or already cancelled |

**Order Errors:**
| Code | Message | Action |
|---|---|---|
| 103 | Duplicate order ID | Use next valid ID |
| 104 | Can't modify filled order | Order already filled |
| 105 | Modify doesn't match original | Order params changed too much |
| 107 | Cannot transmit incomplete order | Missing required field |
| 109 | Price outside range (precautionary settings) | Adjust price or TWS settings |
| 110 | Price doesn't conform to min tick | Check minTick from contractDetails |
| 111 | TIF incompatible with order type | Check TIF/orderType combo |
| 113 | MOC/LOC must use TIF=DAY | Change TIF to DAY |
| 133 | Submit new order failed | Check all order params |
| 134 | Modify order failed | Check modification params |
| 135 | Can't find order with ID | Order may have been cancelled/filled |
| 136 | Order cannot be cancelled | Already terminal state |
| 140 | Size value should be integer | Fix totalQuantity type |
| 146 | Invalid trigger method | Use valid trigger (0-8) |
| 154 | Cannot transmit for halted security | Wait for halt to lift |
| 161 | Cancel attempted when not cancellable | Order already terminal |
| 201 | Order rejected | Check params, margin, contract |
| 202 | Order cancelled | Expected if you cancelled |
| 203 | Security not available for this account | Trading restrictions |
| 326 | ClientId already in use | Use different clientId |
| 329 | Cannot change to new order type | Certain modifications not allowed |
| 388 | Order size smaller than minimum | Increase quantity |
| 10147 | OrderId already in use | Increment orderId |
| 10148 | Order couldn't be sent | Check connection/params |

### 13.2 Error Handling Pattern

**ibapi:**
```python
def error(self, reqId, errorCode, errorString, advancedOrderReject=""):
    # System messages (not errors)
    if errorCode in (2104, 2106, 2158):
        return  # connection OK messages

    # Connection issues
    if errorCode == 1100:
        self.connected = False
        # Wait for reconnect
    elif errorCode in (1101, 1102):
        self.connected = True
        self.resubscribe_all()

    # Market data
    elif errorCode == 354:
        # No market data subscription — switch to delayed
        self.reqMarketDataType(3)

    # Order errors
    elif errorCode in (103, 10147):
        self.reqIds(-1)  # request new valid ID
    elif errorCode == 201:
        print(f"ORDER REJECTED: {errorString}")

    # Log everything else
    else:
        print(f"Error {reqId}: [{errorCode}] {errorString}")
```

**ib_insync:**
```python
def onError(reqId, errorCode, errorString, contract):
    if errorCode in (2104, 2106, 2158):
        return  # informational
    print(f"Error {reqId}: [{errorCode}] {errorString}")
    if contract:
        print(f"  Contract: {contract}")

ib.errorEvent += onError
```

### 13.3 Common Pitfalls

1. **Not waiting for `nextValidId`** before placing orders
2. **Using `time.sleep()`** instead of `ib.sleep()` in ib_insync (blocks event loop!)
3. **Duplicate clientId** — each connection needs unique ID
4. **Not qualifying contracts** before requesting data/placing orders
5. **NASDAQ vs ISLAND** — IB Gateway needs ISLAND, TWS accepts both
6. **Order transmit flag** — forgetting `transmit=False` on bracket parents
7. **Pacing violations** — requesting historical data too fast
8. **Max market data lines** — too many concurrent streaming subscriptions
9. **ETradeOnly/FirmQuoteOnly error (2168/2169)** — These attributes are deprecated in TWS 983+. Remove them from your Order object or update ibapi.
10. **Paper trading delayed fills** — paper account simulates with delays, not real-time execution
11. **Not handling reconnection** — daily server reset disconnects everyone (~23:45-00:45 ET)
12. **Date format** — historical data endDateTime format must be exact: `'YYYYMMDD HH:MM:SS'` or `''` for now
13. **Flask/Django with ib_insync** — These sync frameworks are incompatible with asyncio. Use Quart/FastAPI instead.
14. **reqAccountUpdates single account** — Only ONE subscription at a time. Use reqPositions for multi-account.
15. **Futures settlement price** — Daily bar close for futures may be the settlement price, not the last trade.
16. **Max 50 messages/second** — Exceeding this (error 100) may cause TWS to disconnect your client.

---

## 14. Trading Bot Patterns

### 14.1 Production Connection Manager

```python
from ib_insync import *
import asyncio
import logging

log = logging.getLogger('bot')

class ConnectionManager:
    def __init__(self, host='127.0.0.1', port=4002, client_id=1):
        self.host = host
        self.port = port
        self.client_id = client_id
        self.ib = IB()
        self._setup_events()

    def _setup_events(self):
        self.ib.connectedEvent += self._on_connected
        self.ib.disconnectedEvent += self._on_disconnected
        self.ib.errorEvent += self._on_error

    def _on_connected(self):
        log.info("Connected to TWS/Gateway")

    def _on_disconnected(self):
        log.warning("Disconnected! Attempting reconnect...")
        self._reconnect()

    def _on_error(self, reqId, errorCode, errorString, contract):
        if errorCode in (2104, 2106, 2158):
            return
        if errorCode == 1100:
            log.warning("Connectivity lost to IB servers")
        elif errorCode in (1101, 1102):
            log.info("Connectivity restored")
        else:
            log.error(f"Error {reqId}: [{errorCode}] {errorString}")

    def _reconnect(self, max_attempts=10, delay=5):
        for attempt in range(max_attempts):
            try:
                self.ib.sleep(delay)
                if not self.ib.isConnected():
                    self.ib.connect(self.host, self.port, self.client_id)
                    log.info(f"Reconnected on attempt {attempt + 1}")
                    return True
            except Exception as e:
                log.error(f"Reconnect attempt {attempt + 1} failed: {e}")
        log.critical("Failed to reconnect after max attempts")
        return False

    def connect(self):
        self.ib.connect(self.host, self.port, self.client_id)
        return self.ib
```

### 14.2 Multi-Portfolio Position Tracker

```python
class PortfolioTracker:
    """Track positions across multiple portfolios/accounts."""

    def __init__(self, ib: IB, accounts: list):
        self.ib = ib
        self.accounts = accounts
        self.positions = {}  # {account: {symbol: Position}}

        ib.positionEvent += self._on_position

    def _on_position(self, position):
        acct = position.account
        sym = position.contract.symbol
        if acct not in self.positions:
            self.positions[acct] = {}
        if position.position == 0:
            self.positions[acct].pop(sym, None)
        else:
            self.positions[acct][sym] = position

    def refresh(self):
        """Snapshot all positions."""
        self.positions.clear()
        for p in self.ib.positions():
            self._on_position(p)

    def get_total_exposure(self, symbol):
        """Get total position across all accounts."""
        total = 0
        for acct_positions in self.positions.values():
            if symbol in acct_positions:
                total += acct_positions[symbol].position
        return total

    def get_account_positions(self, account):
        return self.positions.get(account, {})
```

### 14.3 Order State Machine

```python
from enum import Enum

class OrderState(Enum):
    CREATED = 'created'
    SUBMITTED = 'submitted'
    PARTIAL = 'partial'
    FILLED = 'filled'
    CANCELLED = 'cancelled'
    ERROR = 'error'

class ManagedOrder:
    def __init__(self, ib: IB, contract, order):
        self.ib = ib
        self.contract = contract
        self.order = order
        self.trade = None
        self.state = OrderState.CREATED
        self.fills = []

    def submit(self):
        self.trade = self.ib.placeOrder(self.contract, self.order)
        self.state = OrderState.SUBMITTED
        self.trade.filledEvent += self._on_filled
        self.trade.cancelledEvent += self._on_cancelled
        self.trade.statusEvent += self._on_status
        return self.trade

    def _on_status(self, trade):
        status = trade.orderStatus.status
        if status == 'Filled':
            self.state = OrderState.FILLED
        elif status in ('Cancelled', 'ApiCancelled'):
            self.state = OrderState.CANCELLED
        elif trade.orderStatus.filled > 0:
            self.state = OrderState.PARTIAL

    def _on_filled(self, trade, fill):
        self.fills.append(fill)
        self.state = OrderState.FILLED

    def _on_cancelled(self, trade):
        self.state = OrderState.CANCELLED

    def cancel(self):
        if self.trade and self.state == OrderState.SUBMITTED:
            self.ib.cancelOrder(self.order)

    def modify_price(self, new_price):
        self.order.lmtPrice = new_price
        self.trade = self.ib.placeOrder(self.contract, self.order)
```

### 14.4 Risk Management

```python
class RiskManager:
    def __init__(self, ib: IB, account: str, max_position_pct=0.05,
                 max_loss_pct=0.02, max_daily_loss=1000):
        self.ib = ib
        self.account = account
        self.max_position_pct = max_position_pct
        self.max_loss_pct = max_loss_pct
        self.max_daily_loss = max_daily_loss

    def get_nav(self):
        for av in self.ib.accountValues():
            if av.tag == 'NetLiquidation' and av.currency == 'USD':
                return float(av.value)
        return 0

    def get_daily_pnl(self):
        for p in self.ib.pnl():
            if p.account == self.account:
                return p.dailyPnL or 0
        return 0

    def check_order_allowed(self, contract, quantity, price):
        nav = self.get_nav()
        if nav == 0:
            return False, "Cannot determine NAV"

        # Check daily loss limit
        daily_pnl = self.get_daily_pnl()
        if daily_pnl < -self.max_daily_loss:
            return False, f"Daily loss limit reached: ${daily_pnl:.2f}"

        # Check position size
        order_value = abs(quantity * price)
        if order_value / nav > self.max_position_pct:
            return False, f"Position too large: {order_value/nav:.1%} > {self.max_position_pct:.1%}"

        # Use what-if to check margin
        order = LimitOrder('BUY' if quantity > 0 else 'SELL', abs(quantity), price)
        state = self.ib.whatIfOrder(contract, order)
        if state and float(state.initMarginChange or 0) > nav * 0.5:
            return False, "Margin requirement too high"

        return True, "OK"
```

### 14.5 Notification Pattern (Telegram Integration)

```python
import requests

class TelegramNotifier:
    def __init__(self, token, chat_id):
        self.token = token
        self.chat_id = chat_id
        self.base_url = f"https://api.telegram.org/bot{token}"

    def send(self, message):
        try:
            requests.post(f"{self.base_url}/sendMessage",
                         json={'chat_id': self.chat_id, 'text': message,
                               'parse_mode': 'HTML'}, timeout=5)
        except Exception:
            pass  # non-critical

    def setup_trade_alerts(self, ib: IB):
        def on_fill(trade, fill):
            msg = (f"<b>FILL</b>\n"
                   f"{trade.contract.symbol} {fill.execution.side} "
                   f"{fill.execution.shares}@{fill.execution.price}\n"
                   f"Account: {fill.execution.acctNumber}")
            self.send(msg)

        def on_error(reqId, code, msg, contract):
            if code not in (2104, 2106, 2158) and code < 2000:
                self.send(f"⚠️ Error [{code}]: {msg}")

        ib.execDetailsEvent += lambda trade, fill: on_fill(trade, fill)
        ib.errorEvent += on_error
```

### 14.6 Historical Data Downloader (Pacing-Aware)

```python
import time as _time
from collections import deque

class PacingAwareDownloader:
    """Downloads historical data respecting IB's rate limits."""

    def __init__(self, ib: IB):
        self.ib = ib
        self._request_times = deque(maxlen=60)

    def _wait_for_pacing(self):
        now = _time.time()
        # Remove requests older than 10 minutes
        while self._request_times and (now - self._request_times[0]) > 600:
            self._request_times.popleft()

        # If at limit, wait
        if len(self._request_times) >= 58:  # leave margin
            wait_time = 600 - (now - self._request_times[0]) + 1
            print(f"Pacing: waiting {wait_time:.0f}s")
            self.ib.sleep(wait_time)

        self._request_times.append(_time.time())

    def download(self, contract, duration='1 Y', bar_size='1 day',
                 what_to_show='TRADES'):
        self._wait_for_pacing()
        bars = self.ib.reqHistoricalData(
            contract, endDateTime='', durationStr=duration,
            barSizeSetting=bar_size, whatToShow=what_to_show,
            useRTH=True)
        return util.df(bars) if bars else None

    def download_chunks(self, contract, total_days=365, bar_size='1 min'):
        """Download large amounts by chunking to avoid timeouts."""
        import datetime
        all_bars = []
        end = datetime.datetime.now()
        chunk_days = 1 if '1 secs' in bar_size or '5 secs' in bar_size else 5

        remaining = total_days
        while remaining > 0:
            days = min(chunk_days, remaining)
            self._wait_for_pacing()
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime=end.strftime('%Y%m%d %H:%M:%S'),
                durationStr=f'{days} D',
                barSizeSetting=bar_size,
                whatToShow='TRADES', useRTH=False)

            if bars:
                all_bars = list(bars) + all_bars
                end = bars[0].date
            remaining -= days
            self.ib.sleep(1)  # small delay between chunks

        return util.df(all_bars) if all_bars else None
```

---

## Appendix A: Quick Reference — Duration/Bar Size Compatibility

| Bar Size | Max Duration |
|---|---|
| 1 secs | 1800 S |
| 5 secs | 3600 S |
| 10 secs | 14400 S |
| 15 secs | 14400 S |
| 30 secs | 28800 S |
| 1 min | 1 D |
| 2 mins | 2 D |
| 3 mins | 1 W |
| 5 mins | 1 W |
| 10 mins | 1 W |
| 15 mins | 2 W |
| 20 mins | 1 M |
| 30 mins | 1 M |
| 1 hour | 1 M |
| 2 hours | 1 M |
| 3 hours | 1 M |
| 4 hours | 1 M |
| 8 hours | 1 M |
| 1 day | 1 Y |
| 1 week | 1 Y |
| 1 month | 1 Y |

## Appendix B: Account Tags Quick Reference

| Tag | Description |
|---|---|
| NetLiquidation | Total portfolio value |
| TotalCashValue | Cash balance |
| SettledCash | Settled cash |
| BuyingPower | Available buying power |
| GrossPositionValue | Sum of absolute position values |
| InitMarginReq | Initial margin requirement |
| MaintMarginReq | Maintenance margin requirement |
| AvailableFunds | Available funds for new positions |
| ExcessLiquidity | Excess liquidity |
| Cushion | Excess liquidity / net liquidation |
| DayTradesRemaining | Pattern day trading remaining |
| Leverage | Current leverage |
| UnrealizedPnL | Total unrealized P&L |
| RealizedPnL | Total realized P&L |

## Appendix C: Install Commands

```bash
# Native ibapi (from IB website download, then):
cd /path/to/TWS_API/source/pythonclient
pip install .

# ib_insync (legacy, no longer maintained)
pip install ib_insync

# ib_async (recommended, actively maintained fork)
pip install ib_async

# Note: ib_insync/ib_async do NOT require ibapi to be installed
```

## Appendix D: Key URLs

- **Official TWS API Docs**: https://www.interactivebrokers.com/campus/ibkr-api-page/twsapi-doc/
- **Legacy API Docs (still useful)**: https://interactivebrokers.github.io/tws-api/
- **ib_insync Docs**: https://ib-insync.readthedocs.io/api.html
- **ib_async GitHub**: https://github.com/ib-api-reloaded/ib_async
- **ib_insync GitHub**: https://github.com/erdewit/ib_insync
- **Error Codes Reference**: https://interactivebrokers.github.io/tws-api/message_codes.html
- **Order Types Reference**: https://www.interactivebrokers.com/campus/ibkr-api-page/order-types/
- **Dmitry's TWS API FAQ**: https://dimon.ca/dmitrys-tws-api-faq/
