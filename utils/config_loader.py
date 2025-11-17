#!/usr/bin/env python3
"""
CONFIG LOADER
=============
Carga y valida el archivo de configuración config.yaml
Proporciona acceso fácil a todas las configuraciones del sistema
"""

import yaml
import os
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass
import warnings


@dataclass
class TradingConfig:
    """Configuración centralizada del trading bot"""

    def __init__(self, config_dict: Dict[str, Any]):
        self._config = config_dict

    def get(self, key: str, default: Any = None) -> Any:
        """
        Obtiene un valor de configuración usando notación de puntos

        Ejemplo:
            config.get('capital.initial')
            config.get('strategies.sma_crossover.params.fast_period')
        """
        keys = key.split('.')
        value = self._config

        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default

        return value

    def set(self, key: str, value: Any):
        """
        Establece un valor de configuración usando notación de puntos

        Ejemplo:
            config.set('capital.initial', 200000)
        """
        keys = key.split('.')
        config = self._config

        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]

        config[keys[-1]] = value

    @property
    def mode(self) -> str:
        """Modo de operación: backtest, paper, live, notify_only"""
        return self.get('mode', 'backtest')

    @property
    def initial_capital(self) -> float:
        """Capital inicial"""
        return self.get('capital.initial', 100000)

    @property
    def risk_per_trade(self) -> float:
        """Riesgo por trade"""
        return self.get('capital.risk_per_trade', 0.015)

    @property
    def max_positions(self) -> int:
        """Máximo número de posiciones simultáneas"""
        return self.get('capital.max_positions', 3)

    @property
    def commission(self) -> float:
        """Comisión por trade"""
        return self.get('costs.commission', 2.0)

    @property
    def slippage(self) -> float:
        """Slippage"""
        return self.get('costs.slippage', 0.0001)

    @property
    def spread_points(self) -> float:
        """Spread en puntos"""
        return self.get('costs.spread_points', 1.0)

    @property
    def point_value(self) -> float:
        """Valor de 1 punto"""
        return self.get('costs.point_value', 25)

    @property
    def enabled_strategies(self) -> Dict[str, Dict]:
        """Retorna diccionario de estrategias habilitadas"""
        strategies = self.get('strategies', {})
        return {
            name: config
            for name, config in strategies.items()
            if config.get('enabled', False)
        }

    @property
    def strategy_weights(self) -> Dict[str, float]:
        """Pesos de estrategias habilitadas"""
        enabled = self.enabled_strategies
        return {
            name: config.get('weight', 0.0)
            for name, config in enabled.items()
        }

    @property
    def ibkr_enabled(self) -> bool:
        """¿Está habilitado Interactive Brokers?"""
        return self.get('ibkr.enabled', False)

    @property
    def telegram_enabled(self) -> bool:
        """¿Están habilitadas las notificaciones de Telegram?"""
        return self.get('telegram.enabled', False)

    @property
    def auto_execute(self) -> bool:
        """¿Ejecutar trades automáticamente?"""
        return self.get('trading.auto_execute', False)

    @property
    def verbose(self) -> bool:
        """Modo verbose"""
        return self.get('testing.verbose', True)

    @property
    def data_file(self) -> str:
        """Archivo de datos para backtesting"""
        return self.get('backtest.data_file', 'OHLC_data.csv')

    @property
    def optimization_method(self) -> str:
        """Método de optimización"""
        return self.get('optimization.method', 'hybrid')

    def to_dict(self) -> Dict[str, Any]:
        """Retorna configuración completa como diccionario"""
        return self._config.copy()


