# TODO: Mejoras Detección de Régimen

**Objetivo**: Régimen más preciso para filtrar entradas y ajustar estrategia  
**Estado**: Planificación  
**Fecha**: 2026-01-08  

---

## ✅ LO QUE YA TIENES IMPLEMENTADO

```
┌───────────────────┬─────────────────────────────────┬───────────────────────────────┐
│     Dimensión     │           Indicadores           │            Valores            │
├───────────────────┼─────────────────────────────────┼───────────────────────────────┤
│ Trend Regime      │ SPY, SMAs, Breadth (24 stocks)  │ BULL / BEAR / SIDEWAYS        │
├───────────────────┼─────────────────────────────────┼───────────────────────────────┤
│ Volatility Regime │ VIX (stocks), BTC ATR% (crypto) │ LOW / NORMAL / HIGH / EXTREME │
└───────────────────┴─────────────────────────────────┴───────────────────────────────┘

Trend:      SPY > SMA200 AND SMA50 > SMA200 AND Breadth > 60% = BULL
Volatility: VIX > 30 = NO TRADING, VIX 20-30 = Size × 50%
Crypto:     BTC ATR% > 6% = NO TRADING
```

**Estado**: ✅ Funcional, buena base

---

## ❌ PROBLEMA PRINCIPAL

Tus símbolos (IONQ, RGTI, MSTR, COIN) **NO siguen SPY**:

```
Escenario real:
- SPY en BULL (S&P 500 subiendo)
- SOXX en BEAR (semiconductors/quantum bajando)
- Tu bot: "SPY BULL → entrar LONG IONQ"
- Resultado: IONQ baja porque sigue SOXX, no SPY → pérdida
```

---

## 📊 RESUMEN DE MEJORAS (Prioridades actualizadas)

| # | Mejora | Impacto | Complejidad | Prioridad |
|---|--------|---------|-------------|-----------|
| 1 | **Régimen por sector** | 🔴 Alto | Media | **PRIMERO** |
| 2 | Detección de transiciones | 🟡 Medio | Baja | Segundo |
| 3 | Multi-timeframe | 🟢 Bajo | Media | Opcional |

**Nota**: Multi-timeframe baja prioridad porque ya tienes SMA200+SMA50 que captura tendencias largas.

---

## MEJORA 1: Régimen por Sector (PRIORIDAD ALTA)

### Problema
Tu régimen actual usa SPY para TODOS los símbolos, pero:
- **IONQ, RGTI, QBTS** → Siguen SOXX (semiconductors), no SPY
- **MSTR, COIN, HOOD** → Siguen BTC-USD, no SPY
- **LCID** → Sigue sector EV, no SPY

### Solución: Mapear símbolos a proxies de sector

```
┌─────────────────────────┬───────────┬────────────────────────────────────┐
│        Sector           │   Proxy   │             Símbolos               │
├─────────────────────────┼───────────┼────────────────────────────────────┤
│ Semiconductors/Quantum  │ SOXX      │ IONQ, RGTI, QBTS, ARQQ, QUBT,      │
│                         │           │ NVDA, AMD, SMCI                    │
├─────────────────────────┼───────────┼────────────────────────────────────┤
│ Crypto-related          │ BTC-USD   │ MSTR, COIN, HOOD, MARA, RIOT       │
├─────────────────────────┼───────────┼────────────────────────────────────┤
│ EV / Clean Energy       │ QCLN      │ LCID, RIVN, TSLA                   │
├─────────────────────────┼───────────┼────────────────────────────────────┤
│ Fintech                 │ XLF       │ AFRM, UPST, SOFI                   │
├─────────────────────────┼───────────┼────────────────────────────────────┤
│ Speculative / Meme      │ IWM       │ SOUN, KULR                         │
├─────────────────────────┼───────────┼────────────────────────────────────┤
│ General / Mega caps     │ SPY       │ AAPL, MSFT, GOOGL (si los añades)  │
├─────────────────────────┼───────────┼────────────────────────────────────┤
│ Crypto (directo)        │ BTC-USD   │ BTC-USD, ETH-USD, SOL-USD, etc.    │
└─────────────────────────┴───────────┴────────────────────────────────────┘
```

### Tasks

