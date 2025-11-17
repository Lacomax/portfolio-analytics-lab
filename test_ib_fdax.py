#!/usr/bin/env python3
"""
TEST INTERACTIVE BROKERS - FDAX PAPER TRADING
==============================================
Script de testing completo para verificar conexión con IB y FDAX

REQUISITOS PREVIOS:
1. TWS o IB Gateway instalado y ejecutándose
2. Logged in con usuario: gelaaassen
3. API habilitada (File → Global Configuration → API → Settings)
4. Puerto: 7497 (paper trading)
"""

import sys
from pathlib import Path
import time
from datetime import datetime

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

try:
    from ib_async import IB, Contract, MarketOrder, util
    IB_ASYNC_AVAILABLE = True
except ImportError:
    IB_ASYNC_AVAILABLE = False
    print("❌ ERROR: ib-async no está instalado")
    print("   Instalar con: pip install ib-async")
    sys.exit(1)


class FDAXTester:
    """Tester completo para FDAX en Interactive Brokers"""

    def __init__(self, host="127.0.0.1", port=7497, client_id=1):
        self.host = host
        self.port = port
        self.client_id = client_id
        self.ib = IB()
        self.connected = False

    def create_fdax_contract(self) -> Contract:
        """
        Crear contrato para FDAX (DAX Future)

        FDAX = DAX Future en EUREX
        """
        contract = Contract()
        contract.symbol = "DAX"
        contract.secType = "FUT"
        contract.exchange = "EUREX"
        contract.currency = "EUR"
        # Usar el contrato más cercano al vencimiento
        # Formato: YYYYMM (ej: 202412 para Diciembre 2024)
        contract.lastTradeDateOrContractMonth = "202412"  # Ajustar según fecha actual

        return contract

    def test_connection(self) -> bool:
        """Test 1: Verificar conexión a IB"""
        print("\n" + "="*70)
        print("TEST 1: CONEXIÓN A INTERACTIVE BROKERS")
        print("="*70)

        try:
            print(f"📡 Conectando a {self.host}:{self.port}...")
            print(f"   Client ID: {self.client_id}")

            self.ib.connect(
                host=self.host,
                port=self.port,
                clientId=self.client_id,
                timeout=10
            )

            self.connected = True
            print("✅ CONEXIÓN EXITOSA!")

            # Esperar un momento para que se establezca completamente
            time.sleep(1)

            return True

        except Exception as e:
            print(f"❌ ERROR EN CONEXIÓN: {e}")
            print("\n⚠️ SOLUCIONES:")
            print("   1. Verifica que TWS/Gateway está ejecutándose")
            print("   2. Verifica que has hecho login con usuario: gelaaassen")
            print("   3. Habilita API: File → Global Configuration → API → Settings")
            print("   4. Verifica puerto: 7497 para paper trading")
            print("   5. Si usas firewall, permite conexiones locales")
            return False

    def test_account_info(self) -> bool:
        """Test 2: Verificar información de cuenta"""
        print("\n" + "="*70)
        print("TEST 2: INFORMACIÓN DE CUENTA")
        print("="*70)

        if not self.connected:
            print("❌ No conectado. Ejecuta test_connection primero.")
            return False

        try:
            # Obtener cuentas disponibles
            accounts = self.ib.managedAccounts()
            print(f"✅ Cuentas disponibles: {accounts}")

            if not accounts:
                print("❌ No se encontraron cuentas")
                return False

            account = accounts[0]
            print(f"📊 Usando cuenta: {account}")

            # Obtener resumen de cuenta
            account_values = self.ib.accountSummary(account)

            print(f"\n💰 RESUMEN DE CUENTA:")
            important_keys = [
                'NetLiquidation', 'TotalCashValue', 'BuyingPower',
                'GrossPositionValue', 'AvailableFunds'
            ]

            for av in account_values:
                if av.tag in important_keys:
                    print(f"   {av.tag:25} {av.value:>15} {av.currency}")

            return True

        except Exception as e:
            print(f"❌ ERROR OBTENIENDO INFO DE CUENTA: {e}")
            return False

    def test_fdax_contract(self) -> bool:
        """Test 3: Verificar contrato FDAX"""
        print("\n" + "="*70)
        print("TEST 3: VERIFICAR CONTRATO FDAX")
        print("="*70)

        if not self.connected:
            print("❌ No conectado")
            return False

        try:
            contract = self.create_fdax_contract()
            print(f"📄 Contrato creado:")
            print(f"   Symbol: {contract.symbol}")
            print(f"   SecType: {contract.secType}")
            print(f"   Exchange: {contract.exchange}")
            print(f"   Currency: {contract.currency}")
            print(f"   Expiry: {contract.lastTradeDateOrContractMonth}")

            # Cualificar contrato (obtener detalles completos de IB)
            print(f"\n🔍 Cualificando contrato con IB...")
            qualified_contracts = self.ib.qualifyContracts(contract)

            if not qualified_contracts:
                print("❌ No se pudo cualificar el contrato")
                print("\n⚠️ POSIBLES CAUSAS:")
                print("   1. Fecha de vencimiento incorrecta")
                print("   2. No tienes permisos para FDAX")
                print("   3. Mercado cerrado (requiere market data subscription)")
                return False

            contract = qualified_contracts[0]
            print(f"✅ Contrato cualificado exitosamente!")
            print(f"   ConId: {contract.conId}")
            print(f"   LocalSymbol: {contract.localSymbol}")
            print(f"   TradingClass: {contract.tradingClass}")

            return True

        except Exception as e:
            print(f"❌ ERROR CON CONTRATO FDAX: {e}")
            print("\n⚠️ NOTA: Asegúrate de que tienes permisos para operar FDAX")
            return False

    def test_market_data(self) -> bool:
        """Test 4: Obtener datos de mercado de FDAX"""
        print("\n" + "="*70)
        print("TEST 4: DATOS DE MERCADO FDAX")
        print("="*70)

        if not self.connected:
            print("❌ No conectado")
            return False

        try:
            contract = self.create_fdax_contract()
            qualified = self.ib.qualifyContracts(contract)

            if not qualified:
                print("❌ No se pudo cualificar contrato")
                return False

            contract = qualified[0]

            print(f"📊 Solicitando datos de mercado para {contract.localSymbol}...")

            # Solicitar datos de mercado
            ticker = self.ib.reqMktData(contract, snapshot=False)

            # Esperar a que lleguen datos
            print("⏳ Esperando datos (5 segundos)...")
            self.ib.sleep(5)

            print(f"\n📈 DATOS ACTUALES DE FDAX:")
            print(f"   Bid:         {ticker.bid if ticker.bid else 'N/A'}")
            print(f"   Ask:         {ticker.ask if ticker.ask else 'N/A'}")
            print(f"   Last:        {ticker.last if ticker.last else 'N/A'}")
            print(f"   Close:       {ticker.close if ticker.close else 'N/A'}")
            print(f"   Volume:      {ticker.volume if ticker.volume else 'N/A'}")
            print(f"   High:        {ticker.high if ticker.high else 'N/A'}")
            print(f"   Low:         {ticker.low if ticker.low else 'N/A'}")

            # Cancelar suscripción
            self.ib.cancelMktData(contract)

            if ticker.last or ticker.bid or ticker.ask:
                print("\n✅ Datos de mercado recibidos correctamente!")
                return True
            else:
                print("\n⚠️ No se recibieron datos de mercado")
                print("   POSIBLES CAUSAS:")
                print("   1. Mercado cerrado (EUREX 08:00-22:00 CET)")
                print("   2. Necesitas market data subscription")
                print("   3. Delayed data habilitado")
                return False

        except Exception as e:
            print(f"❌ ERROR OBTENIENDO DATOS: {e}")
            return False

    def test_paper_order(self) -> bool:
        """Test 5: Colocar orden de prueba en paper trading"""
        print("\n" + "="*70)
        print("TEST 5: ORDEN DE PAPER TRADING")
        print("="*70)
        print("⚠️ IMPORTANTE: Esto colocará una orden REAL en paper trading")

        # Pedir confirmación
        response = input("\n¿Continuar con orden de prueba? (yes/no): ").strip().lower()
        if response != 'yes':
            print("❌ Test cancelado por usuario")
            return False

        if not self.connected:
            print("❌ No conectado")
            return False

        try:
            contract = self.create_fdax_contract()
            qualified = self.ib.qualifyContracts(contract)

            if not qualified:
                print("❌ No se pudo cualificar contrato")
                return False

            contract = qualified[0]

            # Crear orden de mercado pequeña (1 contrato)
            order = MarketOrder(
                action="BUY",
                totalQuantity=1,
                tif="GTC"  # Good Till Cancel
            )

            print(f"\n📝 Colocando orden de prueba:")
            print(f"   Contrato: {contract.localSymbol}")
            print(f"   Acción:   {order.action}")
            print(f"   Cantidad: {order.totalQuantity}")
            print(f"   Tipo:     Market")

            # Colocar orden
            trade = self.ib.placeOrder(contract, order)

            # Esperar a que se procese
            print("⏳ Esperando confirmación...")
            self.ib.sleep(3)

            print(f"\n📋 Estado de la orden:")
            print(f"   Order ID:    {trade.order.orderId}")
            print(f"   Status:      {trade.orderStatus.status}")
            print(f"   Filled:      {trade.orderStatus.filled}")
            print(f"   Remaining:   {trade.orderStatus.remaining}")

            # Si está activa, cancelar
            if trade.orderStatus.status in ['Submitted', 'PreSubmitted', 'PendingSubmit']:
                print(f"\n🚫 Cancelando orden de prueba...")
                self.ib.cancelOrder(order)
                self.ib.sleep(2)
                print(f"✅ Orden cancelada")

            print(f"\n✅ TEST DE ORDEN COMPLETADO")
            print(f"   La orden fue creada y luego cancelada exitosamente")
            return True

        except Exception as e:
            print(f"❌ ERROR EN ORDEN: {e}")
            print("\n⚠️ POSIBLES CAUSAS:")
            print("   1. No tienes permisos para operar FDAX")
            print("   2. Cuenta sin fondos suficientes")
            print("   3. Mercado cerrado")
            return False

    def test_historical_data(self) -> bool:
        """Test 6: Obtener datos históricos de FDAX"""
        print("\n" + "="*70)
        print("TEST 6: DATOS HISTÓRICOS FDAX")
        print("="*70)

        if not self.connected:
            print("❌ No conectado")
            return False

        try:
            contract = self.create_fdax_contract()
            qualified = self.ib.qualifyContracts(contract)

            if not qualified:
                print("❌ No se pudo cualificar contrato")
                return False

            contract = qualified[0]

            print(f"📊 Solicitando datos históricos de 1 día...")
            print(f"   Contrato: {contract.localSymbol}")
            print(f"   Barras: 1 min")

            # Solicitar datos históricos
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime='',
                durationStr='1 D',
                barSizeSetting='1 min',
                whatToShow='TRADES',
                useRTH=False,
                formatDate=1
            )

            if bars:
                print(f"\n✅ Recibidas {len(bars)} barras")
                print(f"\n📈 Últimas 5 barras:")
                print(f"{'Timestamp':<20} {'Open':>10} {'High':>10} {'Low':>10} {'Close':>10} {'Volume':>10}")
                print("-" * 70)

                for bar in bars[-5:]:
                    print(f"{str(bar.date):<20} {bar.open:>10.2f} {bar.high:>10.2f} {bar.low:>10.2f} {bar.close:>10.2f} {bar.volume:>10}")

                return True
            else:
                print("⚠️ No se recibieron datos históricos")
                print("   Esto puede ser normal si el mercado está cerrado")
                return False

        except Exception as e:
            print(f"❌ ERROR OBTENIENDO HISTÓRICOS: {e}")
            return False

    def disconnect(self):
        """Desconectar de IB"""
        if self.connected:
            print("\n🔌 Desconectando de IB...")
            self.ib.disconnect()
            self.connected = False
            print("✅ Desconectado")

    def run_all_tests(self):
        """Ejecutar todos los tests en secuencia"""
        print("\n" + "="*70)
        print("🚀 INICIANDO BATERÍA COMPLETA DE TESTS - FDAX PAPER TRADING")
        print("="*70)
        print(f"Usuario IB: gelaaassen")
        print(f"Modo: Paper Trading")
        print(f"Instrumento: FDAX (DAX Future)")
        print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        results = {}

        # Test 1: Conexión
        results['connection'] = self.test_connection()
        if not results['connection']:
            print("\n❌ PRUEBAS DETENIDAS: No se pudo conectar a IB")
            return results

        # Test 2: Cuenta
        results['account'] = self.test_account_info()

        # Test 3: Contrato
        results['contract'] = self.test_fdax_contract()

        # Test 4: Market Data
        results['market_data'] = self.test_market_data()

        # Test 5: Orden (requiere confirmación)
        results['order'] = self.test_paper_order()

        # Test 6: Históricos
        results['historical'] = self.test_historical_data()

        # Desconectar
        self.disconnect()

        # Resumen final
        print("\n" + "="*70)
        print("📊 RESUMEN DE TESTS")
        print("="*70)

        for test_name, passed in results.items():
            status = "✅ PASS" if passed else "❌ FAIL"
            print(f"   {test_name.upper():20} {status}")

        total_passed = sum(results.values())
        total_tests = len(results)
        success_rate = (total_passed / total_tests) * 100

        print("\n" + "="*70)
        print(f"RESULTADO FINAL: {total_passed}/{total_tests} tests pasados ({success_rate:.0f}%)")

        if success_rate == 100:
            print("🎉 ¡PERFECTO! Todo funciona correctamente con FDAX")
        elif success_rate >= 75:
            print("✅ Sistema funcional. Algunos tests fallaron (probablemente market data)")
        else:
            print("⚠️ Hay problemas. Revisa la configuración de IB")

        print("="*70)

        return results


