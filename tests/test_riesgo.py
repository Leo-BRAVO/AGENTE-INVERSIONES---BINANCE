import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "user_data" / "strategies"))
from riesgo import (  # noqa: E402
    NIVELES_CONSENSO, Reglas, apalancamiento_max_por_liquidacion, distancia_liquidacion,
    elegir_apalancamiento, estado_perdidas, niveles_validos, tamano_posicion,
)

R = Reglas()


@pytest.mark.parametrize("stop", [0.005, 0.01, 0.02, 0.04, 0.08, 0.15])
@pytest.mark.parametrize("nivel", list(NIVELES_CONSENSO))
def test_nunca_pasa_tope_ni_liquida_antes_del_stop(stop, nivel):
    riesgo, techo = NIVELES_CONSENSO[nivel]
    x = elegir_apalancamiento(stop, techo, R)
    assert 1 <= x <= min(techo, R.apalancamiento_max)
    if x > 1:
        assert distancia_liquidacion(x, R) >= R.factor_liq_stop * stop - 1e-9
    t = tamano_posicion(riesgo, stop, x, 30.0, R)
    assert t["riesgo"] <= R.riesgo_max_usd + 1e-9
    assert t["riesgo"] <= riesgo + 1e-9
    assert t["margen"] <= R.margen_max_usd + 1e-9
    assert t["margen"] <= 0.40 * 30.0 + 1e-9


def test_ejemplos_del_plano():
    # stop 4% con riesgo de 3 dolares: posicion de unos 72 y margen de unos 7,2 con x10
    t = tamano_posicion(3.0, 0.04, 10, 30.0, R)
    assert t["nocional"] == pytest.approx(72.29, abs=0.01)
    assert t["margen"] == pytest.approx(7.23, abs=0.01)
    # stop 1%: el techo de margen recorta y el riesgo baja a ~1,38
    t = tamano_posicion(3.0, 0.01, 10, 30.0, R)
    assert t["margen"] == pytest.approx(12.0)
    assert t["riesgo"] == pytest.approx(1.38, abs=0.01)
    # stop 8%: maximo x5
    assert elegir_apalancamiento(0.08, 10, R) == 5
    assert apalancamiento_max_por_liquidacion(0.08, R) < 6


def test_margen_se_achica_con_saldo_bajo():
    t = tamano_posicion(3.0, 0.01, 10, 10.0, R)
    assert t["margen"] == pytest.approx(4.0)


def test_cortes_de_perdida():
    assert estado_perdidas(0, 0, R) == "ok"
    assert estado_perdidas(6, 6, R) == "pausa_dia"
    assert estado_perdidas(12, 0, R) == "revision"
    assert estado_perdidas(30, 0, R) == "corte"


def test_niveles_de_salida():
    assert niveles_validos("long", 100, 98, 104)
    assert not niveles_validos("long", 100, 101, 104)
    assert niveles_validos("short", 100, 102, 96)
    assert not niveles_validos("short", 100, 102, 101 + 3)


def test_correlacion_alta_bloquea_monedas_que_se_mueven_igual():
    from riesgo import correlacion_alta, Reglas
    import random
    random.seed(3)
    a = [100.0]
    for _ in range(40):
        a.append(a[-1] * (1 + random.uniform(-0.03, 0.03)))
    b = [x * 2 for x in a]                       # misma moneda en otra escala
    assert correlacion_alta(a, b, Reglas())
    c = [100.0]
    for _ in range(40):
        c.append(c[-1] * (1 + random.uniform(-0.03, 0.03)))
    assert not correlacion_alta(a, c, Reglas())  # independientes
    assert not correlacion_alta(a[:5], b[:5], Reglas())  # pocos dias: no bloquea
