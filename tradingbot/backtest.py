"""Backtest de la estrategia con la MISMA lógica del informe diario.

Reglas: decisiones con el cierre del día t, ejecutadas en t+1 (sin look-ahead); costes por rotación;
rebalanceo cada N sesiones. No modela stops intradía, impuestos ni slippage extremo.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import analysis, risk
from .indicators import TRADING_DAYS, max_drawdown
from .portfolio import target_weights


def run(closes: pd.DataFrame, cfg, tradable: list[str]) -> dict:
    scores = analysis.score_frame(closes[tradable], cfg.benchmark)
    rscore = risk.risk_score(closes, cfg.benchmark)
    rets = closes[tradable].pct_change(fill_method=None).fillna(0)

    start = scores.dropna(how="all").index.min()
    if start is None or pd.isna(start):
        raise ValueError("Histórico insuficiente para el backtest (se necesitan ~1 año de datos)")
    dates = closes.index[closes.index >= start]
    w = pd.Series(0.0, index=tradable)
    equity, weights_hist, turnover_total = [1.0], [], 0.0
    cost = cfg.cost_bps / 1e4

    for i in range(len(dates) - 1):
        t, t1 = dates[i], dates[i + 1]
        if i % cfg.rebalance_days == 0:
            _, expo = risk.regime(float(rscore.loc[t]))
            window = rets.loc[:t].iloc[-60:]
            new = target_weights(scores.loc[t], window, max_positions=cfg.max_positions,
                                 max_weight=cfg.max_weight, min_score=cfg.min_score,
                                 target_vol=cfg.target_vol, exposure=expo).reindex(tradable).fillna(0)
            turn = float((new - w).abs().sum())
            turnover_total += turn
            equity[-1] *= (1 - turn * cost)
            w = new
        day = float((w * rets.loc[t1]).sum())
        equity.append(equity[-1] * (1 + day))
        # los pesos derivan con los precios hasta el próximo rebalanceo
        grown = w * (1 + rets.loc[t1])
        w = grown / (1 + day) if (1 + day) > 0 else grown
        weights_hist.append(w.sum())

    eq = pd.Series(equity, index=dates)
    bench = closes[cfg.benchmark].loc[dates]
    bench = bench / bench.iloc[0]
    years = len(dates) / TRADING_DAYS
    return {"equity": eq, "benchmark": bench,
            "strategy": stats(eq), "buy_hold": stats(bench),
            "avg_exposure": float(np.mean(weights_hist)) if weights_hist else 0.0,
            "turnover_per_year": turnover_total / years if years > 0 else 0.0,
            "start": dates[0].date().isoformat(), "end": dates[-1].date().isoformat()}


def stats(eq: pd.Series) -> dict:
    r = eq.pct_change().dropna()
    years = len(r) / TRADING_DAYS
    cagr = float(eq.iloc[-1] ** (1 / years) - 1) if years > 0 and eq.iloc[-1] > 0 else float("nan")
    vol = float(r.std() * np.sqrt(TRADING_DAYS))
    downside = r[r < 0].std() * np.sqrt(TRADING_DAYS)
    mdd = max_drawdown(eq)
    return {"total": float(eq.iloc[-1] / eq.iloc[0] - 1), "cagr": cagr, "vol": vol,
            "sharpe": float(r.mean() / r.std() * np.sqrt(TRADING_DAYS)) if r.std() > 0 else 0.0,
            "sortino": float(r.mean() * TRADING_DAYS / downside) if downside > 0 else 0.0,
            "max_dd": mdd, "calmar": float(cagr / abs(mdd)) if mdd < 0 else 0.0,
            "pct_up_days": float((r > 0).mean())}