#### Task 1.1: Crear mapping de símbolos a sectores
```
Archivo: src/regime/sector_mapping.py (NUEVO)

SECTOR_MAP = {
    "semiconductors": {
        "proxy": "SOXX",
        "symbols": ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT", "NVDA", "AMD", "SMCI"]
    },
    "crypto_stocks": {
        "proxy": "BTC-USD",
        "symbols": ["MSTR", "COIN", "HOOD", "MARA", "RIOT", "CLSK"]
    },
    "ev_clean": {
        "proxy": "QCLN", 
        "symbols": ["LCID", "RIVN"]
    },
    "fintech": {
        "proxy": "XLF",
        "symbols": ["AFRM", "UPST", "SOFI"]
    },
    "speculative": {
        "proxy": "IWM",
        "symbols": ["SOUN", "KULR"]
    },
    "crypto_direct": {
        "proxy": "BTC-USD",
        "symbols": ["BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD", ...]
    }
}

def get_sector_proxy(symbol: str) -> str:
    """Devuelve el proxy de sector para un símbolo."""
    for sector, data in SECTOR_MAP.items():
        if symbol in data["symbols"]:
            return data["proxy"]
    return "SPY"  # Default fallback
```

#### Task 1.2: Calcular régimen POR SECTOR
```
Archivo: src/regime/market_regime.py (MODIFICAR)

AÑADIR función:

def get_sector_regime(proxy: str) -> str:
    """
    Calcula régimen para un proxy de sector.
    Usa misma lógica que SPY pero con el ETF del sector.
    """
    df = yf.Ticker(proxy).history(period="250d")
    
    sma50 = df['Close'].rolling(50).mean().iloc[-1]
    sma200 = df['Close'].rolling(200).mean().iloc[-1]
    current = df['Close'].iloc[-1]
    
    if current > sma200 and sma50 > sma200:
        return "BULL"
    elif current < sma200 and sma50 < sma200:
        return "BEAR"
    else:
        return "SIDEWAYS"

NOTA: Para BTC-USD no hay SMA200 confiable en todos los casos,
      considerar usar SMA50 + SMA100 en su lugar.
```

#### Task 1.3: Combinar régimen global + sector
```
Archivo: src/regime/market_regime.py (MODIFICAR)

NUEVA LÓGICA:

def get_combined_regime(symbol: str) -> dict:
    """
    Combina régimen global (SPY) con régimen de sector.
    """
    # Régimen global (ya existe)
    global_regime = get_trend_regime()  # Tu función actual
    
    # Régimen de sector (NUEVO)
    proxy = get_sector_proxy(symbol)
    sector_regime = get_sector_regime(proxy)
    
    # Combinar
    return {
        "global": global_regime,      # BULL/BEAR/SIDEWAYS
        "sector": sector_regime,      # BULL/BEAR/SIDEWAYS
        "proxy": proxy,               # "SOXX", "BTC-USD", etc.
        "can_long": can_go_long(global_regime, sector_regime),
        "can_short": can_go_short(global_regime, sector_regime),
        "size_multiplier": get_size_multiplier(global_regime, sector_regime)
    }

TABLA DE DECISIÓN:
┌────────┬────────┬──────────┬───────────┬────────────┐
│ Global │ Sector │ Can LONG │ Can SHORT │ Size Mult  │
├────────┼────────┼──────────┼───────────┼────────────┤
│ BULL   │ BULL   │ ✅ SÍ    │ ❌ NO     │ 100%       │
├────────┼────────┼──────────┼───────────┼────────────┤
│ BULL   │ BEAR   │ ❌ NO    │ ❌ NO     │ 0% (skip)  │
├────────┼────────┼──────────┼───────────┼────────────┤
│ BULL   │ SIDE   │ ⚠️ SÍ    │ ❌ NO     │ 50%        │
├────────┼────────┼──────────┼───────────┼────────────┤
│ BEAR   │ BEAR   │ ❌ NO    │ ✅ SÍ     │ 100%       │
├────────┼────────┼──────────┼───────────┼────────────┤
│ BEAR   │ BULL   │ ⚠️ SÍ    │ ❌ NO     │ 50%        │
├────────┼────────┼──────────┼───────────┼────────────┤
│ BEAR   │ SIDE   │ ❌ NO    │ ⚠️ SÍ     │ 50%        │
├────────┼────────┼──────────┼───────────┼────────────┤
│ SIDE   │ BULL   │ ✅ SÍ    │ ❌ NO     │ 70%        │
├────────┼────────┼──────────┼───────────┼────────────┤
│ SIDE   │ BEAR   │ ❌ NO    │ ✅ SÍ     │ 70%        │
├────────┼────────┼──────────┼───────────┼────────────┤
│ SIDE   │ SIDE   │ ⚠️ SÍ    │ ⚠️ SÍ     │ 50%        │
└────────┴────────┴──────────┴───────────┴────────────┘

REGLA CLAVE: Sector tiene VETO sobre global.
             Si sector está BEAR, no LONG aunque SPY esté BULL.
```

