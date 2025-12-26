# Trading Bot - Guia Facil

## Que es esto?

Este es un **robot que compra y vende acciones automaticamente** para ganar dinero en la bolsa. Imagina que tienes un amigo muy listo que esta mirando los precios de las acciones 24/7 y te dice cuando comprar y cuando vender. Eso es este bot.

---

## Como funciona la bolsa (super resumido)

1. **Compras barato** - Compras una accion a 100 euros
2. **Vendes caro** - La vendes cuando sube a 110 euros
3. **Ganancia** - Te quedas con 10 euros de beneficio

El problema es: Como sabes cuando va a subir o bajar? Para eso usamos **estrategias** y **herramientas de analisis**.

---

## Las partes del bot

### 1. ESTRATEGIAS (7 estrategias diferentes)

Son como 7 amigos expertos, cada uno con su forma de predecir el mercado:

| Estrategia | Que hace | Cuando funciona mejor |
|------------|----------|----------------------|
| **SuperTrend** | Sigue la tendencia. Si sube, compra. Si baja, vende. | Mercados con direccion clara |
| **MACD Triple** | Mira el "momentum" (fuerza del movimiento) | Cuando hay movimientos fuertes |
| **Ichimoku** | Sistema japones que usa nubes para ver tendencias | Tendencias a medio plazo |
| **ADX Trend** | Mide la FUERZA de la tendencia | Para confirmar si la tendencia es real |
| **RSI Bollinger** | Busca precios "demasiado altos" o "demasiado bajos" | Mercados laterales (sin tendencia) |
| **Linda Raschke** | Estrategia rapida para movimientos del dia | Intrad (mismo dia) |
| **Gap Trading** | Aprovecha los "saltos" de precio entre dias | Cuando hay noticias fuertes |

**El truco**: El bot no sigue a UN solo amigo. Escucha a los 7 y hace caso cuando la MAYORIA esta de acuerdo. Esto se llama **ENSEMBLE** (conjunto).

---

### 2. DETECTOR DE REGIMEN DE MERCADO

El mercado puede estar en diferentes "modos":

| Regimen | Que significa | Que hace el bot |
|---------|---------------|-----------------|
| **BULLISH** (Alcista) | Todo sube, optimismo | Compra con confianza |
| **BEARISH** (Bajista) | Todo baja, miedo | NO COMPRA (se queda en cash) |
| **SIDEWAYS** (Lateral) | No sube ni baja, indeciso | Usa estrategias de rango |

**IMPORTANTE**: Si el mercado esta bajista, el bot BLOQUEA las compras. Mejor no hacer nada que perder dinero.

---

### 3. LAS 34 HERRAMIENTAS (MCP Tools)

Cada herramienta hace UNA cosa especifica. Aqui estan todas:

#### Herramientas Basicas (6)

| Tool | Para que sirve | Ejemplo simple |
|------|----------------|----------------|
| `wait_and_check_time` | Espera X segundos | "Espera 30 segundos antes de volver a mirar" |
| `get_market_snapshot` | Ve los precios actuales | "Cuanto vale Apple ahora mismo?" |
| `find_similar_historical_setups` | Busca situaciones parecidas en el pasado | "Cuando paso algo asi antes, que ocurrio?" |
| `execute_trade` | Compra o vende | "Compra 10 acciones de Tesla" |
| `get_portfolio_status` | Ve cuanto dinero tienes | "Cuanto dinero tengo? Cuantas acciones?" |
| `save_decision_to_memory` | Guarda la decision para aprender | "Anota: Compre Apple porque..." |

#### Herramientas del Ensemble (5)

| Tool | Para que sirve |
|------|----------------|
| `get_ensemble_signal` | Pregunta a las 7 estrategias y da una respuesta combinada |
| `get_strategy_rankings` | Que estrategia lo esta haciendo mejor? |
| `get_divergence_analysis` | Las estrategias de tendencia dicen una cosa y las de rango otra? |
| `update_strategy_outcome` | Actualiza si la estrategia acerto o fallo |
| `scan_for_opportunities` | Escanea muchas acciones buscando oportunidades |

#### Herramientas de Riesgo (3)

| Tool | Para que sirve |
|------|----------------|
| `get_risk_status` | Esta todo bien o hay peligro? |
| `get_risk_dashboard` | Panel completo de todos los riesgos |
| `calculate_position_size` | Cuantas acciones debo comprar para no arriesgar demasiado? |

#### Herramientas de Analisis de Mercado (8)

| Tool | Para que sirve |
|------|----------------|
| `get_market_regime` | El mercado esta subiendo, bajando o lateral? |
| `get_timeframe_alignment` | La tendencia de 5 minutos, 1 hora y 1 dia dicen lo mismo? |
| `get_key_levels` | Donde estan los "muros" de soporte y resistencia? |
| `get_volatility_forecast` | El mercado esta tranquilo o loco? |
| `detect_chart_patterns` | Hay figuras como "cabeza y hombros" o "triangulos"? |
| `get_trade_quality_score` | NOTA FINAL: Esta operacion es buena idea? (0-100) |
| `get_market_breadth` | Cuantas acciones suben vs cuantas bajan? |
| `get_seasonality_analysis` | Historicamente, este dia/mes suele subir o bajar? |

