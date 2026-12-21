"""Prueba la estrategia con datos de ejemplo, sin exchange."""
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "user_data" / "strategies"))
from EtapaUnoRiesgoFijo import EtapaUnoRiesgoFijo  # noqa: E402


def velas_de_ejemplo(n=600, seed=7):
    rng = np.random.default_rng(seed)
    cierre = 100 * np.exp(np.cumsum(rng.normal(0, 0.003, n)))
    apertura = np.r_[cierre[0], cierre[:-1]]
    alto = np.maximum(apertura, cierre) * (1 + rng.uniform(0, 0.002, n))
    bajo = np.minimum(apertura, cierre) * (1 - rng.uniform(0, 0.002, n))
    fechas = pd.date_range("2026-01-01", periods=n, freq="5min", tz="UTC")
    return pd.DataFrame({"date": fechas, "open": apertura, "high": alto, "low": bajo,
                         "close": cierre, "volume": rng.uniform(100, 1000, n)})


def estrategia():
    s = EtapaUnoRiesgoFijo({"stake_currency": "USDT", "dry_run": True, "candle_type_def": "futures", "trading_mode": "futures"})
    return s


def test_senales_y_tamano():
    s = estrategia()
    df = velas_de_ejemplo()
    df = s.populate_indicators(df, {"pair": "BTC/USDT:USDT"})
    for col in ("ema9", "ema21", "rsi", "atr"):
        assert col in df and df[col].notna().sum() > 0
    df["ema50_1h"] = df["close"].rolling(50).mean()
    df["ema200_1h"] = df["close"].rolling(200).mean()
    df = s.populate_entry_trend(df, {"pair": "BTC/USDT:USDT"})
    n = int(df.get("enter_long", pd.Series(dtype=float)).fillna(0).sum()
            + df.get("enter_short", pd.Series(dtype=float)).fillna(0).sum())
    assert n > 0  # en datos aleatorios debe haber alguna señal

    s.dp = SimpleNamespace(get_analyzed_dataframe=lambda pair, tf: (df, None),
                           send_msg=lambda *a, **k: None)
    s.wallets = SimpleNamespace(get_total_stake_amount=lambda: 30.0)
    precio = float(df["close"].iloc[-1])
    ahora = datetime.now(timezone.utc)
    x = s.leverage("BTC/USDT:USDT", ahora, precio, 1.0, 125.0, None, "long")
    assert 1 <= x <= 10  # etapa 1: techo x10
    margen = s.custom_stake_amount("BTC/USDT:USDT", ahora, precio, 30.0, 1.0, 30.0, x, None, "long")
    dist = s._dist_stop("BTC/USDT:USDT", precio)
    riesgo = margen * x * (dist + 0.0015)
    assert riesgo <= 2.0 + 1e-6  # etapa 1: 2 dolares de riesgo maximo
    assert margen <= 12.0


def test_bloquea_moneda_que_se_mueve_igual_a_una_abierta(monkeypatch):
    import EtapaUnoRiesgoFijo as modulo
    s = estrategia()
    rng = np.random.default_rng(11)
    fechas = pd.date_range("2026-01-01", periods=40, freq="1D", tz="UTC")
    base = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, 40)))
    otra = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, 40)))
    diarios = {
        "ETH/USDT:USDT": pd.DataFrame({"date": fechas, "close": base}),
        "SOL/USDT:USDT": pd.DataFrame({"date": fechas, "close": base * 3}),   # igual a ETH
        "XRP/USDT:USDT": pd.DataFrame({"date": fechas, "close": otra}),       # distinta
    }
    s.dp = SimpleNamespace(get_pair_dataframe=lambda pair, tf: diarios[pair])
    abierta = SimpleNamespace(pair="ETH/USDT:USDT")
    monkeypatch.setattr(modulo.Trade, "get_trades_proxy", staticmethod(lambda **k: [abierta]))
    ahora = fechas[-1] + pd.Timedelta(days=1)
    assert s._choca_por_correlacion("SOL/USDT:USDT", ahora) == "ETH/USDT:USDT"
    assert s._choca_por_correlacion("XRP/USDT:USDT", ahora) is None
