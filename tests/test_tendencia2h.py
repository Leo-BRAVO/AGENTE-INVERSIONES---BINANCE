"""Prueba la estrategia de 2 horas con datos inventados, sin exchange."""
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "user_data" / "strategies"))
from EtapaUnoTendencia2h import EtapaUnoTendencia2h  # noqa: E402

CONF = {"stake_currency": "USDT", "dry_run": True, "candle_type_def": "futures",
        "trading_mode": "futures"}


def velas(n=400, paso=0.004):
    fechas = pd.date_range("2026-01-01", periods=n, freq="2h", tz="UTC")
    cierre = np.r_[np.full(250, 100.0), 100 * np.cumprod(np.full(n - 250, 1 + paso))]
    apertura = np.r_[cierre[0], cierre[:-1]]
    return pd.DataFrame({"date": fechas, "open": apertura, "high": np.maximum(apertura, cierre) * 1.002,
                         "low": np.minimum(apertura, cierre) * 0.998, "close": cierre, "volume": 1000.0})


def preparada():
    s = EtapaUnoTendencia2h(CONF)
    df = s.populate_entry_trend(s.populate_indicators(velas(), {"pair": "SOL/USDT:USDT"}),
                                {"pair": "SOL/USDT:USDT"})
    s.dp = SimpleNamespace(get_analyzed_dataframe=lambda pair, tf: (df, None),
                           send_msg=lambda *a, **k: None)
    s.wallets = SimpleNamespace(get_total_stake_amount=lambda: 30.0)
    return s, df


def test_entra_al_alza_cuando_empieza_la_tendencia():
    s, df = preparada()
    entradas = df.index[df.get("enter_long", pd.Series(dtype=float)).fillna(0) == 1]
    assert len(entradas) >= 1 and entradas[0] >= 250
    assert df.get("enter_short", pd.Series(dtype=float)).fillna(0).sum() == 0


def test_tamano_respeta_tres_dolares_y_tope_diez():
    s, df = preparada()
    precio = float(df["close"].iloc[-1])
    x = s.leverage("SOL/USDT:USDT", None, precio, 1.0, 125.0, None, "long")
    assert 1 <= x <= 10
    margen = s.custom_stake_amount("SOL/USDT:USDT", None, precio, 30.0, 1.0, 30.0, x, None, "long")
    riesgo = margen * x * (s._dist_stop("SOL/USDT:USDT", precio) + 0.0015)
    assert riesgo <= 3.0 + 1e-6 and margen <= 12.0


def _trade(df, k, salidas=0):
    fila = df.iloc[k]
    return SimpleNamespace(pair="SOL/USDT:USDT", open_rate=float(fila["open"]),
                           open_date_utc=fila["date"].to_pydatetime() + timedelta(seconds=5),
                           is_short=False, leverage=5.0, nr_of_successful_exits=salidas,
                           has_open_orders=False, stake_amount=10.0)


def test_cierra_la_mitad_en_la_meta_una_sola_vez():
    s, df = preparada()
    k = int(df.index[df["enter_long"].fillna(0) == 1][0]) + 1
    t = _trade(df, k)
    atr = float(df["atr"].iloc[k - 1])
    lejos = t.open_rate + 2.0 * 2.0 * atr * 1.01
    r = s.adjust_trade_position(t, None, lejos, 0.1, 1, 100, lejos, lejos, 0.1, 0.1)
    assert r == (-5.0, "mitad_en_la_meta")
    t2 = _trade(df, k, salidas=1)
    assert s.adjust_trade_position(t2, None, lejos, 0.1, 1, 100, lejos, lejos, 0.1, 0.1) is None
    cerca = t.open_rate * 1.001
    assert s.adjust_trade_position(t, None, cerca, 0.0, 1, 100, cerca, cerca, 0.0, 0.0) is None


def test_stop_que_sigue_solo_despues_de_la_mitad_y_a_favor():
    s, df = preparada()
    k = int(df.index[df["enter_long"].fillna(0) == 1][0]) + 1
    precio = float(df["close"].iloc[-1])
    antes = s.custom_stoploss("SOL/USDT:USDT", _trade(df, k), None, precio, 0.1, False)
    despues = s.custom_stoploss("SOL/USDT:USDT", _trade(df, k, salidas=1), None, precio, 0.1, False)
    # stoploss_from_absolute da la distancia relativa al precio actual: menor = stop mas cerca
    assert despues < antes
