"""Pruebas del motor de prueba historica con datos inventados (sin internet)."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "investigacion"))
import config_prueba as C  # noqa: E402
import motor  # noqa: E402

INICIO = pd.Timestamp("2021-12-01", tz="UTC")


def serie(precios, tf_ms=3_600_000, ruido=0.002):
    t0 = int(INICIO.timestamp() * 1000)
    p = np.array(precios, dtype=float)
    o = np.r_[p[0], p[:-1]]
    return pd.DataFrame({
        "open_time": t0 + np.arange(len(p)) * tf_ms,
        "open": o, "high": np.maximum(o, p) * (1 + ruido), "low": np.minimum(o, p) * (1 - ruido),
        "close": p, "quote_volume": 1e6,
    })


def plano_luego(n_plano, pasos):
    base = [100.0] * n_plano
    ult = base[-1]
    resto = []
    for paso in pasos:
        ult *= 1 + paso
        resto.append(ult)
    return base + resto


def correr(precios, salida, desde="2021-12-01", hasta="2022-03-01", **kw):
    df = motor.indicadores(serie(precios))
    return motor.simular({"SOLUSDT": df}, {}, "1h", salida, desde, hasta, **kw)


def test_meta_fija_gana_cerca_de_dos_r():
    r = correr(plano_luego(260, [0.004] * 200), "fija")
    assert r.operaciones, "deberia haber al menos una operacion"
    op = r.operaciones[0]
    assert op["lado"] == "largo" and op["motivo"] == "meta"
    assert 1.5 < op["r"] < 2.1


def test_stop_limita_la_perdida_a_tres_dolares():
    precios = plano_luego(260, [0.004] * 2 + [-0.006] * 50)
    r = correr(precios, "fija")
    perdidas = [o for o in r.operaciones if o["pnl"] < 0]
    assert perdidas
    for o in perdidas:
        if o["motivo"] == "stop":
            assert -3.3 < o["pnl"] < 0


def test_stop_que_sigue_asegura_ganancia_en_tendencia_larga():
    precios = plano_luego(260, [0.004] * 150 + [-0.01] * 60)
    r = correr(precios, "sigue")
    op = r.operaciones[0]
    assert op["motivo"] in ("stop", "stop_salto")
    assert op["r"] > 2.0  # dejo correr mas alla de la meta fija


def test_mitad_cierra_parte_en_la_meta_y_deja_correr():
    precios = plano_luego(260, [0.004] * 150 + [-0.01] * 60)
    fija = correr(precios, "fija").operaciones[0]["r"]
    mitad = correr(precios, "mitad").operaciones[0]["r"]
    sigue = correr(precios, "sigue").operaciones[0]["r"]
    assert fija < mitad < sigue


def test_nocional_bajo_el_minimo_no_opera(monkeypatch):
    monkeypatch.setitem(C.NOCIONAL_MINIMO, "SOLUSDT", 10_000.0)
    r = correr(plano_luego(260, [0.004] * 200), "fija")
    assert not r.operaciones and r.omitidas_minimo > 0


def test_apalancamiento_nunca_pasa_de_diez():
    r = correr(plano_luego(260, [0.004] * 200), "fija")
    assert all(o["apal"] <= 10 for o in r.operaciones)


def test_sin_senales_antes_de_200_velas():
    df = motor.indicadores(serie(plano_luego(10, [0.01] * 150)))
    assert (df["senal"] != 0).sum() == 0


def test_segunda_entrada_solo_si_la_primera_tiene_stop_en_entrada():
    # tendencia, retroceso que cruza a la baja y nuevo cruce al alza dentro de la tendencia
    pasos = [0.004] * 60 + [0.0] * 10 + [0.004] * 40 + [-0.01] * 60
    df = motor.indicadores(serie(plano_luego(260, pasos)))
    r1 = motor.simular({"SOLUSDT": df}, {}, "1h", "sigue", "2021-12-01", "2022-03-01")
    r2 = motor.simular({"SOLUSDT": df}, {}, "1h", "sigue", "2021-12-01", "2022-03-01", segunda=True)
    assert not any(o["segunda"] for o in r1.operaciones)
    segundas = [o for o in r2.operaciones if o["segunda"]]
    assert segundas, "deberia sumar una segunda entrada en la ruptura"
    primera = [o for o in r2.operaciones if not o["segunda"]][0]
    assert primera["entrada_t"] <= segundas[0]["entrada_t"]
    # riesgo de la segunda: nunca pasa de 3 dolares
    assert all(o["pnl"] > -3.3 for o in r2.operaciones)


def test_financiacion_cara_impide_entrar():
    df = motor.indicadores(serie(plano_luego(260, [0.004] * 200)))
    t = df["open_time"].to_numpy()
    fin = {"SOLUSDT": pd.DataFrame({"calc_time": t[::8], "rate": 0.002})}
    r = motor.simular({"SOLUSDT": df}, fin, "1h", "fija", "2021-12-01", "2022-03-01")
    assert not r.operaciones and r.omitidas_financiacion > 0


def test_no_abre_dos_monedas_que_se_mueven_igual():
    df = motor.indicadores(serie(plano_luego(260, [0.004] * 200)))
    r = motor.simular({"SOLUSDT": df, "XRPUSDT": df.copy()}, {}, "1h", "fija",
                      "2021-12-01", "2022-03-01", correlacion=lambda a, b, t: 0.95)
    assert r.omitidas_correlacion > 0
    abiertas_juntas = {o["entrada_t"] for o in r.operaciones}
    assert len(r.operaciones) == len(abiertas_juntas) or len(r.operaciones) == 1


def test_familias_de_senal_y_filtro_de_btc():
    precios = plano_luego(260, [0.004] * 200)
    for familia, param in (("ruptura", 20), ("momento", 30)):
        df = motor.indicadores(serie(precios), familia, param)
        assert (df["senal"] == 1).sum() >= 1 and (df["senal"] == -1).sum() == 0
    df = motor.indicadores(serie(precios))
    r = motor.simular({"SOLUSDT": df}, {}, "1h", "fija", "2021-12-01", "2022-03-01",
                      regimen=lambda lado, t: False)
    assert not r.operaciones and r.omitidas_regimen > 0
    r1 = motor.simular({"SOLUSDT": df}, {}, "1h", "fija", "2021-12-01", "2022-03-01", riesgo_usd=1.0)
    assert r1.operaciones and all(o["pnl"] > -1.3 for o in r1.operaciones)


def test_reversion_compra_caida_en_tendencia_y_sale_al_rebotar():
    pasos = [0.003] * 60 + [-0.02, -0.02, -0.015] + [0.01] * 10 + [0.003] * 40
    df = motor.indicadores(serie(plano_luego(260, pasos)), "reversion")
    assert (df["senal"] == 1).sum() >= 1
    r = motor.simular({"SOLUSDT": df}, {}, "1h", "senal", "2021-12-01", "2022-03-01", stop_atr=2.5, riesgo_usd=2.0)
    assert r.operaciones and r.operaciones[0]["motivo"] == "senal_salida" and r.operaciones[0]["pnl"] > 0


def test_meta_corta_sube_el_acierto():
    precios = plano_luego(260, [0.004] * 200)
    r = correr(precios, "fija", toma_r=0.5)
    assert r.operaciones and r.operaciones[0]["motivo"] == "meta" and 0.3 < r.operaciones[0]["r"] < 0.6
