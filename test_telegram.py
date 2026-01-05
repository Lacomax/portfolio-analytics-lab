#!/usr/bin/env python3
"""Test Telegram connection"""
import os
import requests
from dotenv import load_dotenv

load_dotenv()

token = os.getenv('TELEGRAM_BOT_TOKEN')
chat_id = os.getenv('TELEGRAM_CHAT_ID')

if not token or token == 'tu-token-aqui':
    print("❌ TELEGRAM_BOT_TOKEN no configurado")
    print("   Edita .env con tu token de @BotFather")
    exit(1)

if not chat_id or chat_id == 'tu-chat-id-aqui':
    print("❌ TELEGRAM_CHAT_ID no configurado")
    print("   Edita .env con tu ID de @userinfobot")
    exit(1)

# Enviar mensaje de prueba
url = f"https://api.telegram.org/bot{token}/sendMessage"
data = {
    'chat_id': chat_id,
    'text': '🤖 Tradebot conectado!\n\nRecibirás notificaciones de:\n• Señales de trading\n• Entradas/salidas\n• Alertas de riesgo',
    'parse_mode': 'HTML'
}

try:
    response = requests.post(url, data=data, timeout=10)
    if response.status_code == 200:
        print("✅ Telegram configurado correctamente!")
        print("   Revisa tu chat de Telegram")
    else:
        print(f"❌ Error: {response.json()}")
except Exception as e:
    print(f"❌ Error de conexión: {e}")
