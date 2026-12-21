"""Reglas de riesgo en codigo. Ningun agente ni estrategia puede saltarlas.

Todas las funciones son puras para poder probarlas sin exchange.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Reglas:
    capital_inicial: float = 30.0        # unica recarga, sin reposicion
    riesgo_max_usd: float = 3.0          # perdida maxima por operacion, con costos
    apalancamiento_max: float = 10.0     # tope duro
    margen_max_usd: float = 12.0         # margen maximo por operacion
    margen_max_frac_saldo: float = 0.40  # y nunca mas de 40% del saldo del momento
    perdida_diaria_max: float = 6.0      # pausa hasta el dia siguiente (UTC)
    perdida_revision: float = 12.0       # se detiene hasta revision humana
    perdida_corte: float = 30.0          # corte definitivo: todo el capital
    costo_ida_vuelta: float = 0.0015     # supuesto: 0,05% por lado + 0,05% de deslizamiento
    margen_mant: float = 0.01            # supuesto: mantenimiento + comision al liquidar
    colchon_liq: float = 0.95            # Freqtrade acerca la liquidacion 5%
    factor_liq_stop: float = 2.0         # liquidacion al menos al doble de distancia que el stop
    correlacion_max: float = 0.8         # no abrir una moneda que se mueve casi igual a una abierta
    correlacion_dias: int = 30


# Consenso de agentes -> riesgo en dolares y techo de apalancamiento.
# En la etapa 1 no hay agentes. Excepcion temporal por decision de Leo (21-12-2026): se usa el nivel
# "etapa1" (2 dolares, x10) hasta que existan los agentes que votan el nivel.
# La liquidacion siempre queda al doble de distancia que el stop, asi que el x10 baja solo si el stop es ancho.
NIVELES_CONSENSO = {
    "bajo": (1.0, 3.0),    # 3 de 4 de acuerdo
    "medio": (2.0, 6.0),   # 4 de 4 de acuerdo
    "alto": (3.0, 10.0),   # 4 de 4 y confianza media >= 75
    "etapa1": (2.0, 10.0), # decision de Leo (21-12-2026): simulado sin agentes, 2 dolares y tope x10
}


def apalancamiento_max_por_liquidacion(dist_stop: float, r: Reglas) -> float:
    """Mayor apalancamiento que deja la liquidacion a factor_liq_stop veces la distancia del stop.

    Distancia a liquidacion ~ (1/x - m) / (1 - m) * colchon >= factor * stop
    => x <= 1 / (m + factor * stop * (1 - m) / colchon)
    """
    if dist_stop <= 0:
        return 1.0
    m = r.margen_mant
    return 1.0 / (m + r.factor_liq_stop * dist_stop * (1 - m) / r.colchon_liq)


def distancia_liquidacion(apalancamiento: float, r: Reglas) -> float:
    m = r.margen_mant
    return (1.0 / apalancamiento - m) / (1 - m) * r.colchon_liq


def elegir_apalancamiento(dist_stop: float, techo_consenso: float, r: Reglas) -> float:
    x = min(techo_consenso, r.apalancamiento_max, apalancamiento_max_por_liquidacion(dist_stop, r))
    return max(1.0, math.floor(x))  # Binance usa apalancamiento entero


def tamano_posicion(riesgo_usd: float, dist_stop: float, apalancamiento: float,
                    saldo: float, r: Reglas) -> dict:
    """Devuelve nocional, margen y riesgo real. Si el margen pasa el tope, se achica la posicion."""
    riesgo = min(riesgo_usd, r.riesgo_max_usd)
    if dist_stop <= 0 or saldo <= 0:
        return {"nocional": 0.0, "margen": 0.0, "riesgo": 0.0}
    nocional = riesgo / (dist_stop + r.costo_ida_vuelta)
    margen_tope = min(r.margen_max_usd, r.margen_max_frac_saldo * saldo)
    margen = nocional / apalancamiento
    if margen > margen_tope:
        margen = margen_tope
        nocional = margen * apalancamiento
    riesgo_real = nocional * (dist_stop + r.costo_ida_vuelta)
    return {"nocional": nocional, "margen": margen, "riesgo": riesgo_real}


def estado_perdidas(perdida_total: float, perdida_hoy: float, r: Reglas) -> str:
    """'corte', 'revision', 'pausa_dia' u 'ok'. perdida_* en dolares positivos."""
    if perdida_total >= r.perdida_corte:
        return "corte"
    if perdida_total >= r.perdida_revision:
        return "revision"
    if perdida_hoy >= r.perdida_diaria_max:
        return "pausa_dia"
    return "ok"


def niveles_validos(lado: str, entrada: float, stop: float, toma: float) -> bool:
    """La toma de ganancia y el stop deben estar del lado correcto de la entrada."""
    if lado == "long":
        return toma > entrada > stop > 0
    return 0 < toma < entrada < stop


def correlacion_alta(cierres_a, cierres_b, r: Reglas) -> bool:
    """True si los retornos diarios de los ultimos dias tienen correlacion mayor al tope.

    cierres_*: secuencias de precios de cierre diarios, alineadas por fecha, el ultimo al final.
    Con menos de 10 dias en comun no se bloquea.
    """
    n = min(len(cierres_a), len(cierres_b), r.correlacion_dias + 1)
    if n < 11:
        return False
    a = cierres_a[-n:]
    b = cierres_b[-n:]
    ra = [a[i] / a[i - 1] - 1 for i in range(1, n)]
    rb = [b[i] / b[i - 1] - 1 for i in range(1, n)]
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra)
    vb = sum((y - mb) ** 2 for y in rb)
    if va <= 0 or vb <= 0:
        return False
    return cov / math.sqrt(va * vb) > r.correlacion_max
