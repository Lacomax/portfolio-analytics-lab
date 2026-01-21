# IB Live - Free Testing Guide (Without Subscriptions)

## TL;DR

**Qué puedes testear GRATIS ahora**:
- ✅ **US Stocks** (14 símbolos con delayed data)
- ✅ **IB connectivity** (puerto 4002, paper account)
- ✅ **Bracket orders** (entry + SL + TP)
- ✅ **Trailing stops** (modify SL order)

**Qué NO puedes testear sin pagar**:
- ❌ **European stocks** (necesita LSE ~£4/mes)
- ❌ **Crypto** (necesita PAXOS + ZEROHASH ~$2/mes)
- ❌ **Real-time data** (delayed es gratis)

**Resultado**: Puedes **validar IB execution** con 14 US stocks sin pagar subscriptions.

---

## Símbolos con Data GRATIS en IBKR

### ✅ US Stocks (14 Símbolos - Delayed Data Gratuita)

Estos retornaron **60 bars** de historical data:

| Symbol | Name | Type | Data Source |
|--------|------|------|-------------|
| **SOXL** | Semiconductors 3x Bull | Leveraged ETF | IBKR delayed ✅ |
| **SOXS** | Semiconductors 3x Bear | Leveraged ETF | IBKR delayed ✅ |
| **LABU** | Biotech 3x Bull | Leveraged ETF | IBKR delayed ✅ |
| **LABD** | Biotech 3x Bear | Leveraged ETF | IBKR delayed ✅ |
| **TZA** | Russell 2000 3x Bear | Leveraged ETF | IBKR delayed ✅ |
| **HOOD** | Robinhood | Fintech | IBKR delayed ✅ |
| **SPCE** | Virgin Galactic | Space | IBKR delayed ✅ |
| **BBAI** | BigBear.ai | AI/Defense | IBKR delayed ✅ |
| **UPST** | Upstart | Fintech | IBKR delayed ✅ |
| **IONQ** | IonQ | Quantum | IBKR delayed ✅ |
| **RGTI** | Rigetti | Quantum | IBKR delayed ✅ |
| **QUBT** | Quantum Computing | Quantum | IBKR delayed ✅ |
| **QBTS** | D-Wave | Quantum | IBKR delayed ✅ |
| **ARQQ** | Arqit | Quantum | IBKR delayed ✅ |

**Delay**: 15-20 minutos (gratis)
**Suficiente para**: Testear IB connectivity + order execution ✅

---

### ❌ European Stocks (Necesitan Subscription)

Todos retornaron **0 bars** (Error 162):

| Symbol | Market | Subscription Needed | Cost |
|--------|--------|---------------------|------|
| BA.L | London (LSE) | LSE Level 1 | ~£4/month |
| HSBA.L | London (LSE) | LSE Level 1 | ~£4/month |
| RIO.L | London (LSE) | LSE Level 1 | ~£4/month |
| RR.L | London (LSE) | LSE Level 1 | ~£4/month |
| RWE.DE | Germany (XETRA) | Usually free | Try! |
| TEF.MC | Spain (BME) | BME Real-time | ~€2/month |
| BNP.PA | France (Euronext) | Euronext Level 1 | ~€2/month |
| ENEL.MI | Italy (Borsa) | Borsa Italiana | ~€2/month |

**Excepción**: RWE.DE (German) - A veces gratis, pero tus logs muestran 0 bars.

---

### ❌ Crypto (Necesitan Subscription)

| Symbol | Exchange | Subscription | Cost |
|--------|----------|--------------|------|
| BTC-USD, ETH-USD, LTC-USD | PAXOS | Paxos Crypto | ~$1/month |
| DOGE-USD, SOL-USD, etc. | ZEROHASH | Zero Hash Crypto | ~$1/month |

---

## 🧪 Plan de Testing SIN Subscriptions

### Fase 1: Testear IB Connectivity (Ahora - Gratis)

**Objetivo**: Validar que IB Gateway + paper_trader_ib_live funcionan

**Watchlist reducida** (solo US stocks con data):
```
SOXL, SOXS, LABU, LABD, TZA, HOOD, IONQ, RGTI, QUBT, QBTS, ARQQ
```

**Pasos**:

1. **Crear watchlist temporal**:

```bash
# Crear archivo de test
cat > test_watchlist_us_only.json << 'EOF'
{
  "validated_us_stocks_5m": [
    "SOXL", "SOXS", "LABU", "LABD", "TZA",
    "HOOD", "IONQ", "RGTI", "QUBT", "QBTS", "ARQQ"
  ],
  "validated_crypto_4h": [],
  "validated_european_4h": [],
  "validated_asian_1h": [],
  "validated_emerging_1h": []
}
EOF
```

2. **Modificar paper_trader_ib_live.py temporalmente**:

Necesito hacer que cargue solo estos 11 símbolos. ¿Quieres que modifique el código para tener un modo "--test-us-only"?

---

### Fase 2: Testear Order Execution (Dry-Run)

```bash
# Con watchlist US only
python paper_trader_ib_live.py --dry-run

# Expected logs:
# ✅ Retrieved 60 bars for SOXL
# ✅ Signal: SOXL LONG score=42
# ✅ DRY-RUN: Would place bracket order...
# ❌ (Sin European/crypto errors)
```

**Validas**:
- ✅ Data fetch funciona (US stocks)
- ✅ Señales se generan
- ✅ Bracket orders se calculan
- ✅ Sin errores Error 162 (solo US)

---

### Fase 3: Testear Real Orders (Paper Account)

```bash
# Quitar --dry-run
python paper_trader_ib_live.py

# Monitorear
tail -f logs/paper_trader_ib_live.log

# Expected:
# ✅ Placed bracket order: SOXL LONG...
# ✅ Order filled: SOXL @ $XX.XX
# ✅ SL order active: $YY.YY
# ✅ TP order active: $ZZ.ZZ
```

**Validas**:
- ✅ Bracket orders se ejecutan
- ✅ Fills recibidos
- ✅ Trailing stop modifications funcionan
- ✅ **IB execution working** ✅✅✅

---

## 🛠️ Modificación Necesaria

Para que ib_live funcione solo con US stocks (skip European/crypto sin subscription), necesito:

**Opción A: Modo --test-us-only** (Quick)

Añadir flag para cargar watchlist reducida:
```bash
python paper_trader_ib_live.py --test-us-only --dry-run
```

**Opción B: Skip automático si Error 162** (Smart)

Modificar para que:
- Intenta cada símbolo
- Si Error 162 → Skip (no error, solo info log)
- Solo tradea símbolos con data available

**¿Cuál prefieres?** Opción B es mejor (más automático).

---

## 💡 Recomendación: Implementar Skip Inteligente

Voy a modificar `_get_historical_data()` para:

```python
def _get_historical_data(self, symbol):
    bars = self.connector.get_historical_data(...)

    if not bars:
        # ANTES: logger.warning (genera ruido)
        # AHORA: logger.info + return None (silent skip)
        logger.info(f"{symbol}: No IBKR data available (skip trading)")
        return None

    return df
```

**Resultado**:
- ✅ US stocks con data → Tradea normalmente
- ℹ️ European sin data → Skip silenciosamente
- ℹ️ Crypto sin data → Skip silenciosamente
- **Sin errores ruidosos** en logs

¿Quieres que haga esta modificación?