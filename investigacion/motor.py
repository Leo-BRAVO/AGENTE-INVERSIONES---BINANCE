"""Motor de prueba historica para la estrategia de tendencia.

Usa las mismas reglas de riesgo que el bot (user_data/strategies/riesgo.py).
Supuestos conservadores: si en una misma vela se tocan stop y meta, se asume el stop;
si el precio abre mas alla del stop, se sale al precio de apertura.
"""
from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "user_data", "strategies"))
sys.path.insert(0, AQUI)

import riesgo  # noqa: E402
import config_prueba as C  # noqa: E402

TF_MS = {"30m": 30 * 60_000, "1h": 3_600_000, "2h": 7_200_000, "4h": 14_400_000,
         "6h": 21_600_000, "1d": 86_400_000}


def indicadores(df: pd.DataFrame, familia: str = "cruce", param: int | None = None) -> pd.DataFrame:
    """familia: 'cruce' (EMA 20 y 50 a favor de la 200), 'ruptura' (nuevo maximo o minimo de
    param velas a favor de la 200) o 'momento' (cambia el signo del retorno de param velas)."""
    df = df.copy()
    df["ema_r"] = df["close"].ewm(span=C.EMA_RAPIDA, adjust=False).mean()
    df["ema_l"] = df["close"].ewm(span=C.EMA_LENTA, adjust=False).mean()
    df["ema_t"] = df["close"].ewm(span=C.EMA_TENDENCIA, adjust=False).mean()
    prev_close = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev_close).abs(),
                    (df["low"] - prev_close).abs()], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / C.ATR_PERIODO, adjust=False).mean()
    arriba = df["ema_r"] > df["ema_l"]
    cruce_arriba = arriba & ~arriba.shift(1, fill_value=False)
    cruce_abajo = ~arriba & arriba.shift(1, fill_value=False)
    listo = np.arange(len(df)) >= C.EMA_TENDENCIA  # sin senales hasta tener 200 velas
    df["senal"] = 0
    if familia == "cruce":
        df.loc[cruce_arriba & (df["close"] > df["ema_t"]) & listo, "senal"] = 1
        df.loc[cruce_abajo & (df["close"] < df["ema_t"]) & listo, "senal"] = -1
    elif familia == "ruptura":
        n = param or 20
        tope = df["close"].shift(1).rolling(n).max()
        piso = df["close"].shift(1).rolling(n).min()
        df.loc[(df["close"] > tope) & (df["close"] > df["ema_t"]) & listo, "senal"] = 1
        df.loc[(df["close"] < piso) & (df["close"] < df["ema_t"]) & listo, "senal"] = -1
    elif familia == "momento":
        n = param or 30
        signo = np.sign(df["close"] / df["close"].shift(n) - 1)
        cambio = signo != signo.shift(1)
        df.loc[cambio & (signo > 0) & listo, "senal"] = 1
        df.loc[cambio & (signo < 0) & listo, "senal"] = -1
    elif familia == "reversion":
        # compra caidas fuertes dentro de una tendencia alcista (y vende subidas en una bajista);
        # sale cuando el precio vuelve sobre su media corta
        delta = df["close"].diff()
        sube = delta.clip(lower=0).ewm(alpha=1 / 2, adjust=False).mean()
        baja = (-delta.clip(upper=0)).ewm(alpha=1 / 2, adjust=False).mean()
        rsi2 = 100 - 100 / (1 + sube / baja.replace(0, np.nan))
        ema5 = df["close"].ewm(span=5, adjust=False).mean()
        df.loc[(df["close"] > df["ema_t"]) & (rsi2 < 10) & listo, "senal"] = 1
        df.loc[(df["close"] < df["ema_t"]) & (rsi2 > 90) & listo, "senal"] = -1
        df["salir_largo"] = df["close"] > ema5
        df["salir_corto"] = df["close"] < ema5
    else:
        raise ValueError(familia)
    if "salir_largo" not in df:
        df["salir_largo"] = False
        df["salir_corto"] = False
    # senal para sumar una segunda entrada: nuevo maximo (o minimo) de 20 velas a favor de la tendencia
    maxi = df["close"].shift(1).rolling(C.RUPTURA_VELAS).max()
    mini = df["close"].shift(1).rolling(C.RUPTURA_VELAS).min()
    df["sumar"] = 0
    df.loc[(df["close"] > maxi) & arriba & (df["close"] > df["ema_t"]) & listo, "sumar"] = 1
    df.loc[(df["close"] < mini) & ~arriba & (df["close"] < df["ema_t"]) & listo, "sumar"] = -1
    return df