class ConfigLoader:
    """Cargador de configuración con validación"""

    def __init__(self, config_path: str = 'config.yaml'):
        """
        Inicializa el cargador de configuración

        Args:
            config_path: Ruta al archivo config.yaml
        """
        self.config_path = Path(config_path)
        self.config: Optional[TradingConfig] = None

    def load(self) -> TradingConfig:
        """
        Carga y valida el archivo de configuración

        Returns:
            TradingConfig con la configuración cargada

        Raises:
            FileNotFoundError: Si el archivo no existe
            yaml.YAMLError: Si hay error al parsear YAML
            ValueError: Si la configuración es inválida
        """
        if not self.config_path.exists():
            raise FileNotFoundError(f"Archivo de configuración no encontrado: {self.config_path}")

        # Cargar YAML
        with open(self.config_path, 'r', encoding='utf-8') as f:
            config_dict = yaml.safe_load(f)

        if config_dict is None:
            raise ValueError("El archivo de configuración está vacío")

        # Crear objeto de configuración
        self.config = TradingConfig(config_dict)

        # Validar
        self.validate()

        return self.config

    def validate(self):
        """
        Valida la configuración cargada

        Raises:
            ValueError: Si hay errores de validación
        """
        if self.config is None:
            raise ValueError("No hay configuración cargada")

        errors = []

        # Validar modo
        valid_modes = ['backtest', 'paper', 'live', 'notify_only']
        if self.config.mode not in valid_modes:
            errors.append(f"Modo inválido '{self.config.mode}'. Debe ser uno de: {valid_modes}")

        # Validar capital
        if self.config.initial_capital <= 0:
            errors.append("Capital inicial debe ser > 0")

        # Validar riesgo
        if not (0 < self.config.risk_per_trade < 1):
            errors.append("risk_per_trade debe estar entre 0 y 1")

        # Validar estrategias
        strategies = self.config.enabled_strategies
        if len(strategies) == 0:
            warnings.warn("No hay estrategias habilitadas")

        # Validar pesos de estrategias
        total_weight = sum(self.config.strategy_weights.values())
        if abs(total_weight - 1.0) > 0.1 and len(strategies) > 0:
            warnings.warn(f"Suma de pesos de estrategias es {total_weight:.2f}, debería ser ~1.0")

        # Validar IB
        if self.config.mode in ['paper', 'live']:
            if not self.config.ibkr_enabled:
                errors.append(f"Modo '{self.config.mode}' requiere ibkr.enabled=true")

            # Advertencia si modo live
            if self.config.mode == 'live':
                is_paper = self.config.get('ibkr.account.paper_trading', True)
                if not is_paper:
                    warnings.warn("⚠️  ¡ADVERTENCIA! Modo LIVE con cuenta REAL activado. "
                                 "Esto ejecutará trades reales con dinero real.")

        # Validar Telegram
        if self.config.telegram_enabled:
            token = self.config.get('telegram.bot.token', '')
            chat_id = self.config.get('telegram.bot.chat_id', '')

            if not token or token == 'YOUR_BOT_TOKEN_HERE':
                errors.append("Telegram habilitado pero falta bot token válido")
            if not chat_id or chat_id == 'YOUR_CHAT_ID_HERE':
                errors.append("Telegram habilitado pero falta chat_id válido")

        # Validar archivo de datos
        if self.config.mode == 'backtest':
            data_file = self.config.data_file
            if not os.path.exists(data_file):
                errors.append(f"Archivo de datos no encontrado: {data_file}")

        # Si hay errores, lanzar excepción
        if errors:
            error_msg = "Errores de validación de configuración:\n" + "\n".join(f"  - {e}" for e in errors)
            raise ValueError(error_msg)

        return True

    def save(self, output_path: Optional[str] = None):
        """
        Guarda la configuración actual a un archivo YAML

        Args:
            output_path: Ruta del archivo de salida (por defecto: config.yaml)
        """
        if self.config is None:
            raise ValueError("No hay configuración para guardar")

        if output_path is None:
            output_path = self.config_path

        with open(output_path, 'w', encoding='utf-8') as f:
            yaml.dump(self.config.to_dict(), f, default_flow_style=False, allow_unicode=True)

        print(f"✅ Configuración guardada en: {output_path}")

    def print_summary(self):
        """Imprime resumen de la configuración"""
        if self.config is None:
            print("❌ No hay configuración cargada")
            return

        print("\n" + "=" * 70)
        print("CONFIGURACIÓN DEL TRADING BOT")
        print("=" * 70)

        print(f"\n🎯 MODO: {self.config.mode.upper()}")
        print(f"💰 Capital Inicial: €{self.config.initial_capital:,.0f}")
        print(f"⚠️  Riesgo por Trade: {self.config.risk_per_trade * 100:.2f}%")
        print(f"📊 Max Posiciones: {self.config.max_positions}")

        print(f"\n📈 ESTRATEGIAS HABILITADAS:")
        for name, weight in self.config.strategy_weights.items():
            print(f"   - {name:25} (peso: {weight:.2f})")

        print(f"\n💼 INTERACTIVE BROKERS:")
        print(f"   Habilitado: {'✅ Sí' if self.config.ibkr_enabled else '❌ No'}")
        if self.config.ibkr_enabled:
            is_paper = self.config.get('ibkr.account.paper_trading', True)
            print(f"   Cuenta: {'📝 Paper Trading' if is_paper else '💰 LIVE REAL'}")

        print(f"\n📱 TELEGRAM:")
        print(f"   Habilitado: {'✅ Sí' if self.config.telegram_enabled else '❌ No'}")

        print(f"\n🤖 TRADING AUTOMÁTICO:")
        print(f"   Auto-Execute: {'✅ Sí' if self.config.auto_execute else '❌ No (solo avisos)'}")

        print("\n" + "=" * 70)


def load_config(config_path: str = 'config.yaml') -> TradingConfig:
    """
    Función de conveniencia para cargar configuración

    Args:
        config_path: Ruta al archivo config.yaml

    Returns:
        TradingConfig cargado y validado

    Example:
        >>> config = load_config('config.yaml')
        >>> print(config.initial_capital)
        100000
        >>> print(config.get('strategies.sma_crossover.params.fast_period'))
        15
    """
    loader = ConfigLoader(config_path)
    config = loader.load()

    if config.verbose:
        loader.print_summary()

    return config


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    import sys

    # Cargar configuración
    try:
        config = load_config('config.yaml')

        print("\n✅ Configuración cargada y validada correctamente")

        # Ejemplos de acceso
        print("\n📝 EJEMPLOS DE ACCESO:")
        print(f"   config.initial_capital = {config.initial_capital}")
        print(f"   config.get('strategies.sma_crossover.params.fast_period') = {config.get('strategies.sma_crossover.params.fast_period')}")
        print(f"   config.enabled_strategies.keys() = {list(config.enabled_strategies.keys())}")
        print(f"   config.mode = {config.mode}")

    except FileNotFoundError as e:
        print(f"\n❌ Error: {e}")
        print("   Por favor, crea el archivo config.yaml primero")
        sys.exit(1)

    except ValueError as e:
        print(f"\n❌ Error de validación:")
        print(str(e))
        sys.exit(1)

    except Exception as e:
        print(f"\n❌ Error inesperado: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
