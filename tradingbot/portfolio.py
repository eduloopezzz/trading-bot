"""Construcción de cartera: selección por puntuación, pesos por riesgo y objetivo de volatilidad."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .indicators import TRADING_DAYS


def target_weights(scores: pd.Series, returns: pd.DataFrame, *, max_positions: int, max_weight: float,
                   min_score: float, target_vol: float, exposure: float) -> pd.Series:
    """Pesos objetivo. `returns` = rentabilidades diarias recientes (p.ej. 60 sesiones) hasta hoy.
    La suma de pesos <= exposure; el resto queda en liquidez."""
    s = scores.dropna()
    s = s[s >= min_score].sort_values(ascending=False).head(max_positions)
    if s.empty or exposure <= 0:
        return pd.Series(dtype=float)

    r = returns[s.index].dropna(how="all")
    vol = r.std() * np.sqrt(TRADING_DAYS)
    vol = vol.replace(0, np.nan).fillna(vol.max() if vol.notna().any() else 0.2).clip(lower=0.02)

    w = (s / vol)          # más peso a mejor puntuación y menor volatilidad
    w = w / w.sum()
    w = _cap(w, max_weight)

    cov = r.cov().fillna(0) * TRADING_DAYS
    port_vol = float(np.sqrt(max(w.values @ cov.loc[w.index, w.index].values @ w.values, 0)))
    scale = min(1.0, target_vol / port_vol) if port_vol > 0 else 1.0
    return _cap(w * scale * exposure, max_weight)


def _cap(w: pd.Series, cap: float) -> pd.Series:
    """Limita cada peso a `cap` redistribuyendo el exceso, sin superar la suma original."""
    w = w.copy()
    total = w.sum()
    for _ in range(len(w)):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        free = w[~over]
        room = (cap - free).clip(lower=0)
        if room.sum() <= 0:
            break
        w[~over] = free + room / room.sum() * min(excess, room.sum())
    return w * min(1.0, total / w.sum()) if w.sum() > 0 else w


def orders(weights: pd.Series, snaps: dict, capital: float, atr_mult: float) -> list[dict]:
    out = []
    for sym, wt in weights.items():
        sn = snaps[sym]
        price = sn["price"]
        qty = capital * wt / price
        fractional = "-" in sym  # cripto (BTC-USD...) admite fracciones; acciones/ETF, unidades enteras
        qty = np.floor(qty * 1e6) / 1e6 if fractional else np.floor(qty)
        if qty <= 0:
            continue  # capital insuficiente para 1 unidad
        stop = price - atr_mult * sn["atr"]
        out.append({"symbol": sym, "weight": float(qty * price / capital), "amount": float(qty * price), "qty": float(qty),
                    "price": price, "stop": float(max(stop, 0)), "risk_per_unit": float(price - stop),
                    "risk_pct_capital": float(qty * (price - stop) / capital)})
    return out