#### Task 1.4: Integrar en signal scoring
```
Archivo: src/signals/unified_scorer.py (MODIFICAR)

ANTES (actual):
def calculate_score(self, symbol):
    regime = get_trend_regime()  # Solo SPY
    if regime == "BEAR" and signal == "LONG":
        return 0  # Rechazar

DESPUÉS:
def calculate_score(self, symbol):
    combined = get_combined_regime(symbol)  # SPY + Sector
    
    if not combined["can_long"] and signal == "LONG":
        return 0
    if not combined["can_short"] and signal == "SHORT":
        return 0
    
    # Ajustar score final por size_multiplier
    final_score = base_score * combined["size_multiplier"]
    return final_score
```

#### Task 1.5: Actualizar logging
```
MODIFICAR print_regime_status() para mostrar:

📊 RÉGIMEN ACTUAL
┌─────────────┬──────────┐
│ Global (SPY)│ BULL     │
├─────────────┼──────────┤
│ SOXX (semi) │ SIDEWAYS │
│ BTC (crypto)│ BULL     │
│ QCLN (ev)   │ BEAR     │
│ XLF (fin)   │ BULL     │
└─────────────┴──────────┘

Comandos:
python -c "from src.regime.market_regime import print_regime_status; print_regime_status()"
python paper_trader_v2.py --regime
```

#### Task 1.6: Backtest comparativo
```
VALIDACIÓN:

1. Backtest con régimen actual (solo SPY)
2. Backtest con régimen combinado (SPY + sector)
3. Comparar en símbolos que MÁS divergen de SPY:
   - IONQ, RGTI (quantum)
   - MSTR, COIN (crypto)

MÉTRICAS:
- Win rate
- Trades filtrados correctamente
- Drawdown evitado

CRITERIO ÉXITO:
- Reducir trades perdedores en >10%
- O reducir max drawdown en >15%
```

---

## MEJORA 2: Detección de Transiciones (PRIORIDAD MEDIA)

### Problema
Tu régimen actual dice BULL/BEAR/SIDEWAYS, pero no cuánto tiempo lleva ni si está cambiando:
- BULL_EARLY (recién giró) → Agresivo
- BULL_LATE (varios meses, señales agotamiento) → Cautela
- TRANSITIONING → No operar

### Estados propuestos

| Estado | Descripción | Acción |
|--------|-------------|--------|
| **BULL_EARLY** | Cruce alcista hace <15 días | Agresivo, full size |
| **BULL_ESTABLISHED** | Bull confirmado >15 días | Normal |
| **BULL_LATE** | RSI divergencia o >60 días | Tight stops, 50% size |
| **TRANSITIONING** | SMAs muy juntas (<1%) | Skip, solo cerrar |
| **BEAR_EARLY** | Cruce bajista hace <15 días | Defensivo o shorts |
| **BEAR_ESTABLISHED** | Bear confirmado >15 días | Cash o shorts |
| **BEAR_LATE** | RSI divergencia alcista | Watchlist para reversa |

### Tasks

#### Task 2.1: Añadir detección de días desde cruce
```
AÑADIR a market_regime.py:

def days_since_sma_cross(df: pd.DataFrame, fast: int = 50, slow: int = 200) -> int:
    """
    Calcula días desde el último cruce de SMAs.
    """
    sma_fast = df['Close'].rolling(fast).mean()
    sma_slow = df['Close'].rolling(slow).mean()
    
    # Detectar cruces (cambio de signo en la diferencia)
    diff = sma_fast - sma_slow
    crosses = diff.shift(1) * diff < 0
    
    if crosses.any():
        last_cross_idx = crosses[crosses].index[-1]
        return (df.index[-1] - last_cross_idx).days
    return 999  # No hubo cruce en el período
```

