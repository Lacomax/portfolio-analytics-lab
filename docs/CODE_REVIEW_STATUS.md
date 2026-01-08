# Code Review - Estado Actualizado (2026-01-08)

## Resumen de Cambios

### Bugs Criticos Corregidos (4/4)

| Bug | Antes | Despues | Commit |
|-----|-------|---------|--------|
| Trail distance fijo | `entry_price * 0.03` = stop en perdida | `highest_price * 0.015` = stop en ganancia | 3b35ff2 |
| lowest_price = inf | Trailing shorts no funcionaba | `0.0` + check en update | 3b35ff2 |
| NEUTRAL -> short | Trades incorrectos | Explicit reject de NEUTRAL | 3b35ff2 |
| save_state() no atomico | Corrupcion posible | Write temp + atomic rename | 3b35ff2 |

### Top 10 Alta Prioridad (10/10)

| # | Item | Estado | Implementacion |
|---|------|--------|----------------|
| 1 | Trail distance bug | DONE | `highest_price * 0.015` |
| 2 | lowest_price bug | DONE | Default `0.0` + init check |
| 3 | NEUTRAL bug | DONE | Explicit check + reject |
| 4 | Validacion yfinance | DONE | `validate_dataframe()` |
| 5 | Correlacion crypto | DONE | `MAX_CORRELATED_CRYPTO = 2` |
| 6 | ATR-based stops | DONE | `calculate_atr()` + 2x ATR |
| 7 | Limite leveraged ETFs | DONE | `MAX_LEVERAGED_ETFS = 1` |
| 8 | Retry _get_current_price | DONE | 3 attempts, 0.5s delay |
| 9 | Batching API | DONE | `fetch_prices_batch()` |
| 10 | Atomic save_state | DONE | Write temp + rename |


---

## 1. ARQUITECTURA Y DISENO

### 1.1 Estructura General

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| V1/V2 separados vs consolidar? | PENDIENTE | Mantenemos separados para A/B testing. Consolidar despues de 30 dias de datos. |
| 62 subdirectorios -> 25? | PENDIENTE | Baja prioridad. Funcionalidad > estructura. |
| Patron Repository? | PENDIENTE | Media prioridad. Beneficiaria testing. |
| Inyeccion de dependencias? | PENDIENTE | Media prioridad. Facilita mocking. |
| Acoplamiento alto? | PENDIENTE | Aceptable para el tamano actual. |

### 1.2 Flujo de Datos

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Validacion de datos yfinance? | **IMPLEMENTADO** | `validate_dataframe()` valida NaN, outliers, price jumps >50% |
| Inconsistencias Yahoo vs IB? | PENDIENTE | Solo relevante para produccion con IB |
| Flujo unidireccional? | OK | Si, sin ciclos |

### 1.3 Separacion de Responsabilidades

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| PaperTraderV2 hace demasiado? | PENDIENTE | Si, pero funcional. Refactorizar cuando duela. |
| Comisiones duplicadas? | PENDIENTE | Media prioridad |
| Metodos en dataclasses? | PENDIENTE | Baja prioridad |

### 1.4 Patrones de Diseno

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Patron Strategy? | PENDIENTE | Media prioridad |
| Sistema de eventos? | PENDIENTE | Overengineering para tamano actual |
| State Machine posiciones? | PENDIENTE | Baja prioridad |
| Patron Observer? | PENDIENTE | Media prioridad |


---

## 2. GESTION DE RIESGOS

### 2.1 Position Sizing

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| 20% max backtested? | PENDIENTE | Valor conservador. Kelly Criterion futuro. |
| Correlacion posiciones? | **IMPLEMENTADO** | `MAX_CORRELATED_CRYPTO = 2` - Limita crypto correlacionadas |
| Ajuste sizing en drawdown? | PARCIAL | `size_mult` existe, verificar uso |
| Volatility targeting? | **IMPLEMENTADO** | ATR-based stops adaptan a volatilidad |

### 2.2 Stop Loss y Trailing Stops

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Stop -8% para todos? | **MEJORADO** | ATR-based stops: `2x ATR` con min 8% |
| Trailing contradictorio? | **CORREGIDO** | Ahora: 1.5% desde peak, siempre en ganancia |
| ATR-based stops? | **IMPLEMENTADO** | `calculate_atr()` + logica adaptativa |
| Breakeven considera comisiones? | PENDIENTE | Deberia ser ~1.85% no 1.5% |
| Gap protection? | PENDIENTE | Max loss hard limit futuro |

### 2.3 Circuit Breakers

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Timezone del circuit breaker? | PENDIENTE | Deberia ser ET explicito |
| 3 losses - duracion? | PENDIENTE | Auto-reset despues de 4h recomendado |
| Revenge trading protection? | PENDIENTE | Cool-down 30min recomendado |
| Alertas circuit breakers? | OK | Via Telegram |

