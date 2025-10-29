import yfinance as yf
import ssl

ssl._create_default_https_context = ssl._create_unverified_context

# Parámetros ajustables
symbol = '^GDAXI'
interval = '5m'
period = '7d'

# Obtener datos históricos
historical_data = yf.download(symbol, interval=interval, period=period)

# Preparar DataFrame
historical_df = historical_data.reset_index()

# Guardar en CSV
historical_df[['Datetime', 'Open', 'High', 'Low', 'Close']].rename(columns={'Datetime':'Time'}).to_csv('OHLC.csv', index=False)

print('Archivo OHLC.csv generado correctamente.')
