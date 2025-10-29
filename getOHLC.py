import requests
import numpy as np
import csv
import time
import os

def fetch_price(url, session):
    try:
        response = session.get(url, headers={"User-Agent": "XY"})
        data = response.json()
        buyPrice = float(data['Feeds'][0]['B'])
        return buyPrice
    except (requests.RequestException, ValueError, KeyError, IndexError) as e:
        print(f"Error: {e}")
        return None

def write_to_csv(data, filename):
    with open(filename, 'a', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(data)
    print(f"Wrote to CSV: {data}")

def main():
    url = 'https://marketools.plus500.com/Feeds/UpdateTable?instsIds=3017'
    csv_file = 'OHLC_data.csv'
    t_min = -1
    OHLC = [None, None, -np.inf, np.inf, None]

    # Escribir cabecera solo si el archivo no existe o está vacío
    if not os.path.exists(csv_file) or os.stat(csv_file).st_size == 0:
        write_to_csv(['Time', 'Open', 'High', 'Low', 'Close'], csv_file)

    with requests.Session() as session:
        while True:
            now = time.localtime()
            buyPrice = fetch_price(url, session)
            if buyPrice is None:
                time.sleep(10)
                continue

            if t_min != now.tm_min:
                if OHLC[0] is not None:
                    OHLC[4] = buyPrice  # Se fija el Close
                    write_to_csv(OHLC, csv_file)

                # Reiniciar la vela
                t_min = now.tm_min
                OHLC = [time.strftime("%Y/%m/%d %H:%M"), buyPrice, -np.inf, np.inf, None]
            else:
                OHLC[2] = max(OHLC[2], buyPrice)  # High
                OHLC[3] = min(OHLC[3], buyPrice)  # Low

            time.sleep(10)

if __name__ == "__main__":
    main()
