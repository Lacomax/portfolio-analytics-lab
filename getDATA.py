import yfinance as yf
import pandas as pd
import ssl
import certifi
import os

# Configurar certificados SSL
def setup_ssl():
    """Configurar entorno SSL para yfinance"""
    # Añadir certificados de certifi al contexto SSL
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    ssl._create_default_https_context = ssl._create_unverified_context
    
    # Configurar variable de entorno para certificados
    os.environ['SSL_CERT_FILE'] = certifi.where()

# Configurar SSL
setup_ssl()

# Descargar datos
try:
    data = yf.download(
        "^GDAXI",
        period="30d",
        interval="1d",
        auto_adjust=True,
        progress=True
    )
    
    if not data.empty:
        data.to_csv("DAX_1min_fixed.csv")
        print("Descarga exitosa!")
    else:
        print("Datos vacíos. Puede haber problemas con el símbolo.")
        
except Exception as e:
    print(f"Error final: {e}")