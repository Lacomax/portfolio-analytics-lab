import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

# Parámetros ajustables
fast_window = 10
fast_std = 1.5
slow_window = 50
slow_std = 2.5
initial_capital = 10000

# Leer datos
ohlc = pd.read_csv('OHLC_data.csv', parse_dates=['Time'], index_col='Time').sort_index()

# Calcular Bandas de Bollinger
for window, std, prefix in [(10, 1.5, 'fast'), (50, 2.5, 'slow')]:
    ohlc[f'MA_{prefix}'] = ohlc['Close'].rolling(window).mean()
    ohlc[f'STD_{prefix}'] = ohlc['Close'].rolling(window).std(ddof=0)
    ohlc[f'Upper_{prefix}'] = ohlc[f'MA_{prefix}'] + std * ohlc[f'STD_{prefix}']
    ohlc[f'Lower_{prefix}'] = ohlc[f'MA_{prefix}'] - std * ohlc[f'STD_{prefix}']

# Generar señales
conditions_long = (ohlc['Upper_fast'].shift(1) < ohlc['Lower_slow'].shift(1)) & (ohlc['Upper_fast'] >= ohlc['Lower_slow'])
conditions_short = (ohlc['Lower_fast'].shift(1) > ohlc['Upper_slow'].shift(1)) & (ohlc['Lower_fast'] <= ohlc['Upper_slow'])

ohlc['Signal'] = np.select([conditions_long, conditions_short], [1, -1], 0)

# Simulación del backtest
capital = 10000
position, entry_price, profit = 0, 0, 0
profits = []

for time, row in ohlc.iterrows():
    if row['Signal'] == 1:
        if position <= 0:
            if position == -1:
                profit = entry_price - row['Close']
                capital += profit
            position, entry_price = 1, row['Close']
        
    elif row['Signal'] == -1:
        if position >= 0:
            if position == 1:
                profit = row['Close'] - entry_price
                capital += profit
            position, entry_price = -1, row['Close']

# Cierre posición final
if position != 0:
    final_profit = (ohlc.iloc[-1]['Close'] - entry_price) * position
    capital += final_profit

print(f"Capital final: {capital:.2f}")

# Visualización
ohlc[['Close', 'Upper_fast', 'Lower_fast', 'Upper_slow', 'Lower_slow']].plot(figsize=(14,7))
plt.title('Backtesting Estrategia Bollinger')
plt.show()