@dataclass
class Posicion:
    par: str
    lado: int            # 1 largo, -1 corto
    entrada: float
    cantidad: float
    stop: float
    meta: float
    liq: float
    margen: float
    apal: float
    riesgo: float
    t_entrada: int
    extremo: float       # maximo (largo) o minimo (corto) desde la entrada
    mitad_hecha: bool = False
    pnl: float = 0.0     # acumulado: comisiones, financiacion y cierres parciales
    comisiones: float = 0.0
    financiacion: float = 0.0
    nocional_inicial: float = 0.0
    segunda: bool = False


@dataclass
class Resultado:
    operaciones: list = field(default_factory=list)
    saldo_diario: pd.Series | None = None
    omitidas_minimo: int = 0
    omitidas_margen: int = 0
    omitidas_financiacion: int = 0
    omitidas_correlacion: int = 0
    omitidas_regimen: int = 0
    omitidas_pausa: int = 0
    omitidas_filtro: int = 0
    fecha_revision: str | None = None
    saldo_en_revision: float | None = None
    fecha_corte: str | None = None
    saldo_final: float = 0.0


def _reglas_par(mmr: float) -> riesgo.Reglas:
    base = riesgo.Reglas()
    return replace(base, margen_mant=max(base.margen_mant, mmr))