### 2.4 Exposicion y Concentracion

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Max drawdown teorico? | DOCUMENTADO | 48% (6 pos x 8%) o 90% con gaps |
| Exposicion por sector? | PENDIENTE | Recomendado max 2 por sector |
| Limite leveraged ETFs? | **IMPLEMENTADO** | `MAX_LEVERAGED_ETFS = 1` |
| Black swan protection? | PENDIENTE | Futuro: max 50% capital en posiciones |
| VaR portfolio? | PENDIENTE | Media prioridad |


---

## 3. CALIDAD DEL CODIGO

### 3.1 Error Handling

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| except Exception: pass? | PARCIAL | Algunos corregidos, otros pendientes |
| _get_current_price retry? | **IMPLEMENTADO** | 3 intentos con 0.5s delay |
| Rate limits Yahoo? | **MITIGADO** | Batching reduce llamadas 32->1 |
| Perdida conexion Internet? | PENDIENTE | Health check recomendado |
| Distinguir errores API vs logica? | PENDIENTE | Excepciones custom futuro |

### 3.2 Logging

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| print() vs logging? | PENDIENTE | Migrar a logging module |
| Logs persistentes? | PARCIAL | Algunos daemons tienen .log |
| Logging decisiones? | PENDIENTE | Alta prioridad para auditoria |

### 3.3 Type Hints y Documentacion

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Type hints incompletos? | PENDIENTE | Baja prioridad |
| Docstrings? | PENDIENTE | Baja prioridad |
| mypy/pyright? | PENDIENTE | Baja prioridad |

### 3.4 Testing

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Coverage actual? | DESCONOCIDO | Correr pytest --cov |
| Tests integracion? | PENDIENTE | Alta prioridad |
| Tests circuit breakers? | PENDIENTE | Alta prioridad |
| Tests datos reales? | PARCIAL | Backtests existentes |


---

## 4. ESTRATEGIAS Y SENALES

### 4.1 Signal Generation

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Pesos optimizados? | PENDIENTE | Empiricos, optimizar futuro |
| Score > 40 backtested? | OK | Validado ~60% WR |
| EXCELLENT vs GOOD? | PENDIENTE | Trackear WR por quality |
| Rebalanceo pesos? | PENDIENTE | Mensual recomendado |

### 4.2 Timeframes

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Stop 4H tarda horas? | CONOCIDO | Para produccion: ordenes reales en broker |
| Multi-timeframe? | PENDIENTE | Media prioridad |
| 4H crypto overfitting? | POSIBLE | Walk-forward validation recomendado |

### 4.3 Market Regime

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Como se detecta? | DOCUMENTADO | EMA 20/50/200, ADX, VIX |
| Frecuencia actualizacion? | OK | Cada scan (5 min) |
| Lag en cambio? | CONOCIDO | Inherente a EMAs |

### 4.4 Filtros Adicionales

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Fear & Greed umbral? | OK | >75 Extreme Greed, <25 Extreme Fear |
| Calendario 2026? | PENDIENTE | API de calendario recomendada |


---

## 5. SEGURIDAD

### 5.1 API Keys

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| .env en .gitignore? | OK | Si |
| Rotacion keys? | PENDIENTE | Trimestral recomendado |
| Permisos minimos IB? | OK | Solo trading |
| IP whitelisting? | PENDIENTE | Para produccion |

### 5.2 Datos Sensibles

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| JSON state expuesto? | ACEPTABLE | Paper trading, no critico |
| Logs con info sensible? | PENDIENTE | Review logs |
| Datos sanitizados Telegram? | OK | No se envian tokens |

### 5.3 Integridad

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Validacion integridad codigo? | PENDIENTE | Baja prioridad |
| Ordenes maliciosas? | MITIGADO | Limites hardcoded |
| Inyeccion watchlist? | PENDIENTE | Whitelist recomendada |
| Replay attacks? | N/A | No hay API expuesta |
| Validacion estado al cargar? | **MEJORADO** | `_load_state()` con try/except |


---

## 6. PERFORMANCE Y ESCALABILIDAD

### 6.1 Eficiencia

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Batching llamadas API? | **IMPLEMENTADO** | `fetch_prices_batch()` - 1 llamada para N simbolos |
| Caching precios? | PARCIAL | Batch es efectivamente cache por ciclo |
| Limites scan arbitrarios? | OK | Evita rate limits |
| Tiempo ciclo? | OK | ~30-60s, intervalo 5min |

### 6.2 Recursos

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Memory leaks? | PENDIENTE | Profiling recomendado |
| Historial trades ilimitado? | PENDIENTE | Limitar a 1000 en memoria |
| DataFrames liberados? | OK | Variables locales |

### 6.3 Concurrencia

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Single-threaded? | SI | asyncio futuro |
| Lock archivo estado? | PENDIENTE | File lock recomendado |
| Paralelizar scans? | PENDIENTE | concurrent.futures futuro |


---

## 7. OPERACIONES Y MONITOREO

