# UPGRADE PLAN: Full Claude_Prophet Implementation

## Objetivo
Implementar el sistema completo de Claude_Prophet adaptado para IBKR en Python.

## Arquitectura Objetivo

```
Claude Code ──► MCP Server (Python) ──► Trading Backend ──► IBKR API
                    │
                    ├── 40+ Tools
                    ├── Multi-Agent System
                    ├── AI News Intelligence
                    └── Vector Memory (384-dim)
```

## Fase 1: Expandir MCP Tools (6 → 40+)

### Trading Operations (6 tools)
- [x] `execute_trade` → renombrar a `place_stock_order`
- [ ] `place_options_order` - Ejecutar opciones
- [ ] `place_managed_position` - Posición con stop-loss/take-profit automático
- [ ] `close_managed_position` - Cerrar posición gestionada
- [ ] `cancel_order` - Cancelar orden pendiente
- [ ] `close_position` - Cerrar posición existente

### Market Data (10 tools)
- [x] `get_market_snapshot` → expandir
- [x] `get_portfolio_status`
- [ ] `get_account` - Métricas de cuenta, cash, buying power
- [ ] `get_positions` - Todas las posiciones
- [ ] `get_options_positions` - Posiciones de opciones
- [ ] `get_options_chain` - Cadena de opciones para subyacente
- [ ] `get_orders` - Historial de órdenes
- [ ] `get_quote` - Precio real-time
- [ ] `get_latest_bar` - Última vela OHLCV
- [ ] `get_historical_bars` - Serie histórica de precios
- [ ] `get_managed_positions` - Posiciones gestionadas con status

### Intelligence & Analysis (10 tools)
- [ ] `get_quick_market_intelligence` - Noticias limpias con AI
- [ ] `analyze_stocks` - Análisis técnico + contexto noticias
- [ ] `search_news` - Búsqueda de noticias por keyword
- [ ] `get_cleaned_news` - Inteligencia agregada multi-fuente
- [ ] `get_marketwatch_topstories` - Headlines principales
- [ ] `get_marketwatch_realtime` - Feed en vivo
- [ ] `get_marketwatch_bulletins` - Breaking news
- [ ] `get_marketwatch_marketpulse` - Updates del mercado
- [ ] `analyze_options_greeks` - Análisis de Greeks
- [ ] `get_sector_performance` - Performance por sector

### Vector Memory (4 tools)
- [x] `find_similar_historical_setups` → renombrar a `find_similar_setups`
- [x] `save_decision_to_memory` → renombrar a `store_trade_setup`
- [ ] `get_trade_stats` - Win rate, profit factor por filtros
- [ ] `get_learning_insights` - Insights de trades pasados

### Logging & Utilities (6 tools)
- [x] `wait_and_check_time` → renombrar a `wait`
- [ ] `log_decision` - Registrar decisión con reasoning
- [ ] `log_activity` - Entrada al diario
- [ ] `get_activity_log` - Recuperar diario del día
- [ ] `get_datetime` - Hora actual US Eastern
- [ ] `get_market_calendar` - Calendario de mercado

---

## Fase 2: Options Trading Support

### Nuevos Módulos
```
src/
├── options/
│   ├── __init__.py
│   ├── chain_analyzer.py    # Análisis de cadenas
│   ├── greeks_calculator.py # Delta, Gamma, Theta, Vega
│   ├── strategy_builder.py  # LEAPS, spreads, straddles
│   └── options_trader.py    # Ejecución de opciones
```

### Estrategias de Opciones
- LEAPS (60-90+ DTE) - Exposición a largo plazo
- Scalping (0-5 DTE) - Jugadas rápidas direccionales
- Protective Puts - Cobertura
- Calls/Puts direccionales

---

## Fase 3: Multi-Agent System

### Agentes a Implementar
```
.claude/agents/
├── ceo_agent.md           # Riesgo portafolio, asignación capital
├── strategy_agent.md      # Análisis técnico, entry/exit
├── consultant_agent.md    # Adversarial thinking, blind spots
└── engineer_agent.md      # Desarrollo, infraestructura
```

### Cuándo Usar Cada Agente
| Agente | Trigger |
|--------|---------|
| CEO | Antes de desplegar >$20K |
| Strategy | Identificación de trades |
| Consultant | Incertidumbre o sesgo emocional |
| Engineer | Mejoras al sistema |

---

## Fase 4: AI News Intelligence

### Opción A: Google Gemini (como Claude_Prophet)
- Requiere: `GEMINI_API_KEY`
- Costo: ~$0.001 por análisis
- Ventaja: Probado en producción

### Opción B: Claude (ya tienes acceso)
- Usar Claude para limpiar noticias
- Sin costo adicional (parte del API existente)

### Fuentes de Noticias
- MarketWatch (scraping)
- Google News API
- Yahoo Finance
- Finviz

---

## Fase 5: Position Manager (Auto Stop-Loss/Take-Profit)

### Funcionalidad
```python
class PositionManager:
    def monitor_positions(self):
        """Cada 30 segundos verifica:
        - Stop-loss alcanzado → cierra
        - Take-profit alcanzado → cierra
        - Trailing stop activado → ajusta
        """
```

### Reglas de Exit
| Condición | Acción |
|-----------|--------|
| -15% | Stop loss automático |
| +25% a +50% | Take profit agresivo |
| +5% | Activar trailing stop |
| Thesis break | Salir inmediatamente |

---

## Fase 6: Upgrade Vector Memory

### Actual
- Embeddings simples basados en hash
- Cosine similarity básico

### Objetivo
- 384-dimensional embeddings
- Modelo local (sentence-transformers)
- Búsqueda semántica real

```bash
pip install sentence-transformers
```

---

## Risk Management Rules (NO MODIFICAR)

| Regla | Límite |
|-------|--------|
| Max posición individual | 15% del portafolio |
| Max despliegue total | 50% del portafolio |
| Stop loss | -15% o invalidación de tesis |
| Límite pérdida diaria | -5% → HALT trading |
| Reserva de cash | 50-70% siempre |

---

## Orden de Implementación

1. **Semana 1**: Fase 1 (MCP Tools) + Fase 5 (Position Manager)
2. **Semana 2**: Fase 2 (Options) + Fase 6 (Vector Memory)
3. **Semana 3**: Fase 3 (Multi-Agent) + Fase 4 (News)
4. **Semana 4**: Testing, integración, paper trading

---

## Dependencias Adicionales

```bash
pip install sentence-transformers  # Vector embeddings
pip install google-generativeai    # Gemini (opcional)
pip install feedparser             # RSS news
pip install beautifulsoup4         # Web scraping
pip install aiohttp                # Async HTTP
```

---

## Métricas de Éxito

Basado en Claude_Prophet:
- **Target**: 7.6% retorno mensual (vs market 4.52%)
- **Win Rate**: >55%
- **Profit Factor**: >1.5
- **Max Drawdown**: <10%
