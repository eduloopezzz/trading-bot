import numpy as np
import pandas as pd
import pytest

from tradingbot import analysis, backtest, data, indicators as ind, portfolio, report, risk
from tradingbot.config import Config


@pytest.fixture(scope="module")
def market():
    cfg = Config()
    d = data.synthetic(list(cfg.universe) + list(cfg.risk_series), days=900, seed=3)
    closes = data.aligned_closes(d, list(d), d[cfg.benchmark].index)
    return cfg, d, closes


def test_rsi_bounds_and_edge_cases():
    up = pd.Series(np.arange(1, 100, dtype=float))
    assert ind.rsi(up).iloc[-1] == 100
    flat = pd.Series(np.ones(50))
    assert ind.rsi(flat).iloc[-1] == 50
    r = ind.rsi(pd.Series(np.random.default_rng(0).normal(0, 1, 500).cumsum() + 100)).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_no_lookahead(market):
    """Cambiar el futuro no debe cambiar la puntuación ni el riesgo del pasado."""
    cfg, _, closes = market
    cut = closes.index[600]
    a = analysis.score_frame(closes, cfg.benchmark).loc[:cut]
    ra = risk.risk_score(closes, cfg.benchmark).loc[:cut]
    tampered = closes.copy()
    tampered.loc[tampered.index > cut] *= 3.0
    b = analysis.score_frame(tampered, cfg.benchmark).loc[:cut]
    rb = risk.risk_score(tampered, cfg.benchmark).loc[:cut]
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_series_equal(ra, rb)


def test_scores_in_range(market):
    cfg, _, closes = market
    s = analysis.score_frame(closes[list(cfg.universe)], cfg.benchmark).stack().dropna()
    assert s.between(-1, 1).all()


def test_cap_respects_limit_and_sum():
    w = pd.Series([0.7, 0.2, 0.1], index=list("abc"))
    c = portfolio._cap(w, 0.4)
    assert (c <= 0.4 + 1e-9).all() and c.sum() <= 1 + 1e-9


@pytest.mark.parametrize("exposure", [0.25, 0.5, 1.0])
def test_weights_limits(market, exposure):
    cfg, _, closes = market
    scores = analysis.score_frame(closes[list(cfg.universe)], cfg.benchmark).iloc[-1]
    rets = closes[list(cfg.universe)].pct_change(fill_method=None).iloc[-60:]
    w = portfolio.target_weights(scores, rets, max_positions=4, max_weight=0.25, min_score=-1,
                                 target_vol=0.5, exposure=exposure)
    assert len(w) <= 4 and (w <= 0.25 + 1e-9).all() and w.sum() <= exposure + 1e-9 and (w >= 0).all()


def test_no_buy_when_nothing_qualifies(market):
    cfg, _, closes = market
    scores = pd.Series(-0.5, index=list(cfg.universe))
    rets = closes[list(cfg.universe)].pct_change(fill_method=None).iloc[-60:]
    assert portfolio.target_weights(scores, rets, max_positions=5, max_weight=0.3, min_score=0.25,
                                    target_vol=0.12, exposure=1).empty


def test_regime_thresholds():
    assert risk.regime(0)[0] == "FAVORABLE"
    assert risk.regime(50)[0] == "PRECAUCIÓN"
    assert risk.regime(100) == ("DEFENSIVO", 0.25)


def test_clean_fixes_bad_rows():
    idx = pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03", "2024-01-04"])
    df = pd.DataFrame({"open": [1, 1, None, 2], "high": [0.5, 1, 2, 2], "low": [1, 1, 1, 2],
                       "close": [1, 1.1, 0, 2], "volume": [None, 1, 1, 1]}, index=idx)
    c = data.clean(df)
    assert len(c) == 2 and (c["high"] >= c["close"]).all() and (c["low"] <= c["close"]).all()


def test_backtest_and_report(market):
    cfg, d, closes = market
    bt = backtest.run(closes, cfg, list(cfg.universe))
    assert 0.99 < bt["equity"].iloc[0] <= 1 and np.isfinite(bt["strategy"]["sharpe"])
    assert bt["equity"].gt(0).all()
    assert 0 <= bt["avg_exposure"] <= 1
    snap = analysis.snapshot(d["SPY"], d["SPY"]["close"])
    ctx = {"date": "2026-01-01", "demo": True, "market": risk.market_dangers(closes, "SPY"),
           "rows": [("SPY", snap, [])], "plan": portfolio.orders(pd.Series({"SPY": 0.2}), {"SPY": snap}, 10000, 2.5),
           "names": cfg.universe, "capital": 10000, "failed": [], "stale": [], "backtest": bt,
           "benchmark": "SPY", "atr_mult": 2.5, "target_vol": 0.12}
    md = report.build(ctx)
    assert "Peligros del mercado" in md and "SPY" in md
    assert report.to_html(md).startswith("<!DOCTYPE html>")


def test_config_rejects_unknown_key(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"capitl": 5}')
    with pytest.raises(ValueError):
        Config.load(str(p))


def test_dashboard_builds(market, tmp_path):
    import json
    from tradingbot import dashboard
    cfg, d, closes = market
    snaps = {s: analysis.snapshot(d[s], d["SPY"]["close"]) for s in cfg.universe}
    rows = sorted([(s, sn, risk.asset_warnings(s, sn)) for s, sn in snaps.items()], key=lambda r: -r[1]["score"])
    ctx = {"date": "2026-01-01", "demo": True, "market": risk.market_dangers(closes, "SPY"), "rows": rows,
           "plan": portfolio.orders(pd.Series({"SPY": 0.2}), snaps, 10000, 2.5), "names": cfg.universe,
           "capital": 10000, "failed": [], "stale": [], "blocked": [], "benchmark": "SPY",
           "backtest": backtest.run(closes, cfg, list(cfg.universe)), "_data": d, "_closes": closes}
    page = dashboard.build(ctx, cfg, str(tmp_path))
    html = page.read_text(encoding="utf-8")
    assert "/*__DATA__*/null" not in html and "NaN" not in html
    payload = json.loads((tmp_path / "data" / "latest.json").read_text(encoding="utf-8"))
    assert len(payload["assets"]) == len(cfg.universe) and payload["backtest"]["verdict"]
    # ejecutar dos veces el mismo día no duplica el histórico
    dashboard.build(ctx, cfg, str(tmp_path))
    hist = json.loads((tmp_path / "data" / "history_demo.json").read_text(encoding="utf-8"))
    assert len(hist) == 1
