# Trading Bot - TODO Consolidado

**Actualizado**: 2026-01-15
**Estado**: Sistema ~95% operativo

---

## Resumen de Progreso

| Categoría | Implementado | Pendiente |
|-----------|--------------|-----------|
| Core Trading (5 portfolios) | 100% | - |
| Risk Management | 100% | - |
| IBKR Integration | 100% | - |
| Alpaca Connector | 100% | - |
| Circuit Breakers | 100% | - |
| Telegram Bot | 100% | - |
| IB Live Trader | 100% | - |
| Validación Avanzada | 50% | CPCV, Monte Carlo |

---

## Completado Recientemente (15-Ene-2026)

### Hoy
- [x] FLAGS en `/signals` reflejan TODOS los filtros (R:R, ER, Regime, momentum, volume)
- [x] Columna ER (Efficiency Ratio) en `/signals`
- [x] Timezone en mensajes de volatilidad (EST, CET, GMT, etc.)
- [x] Nueva categoría EMERGENTES en `/signals` (Argentina, Sudáfrica, Chile, Australia)
- [x] Mapeo explícito de Canadá (.CA) a mercado US
- [x] Circuit breaker refactorizado - solo VIX y Heat activos
- [x] `paper_trader_ib_live.py` - Trader IB independiente con bracket orders

### Esta Semana
- [x] Regional regime detection (EU→STOXX50E, Asia→N225, US→SPY, Crypto→BTC)
- [x] IB Mirror con persistencia de estado y reconciliación al inicio
- [x] Alpaca Markets connector (`src/alpaca/`)
- [x] Circuit Breakers unificados con Portfolio Heat
- [x] Centralización de config - todos los valores en config.yaml
- [x] 17 bugs críticos corregidos (análisis de 8 agentes)

---

## Pendiente - Próximas Semanas

### ALTO - Validación Avanzada (López de Prado)
| Tarea | Prioridad | Estimación | Notas |
|-------|-----------|------------|-------|
| Purged K-Fold CV | MEDIO | 4h | Cross-validation sin lookahead bias |
| Deflated Sharpe Ratio | MEDIO | 2h | Ajustar Sharpe por múltiples tests |
| Probability of Backtest Overfitting | BAJO | 3h | Detectar si estrategia está sobreajustada |

### MEDIO - Mejoras Opcionales
| Tarea | Prioridad | Estimación | Condición |
|-------|-----------|------------|-----------|
| SQLite Migration | MEDIO | 4-6h | Solo si JSON causa problemas de concurrencia |
| Tiingo como backup de datos | BAJO | 2h | Si Yahoo tiene problemas frecuentes |
| Monte Carlo stress testing | BAJO | 3h | Para validar max drawdown esperado |

### BAJO - Backlog (v4 Future)
| Tarea | Fuente | Notas |
|-------|--------|-------|
| Hurst Exponent | Chan | Detectar mean-reversion vs momentum |
| Dollar Bars | López de Prado | Barras basadas en volumen $ |
| Feature Importance (MDI) | López de Prado | Ranking de importancia de features |
| Multi-Timeframe Regime | Kaufman | Combinar regímenes mensual/semanal/diario |
| KAMA Adaptive MA | Kaufman | Ya implementado pero no usado en entries |
| Kraken para Crypto | - | Alternativa a Yahoo para crypto |
| Futures (Tradovate) | - | Expansión a futuros |

---

## Arquitectura Actual (100% Operativa)

### 5 Portfolios Activos
| Portfolio | Sizing | Entry | Features |
|-----------|--------|-------|----------|
| **AGGRESSIVE** | Fixed 20% | EXCELLENT, >35 | Mínimos filtros |
| **CONSERVATIVE** | Fixed 20% | GOOD+, >40 | Regime + Calendar + Sector |
| **HYBRID** | Mixed | GOOD+, >40 | CARVER stocks, SMART crypto |
| **SMART** | Score-based | GOOD+, >40 | A1-A5: Momentum, Partial exits |
| **CARVER** | ATR + Kelly | GOOD+, >40 | Volatility targeting, Transitions |

### Risk Management Activo
```
Kill Switch:        STOP_TRADING file
Daily Loss (B4):    -3% → halt per portfolio
Emergency DD (B5):  -10% → halt per portfolio
Circuit Breaker:    VIX >35 → halt global
Portfolio Heat:     >6% → no new entries
Correlation (B1):   >0.70 → skip entry
Cooling (B2):       3 losses → 2h pause
```

### Data Sources
```
Primary:   IBKR (real-time, requires subscription)
Secondary: Yahoo Finance (15-min delay stocks, real-time crypto)
Tertiary:  Alpaca (commission-free, US stocks only)
```

### Brokers Configurados
| Broker | Uso | Estado |
|--------|-----|--------|
| IBKR Gateway | Mirror + Live trader | ✅ Operativo |
| Alpaca | Backup US stocks | ✅ Connector listo |
| Yahoo | Data fallback | ✅ Operativo |

---

## Libros de Referencia Aplicados

| Libro | Autor | Features Implementadas |
|-------|-------|------------------------|
| Mathematics of Money Management | Ralph Vince | Half-Kelly, MAE/MFE tracking |
| Systematic Trading | Robert Carver | ATR sizing, volatility targeting |
| Algorithmic Trading | Ernest Chan | Regime transitions, daily limits |
| Trading Systems and Methods | Perry Kaufman | Efficiency Ratio, KAMA |
| Advances in Financial ML | López de Prado | Pendiente: CPCV, Deflated Sharpe |

---

## Comandos Útiles

### Status Rápido
```bash
python paper_trader_v3.py --status
python daemon_watchdog.py --status
```

### Telegram
```
/status     - 5 portfolios comparison
/positions  - Posiciones abiertas
/trades     - Historial
/signals    - Señales real-time con FLAGS
/regime     - Régimen de mercado
/calendar   - Horarios y eventos
/analytics  - Performance stats
```

### Daemons
```bash
python daemon_watchdog.py --restart-all   # Reiniciar todos
python daemon_watchdog.py --stop-all      # Parar todos
```

---

*Última actualización: 2026-01-15 16:30 CET*