### 7.1 Deployment

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Como se despliega? | MEJORADO | PowerShell Start-Process (documentado) |
| Health checks? | **IMPLEMENTADO** | `daemon_watchdog.py` |
| Monitoreo CPU/memoria? | PENDIENTE | prometheus futuro |
| Runbook incidentes? | PENDIENTE | Crear docs/RUNBOOK.md |

### 7.2 Observabilidad

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Metricas tiempo real? | PARCIAL | Via Telegram /quick, /compare |
| A/B testing V1 vs V2? | **ACTIVO** | Corriendo en paralelo |
| Alertas anomalias? | PARCIAL | Solo circuit breakers |

### 7.3 Disaster Recovery

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Restauracion tras reinicio? | **IMPLEMENTADO** | `_load_state()` en V2 |
| Backups? | PARCIAL | Manuales, automatizar |
| Rollback codigo? | OK | Git |


---

## 8. ASPECTOS FINANCIEROS Y REGULATORIOS

### 8.1 Costos Reales

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Comisiones IBKR completas? | PARCIAL | Falta SEC/TAF fees (~$0.0001/share) |
| Spread bid-ask real? | PENDIENTE | 0.02% fijo, deberia ser dinamico |
| Slippage realista? | PENDIENTE | 0.05% fijo, variable por volatilidad |
| Costos financiamiento? | N/A | Posiciones intraday |

### 8.2 Tax Implications

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Reporte fiscal? | PENDIENTE | Export CSV futuro |
| Wash sale tracking? | PENDIENTE | Para produccion USA |
| Short vs long term? | N/A | Todo short-term |

### 8.3 Compliance

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Regulaciones trading auto? | PENDIENTE | Consultar abogado para produccion |
| Pattern day trader? | PENDIENTE | Contador de day trades recomendado |
| Logs auditoria? | PENDIENTE | Alta prioridad para produccion |


---

## 9. MEJORAS FUTURAS

| Pregunta | Estado | Respuesta Actualizada |
|----------|--------|----------------------|
| Machine Learning? | FUTURO | Despues de mas datos historicos |
| Sentiment Twitter/Reddit? | FUTURO | VADER sentiment recomendado |
| Options trading? | FUTURO | Covered calls, protective puts |
| Multi-account? | FUTURO | Config por cuenta |
| TradingView integration? | FUTURO | Webhooks |
| Dashboard web? | FUTURO | Streamlit o Dash |
| API REST propia? | FUTURO | FastAPI |


---

## 10. PREGUNTAS ESPECIFICAS DEL CODIGO

| Linea | Pregunta | Estado | Respuesta |
|-------|----------|--------|-----------|
| 139 | lowest_price = inf | **CORREGIDO** | Ahora `0.0` + check |
| 351 | position_value shorts | OK | Formula correcta, confusa |
| 468 | len(df) < 50 | OK | Indicadores necesitan historia |
| 507 | NEUTRAL -> short | **CORREGIDO** | Explicit reject |
| 662-663 | trail_distance fijo | **CORREGIDO** | Ahora desde highest_price |
| 795-803 | Loop limita scan | OK | Loops independientes |
| 867-868 | drawdown > 3% | OK | Logica razonable |
| memory_trade_id None | OK | Graceful degradation |
| refresh_prices throttling | **MEJORADO** | Batch reduce llamadas |
| save_state corrupcion | **CORREGIDO** | Atomic write |


---

## Metricas de Progreso

### Por Categoria

| Categoria | Total | Resuelto | Pendiente | % |
|-----------|-------|----------|-----------|---|
| Arquitectura | 15 | 2 | 13 | 13% |
| Riesgos | 18 | 8 | 10 | 44% |
| Codigo | 15 | 4 | 11 | 27% |
| Estrategias | 12 | 2 | 10 | 17% |
| Seguridad | 12 | 3 | 9 | 25% |
| Performance | 10 | 4 | 6 | 40% |
| Operaciones | 10 | 4 | 6 | 40% |
| Financiero | 10 | 0 | 10 | 0% |
| Futuro | 8 | 0 | 8 | 0% |
| Codigo especifico | 10 | 6 | 4 | 60% |
| **TOTAL** | **120** | **33** | **87** | **28%** |

### Por Prioridad

| Prioridad | Total | Resuelto | Pendiente |
|-----------|-------|----------|-----------|
| CRITICA (bugs) | 4 | 4 | 0 |
| ALTA | 10 | 10 | 0 |
| MEDIA | ~40 | 8 | ~32 |
| BAJA | ~66 | 11 | ~55 |


---

## Proximos Pasos Recomendados

### Inmediato (esta semana)
1. Tests de integracion para flujo completo
2. Tests para circuit breakers
3. Logging estructurado (migrar print -> logging)

### Corto plazo (2 semanas)
1. Breakeven ajustado por comisiones (1.85%)
2. Cool-down entre trades mismo simbolo
3. Limite por sector (max 2 posiciones)

### Medio plazo (1 mes)
1. Dashboard web (Streamlit)
2. API calendario economico
3. Reporte fiscal CSV

### Largo plazo
1. Machine Learning para senales
2. Options hedging
3. Multi-account support