#### Task 2.2: Detectar agotamiento (LATE)
```
AÑADIR:

def is_trend_exhausted(df: pd.DataFrame) -> bool:
    """
    Detecta si la tendencia está agotada.
    Señales: RSI divergence, volumen decreciente.
    """
    # RSI
    rsi = calculate_rsi(df['Close'], 14)
    price_higher = df['Close'].iloc[-1] > df['Close'].iloc[-20]
    rsi_lower = rsi.iloc[-1] < rsi.iloc[-20]
    
    # Divergencia bajista (precio sube, RSI baja) en BULL
    if price_higher and rsi_lower:
        return True
    
    # Divergencia alcista (precio baja, RSI sube) en BEAR
    price_lower = df['Close'].iloc[-1] < df['Close'].iloc[-20]
    rsi_higher = rsi.iloc[-1] > rsi.iloc[-20]
    if price_lower and rsi_higher:
        return True
    
    return False
```

#### Task 2.3: Implementar estado de transición
```
MODIFICAR get_trend_regime() para devolver estado completo:

def get_trend_regime_with_state(proxy: str = "SPY") -> dict:
    df = yf.Ticker(proxy).history(period="250d")
    
    # Régimen básico (ya existe)
    base_regime = get_trend_regime()  # BULL/BEAR/SIDEWAYS
    
    # Días desde cruce
    days = days_since_sma_cross(df)
    
    # Agotamiento
    exhausted = is_trend_exhausted(df)
    
    # Determinar estado
    if base_regime == "BULL":
        if days < 15:
            state = "BULL_EARLY"
        elif exhausted:
            state = "BULL_LATE"
        else:
            state = "BULL_ESTABLISHED"
    elif base_regime == "BEAR":
        if days < 15:
            state = "BEAR_EARLY"
        elif exhausted:
            state = "BEAR_LATE"
        else:
            state = "BEAR_ESTABLISHED"
    else:
        state = "SIDEWAYS"
    
    return {
        "regime": base_regime,
        "state": state,
        "days_since_cross": days,
        "exhausted": exhausted
    }
```

#### Task 2.4: Mapear estados a sizing
```
TABLA DE SIZING:

STATE_SIZING = {
    "BULL_EARLY": 1.0,       # Full size, oportunidad
    "BULL_ESTABLISHED": 1.0, # Normal
    "BULL_LATE": 0.5,        # Reducir, tight stops
    "SIDEWAYS": 0.7,         # Cautela
    "BEAR_EARLY": 0.0,       # No LONGs
    "BEAR_ESTABLISHED": 0.0, # No LONGs
    "BEAR_LATE": 0.25,       # Empezar a buscar reversa
}

USO:
size_mult = STATE_SIZING.get(regime_state, 0.5)
position_size = base_size * size_mult
```

#### Task 2.5: Logging de transiciones
```
AÑADIR alertas cuando cambie el estado:

if previous_state != current_state:
    msg = f"[REGIME] {proxy}: {previous_state} → {current_state}"
    print(msg)
    send_telegram_alert(msg)  # Opcional

Ejemplos:
"[REGIME] SPY: BULL_ESTABLISHED → BULL_LATE (RSI divergence)"
"[REGIME] SOXX: BEAR_ESTABLISHED → BEAR_LATE (possible reversal)"
"[REGIME] BTC: SIDEWAYS → BULL_EARLY (crossed SMA50)"
```

---

## MEJORA 3: Multi-Timeframe (OPCIONAL - Prioridad baja)

### Por qué es opcional
Ya tienes SMA50 + SMA200 que captura tendencias largas. Añadir mensual/semanal explícito da beneficio incremental, no transformacional.

### Concepto
```
MENSUAL (tendencia primaria)     SEMANAL (secundaria)    DIARIO (táctica)
        ↓                              ↓                       ↓
    BULL/BEAR                      BULL/BEAR               BULL/BEAR
        ↓                              ↓                       ↓
        └──────────────────────────────┴───────────────────────┘
                                       ↓
                            RÉGIMEN COMBINADO
```

### Implementación simple (si decides hacerlo)

