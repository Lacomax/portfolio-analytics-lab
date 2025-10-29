# setup_optimizer.py - Script de instalación y verificación
"""
Script para verificar y configurar el entorno optimizado
"""

import sys
import os
import subprocess

def check_and_install_dependencies():
    """Verifica e instala dependencias necesarias"""
    required = {
        'numpy': '1.20.0',
        'pandas': '1.3.0',
        'numba': '0.53.0',
        'matplotlib': '3.3.0'
    }
    
    print("Verificando dependencias...")
    missing = []
    
    for package, min_version in required.items():
        try:
            module = __import__(package)
            version = getattr(module, '__version__', '0.0.0')
            print(f"  ✓ {package} {version}")
        except ImportError:
            missing.append(package)
            print(f"  ✗ {package} no instalado")
    
    if missing:
        print(f"\nInstalando paquetes faltantes: {', '.join(missing)}")
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install"] + missing)
            print("✅ Dependencias instaladas correctamente")
        except:
            print("❌ Error instalando dependencias. Ejecuta manualmente:")
            print(f"   pip install {' '.join(missing)}")
            return False
    
    return True

def verify_files():
    """Verifica que todos los archivos necesarios existan"""
    required_files = [
        'config.py',
        'utils.py',
        'metrics.py',
        'risk_management.py',
        'reporting.py'
    ]
    
    optional_files = [
        'backtest.py',
        'backtest_advanced.py',
        'signals_advanced.py',
        'optimizer.py'
    ]
    
    print("\nVerificando archivos...")
    
    missing_required = []
    for file in required_files:
        if os.path.exists(file):
            print(f"  ✓ {file}")
        else:
            missing_required.append(file)
            print(f"  ✗ {file} FALTANTE (requerido)")
    
    for file in optional_files:
        if os.path.exists(file):
            print(f"  ✓ {file}")
        else:
            print(f"  ⚠ {file} no encontrado (opcional)")
    
    if missing_required:
        print(f"\n❌ Archivos requeridos faltantes: {', '.join(missing_required)}")
        return False
    
    return True

def test_optimization():
    """Ejecuta una prueba rápida de optimización"""
    print("\nEjecutando prueba rápida...")
    
    try:
        # Importar módulos
        from utils import load_csv
        from config import CSV_PATH
        
        # Intentar cargar datos
        print("  Cargando datos...")
        df = load_csv(CSV_PATH)
        print(f"  ✓ Datos cargados: {len(df)} barras")
        
        # Probar backtest
        print("  Probando backtest...")
        
        # Intentar con versión optimizada primero
        try:
            from backtest_optimized import backtest_bb_strategy_optimized
            result = backtest_bb_strategy_optimized(
                df, wf=7, ws=40, sf=2.0, ss=1.5,
                stop_pct=1.5, tp_pct=2.5, spread=0.0, slippage=0.0,
                invert_strategy=False
            )
            print("  ✓ Usando backtest OPTIMIZADO")
        except ImportError:
            # Fallback a versión estándar
            from backtest import backtest_bb_strategy
            result = backtest_bb_strategy(
                df, wf=7, ws=40, sf=2.0, ss=1.5,
                stop_pct=1.5, tp_pct=2.5, spread=0.0, slippage=0.0,
                invert_strategy=False
            )
            print("  ✓ Usando backtest ESTÁNDAR")
        
        if result['fitness'] > -999:
            print(f"  ✓ Backtest exitoso: {len(result['trades'])} trades")
            return True
        else:
            print("  ⚠ Backtest sin trades válidos")
            return True  # No es un error fatal
            
    except Exception as e:
        print(f"  ✗ Error en prueba: {e}")
        return False

def main():
    print("="*60)
    print("SETUP DE OPTIMIZADOR DE TRADING")
    print("="*60)
    
    # Paso 1: Verificar dependencias
    if not check_and_install_dependencies():
        print("\n❌ Setup fallido: dependencias")
        return 1
    
    # Paso 2: Verificar archivos
    if not verify_files():
        print("\n❌ Setup fallido: archivos faltantes")
        return 1
    
    # Paso 3: Test de funcionamiento
    if not test_optimization():
        print("\n⚠ Test de optimización con problemas")
        print("   Pero puedes intentar ejecutar main_ultra.py")
    
    print("\n" + "="*60)
    print("✅ SETUP COMPLETADO")
    print("="*60)
    print("\nAhora puedes ejecutar:")
    print("  python main_ultra.py     # Para versión optimizada")
    print("  python main.py           # Para versión estándar")
    print("  python main_advanced.py  # Para versión avanzada")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())