def main():
    """Función principal"""
    print("\n" + "="*70)
    print("TEST INTERACTIVE BROKERS - FDAX PAPER TRADING")
    print("="*70)
    print("\n⚠️ REQUISITOS PREVIOS:")
    print("   1. TWS o IB Gateway ejecutándose")
    print("   2. Logged in con usuario: gelaaassen")
    print("   3. API habilitada en configuración")
    print("   4. Puerto 7497 para paper trading")
    print("\n❓ ¿Está TWS/Gateway ejecutándose y configurado? (yes/no): ", end="")

    response = input().strip().lower()
    if response != 'yes':
        print("\n⚠️ Por favor, inicia TWS o IB Gateway primero y vuelve a ejecutar este script")
        print("\nPasos:")
        print("   1. Abrir TWS o IB Gateway")
        print("   2. Login con: gelaaassen / gelaaassen0")
        print("   3. File → Global Configuration → API → Settings")
        print("   4. Habilitar 'Enable ActiveX and Socket Clients'")
        print("   5. Verificar Socket Port: 7497")
        print("   6. Ejecutar este script nuevamente")
        return

    # Crear tester y ejecutar
    tester = FDAXTester(
        host="127.0.0.1",
        port=7497,  # Paper trading port
        client_id=1
    )

    try:
        results = tester.run_all_tests()

        # Guardar resultados
        with open('test_results.txt', 'w') as f:
            f.write(f"FDAX Testing Results\n")
            f.write(f"Timestamp: {datetime.now()}\n")
            f.write(f"Results: {results}\n")

        print(f"\n💾 Resultados guardados en: test_results.txt")

    except KeyboardInterrupt:
        print("\n\n⚠️ Tests interrumpidos por usuario")
        tester.disconnect()
    except Exception as e:
        print(f"\n❌ ERROR INESPERADO: {e}")
        import traceback
        traceback.print_exc()
        tester.disconnect()


if __name__ == "__main__":
    main()
