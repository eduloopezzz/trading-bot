"""Puntuación de cada activo (de -1 a +1) combinando tendencia, momentum y estado de corto plazo.

Todo está vectorizado sobre el histórico, así el backtest usa exactamente la misma lógica que
el informe diario, y cada valor en la fecha t solo depende de datos hasta t.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind

WEIGHTS = {"trend": 0.35, "momentum": 0.35, "relative": 0.15, "short_term": 0.15}


def components(close: pd.Series, bench: pd.Series | None = None) -> pd.DataFrame:
    s50, s200 = ind.sma(close, 50), ind.sma(close, 200)
    vol = ind.realized_vol(close, 60)
    mom_12_1 = ind.momentum(close, 252, 21)
    mom_3 = ind.momentum(close, 63)
    r = ind.rsi(close, 14)
    _, _, hist = ind.macd(close)

    # Tendencia: posición frente a medias y pendiente de la media de 200
    trend = (np.sign(close - s200) * 0.5 + np.sign(s50 - s200) * 0.3
             + np.sign(s200 - s200.shift(20)) * 0.2)

    # Momentum ajustado por volatilidad (Sharpe implícito), comprimido a [-1, 1]
    mom = 0.6 * np.tanh((mom_12_1 / vol) / 1.0) + 0.4 * np.tanh((mom_3 / (vol * 0.5)) / 1.0)
    mom = mom.where(mom_12_1.notna(), np.tanh(mom_3 / (vol * 0.5)))  # histórico corto

    # Fuerza relativa frente al benchmark (3 y 6 meses)
    if bench is not None:
        rel_raw = (ind.momentum(close, 126) - ind.momentum(bench, 126)) + \
                  (ind.momentum(close, 63) - ind.momentum(bench, 63))
        relative = np.tanh(rel_raw / (vol.clip(lower=0.05)))
    else:
        relative = pd.Series(0.0, index=close.index)

    # Corto plazo: MACD + RSI (sobrecompra penaliza, sobreventa en tendencia alcista suma)
    st = np.sign(hist) * 0.4
    st = st - ((r - 70).clip(lower=0) / 15).clip(upper=1) * 0.6
    st = st + ((30 - r).clip(lower=0) / 15).clip(upper=1) * 0.6 * (trend > 0)

    df = pd.DataFrame({"trend": trend, "momentum": mom, "relative": relative, "short_term": st})
    return df.clip(-1, 1)


def score_series(close: pd.Series, bench: pd.Series | None = None) -> pd.Series:
    c = components(close, bench)
    s = sum(c[k] * w for k, w in WEIGHTS.items())
    return s.where(c[["trend", "momentum"]].notna().all(axis=1))


def score_frame(closes: pd.DataFrame, benchmark: str) -> pd.DataFrame:
    bench = closes[benchmark]
    return pd.DataFrame({s: score_series(closes[s].dropna(), bench.reindex(closes[s].dropna().index))
                         .reindex(closes.index) for s in closes.columns})


def label(score: float) -> str:
    if np.isnan(score):
        return "SIN DATOS"
    if score >= 0.5:
        return "COMPRA FUERTE"
    if score >= 0.25:
        return "COMPRA"
    if score >= -0.1:
        return "NEUTRAL / MANTENER"
    if score >= -0.4:
        return "DÉBIL / REDUCIR"
    return "EVITAR"


def snapshot(df: pd.DataFrame, bench_close: pd.Series) -> dict:
    """Métricas actuales de un activo, para el informe."""
    close = df["close"]
    b = bench_close.reindex(close.index, method="ffill")
    comp = components(close, b).iloc[-1]
    score = float(sum(comp[k] * w for k, w in WEIGHTS.items()))
    a = ind.atr(df["high"], df["low"], close).iloc[-1]
    s200 = ind.sma(close, 200).iloc[-1]
    last = float(close.iloc[-1])
    return {
        "price": last,
        "date": close.index[-1].date().isoformat(),
        "chg_1d": float(close.iloc[-1] / close.iloc[-2] - 1),
        "chg_1m": float(ind.momentum(close, 21).iloc[-1]),
        "chg_3m": float(ind.momentum(close, 63).iloc[-1]),
        "chg_12m": float(ind.momentum(close, 252).iloc[-1]) if len(close) > 252 else np.nan,
        "rsi": float(ind.rsi(close).iloc[-1]),
        "vol": float(ind.realized_vol(close, 20).iloc[-1]),
        "vol_60": float(ind.realized_vol(close, 60).iloc[-1]),
        "atr": float(a),
        "dist_sma200": float(last / s200 - 1) if s200 == s200 else np.nan,
        "drawdown": float(ind.drawdown(close).iloc[-1]),
        "bb_z": float(ind.bollinger_z(close).iloc[-1]),
        "components": {k: float(v) for k, v in comp.items()},
        "score": score,
        "signal": label(score),
    }