def simular(datos: dict, fin: dict, tf: str, salida: str, desde: str, hasta: str,
            mmr: dict | None = None, max_apal: dict | None = None,
            saldo_inicial: float | None = None, segunda: bool = False,
            correlacion=None, riesgo_usd: float | None = None, regimen=None,
            max_posiciones: int | None = None, sigue_atr: float | None = None,
            pausa=None, filtro_par=None, toma_r: float | None = None,
            stop_atr: float | None = None) -> Resultado:
    """datos: par -> DataFrame con indicadores; fin: par -> DataFrame calc_time, rate."""
    mmr = mmr or {}
    max_apal = max_apal or {}
    r0 = riesgo.Reglas()
    saldo = r0.capital_inicial if saldo_inicial is None else saldo_inicial
    capital = r0.capital_inicial
    t0 = int(pd.Timestamp(desde, tz="UTC").timestamp() * 1000)
    t1 = int(pd.Timestamp(hasta, tz="UTC").timestamp() * 1000)
    paso = TF_MS[tf]
    riesgo_op = C.RIESGO_USD if riesgo_usd is None else riesgo_usd
    max_pos = C.MAX_POSICIONES if max_posiciones is None else max_posiciones
    dist_sigue = C.SIGUE_ATR if sigue_atr is None else sigue_atr
    meta_r = C.TOMA_R if toma_r is None else toma_r
    mult_stop = C.STOP_ATR if stop_atr is None else stop_atr

    # Indices por tiempo para cada par
    tablas = {}
    for par, df in datos.items():
        d = df[(df["open_time"] >= t0 - paso) & (df["open_time"] < t1)]
        if len(d):
            tablas[par] = {
                "idx": {int(x): k for k, x in enumerate(d["open_time"].to_numpy())},
                "t": d["open_time"].to_numpy().astype("int64"),
                **{k: d[k].to_numpy().astype(float) for k in
                   ("open", "high", "low", "close", "atr", "quote_volume")},
                "senal": d["senal"].to_numpy().astype(int),
                "sumar": d["sumar"].to_numpy().astype(int),
                "salir_largo": d["salir_largo"].to_numpy().astype(bool),
                "salir_corto": d["salir_corto"].to_numpy().astype(bool),
            }
    tiempos = sorted(set().union(*[set(tb["idx"]) for tb in tablas.values()])) if tablas else []
    fin_arr = {p: (f["calc_time"].to_numpy(), f["rate"].to_numpy()) for p, f in fin.items()}

    res = Resultado()
    abiertas: dict[str, Posicion] = {}
    espera: dict[str, int] = {}
    perdida_dia: dict[str, float] = {}
    saldo_por_dia: dict[str, float] = {}
    cortado = False

    def dia(t):
        return pd.Timestamp(t, unit="ms", tz="UTC").strftime("%Y-%m-%d")

    def cerrar(pos: Posicion, precio: float, cantidad: float, t: int, motivo: str, creador=False):
        nonlocal saldo
        com = precio * cantidad * (C.COMISION_CREADOR if creador else C.COMISION_TOMADOR)
        bruto = (precio - pos.entrada) * cantidad * pos.lado
        pos.pnl += bruto - com
        pos.comisiones += com
        pos.cantidad -= cantidad
        if pos.cantidad <= 1e-12:
            saldo += pos.pnl
            d = dia(t)
            perdida_dia[d] = perdida_dia.get(d, 0.0) - pos.pnl  # neto del dia, positivo si se perdio
            res.operaciones.append({
                "par": pos.par, "lado": "largo" if pos.lado == 1 else "corto",
                "entrada_t": dia(pos.t_entrada), "salida_t": dia(t), "motivo": motivo,
                "pnl": pos.pnl, "r": pos.pnl / pos.riesgo if pos.riesgo else 0.0,
                "apal": pos.apal, "nocional": pos.nocional_inicial,
                "comisiones": pos.comisiones, "financiacion": pos.financiacion,
                "segunda": pos.segunda,
            })
            return True
        return False

    for i, t in enumerate(tiempos):
        if t < t0:
            continue
        d_hoy = dia(t)

        # 1) entradas al precio de apertura, con la senal de la vela anterior ya cerrada
        if not cortado:
            perdida_total = max(0.0, capital - saldo)
            estado = riesgo.estado_perdidas(perdida_total, max(0.0, perdida_dia.get(d_hoy, 0.0)), r0)
            if estado == "revision" and res.fecha_revision is None:
                res.fecha_revision, res.saldo_en_revision = d_hoy, saldo
            if estado == "corte" or saldo <= 0:
                cortado = True
                res.fecha_corte = d_hoy
            candidatas = []
            if pausa is not None and pausa(t):
                res.omitidas_pausa += 1
            elif estado in ("ok", "revision") and len(abiertas) < max_pos:
                for par, tb in tablas.items():
                    if espera.get(par, -1) > i:
                        continue
                    k = tb["idx"].get(t)
                    kp = tb["idx"].get(t - paso)
                    if k is None or kp is None:
                        continue
                    sen = int(tb["senal"][kp])
                    if par in abiertas:
                        sen = int(tb["sumar"][kp])
                    if sen == 0 or not (tb["atr"][kp] > 0):
                        continue
                    clave = par
                    if par in abiertas:
                        # segunda entrada: solo si se permite, en el mismo sentido, y la primera
                        # ya va ganando con su stop en el precio de entrada o mejor
                        primera = abiertas[par]
                        if not segunda or f"{par}#2" in abiertas or primera.lado != sen:
                            continue
                        if (primera.stop - primera.entrada) * primera.lado < 0:
                            continue
                        clave = f"{par}#2"
                    fila_prev = {"senal": sen, "atr": tb["atr"][kp], "open_now": tb["open"][k]}
                    candidatas.append((tb["quote_volume"][kp], par, clave, fila_prev))
            candidatas.sort(key=lambda x: (-x[0], x[2]))
            for _, par, clave, fp in candidatas:
                if len(abiertas) >= max_pos:
                    break
                lado = int(fp["senal"])
                # filtro de mercado: solo a favor de la tendencia diaria de BTC
                if regimen is not None and not regimen(lado, t):
                    res.omitidas_regimen += 1
                    continue
                # filtro con datos de posiciones y flujo de otros operadores
                if filtro_par is not None and not filtro_par(par, lado, t):
                    res.omitidas_filtro += 1
                    continue
                # financiacion cara: no se entra si la ultima tasa conocida cobra mucho en este sentido
                if par in fin_arr:
                    ct, rt = fin_arr[par]
                    j = np.searchsorted(ct, t) - 1
                    if j >= 0 and rt[j] * lado > C.FINANCIACION_MAX:
                        res.omitidas_financiacion += 1
                        continue
                # monedas que se mueven igual: no se abre otra distinta muy parecida a una abierta
                if correlacion is not None and clave == par:
                    otras = {q.par for q in abiertas.values() if q.par != par}
                    if any(correlacion(par, q, t) > C.CORRELACION_MAX for q in otras):
                        res.omitidas_correlacion += 1
                        continue
                entrada = float(fp["open_now"]) * (1 + lado * C.DESLIZAMIENTO_ENTRADA)
                dist_px = mult_stop * float(fp["atr"])
                dist = dist_px / entrada
                if dist <= 0 or dist >= 0.5:
                    continue
                rp = _reglas_par(mmr.get(par, 0.0))
                techo = min(C.TECHO_APALANCAMIENTO, max_apal.get(par, C.TECHO_APALANCAMIENTO))
                apal = riesgo.elegir_apalancamiento(dist, techo, rp)
                # riesgo total por moneda: la primera con stop en entrada aporta solo sus costos
                riesgo_libre = riesgo_op
                if clave != par:
                    pr = abiertas[par]
                    riesgo_libre -= max(0.0, (pr.entrada - pr.stop) * pr.lado * pr.cantidad
                                        + pr.cantidad * pr.entrada * C.COMISION_TOMADOR)
                if riesgo_libre <= 0:
                    continue
                tam = riesgo.tamano_posicion(riesgo_libre, dist, apal, saldo, rp)
                minimo = C.NOCIONAL_MINIMO.get(par, C.NOCIONAL_MINIMO_DEFECTO)
                if tam["nocional"] < minimo:
                    res.omitidas_minimo += 1
                    continue
                margen_usado = sum(q.margen for q in abiertas.values())
                if tam["margen"] > saldo - margen_usado:
                    res.omitidas_margen += 1
                    continue
                cant = tam["nocional"] / entrada
                stop = entrada - lado * dist_px
                meta = entrada + lado * meta_r * dist_px
                liq = entrada * (1 - lado * riesgo.distancia_liquidacion(apal, rp))
                pos = Posicion(par, lado, entrada, cant, stop, meta, liq, tam["margen"], apal,
                               tam["riesgo"], t, entrada, nocional_inicial=tam["nocional"],
                               segunda=clave != par)
                com = tam["nocional"] * C.COMISION_TOMADOR
                pos.pnl -= com
                pos.comisiones += com
                abiertas[clave] = pos

        # 2) recorrer la vela de cada posicion abierta
        for clave in list(abiertas):
            pos = abiertas[clave]
            par = pos.par
            tb = tablas[par]
            k = tb["idx"].get(t)
            if k is None:
                if t > tb["t"][-1]:  # el par salio de la lista: se cierra al ultimo precio
                    cerrar(pos, float(tb["close"][-1]), pos.cantidad, t, "par_retirado")
                    del abiertas[clave]
                continue
            o, h, l, c, atr = (float(tb[n][k]) for n in ("open", "high", "low", "close", "atr"))
            # financiacion cobrada dentro de esta vela
            if par in fin_arr:
                ct, rt = fin_arr[par]
                a, b = np.searchsorted(ct, t), np.searchsorted(ct, t + paso)
                for j in range(a, b):
                    pago = -pos.lado * rt[j] * pos.cantidad * c
                    pos.pnl += pago
                    pos.financiacion += pago
            lado = pos.lado
            # salida por senal (version de reversion): la vela anterior cerro sobre (o bajo) su media corta
            if salida == "senal" and k > 0 and pos.t_entrada < t:
                if (lado == 1 and tb["salir_largo"][k - 1]) or (lado == -1 and tb["salir_corto"][k - 1]):
                    if (o - pos.stop) * lado > 0:
                        cerrar(pos, o * (1 - lado * C.DESLIZAMIENTO_ENTRADA), pos.cantidad, t, "senal_salida")
                        del abiertas[clave]
                        espera[par] = i + C.ESPERA_VELAS
                        continue
            peor = l if lado == 1 else h
            mejor = h if lado == 1 else l
            cerrado = False
            # gap mas alla de la liquidacion: se pierde el margen
            if (o - pos.liq) * lado <= 0:
                # se pierde el margen de lo que queda abierto, mas lo ya acumulado
                pos.pnl -= pos.margen * (pos.cantidad * pos.entrada / pos.nocional_inicial)
                pos.cantidad = 0.0
                cerrado = cerrar(pos, o, 0.0, t, "liquidacion")
            elif (o - pos.stop) * lado <= 0:
                cerrado = cerrar(pos, o, pos.cantidad, t, "stop_salto")
            elif (peor - pos.stop) * lado <= 0:
                px = pos.stop * (1 - lado * C.DESLIZAMIENTO_STOP)
                cerrado = cerrar(pos, px, pos.cantidad, t, "stop")
            elif (mejor - pos.meta) * lado >= 0:
                if salida == "fija":
                    cerrado = cerrar(pos, pos.meta, pos.cantidad, t, "meta", creador=True)
                elif salida == "mitad" and not pos.mitad_hecha:
                    cerrar(pos, pos.meta, pos.cantidad / 2, t, "meta_mitad", creador=True)
                    pos.mitad_hecha = True
            if cerrado:
                del abiertas[clave]
                if not pos.segunda:
                    espera[par] = i + C.ESPERA_VELAS
                continue
            # actualizar el stop que sigue, solo a favor, con la vela ya cerrada
            pos.extremo = max(pos.extremo, h) if lado == 1 else min(pos.extremo, l)
            if salida == "sigue" or (salida == "mitad" and pos.mitad_hecha):
                nuevo = pos.extremo - lado * dist_sigue * atr
                if (nuevo - pos.stop) * lado > 0:
                    pos.stop = nuevo

        saldo_por_dia[d_hoy] = saldo

    # cerrar lo abierto al ultimo precio
    for pos in list(abiertas.values()):
        tb = tablas[pos.par]
        cerrar(pos, float(tb["close"][-1]), pos.cantidad, int(tb["t"][-1]), "fin_tramo")
    res.saldo_final = saldo
    if saldo_por_dia:
        s = pd.Series(saldo_por_dia)
        s.index = pd.to_datetime(s.index)
        res.saldo_diario = s
    return res
