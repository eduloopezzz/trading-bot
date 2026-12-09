"""Genera la web interactiva (docs/index.html) y guarda el histórico diario (docs/data/history.json)."""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import indicators as ind
from . import risk

CATEGORIES = {
    "Índices": ["SPY", "QQQ", "IWM", "EFA", "EEM"],
    "Sectores": ["XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE", "XLC"],
    "Renta fija": ["TLT", "IEF", "HYG"],
    "Materias primas": ["GLD", "SLV", "USO"],
    "Cripto": ["BTC-USD", "ETH-USD"],
}
RISK_FACTORS = {  # nombre visible, puntos máximos, qué mide
    "tendencia": ("Tendencia del S&P 500", 25, "Precio por debajo de la media de 200 sesiones y cruce bajista de medias."),
    "caida": ("Caída desde máximos", 20, "Cuánto ha bajado el S&P 500 desde su último máximo."),
    "volatilidad": ("Volatilidad real", 15, "Cuánto se mueve el S&P 500 día a día (últimas 20 sesiones)."),
    "vix": ("Miedo (VIX)", 25, "Volatilidad que esperan las opciones; sube cuando hay nervios."),
    "amplitud": ("Amplitud", 15, "Cuántos mercados y sectores siguen en tendencia alcista."),
    "credito": ("Estrés de crédito", 12, "Bonos de empresas arriesgadas cayendo frente a bonos del Tesoro."),
    "curva": ("Curva de tipos", 5, "Tipos a 10 años por debajo de los de 3 meses: aviso de recesión."),
    "correlacion": ("Correlación", 8, "Todos los sectores moviéndose a la vez: diversificar protege menos."),
}
HISTORY_DAYS = 400   # días de precio por activo en la web
RISK_DAYS = 756      # ~3 años de historial de riesgo


def _clean(o):
    """Convierte NaN/inf y tipos de numpy a JSON válido."""
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else round(f, 6)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o


def _series(s: pd.Series) -> list:
    return [None if pd.isna(v) else round(float(v), 4) for v in s]


def category(sym: str) -> str:
    return next((c for c, syms in CATEGORIES.items() if sym in syms), "Otros")


def explain(sym: str, sn: dict, warnings: list, in_plan: bool, blocked: bool) -> list[str]:
    """Explicación en lenguaje llano de por qué un activo tiene su puntuación."""
    c, out = sn["components"], []
    t = c["trend"]
    if t >= 0.8:
        out.append("Tendencia alcista clara: cotiza por encima de su media de 200 sesiones y esa media sube.")
    elif t >= 0.2:
        out.append("Tendencia alcista, aunque no del todo consolidada.")
    elif t > -0.2:
        out.append("Sin tendencia definida: las medias no se ponen de acuerdo.")
    elif t > -0.8:
        out.append("Tendencia bajista: cotiza por debajo de su media de 200 sesiones o esta baja.")
    else:
        out.append("Tendencia bajista clara: por debajo de sus medias y con la media de 200 cayendo.")
    m = c["momentum"]
    out.append("Momentum fuerte: ha subido mucho en relación con lo que suele moverse." if m > 0.5 else
               "Momentum positivo moderado." if m > 0.1 else
               "Momentum plano." if m > -0.1 else
               "Momentum negativo: los últimos meses han sido malos." if m > -0.5 else
               "Momentum muy negativo: caídas fuertes y sostenidas.")
    r = c["relative"]
    if r > 0.3:
        out.append("Lo está haciendo mejor que el S&P 500.")
    elif r < -0.3:
        out.append("Lo está haciendo peor que el S&P 500.")
    if sn["rsi"] > 70:
        out.append(f"Corto plazo recalentado (RSI {sn['rsi']:.0f}): mejor no perseguir el precio.")
    elif sn["rsi"] < 30:
        out.append(f"Corto plazo muy castigado (RSI {sn['rsi']:.0f}).")
    if blocked:
        out.append("No entra hoy en la cartera por un aviso de riesgo (sobrecompra extrema o movimiento anómalo).")
    elif in_plan:
        out.append("Está en la cartera propuesta de hoy.")
    elif sn["score"] >= 0.25:
        out.append("Puntúa bien, pero hay otros con mejor relación entre puntuación y riesgo.")
    return out


def verdict(bt: dict) -> str:
    s, b = bt["strategy"], bt["buy_hold"]
    parts = []
    if s["cagr"] >= b["cagr"]:
        parts.append(f"En este periodo la estrategia ganó más que comprar y mantener ({s['cagr']:.1%} frente a {b['cagr']:.1%} al año).")
    else:
        parts.append(f"En este periodo la estrategia ganó MENOS que comprar y mantener el S&P 500 "
                     f"({s['cagr']:.1%} frente a {b['cagr']:.1%} al año).")
    if s["max_dd"] > b["max_dd"]:
        parts.append(f"A cambio, su peor caída fue menor ({s['max_dd']:.0%} frente a {b['max_dd']:.0%}).")
    if s["sharpe"] < b["sharpe"]:
        parts.append("Su rentabilidad por unidad de riesgo (Sharpe) también fue peor: en este periodo, "
                     "seguir sus señales no habría compensado frente a un fondo indexado.")
    else:
        parts.append("Su rentabilidad por unidad de riesgo (Sharpe) fue mejor.")
    return " ".join(parts)


