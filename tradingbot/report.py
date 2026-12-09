"""Genera el informe diario en Markdown y HTML."""
from __future__ import annotations

import html
import math
from datetime import datetime

DISCLAIMER = ("Este informe se genera automáticamente a partir de indicadores técnicos y de riesgo. "
              "No es asesoramiento financiero. Ningún sistema acierta siempre: las rentabilidades pasadas "
              "no garantizan las futuras. Invierte solo lo que puedas permitirte perder.")


def pct(x, signed=True):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return f"{x:+.1%}" if signed else f"{x:.1%}"


def build(ctx: dict) -> str:
    m, rows, plan = ctx["market"], ctx["rows"], ctx["plan"]
    L = [f"# Informe de mercado — {ctx['date']}", ""]
    if ctx.get("demo"):
        L += ["> **MODO DEMO: datos simulados, no reales. No tomes decisiones con este informe.**", ""]
    L += [f"**Régimen: {m['regime']}** · Riesgo {m['score']:.0f}/100 · "
          f"Exposición máxima recomendada a activos de riesgo: **{m['exposure']:.0%}**", "",
          "## Peligros del mercado", ""]
    L += [f"- **[{x['nivel']}]** {x['texto']}" for x in m["messages"]]
    comp = ", ".join(f"{k} {v:.0f}" for k, v in m["components"].items() if v > 0) or "ninguno"
    L += ["", f"_Factores que suman riesgo: {comp}_", "", "## Dónde invertir hoy (plan de cartera)", ""]
    if plan:
        L += ["| Activo | Peso | Importe | Cantidad | Precio | Stop (ATR) | Riesgo s/capital |",
              "|---|---:|---:|---:|---:|---:|---:|"]
        for o in plan:
            L.append(f"| {o['symbol']} ({ctx['names'][o['symbol']]}) | {o['weight']:.1%} | {o['amount']:,.0f} | "
                     f"{o['qty']:g} | {o['price']:,.2f} | {o['stop']:,.2f} | {o['risk_pct_capital']:.2%} |")
        cash = 1 - sum(o["weight"] for o in plan)
        L += ["", f"Liquidez / monetario: **{cash:.1%}** (capital de referencia {ctx['capital']:,.0f})."]
    else:
        L += ["Ningún activo supera el umbral de calidad hoy. **Recomendación: liquidez / monetario.**"]
    L += ["", "## Ranking completo", "",
          "| # | Activo | Señal | Puntuación | 1d | 1m | 3m | 12m | RSI | Vol | vs MM200 | Avisos |",
          "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for i, (sym, s, warns) in enumerate(rows, 1):
        L.append(f"| {i} | {sym} | {s['signal']} | {s['score']:+.2f} | {pct(s['chg_1d'])} | {pct(s['chg_1m'])} | "
                 f"{pct(s['chg_3m'])} | {pct(s['chg_12m'])} | {s['rsi']:.0f} | {pct(s['vol'], False)} | "
                 f"{pct(s['dist_sma200'])} | {'; '.join(warns) or '—'} |")
    if ctx.get("stale"):
        L += ["", f"⚠️ Datos atrasados (último cierre anterior al resto): {', '.join(ctx['stale'])}"]
    if ctx.get("failed"):
        L += ["", f"⚠️ No se pudieron descargar: {', '.join(ctx['failed'])}"]
    if ctx.get("backtest"):
        bt = ctx["backtest"]
        L += ["", f"## Backtest de la estrategia ({bt['start']} → {bt['end']})", "",
              "| | Estrategia | Comprar y mantener " + ctx["benchmark"] + " |", "|---|---:|---:|"]
        for k, n in [("total", "Rentabilidad total"), ("cagr", "Anual (CAGR)"), ("vol", "Volatilidad"),
                     ("max_dd", "Máxima caída"), ("sharpe", "Sharpe"), ("sortino", "Sortino"), ("calmar", "Calmar")]:
            a, b = bt["strategy"][k], bt["buy_hold"][k]
            f = (lambda v: f"{v:.2f}") if k in ("sharpe", "sortino", "calmar") else (lambda v: pct(v, k != "vol"))
            L.append(f"| {n} | {f(a)} | {f(b)} |")
        L += ["", f"Exposición media {bt['avg_exposure']:.0%} · rotación {bt['turnover_per_year']:.1f}x/año · "
              "incluye costes; decisiones al cierre y ejecución al día siguiente."]
    L += ["", "## Cómo leer este informe", "",
          "- **Puntuación** (-1 a +1): 35% tendencia, 35% momentum ajustado por volatilidad, "
          "15% fuerza relativa vs " + ctx["benchmark"] + ", 15% corto plazo (MACD/RSI).",
          "- **Stop**: precio − " + f"{ctx['atr_mult']}" + "×ATR. Si se toca, salir sin discutir.",
          "- **Pesos**: más peso a mejor puntuación y menor volatilidad; cartera escalada a "
          f"{ctx['target_vol']:.0%} de volatilidad anual y limitada por el régimen de riesgo.",
          "", f"_{DISCLAIMER}_", f"_Generado {datetime.now():%Y-%m-%d %H:%M}_"]
    return "\n".join(L)


def to_html(md: str, equity_svg: str = "") -> str:
    """Conversión mínima de nuestro Markdown (títulos, listas, tablas) a HTML autónomo."""
    out, table = [], []

    def inline(t):
        t = html.escape(t)
        import re
        t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
        t = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"<em>\1</em>", t)
        return t

    def flush():
        if not table:
            return
        rows = [r.strip().strip("|").split("|") for r in table if not set(r.replace("|", "").strip()) <= set("-:")]
        out.append("<table><thead><tr>" + "".join(f"<th>{inline(c.strip())}</th>" for c in rows[0]) + "</tr></thead><tbody>")
        for r in rows[1:]:
            cells = []
            for c in r:
                c = c.strip()
                cls = ' class="pos"' if c.startswith("+") else ' class="neg"' if c.startswith("-") and c != "-" else ""
                cells.append(f"<td{cls}>{inline(c)}</td>")
            out.append("<tr>" + "".join(cells) + "</tr>")
        out.append("</tbody></table>")
        table.clear()

    in_list = False
    for line in md.splitlines():
        if line.startswith("|"):
            table.append(line)
            continue
        flush()
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("# "):
            out.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.startswith("## "):
            if "Backtest" in line and equity_svg:
                out.append(f"<h2>{inline(line[3:])}</h2>{equity_svg}")
                continue
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("> "):
            out.append(f'<p class="warn">{inline(line[2:])}</p>')
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
    flush()
    if in_list:
        out.append("</ul>")
    css = """body{font:15px/1.5 system-ui,sans-serif;max-width:1200px;margin:2rem auto;padding:0 1rem;color:#1d1d1f;background:#fafafa}
h1{font-size:1.6rem}h2{margin-top:2rem;border-bottom:1px solid #ddd;padding-bottom:.3rem}
table{border-collapse:collapse;width:100%;font-size:13px;background:#fff}th,td{padding:6px 8px;border-bottom:1px solid #eee;text-align:right}
th:nth-child(-n+3),td:nth-child(-n+3){text-align:left}td:last-child{text-align:left;color:#8a5a00}
.pos{color:#0a7a3d}.neg{color:#b42318}.warn{background:#fff3cd;padding:.6rem 1rem;border-radius:6px}
li strong{font-family:monospace}"""
    return f'<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Informe de mercado</title><style>{css}</style></head><body>{"".join(out)}</body></html>'


def equity_svg(eq, bench, w=900, h=260) -> str:
    import pandas as pd
    df = pd.DataFrame({"s": eq, "b": bench}).dropna()
    if len(df) < 2:
        return ""
    df = df.iloc[:: max(1, len(df) // 400)]
    lo, hi = df.min().min(), df.max().max()
    pad = 30

    def path(col):
        xs = [pad + i * (w - 2 * pad) / (len(df) - 1) for i in range(len(df))]
        ys = [h - pad - (v - lo) / (hi - lo or 1) * (h - 2 * pad) for v in df[col]]
        return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))

    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Curva de capital">'
            f'<rect width="{w}" height="{h}" fill="#fff"/>'
            f'<path d="{path("b")}" fill="none" stroke="#9aa0a6" stroke-width="1.5"/>'
            f'<path d="{path("s")}" fill="none" stroke="#1a56db" stroke-width="2"/>'
            f'<text x="{pad}" y="18" font-size="12" fill="#1a56db">Estrategia</text>'
            f'<text x="{pad + 80}" y="18" font-size="12" fill="#9aa0a6">Comprar y mantener</text></svg>')