#### Herramientas de Sector y Momentum (4)

| Tool | Para que sirve |
|------|----------------|
| `get_sector_rotation` | Que sectores estan de moda? (tecnologia, banca, energia...) |
| `get_momentum_dashboard` | La accion tiene fuerza o esta perdiendo impulso? |
| `get_order_flow_analysis` | Los grandes inversores estan comprando o vendiendo? |
| `check_correlation` | Si ya tengo Apple, tiene sentido comprar Microsoft? (son muy parecidas) |

#### Herramientas de Sentimiento (2)

| Tool | Para que sirve |
|------|----------------|
| `get_sentiment_analysis` | El mercado tiene miedo o esta euforico? |
| `get_news_intelligence` | Que dicen las noticias? Positivo o negativo? |

#### Herramientas de Ejecucion (2)

| Tool | Para que sirve |
|------|----------------|
| `get_liquidity_analysis` | Puedo comprar sin mover el precio? |
| `manage_trailing_stop` | Mueve automaticamente el stop loss para proteger ganancias |

#### Herramientas Avanzadas (4)

| Tool | Para que sirve |
|------|----------------|
| `get_options_analytics` | Calcula precios y "griegos" de opciones |
| `get_event_calendar` | Hay eventos importantes proximos? (Fed, earnings...) |
| `run_stress_test` | Si hay un crash como en 2008, cuanto perderia? |
| `get_pair_analysis` | Analiza pares de acciones para arbitraje |

---

## Como decide el bot si comprar o no

```
1. MIRA EL REGIMEN
   - Si es BEARISH (bajista) -> NO COMPRA, se queda en cash
   - Si es BULLISH o SIDEWAYS -> Sigue adelante

2. PREGUNTA A LAS 7 ESTRATEGIAS
   - Cada una dice: COMPRAR, VENDER o NADA
   - Si la mayoria dice COMPRAR -> Senal de compra

3. CALCULA LA CALIDAD (Trade Quality Score)
   - Combina: estrategias + regimen + niveles + volatilidad + patrones
   - Si la nota es > 75 -> COMPRAR
   - Si es 55-74 -> Comprar con menos dinero
   - Si es < 55 -> NO COMPRAR

4. CALCULA CUANTO COMPRAR
   - Nunca mas del 20% del dinero en una accion
   - Si hay mucha volatilidad, compra menos

5. EJECUTA Y PONE STOP LOSS
   - Compra las acciones
   - Pone un stop loss (si baja X%, vende automatico para no perder mas)

6. GUARDA EN MEMORIA
   - Anota la decision para aprender de errores
```

---

## Reglas de Seguridad (MUY IMPORTANTES)

El bot tiene reglas que NUNCA rompe:

| Regla | Que significa |
|-------|---------------|
| **Max 20% por posicion** | Nunca pone mas del 20% del dinero en una sola accion |
| **Max 3 posiciones** | Maximo 3 acciones diferentes a la vez |
| **Stop loss -8%** | Si pierde 8%, vende automatico |
| **Circuit breaker -5%** | Si pierde 5% en un dia, PARA de operar |
| **3 perdidas seguidas** | Para y analiza que esta pasando |

---

## El Descubrimiento Importante: Regimen-Aware

Descubrimos con backtest (simulacion del pasado) que:

- En **mercado alcista**: El bot gana +$2,993
- En **mercado bajista**: El bot PERDIA -$944

**Por que?** Porque seguia comprando cuando todo bajaba!

**Solucion**: Ahora el bot detecta el regimen y en mercados bajistas:
- BLOQUEA todas las estrategias de compra
- Se queda en CASH (dinero en efectivo)
- Espera a que el mercado mejore

**Resultado**: Evitamos perder esos $944. Es mejor no hacer nada que perder dinero.

---

## Archivos Importantes

| Archivo | Que contiene |
|---------|--------------|
| `src/mcp_server/server.py` | Las 34 herramientas |
| `src/ensemble/strategy_ensemble.py` | El sistema que combina las 7 estrategias |
| `src/regime/detector.py` | El detector de regimen de mercado |
| `strategies/` | Las 7 estrategias individuales |
| `src/risk/monitor.py` | El sistema de control de riesgos |

---

## Comandos Utiles

```bash
# Escanear oportunidades
python -m src.ensemble.scanner SPY AAPL MSFT NVDA

# Ver escaneo detallado
python -m src.ensemble.scanner --detail high

# Correr backtest (simulacion)
python -m src.ensemble.backtester

# Correr tests
python -m pytest tests/ -v
```

---

## Resumen Final

1. **7 estrategias** miran el mercado desde diferentes angulos
2. **El ensemble** combina sus opiniones para una decision mas segura
3. **El detector de regimen** evita operar cuando el mercado esta mal
4. **34 herramientas** analizan todo: precios, riesgo, noticias, patrones...
5. **Reglas estrictas** protegen el dinero de perdidas grandes

**El objetivo**: Ganar dinero de forma CONSISTENTE, evitando las grandes perdidas. No se trata de ganar mucho rapido, sino de ganar poco a poco sin arriesgar todo.

---

*"El mejor trade es el que NO haces cuando las condiciones no son buenas."*