```
LÓGICA:

def get_multi_timeframe_regime(proxy: str = "SPY") -> dict:
    # Mensual: SMA 10 > SMA 20 meses
    monthly = yf.Ticker(proxy).history(period="3y", interval="1mo")
    monthly_bull = monthly['Close'].rolling(10).mean().iloc[-1] > \
                   monthly['Close'].rolling(20).mean().iloc[-1]
    
    # Semanal: SMA 10 > SMA 40 semanas
    weekly = yf.Ticker(proxy).history(period="2y", interval="1wk")
    weekly_bull = weekly['Close'].rolling(10).mean().iloc[-1] > \
                  weekly['Close'].rolling(40).mean().iloc[-1]
    
    # Diario: Ya lo tienes (SMA50 > SMA200)
    daily_regime = get_trend_regime()
    
    return {
        "monthly": "BULL" if monthly_bull else "BEAR",
        "weekly": "BULL" if weekly_bull else "BEAR",
        "daily": daily_regime
    }

DECISIÓN:
- Todos BULL → Máxima confianza
- Mensual BULL + Diario BEAR → Pullback, esperar
- Mensual BEAR + Diario BULL → Bear rally, no confiar
```

### Cuándo implementarlo
- Después de tener Mejora 1 (sector) funcionando
- Si notas que entras en rallies de bear market
- Si quieres filtro adicional para posiciones grandes

---

## 📅 ORDEN DE IMPLEMENTACIÓN

```
FASE 1 (2-3 días): Régimen por Sector ← MÁXIMA PRIORIDAD
├── Task 1.1: Crear mapping símbolos → sectores
├── Task 1.2: Función get_sector_regime()
├── Task 1.3: Combinar global + sector
├── Task 1.4: Integrar en signal scorer
├── Task 1.5: Actualizar logging/status
└── Task 1.6: Backtest comparativo

FASE 2 (1-2 días): Transiciones
├── Task 2.1: Detectar días desde cruce
├── Task 2.2: Detectar agotamiento (RSI divergence)
├── Task 2.3: Implementar estados (_EARLY, _LATE, etc.)
├── Task 2.4: Mapear estados a sizing
└── Task 2.5: Logging de cambios de estado

FASE 3 (opcional): Multi-timeframe
└── Solo si las mejoras anteriores no son suficientes

FASE 4 (1-2 días): Documentación y ajustes
├── Actualizar CLAUDE.md con nuevas reglas
├── Ajustar parámetros según backtest
└── Monitorear en paper trading
```

---

## 📋 CRITERIOS DE ÉXITO

| Métrica | Objetivo |
|---------|----------|
| Trades filtrados correctamente | +20% (cuando sector diverge de SPY) |
| Win rate | +3-5% |
| Max drawdown | -15% |
| Falsos positivos evitados | Medir antes/después |

### Escenario de prueba específico

```
CASO DE PRUEBA:

1. Buscar período histórico donde:
   - SPY estaba BULL
   - SOXX estaba BEAR (o viceversa)

2. Ver trades de IONQ, RGTI en ese período:
   - Sistema actual: ¿Entró LONG porque SPY BULL?
   - Sistema nuevo: ¿Hubiera filtrado porque SOXX BEAR?

3. Resultado esperado:
   - Menos trades perdedores en símbolos que divergen
```

---

## ⚠️ RIESGOS Y MITIGACIONES

| Riesgo | Mitigación |
|--------|------------|
| Over-filtering (muy pocos trades) | Ajustar tabla de decisión, permitir divergencias con size reducido |
| Proxy incorrecto para un símbolo | Revisar correlaciones históricas, ajustar mapping |
| Sector proxy no tiene datos | Fallback a SPY |
| Complejidad añadida = bugs | Tests unitarios, logging detallado |

---

## 🔗 INTEGRACIÓN CON OTROS SISTEMAS

| Sistema | Cómo se relaciona |
|---------|-------------------|
| Volatility Regime (VIX/BTC ATR) | Ya existe, sigue funcionando igual |
| ATR Trailing Stops | Sin cambios |
| Position Sizing | Se multiplica por sector_multiplier |
| Signal Scorer | Añadir check de sector antes de score final |

---

## 📝 RESUMEN EJECUTIVO

```
LO QUE TIENES:
✅ Trend regime (SPY + SMA + Breadth)
✅ Volatility regime (VIX + BTC ATR)
✅ Lógica BULL→LONG, BEAR→SHORT

LO QUE FALTA (priorizado):
1. 🔴 Régimen por SECTOR (IONQ≠SPY, MSTR≠SPY)
2. 🟡 Detección de TRANSICIONES (early/late/exhausted)
3. 🟢 Multi-timeframe (opcional, beneficio incremental)

IMPACTO ESPERADO:
- Evitar trades donde sector diverge de mercado general
- Reducir drawdown en correcciones sectoriales
- Sizing adaptativo según fase del ciclo
```

---

*Documento actualizado: 2026-01-08*
*Basado en implementación actual de V2*
