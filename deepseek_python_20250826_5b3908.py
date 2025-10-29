import numpy as np
import pandas as pd
from numba import jit
from itertools import product
import warnings
warnings.filterwarnings('ignore')

# Configuración base para optimización
class OptimizedTradingBot:
    def __init__(self):
        self.INITIAL_CAPITAL = 10000.0
        self.COMMISSION = 0.0002  # Ultra bajo para HFT
        self.TIMEFRAME = '1m'     # Timeframe específico

        # Rango de parámetros para optimización
        self.param_ranges = {
            'ema_fast': range(3, 15, 2),
            'ema_slow': range(10, 30, 3),
            'rsi_period': range(5, 20, 2),
            'atr_period': range(5, 20, 2),
            'rsi_overbought': range(60, 80, 2),
            'rsi_oversold': range(20, 40, 2),
            'risk_per_trade': [0.005, 0.0075, 0.01, 0.0125],
            'trailing_multiplier': [1.0, 1.25, 1.5, 1.75, 2.0]
        }

    @staticmethod
    @jit(nopython=True)
    def calculate_ema(prices, period):
        ema = np.zeros_like(prices)
        multiplier = 2.0 / (period + 1)
        ema[0] = prices[0]

        for i in range(1, len(prices)):
            ema[i] = (prices[i] - ema[i-1]) * multiplier + ema[i-1]
        return ema

    @staticmethod
    @jit(nopython=True)
    def calculate_rsi(prices, period):
        deltas = np.diff(prices)
        seed = deltas[:period+1]
        up = seed[seed >= 0].sum()/period
        down = -seed[seed < 0].sum()/period
        rs = up/down
        rsi = np.zeros_like(prices)
        rsi[:period] = 100. - 100./(1.+rs)

        for i in range(period, len(prices)):
            delta = deltas[i-1]
            if delta > 0:
                upval = delta
                downval = 0.
            else:
                upval = 0.
                downval = -delta

            up = (up*(period-1) + upval)/period
            down = (down*(period-1) + downval)/period
            rs = up/down
            rsi[i] = 100. - 100./(1.+rs)

        return rsi

    @staticmethod
    @jit(nopython=True)
    def calculate_atr(high, low, close, period):
        tr = np.zeros(len(high))
        tr[0] = high[0] - low[0]

        for i in range(1, len(high)):
            tr[i] = max(high[i] - low[i],
                        abs(high[i] - close[i-1]),
                        abs(low[i] - close[i-1]))

        atr = np.zeros_like(tr)
        atr[period] = tr[1:period+1].mean()

        for i in range(period+1, len(tr)):
            atr[i] = (atr[i-1] * (period-1) + tr[i]) / period

        return atr

    @staticmethod
    @jit(nopython=True)
    def calculate_macd(prices, fast=12, slow=26, signal=9):
        ema_fast = OptimizedTradingBot.calculate_ema(prices, fast)
        ema_slow = OptimizedTradingBot.calculate_ema(prices, slow)
        macd = ema_fast - ema_slow
        signal_line = OptimizedTradingBot.calculate_ema(macd, signal)
        histogram = macd - signal_line
        return macd, signal_line, histogram

    def generate_signals(self, df, params):
        closes = df['C'].values
        highs = df['H'].values
        lows = df['L'].values

        # Calcular todos los indicadores
        ema_fast = self.calculate_ema(closes, params['ema_fast'])
        ema_slow = self.calculate_ema(closes, params['ema_slow'])
        rsi = self.calculate_rsi(closes, params['rsi_period'])
        atr = self.calculate_atr(highs, lows, closes, params['atr_period'])
        macd, signal, hist = self.calculate_macd(closes, 12, 26, 9)

        signals = np.zeros(len(closes), dtype=np.int8)

        for i in range(max(params['ema_slow'], params['rsi_period'], params['atr_period']), len(closes)):
            # Condiciones de entrada mejoradas
            price_above_slow = closes[i] > ema_slow[i]
            trend_strength = abs(closes[i] - ema_slow[i]) > atr[i] * 0.3
            macd_bullish = macd[i] > signal[i] and macd[i-1] <= signal[i-1]
            macd_bearish = macd[i] < signal[i] and macd[i-1] >= signal[i-1]

            # Señal de compra con confirmación múltiple
            if (ema_fast[i] > ema_slow[i] and ema_fast[i-1] <= ema_slow[i-1] and
                rsi[i] < params['rsi_overbought'] and price_above_slow and
                trend_strength and macd_bullish and hist[i] > 0):
                signals[i] = 1

            # Señal de venta con confirmación múltiple
            elif (ema_fast[i] < ema_slow[i] and ema_fast[i-1] >= ema_slow[i-1] and
                  rsi[i] > params['rsi_oversold'] and not price_above_slow and
                  trend_strength and macd_bearish and hist[i] < 0):
                signals[i] = -1

        return signals, atr

    def backtest(self, df, params):
        closes = df['C'].values
        signals, atr = self.generate_signals(df, params)

        capital = self.INITIAL_CAPITAL
        position = 0
        entry_price = 0
        stop_loss = 0
        trailing_stop = 0
        trades = []
        equity_curve = [capital]

        for i in range(len(closes)):
            current_price = closes[i]

            # Gestión de posición existente
            if position > 0:
                # Actualizar trailing stop
                new_trailing_stop = current_price - atr[i] * params['trailing_multiplier']
                trailing_stop = max(trailing_stop, new_trailing_stop) if trailing_stop != 0 else new_trailing_stop

                # Verificar stop loss o trailing stop
                if current_price <= trailing_stop or current_price <= stop_loss:
                    exit_price = min(current_price, stop_loss, trailing_stop)
                    pnl = position * (exit_price - entry_price) * (1 - 2*self.COMMISSION)
                    capital += pnl
                    trades.append(('LONG', entry_price, exit_price, pnl, i))
                    position = 0
                    trailing_stop = 0

            elif position < 0:
                # Lógica para posiciones cortas (similar)
                pass

            # Apertura de nuevas posiciones
            if position == 0 and signals[i] != 0:
                position_size = (capital * params['risk_per_trade']) / atr[i]

                if signals[i] == 1:  # Largo
                    entry_price = current_price
                    stop_loss = entry_price - atr[i] * 1.5
                    trailing_stop = entry_price - atr[i] * params['trailing_multiplier']
                    position = position_size
                    capital -= position_size * entry_price * (1 + self.COMMISSION)

        # Calcular métricas
        if len(trades) == 0:
            return None

        total_trades = len(trades)
        winning_trades = len([t for t in trades if t[3] > 0])
        win_rate = winning_trades / total_trades
        total_return = (capital - self.INITIAL_CAPITAL) / self.INITIAL_CAPITAL * 100

        equity_array = np.array(equity_curve)
        peak = np.maximum.accumulate(equity_array)
        drawdown = (peak - equity_array) / peak * 100
        max_drawdown = np.max(drawdown)

        returns = np.diff(equity_array) / equity_array[:-1]
        sharpe_ratio = np.mean(returns) / (np.std(returns) + 1e-10) * np.sqrt(525600)  # 1m data

        return {
            'final_capital': capital,
            'total_trades': total_trades,
            'win_rate': win_rate,
            'total_return': total_return,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe_ratio,
            'params': params
        }

    def optimize_parameters(self, df, max_combinations=1000):
        best_result = None
        best_score = -np.inf
        combinations_tested = 0

        # Generar combinaciones de parámetros
        param_combinations = list(product(
            self.param_ranges['ema_fast'],
            self.param_ranges['ema_slow'],
            self.param_ranges['rsi_period'],
            self.param_ranges['atr_period'],
            self.param_ranges['rsi_overbought'],
            self.param_ranges['rsi_oversold'],
            self.param_ranges['risk_per_trade'],
            self.param_ranges['trailing_multiplier']
        ))

        # Limitar número de combinaciones
        if len(param_combinations) > max_combinations:
            param_combinations = param_combinations[:max_combinations]

        for combo in param_combinations:
            params = {
                'ema_fast': combo[0],
                'ema_slow': combo[1],
                'rsi_period': combo[2],
                'atr_period': combo[3],
                'rsi_overbought': combo[4],
                'rsi_oversold': combo[5],
                'risk_per_trade': combo[6],
                'trailing_multiplier': combo[7]
            }

            result = self.backtest(df, params)
            if result is None:
                continue

            # Función de score personalizada (peso: Sharpe > Return > Drawdown)
            score = (result['sharpe_ratio'] * 0.5 +
                    result['total_return'] * 0.3 -
                    result['max_drawdown'] * 0.2)

            if score > best_score:
                best_score = score
                best_result = result

            combinations_tested += 1
            if combinations_tested % 100 == 0:
                print(f"Tested {combinations_tested} combinations...")

        return best_result

