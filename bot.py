#!/usr/bin/env python3
"""Bot de análisis de mercado.

  python bot.py report              # informe diario (datos reales de Yahoo Finance)
  python bot.py report --backtest   # + backtest histórico de la estrategia
  python bot.py backtest            # solo backtest
  python bot.py report --demo       # prueba sin internet con datos simulados
  python bot.py dashboard           # web interactiva en docs/index.html
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import pandas as pd

from tradingbot import analysis, backtest, dashboard, data, portfolio, report, risk
from tradingbot.config import Config


def load(cfg: Config, demo: bool):
    symbols = list(cfg.universe) + list(cfg.risk_series)
    if demo:
        return data.synthetic(symbols), []
    d, failed = data.load_all(symbols, cfg.history_years, cfg.cache_dir, cfg.cache_hours)
    if cfg.benchmark not in d:
        sys.exit(f"ERROR: no se pudo obtener el benchmark {cfg.benchmark}. Revisa tu conexión.")
    return d, failed


def make_closes(d: dict, cfg: Config) -> pd.DataFrame:
    cal = d[cfg.benchmark].index
    return data.aligned_closes(d, list(d), cal)


def analyze(cfg: Config, demo: bool, with_backtest: bool) -> dict:
    """Ejecuta todo el análisis y devuelve un contexto común para el informe y la web."""
    d, failed = load(cfg, demo)
    closes = make_closes(d, cfg)
    tradable = [s for s in cfg.universe if s in d]
    bench = d[cfg.benchmark]["close"]
    last_date = bench.index[-1]

    snaps, rows, stale = {}, [], []
    for s in tradable:
        if len(d[s]) < 210:
            logging.warning("%s: menos de 210 sesiones, se omite", s)
            continue
        if d[s].index[-1] < last_date - pd.Timedelta(days=5):
            stale.append(s)
            continue  # no recomendar con datos viejos
        snaps[s] = analysis.snapshot(d[s], bench)
        rows.append((s, snaps[s], risk.asset_warnings(s, snaps[s])))
    rows.sort(key=lambda r: -r[1]["score"])

    market = risk.market_dangers(closes, cfg.benchmark)
    scores = pd.Series({s: sn["score"] for s, sn in snaps.items()})
    # activos con avisos graves de sobrecompra/movimiento anómalo no entran nuevos en cartera
    blocked = {s for s, sn, w in rows if any("sobrecompra extrema" in x or "anómalo" in x for x in w)}
    rets = closes[list(snaps)].pct_change(fill_method=None).iloc[-60:]
    weights = portfolio.target_weights(scores.drop(list(blocked), errors="ignore"), rets,
                                       max_positions=cfg.max_positions, max_weight=cfg.max_weight,
                                       min_score=cfg.min_score, target_vol=cfg.target_vol,
                                       exposure=market["exposure"])
    plan = portfolio.orders(weights, snaps, cfg.capital, cfg.atr_stop_mult)
    bt = backtest.run(closes, cfg, [s for s in tradable if s in closes]) if with_backtest else None

    return {"date": last_date.date().isoformat(), "demo": demo, "market": market, "rows": rows,
            "plan": plan, "names": cfg.universe, "capital": cfg.capital, "failed": failed, "stale": stale,
            "blocked": sorted(blocked), "backtest": bt, "benchmark": cfg.benchmark,
            "atr_mult": cfg.atr_stop_mult, "target_vol": cfg.target_vol,
            "_data": d, "_closes": closes}


def cmd_report(cfg: Config, args) -> None:
    ctx = analyze(cfg, args.demo, args.backtest)
    bt = ctx["backtest"]
    svg = report.equity_svg(bt["equity"], bt["benchmark"]) if bt else ""
    md = report.build(ctx)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"informe_{ctx['date']}" + ("_DEMO" if args.demo else "")
    (out / f"{stem}.md").write_text(md, encoding="utf-8")
    (out / f"{stem}.html").write_text(report.to_html(md, svg), encoding="utf-8")
    (out / f"{stem}.json").write_text(json.dumps(
        {"market": ctx["market"], "plan": ctx["plan"],
         "ranking": [{"symbol": s, **sn, "warnings": w} for s, sn, w in ctx["rows"]]},
        ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    print(md)
    print(f"\nGuardado en {out / stem}.(md|html|json)")


def cmd_dashboard(cfg: Config, args) -> None:
    ctx = analyze(cfg, args.demo, with_backtest=True)
    path = dashboard.build(ctx, cfg, args.out if args.out != "informes" else "docs")
    print(f"Web generada: {path}  (ábrela con doble clic)")


def cmd_backtest(cfg: Config, args) -> None:
    d, _ = load(cfg, args.demo)
    closes = make_closes(d, cfg)
    bt = backtest.run(closes, cfg, [s for s in cfg.universe if s in d])
    print(f"Periodo {bt['start']} → {bt['end']}")
    print(f"{'':14}{'Estrategia':>12}{'Buy&Hold':>12}")
    for k in ("total", "cagr", "vol", "max_dd", "sharpe", "sortino", "calmar"):
        a, b = bt["strategy"][k], bt["buy_hold"][k]
        fmt = "{:>12.2f}" if k in ("sharpe", "sortino", "calmar") else "{:>12.1%}"
        print(f"{k:14}" + fmt.format(a) + fmt.format(b))
    print(f"Exposición media {bt['avg_exposure']:.0%}, rotación {bt['turnover_per_year']:.1f}x/año")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="Bot de análisis de mercado")
    p.add_argument("command", choices=["report", "backtest", "dashboard"])
    p.add_argument("--config", help="JSON con ajustes (ver config.example.json)")
    p.add_argument("--demo", action="store_true", help="datos simulados, sin internet")
    p.add_argument("--backtest", action="store_true", help="incluir backtest en el informe")
    p.add_argument("--out", default="informes", help="carpeta de salida (web: docs/)")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")
    cfg = Config.load(args.config)
    {"report": cmd_report, "backtest": cmd_backtest, "dashboard": cmd_dashboard}[args.command](cfg, args)


if __name__ == "__main__":
    main()
