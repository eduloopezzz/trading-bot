"""Configuración del bot. Se puede sobrescribir con un JSON (ver config.example.json)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

DEFAULT_UNIVERSE = {
    # Índices / amplitud
    "SPY": "S&P 500", "QQQ": "Nasdaq 100", "IWM": "Russell 2000 (small caps)",
    "EFA": "Desarrollados ex-EEUU", "EEM": "Emergentes",
    # Sectores
    "XLK": "Tecnología", "XLF": "Financiero", "XLE": "Energía", "XLV": "Salud",
    "XLI": "Industria", "XLY": "Consumo discrecional", "XLP": "Consumo básico",
    "XLU": "Utilities", "XLB": "Materiales", "XLRE": "Inmobiliario", "XLC": "Comunicaciones",
    # Renta fija, materias primas, cripto
    "TLT": "Bonos EEUU 20+ años", "IEF": "Bonos EEUU 7-10 años", "HYG": "High Yield",
    "GLD": "Oro", "SLV": "Plata", "USO": "Petróleo", "BTC-USD": "Bitcoin", "ETH-USD": "Ethereum",
}

# Series que solo se usan para medir riesgo (no se recomiendan como inversión)
DEFAULT_RISK_SERIES = {"^VIX": "VIX (volatilidad implícita)", "^TNX": "Rendimiento bono 10 años",
                       "^IRX": "Letra del Tesoro 3 meses"}


@dataclass
class Config:
    universe: dict = field(default_factory=lambda: dict(DEFAULT_UNIVERSE))
    risk_series: dict = field(default_factory=lambda: dict(DEFAULT_RISK_SERIES))
    benchmark: str = "SPY"
    history_years: int = 6
    cache_dir: str = ".cache"
    cache_hours: float = 6.0
    # Cartera
    capital: float = 10_000.0
    max_positions: int = 6
    max_weight: float = 0.25          # peso máximo por activo
    target_vol: float = 0.12          # volatilidad anual objetivo de la cartera
    atr_stop_mult: float = 2.5        # stop = precio - k * ATR
    min_score: float = 0.25           # puntuación mínima para recomendar compra
    # Backtest
    rebalance_days: int = 5
    cost_bps: float = 10.0            # coste por operación (comisión + spread), en puntos básicos

    @classmethod
    def load(cls, path: str | None) -> "Config":
        cfg = cls()
        if path:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            for k, v in data.items():
                if not hasattr(cfg, k):
                    raise ValueError(f"Clave de configuración desconocida: {k}")
                setattr(cfg, k, v)
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if self.benchmark not in self.universe:
            raise ValueError("El benchmark debe estar en el universo")
        if not 0 < self.max_weight <= 1:
            raise ValueError("max_weight debe estar en (0, 1]")
        if self.max_positions < 1 or self.rebalance_days < 1:
            raise ValueError("max_positions y rebalance_days deben ser >= 1")
        if self.target_vol <= 0 or self.capital <= 0:
            raise ValueError("target_vol y capital deben ser > 0")

    def to_dict(self) -> dict:
        return asdict(self)