# Uso del bot
if __name__ == "__main__":
    bot = OptimizedTradingBot()

    # Cargar datos (asegúrate de que el CSV tenga columnas: T, O, H, L, C)
    df = pd.read_csv('../OHLC_data.csv')
    df['T'] = pd.to_datetime(df['T'])
    df = df.sort_values('T').reset_index(drop=True)

    # Optimizar parámetros
    print("Starting optimization...")
    best_result = bot.optimize_parameters(df)

    if best_result:
        print("\n=== Best Parameters Found ===")
        print(f"EMA Fast: {best_result['params']['ema_fast']}")
        print(f"EMA Slow: {best_result['params']['ema_slow']}")
        print(f"RSI Period: {best_result['params']['rsi_period']}")
        print(f"ATR Period: {best_result['params']['atr_period']}")
        print(f"RSI Overbought: {best_result['params']['rsi_overbought']}")
        print(f"RSI Oversold: {best_result['params']['rsi_oversold']}")
        print(f"Risk per Trade: {best_result['params']['risk_per_trade']}")
        print(f"Trailing Stop Multiplier: {best_result['params']['trailing_multiplier']}")

        print("\n=== Performance Metrics ===")
        print(f"Final Capital: ${best_result['final_capital']:.2f}")
        print(f"Total Return: {best_result['total_return']:.2f}%")
        print(f"Total Trades: {best_result['total_trades']}")
        print(f"Win Rate: {best_result['win_rate']:.2%}")
        print(f"Max Drawdown: {best_result['max_drawdown']:.2f}%")
        print(f"Sharpe Ratio: {best_result['sharpe_ratio']:.2f}")
    else:
        print("No viable strategy found with current parameters")
