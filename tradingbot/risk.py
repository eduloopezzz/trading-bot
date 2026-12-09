"""Detección de peligros de mercado y régimen de riesgo (0 = tranquilo, 100 = máximo peligro)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind

EQUITY_HINT = {"SPY", "QQQ", "IWM", "EFA", "EEM", "XLK", "XLF", "XLE", "XLV", "XLI", "XLY",
               "XLP", "XLU", "XLB", "XLRE", "XLC"}
SECTORS = ["XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE", "XLC"]

REGIMES = [  # (umbral máximo de riesgo, nombre, exposición máxima a activos de riesgo)
    (25, "FAVORABLE", 1.00),
    (45, "NEUTRAL", 0.80),
    (65, "PRECAUCIÓN", 0.50),
    (101, "DEFENSIVO", 0.25),
]


def risk_components(closes: pd.DataFrame, benchmark: str) -> pd.DataFrame:
    """Puntos de riesgo por factor y por fecha (vectorizado, sin look-ahead)."""
    b = closes[benchmark]
    pts = pd.DataFrame(index=closes.index)

    s200 = ind.sma(b, 200)
    pts["tendencia"] = np.where(b < s200, 20, 0) + np.where(ind.sma(b, 50) < s200, 5, 0)
    dd = ind.drawdown(b)
    pts["caida"] = np.select([dd < -0.20, dd < -0.10, dd < -0.05], [20, 12, 5], 0)
    rv = ind.realized_vol(b, 20)
    pts["volatilidad"] = np.select([rv > 0.35, rv > 0.25, rv > 0.18], [15, 10, 4], 0)

    if "^VIX" in closes:
        v = closes["^VIX"]
        jump = v / v.rolling(5, min_periods=5).min() - 1
        pts["vix"] = np.select([v > 35, v > 25, v > 20], [20, 12, 5], 0) + np.where(jump > 0.4, 5, 0)

    eq = [c for c in closes.columns if c in EQUITY_HINT]
    if len(eq) >= 5:
        above = pd.DataFrame({c: closes[c] > ind.sma(closes[c], 200) for c in eq})
        valid = pd.DataFrame({c: ind.sma(closes[c], 200).notna() for c in eq})
        breadth = above.sum(axis=1) / valid.sum(axis=1).replace(0, np.nan)
        pts["amplitud"] = np.select([breadth < 0.3, breadth < 0.5], [15, 7], 0)

    if {"HYG", "IEF"} <= set(closes.columns):
        ratio = closes["HYG"] / closes["IEF"]
        stress = (ratio < ind.sma(ratio, 50)) & (ind.momentum(ratio, 21) < -0.02)
        pts["credito"] = np.where(stress, 12, 0)

    if {"^TNX", "^IRX"} <= set(closes.columns):
        pts["curva"] = np.where(closes["^TNX"] - closes["^IRX"] < 0, 5, 0)

    sec = [c for c in SECTORS if c in closes]
    if len(sec) >= 5:
        rets = closes[sec].pct_change(fill_method=None)
        corr = rets.rolling(20, min_periods=20).corr()
        n = len(sec)
        avg = corr.groupby(level=0).apply(lambda m: (m.values.sum() - n) / (n * n - n))
        pts["correlacion"] = np.where(avg.reindex(closes.index) > 0.75, 8, 0)

    return pts.fillna(0)


def risk_score(closes: pd.DataFrame, benchmark: str) -> pd.Series:
    return risk_components(closes, benchmark).sum(axis=1).clip(0, 100)


def regime(score: float) -> tuple[str, float]:
    for limit, name, exposure in REGIMES:
        if score < limit:
            return name, exposure
    return REGIMES[-1][1], REGIMES[-1][2]


def market_dangers(closes: pd.DataFrame, benchmark: str) -> dict:
    """Situación actual del mercado con explicaciones legibles."""
    comp = risk_components(closes, benchmark).iloc[-1]
    score = float(min(comp.sum(), 100))
    name, exposure = regime(score)
    b = closes[benchmark].dropna()
    msgs = []

    def add(level, text):
        msgs.append({"nivel": level, "texto": text})

    s200 = ind.sma(b, 200).iloc[-1]
    if b.iloc[-1] < s200:
        add("ALTO", f"{benchmark} cotiza por debajo de su media de 200 sesiones ({b.iloc[-1] / s200 - 1:+.1%}): "
                    "tendencia principal bajista. Históricamente las mayores caídas ocurren en este régimen.")
    dd = ind.drawdown(b).iloc[-1]
    if dd < -0.05:
        add("ALTO" if dd < -0.10 else "MEDIO", f"{benchmark} está un {abs(dd):.1%} por debajo de su máximo.")
    rv = ind.realized_vol(b, 20).iloc[-1]
    if rv > 0.18:
        add("ALTO" if rv > 0.25 else "MEDIO", f"Volatilidad realizada a 20 días elevada: {rv:.0%} anualizada.")
    if "^VIX" in closes and closes["^VIX"].notna().any():
        v = closes["^VIX"].dropna()
        if v.iloc[-1] > 20:
            add("ALTO" if v.iloc[-1] > 25 else "MEDIO", f"VIX en {v.iloc[-1]:.1f}: el mercado descuenta movimientos fuertes.")
        if len(v) > 5 and v.iloc[-1] / v.iloc[-6:].min() - 1 > 0.4:
            add("ALTO", "Repunte brusco del VIX (>40% en 5 sesiones): posible episodio de pánico.")
        if v.iloc[-1] < 13:
            add("BAJO", f"VIX muy bajo ({v.iloc[-1]:.1f}): complacencia; los sustos llegan cuando nadie se cubre.")
    if comp.get("amplitud", 0) > 0:
        add("MEDIO" if comp["amplitud"] < 15 else "ALTO",
            "Amplitud débil: pocos mercados/sectores por encima de su media de 200. Subida poco sólida.")
    if comp.get("credito", 0) > 0:
        add("ALTO", "Estrés de crédito: el high yield pierde frente a bonos del Tesoro (HYG/IEF cayendo).")
    if comp.get("curva", 0) > 0:
        add("MEDIO", "Curva de tipos invertida (10 años < 3 meses): señal clásica de riesgo de recesión.")
    if comp.get("correlacion", 0) > 0:
        add("MEDIO", "Correlación entre sectores muy alta: todo se mueve junto, la diversificación protege menos.")
    if not msgs:
        add("BAJO", "Sin señales de alarma relevantes en los indicadores de mercado.")
    return {"score": score, "regime": name, "exposure": exposure,
            "components": {k: float(v) for k, v in comp.items()}, "messages": msgs}


def asset_warnings(sym: str, snap: dict) -> list[str]:
    w = []
    if snap["rsi"] > 78:
        w.append(f"sobrecompra extrema (RSI {snap['rsi']:.0f})")
    elif snap["rsi"] < 22:
        w.append(f"sobreventa extrema (RSI {snap['rsi']:.0f}), puede seguir cayendo")
    if snap["dist_sma200"] == snap["dist_sma200"] and snap["dist_sma200"] > 0.25:
        w.append(f"muy extendido: {snap['dist_sma200']:+.0%} sobre su media de 200")
    if snap["vol_60"] == snap["vol_60"] and snap["vol"] > 1.8 * snap["vol_60"] and snap["vol"] > 0.15:
        w.append(f"volatilidad disparada ({snap['vol']:.0%} vs {snap['vol_60']:.0%} habitual)")
    if snap["drawdown"] < -0.30:
        w.append(f"en caída profunda ({snap['drawdown']:.0%} desde máximos)")
    if abs(snap["chg_1d"]) > 3 * snap["vol"] / np.sqrt(252) and snap["vol"] > 0:
        w.append(f"movimiento anómalo hoy ({snap['chg_1d']:+.1%})")
    return w
