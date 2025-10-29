#!/usr/bin/env python3
"""
Analiza el JSON de resultados de optimización para encontrar el mejor candidato
para inversión
"""
import json
import sys

def analyze_results(json_path='optimization_results.json'):
    """Analiza resultados y muestra candidatos para inversión"""

    try:
        with open(json_path, 'r') as f:
            data = json.load(f)
    except FileNotFoundError:
        print(f"❌ No se encontró el archivo: {json_path}")
        sys.exit(1)

    all_results = data.get('all_results', [])

    if not all_results:
        print("❌ No hay resultados en el JSON")
        sys.exit(1)

    print("="*70)
    print("📊 ANÁLISIS DE RESULTADOS DE OPTIMIZACIÓN")
    print("="*70)

    # Separar normales vs invertidos
    normal_results = [r for r in all_results if not r.get('is_inverted', False)]
    inverted_results = [r for r in all_results if r.get('is_inverted', False)]

    print(f"\n📈 Total resultados: {len(all_results)}")
    print(f"   Normales:   {len(normal_results)}")
    print(f"   Invertidos: {len(inverted_results)}")

    # Mejor de todos
    best_overall = max(all_results, key=lambda x: x.get('fitness_score', -999999))
    print(f"\n🏆 MEJOR DE TODOS:")
    print(f"   PnL:      €{best_overall['pnl']:>12,.2f}")
    print(f"   Return:   {best_overall['total_return']*100:>12.2f}%")
    print(f"   Sharpe:   {best_overall['sharpe_ratio']:>12.2f}")
    print(f"   Trades:   {best_overall['num_trades']:>12}")
    print(f"   Fitness:  {best_overall['fitness_score']:>12.2f}")
    print(f"   Invertido: {'SÍ' if best_overall['is_inverted'] else 'NO'}")

    if normal_results:
        # Mejor normal
        best_normal = max(normal_results, key=lambda x: x.get('fitness_score', -999999))
        print(f"\n🏆 MEJOR NORMAL:")
        print(f"   PnL:      €{best_normal['pnl']:>12,.2f}")
        print(f"   Fitness:  {best_normal['fitness_score']:>12.2f}")

        # Peor normal (candidato a invertir)
        worst_normal = min(normal_results, key=lambda x: x.get('fitness_score', -999999))
        print(f"\n💀 PEOR NORMAL (Candidato a invertir):")
        print(f"   PnL:      €{worst_normal['pnl']:>12,.2f}")
        print(f"   Return:   {worst_normal['total_return']*100:>12.2f}%")
        print(f"   Sharpe:   {worst_normal['sharpe_ratio']:>12.2f}")
        print(f"   Trades:   {worst_normal['num_trades']:>12}")
        print(f"   Fitness:  {worst_normal['fitness_score']:>12.2f}")
        print(f"\n   📋 PARÁMETROS:")
        for key, value in worst_normal['parameters'].items():
            if isinstance(value, float):
                print(f"      {key:25} = {value:.3f}")
            else:
                print(f"      {key:25} = {value}")

        # Predicción si se invirtiera
        print(f"\n🔮 PREDICCIÓN SI SE INVIERTE:")
        predicted_pnl = -worst_normal['pnl']
        print(f"   PnL esperado: €{predicted_pnl:>12,.2f}")

        if predicted_pnl > best_overall['pnl']:
            print(f"   🎉 ¡ESTO SERÍA MEJOR QUE EL MEJOR ACTUAL!")
            print(f"   Mejora potencial: €{predicted_pnl - best_overall['pnl']:>12,.2f}")
        else:
            print(f"   ⚠️ Aún sería peor que el mejor actual")
            print(f"   Diferencia: €{predicted_pnl - best_overall['pnl']:>12,.2f}")

    # Top 5 peores normales (candidatos a invertir)
    if len(normal_results) >= 5:
        print(f"\n📉 TOP 5 PEORES NORMALES (Candidatos a invertir):")
        worst_5 = sorted(normal_results, key=lambda x: x.get('pnl', 0))[:5]
        for i, result in enumerate(worst_5, 1):
            predicted_pnl = -result['pnl']
            print(f"\n   {i}. PnL actual: €{result['pnl']:>10,.2f}  →  Invertido: €{predicted_pnl:>10,.2f}")
            print(f"      Trades: {result['num_trades']:>4}  |  Win Rate: {result['win_rate']*100:>5.1f}%")

    print("\n" + "="*70)
    print("💡 TIP: Ejecuta 'python run_optimization.py --quick' para que")
    print("    el optimizador automáticamente pruebe la inversión del peor")
    print("="*70)

if __name__ == "__main__":
    if len(sys.argv) > 1:
        analyze_results(sys.argv[1])
    else:
        analyze_results()
