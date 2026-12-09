"""Descarga de datos diarios (Yahoo Finance, API pública) con caché, validación y modo demo."""
from __future__ import annotations

import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

log = logging.getLogger(__name__)
COLUMNS = ["open", "high", "low", "close", "volume"]
YAHOO_URL = "https://query2.finance.yahoo.com/v8/finance/chart/{symbol}"


class DataError(RuntimeError):
    pass


def _yahoo(symbol: str, years: int, retries: int = 3) -> pd.DataFrame:
    params = {"range": f"{years}y", "interval": "1d", "events": "div,split", "includeAdjustedClose": "true"}
    headers = {"User-Agent": "Mozilla/5.0 (compatible; tradingbot/1.0)"}
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            r = requests.get(YAHOO_URL.format(symbol=symbol), params=params, headers=headers, timeout=20)
            r.raise_for_status()
            res = r.json()["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            df = pd.DataFrame({c: q.get(c) for c in COLUMNS},
                              index=pd.to_datetime(res["timestamp"], unit="s").normalize())
            adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose")
            if adj is not None:  # ajusta OHLC por dividendos y splits
                factor = pd.Series(adj, index=df.index) / df["close"]
                for c in ("open", "high", "low", "close"):
                    df[c] = df[c] * factor
            return df
        except Exception as e:  # red, rate-limit, símbolo inválido...
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise DataError(f"No se pudo descargar {symbol}: {last_err}")


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Elimina duplicados, filas vacías, precios no positivos y corrige high/low incoherentes."""
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["close"])
    df = df[df["close"] > 0]
    for c in ("open", "high", "low"):
        df[c] = df[c].fillna(df["close"])
    df["high"] = df[["open", "high", "low", "close"]].max(axis=1)
    df["low"] = df[["open", "high", "low", "close"]].min(axis=1)
    df["volume"] = df["volume"].fillna(0)
    return df[COLUMNS]


def load_symbol(symbol: str, years: int, cache_dir: str, cache_hours: float) -> pd.DataFrame:
    path = Path(cache_dir) / f"{symbol.replace('^', '_')}.csv"
    if path.exists() and (time.time() - path.stat().st_mtime) < cache_hours * 3600:
        return pd.read_csv(path, index_col=0, parse_dates=True)
    try:
        df = clean(_yahoo(symbol, years))
    except DataError:
        if path.exists():
            log.warning("Usando caché antigua para %s", symbol)
            return pd.read_csv(path, index_col=0, parse_dates=True)
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path)
    return df


def load_all(symbols, years: int, cache_dir: str, cache_hours: float) -> tuple[dict, list]:
    data, failed = {}, []
    for s in symbols:
        try:
            df = load_symbol(s, years, cache_dir, cache_hours)
            if len(df) < 60:
                raise DataError("histórico insuficiente")
            data[s] = df
        except Exception as e:
            log.warning("%s: %s", s, e)
            failed.append(s)
    return data, failed


def synthetic(symbols, days: int = 1500, seed: int = 7, end: str | None = None) -> dict:
    """Datos simulados (para probar el bot sin conexión). NO son datos reales."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=end or pd.Timestamp.today().normalize(), periods=days)
    market = rng.normal(0.0003, 0.011, days)
    out = {}
    for i, s in enumerate(symbols):
        if s == "^VIX":
            vix = 18 + np.cumsum(rng.normal(0, 0.8, days)) * 0.3
            close = np.clip(vix - 300 * pd.Series(market).rolling(10, min_periods=1).mean().values, 9, 80)
        elif s in ("^TNX", "^IRX"):
            close = np.clip((4.2 if s == "^TNX" else 4.0) + np.cumsum(rng.normal(0, 0.03, days)), 0.1, 10)
        else:
            beta, drift, vol = rng.uniform(0.2, 1.4), rng.uniform(-0.0002, 0.0006), rng.uniform(0.006, 0.02)
            r = beta * market + rng.normal(drift, vol, days)
            close = 50 * np.exp(np.cumsum(r)) * (1 + i * 0.1)
        noise = np.abs(rng.normal(0, 0.006, days))
        df = pd.DataFrame({"open": close * (1 + rng.normal(0, 0.003, days)), "high": close * (1 + noise),
                           "low": close * (1 - noise), "close": close,
                           "volume": rng.integers(1e5, 1e7, days).astype(float)}, index=idx)
        out[s] = clean(df)
    return out


def aligned_closes(data: dict, symbols, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """Cierres alineados al calendario del benchmark (cripto cotiza 7 días)."""
    cols = {s: data[s]["close"].reindex(calendar, method="ffill", limit=5) for s in symbols if s in data}
    return pd.DataFrame(cols)