def update_history(path: Path, entry: dict) -> list:
    hist = []
    if path.exists():
        try:
            hist = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            hist = []
    hist = [h for h in hist if h.get("date") != entry["date"]] + [entry]
    hist.sort(key=lambda h: h["date"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_clean(hist), ensure_ascii=False, indent=1), encoding="utf-8")
    return hist


def build(ctx: dict, cfg, out_dir: str = "docs") -> Path:
    out = Path(out_dir)
    d, closes, bench = ctx["_data"], ctx["_closes"], ctx["benchmark"]
    plan_w = {o["symbol"]: o for o in ctx["plan"]}
    blocked = set(ctx.get("blocked", []))

    cal = closes.index[-HISTORY_DAYS:]
    assets = []
    for sym, sn, warns in ctx["rows"]:
        c = d[sym]["close"]
        s50, s200 = ind.sma(c, 50), ind.sma(c, 200)
        idx = c.index[c.index >= cal[0]]
        assets.append({
            "symbol": sym, "name": ctx["names"][sym], "category": category(sym), **sn,
            "warnings": warns, "in_plan": sym in plan_w, "blocked": sym in blocked,
            "plan": plan_w.get(sym), "explain": explain(sym, sn, warns, sym in plan_w, sym in blocked),
            "chart": {"dates": [x.date().isoformat() for x in idx], "close": _series(c.loc[idx]),
                      "sma50": _series(s50.loc[idx]), "sma200": _series(s200.loc[idx])},
        })

    rs = risk.risk_score(closes, bench).iloc[-RISK_DAYS:]
    bclose = closes[bench].loc[rs.index]
    market = dict(ctx["market"])
    market["factors"] = [{"key": k, "name": n, "max": mx, "desc": desc, "points": market["components"].get(k, 0.0),
                          "available": k in market["components"]} for k, (n, mx, desc) in RISK_FACTORS.items()]

    bt = ctx["backtest"]
    backtest = None
    if bt:
        step = max(1, len(bt["equity"]) // 600)
        eq, bm = bt["equity"].iloc[::step], bt["benchmark"].iloc[::step]
        backtest = {"dates": [x.date().isoformat() for x in eq.index], "strategy": _series(eq), "benchmark": _series(bm),
                    "dd_strategy": _series(ind.drawdown(bt["equity"]).iloc[::step]),
                    "dd_benchmark": _series(ind.drawdown(bt["benchmark"]).iloc[::step]),
                    "stats": {"strategy": bt["strategy"], "buy_hold": bt["buy_hold"]},
                    "avg_exposure": bt["avg_exposure"], "turnover": bt["turnover_per_year"],
                    "start": bt["start"], "end": bt["end"], "verdict": verdict(bt)}

    entry = {"date": ctx["date"], "regime": market["regime"], "score": market["score"],
             "exposure": market["exposure"], "demo": ctx["demo"],
             "plan": [{"symbol": o["symbol"], "weight": o["weight"], "price": o["price"]} for o in ctx["plan"]],
             "top": [a["symbol"] for a in assets[:5]],
             "bench_price": float(closes[bench].dropna().iloc[-1])}
    hist_path = out / "data" / ("history_demo.json" if ctx["demo"] else "history.json")
    history = update_history(hist_path, entry)

    payload = _clean({
        "meta": {"date": ctx["date"], "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                 "demo": ctx["demo"], "benchmark": bench, "capital": cfg.capital, "atr_mult": cfg.atr_stop_mult,
                 "target_vol": cfg.target_vol, "max_positions": cfg.max_positions, "min_score": cfg.min_score,
                 "failed": ctx["failed"], "stale": ctx["stale"]},
        "market": market,
        "risk_history": {"dates": [x.date().isoformat() for x in rs.index], "score": _series(rs),
                         "bench": _series(bclose)},
        "assets": assets,
        "plan": ctx["plan"],
        "cash": 1 - sum(o["weight"] for o in ctx["plan"]),
        "backtest": backtest,
        "history": history[-250:],
        "categories": list(CATEGORIES),
    })
    template = (Path(__file__).parent / "templates" / "dashboard.html").read_text(encoding="utf-8")
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = template.replace("/*__DATA__*/null", blob)
    out.mkdir(parents=True, exist_ok=True)
    (out / "data" / "latest.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    page = out / "index.html"
    page.write_text(html, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return page
