"""Compara la estrategia de tendencia en 6 temporalidades y 3 formas de salida.

Regla de eleccion fijada antes de ver resultados: entre las variantes con al menos 30
operaciones y ganancia neta positiva en el tramo para elegir, gana la de mayor Sharpe.
Despues se mira el tramo de validacion de esa variante. Pasa a simulado en vivo si en
validacion gana dinero despues de todos los costos y su peor caida es menor a 12 dolares.

Uso: python comparar.py --datos datos --salida resultados
"""
from __future__ import annotations

import argparse
import json
import math
import os
from statistics import NormalDist

import numpy as np
import pandas as pd

import config_prueba as C
import motor

N = NormalDist()


def cargar(datos_dir: str, tf: str):
    datos, fin = {}, {}
    for p in C.PARES:
        ruta = os.path.join(datos_dir, f"{p}_{tf}.csv.gz")
        if not os.path.exists(ruta):
            continue
        df = pd.read_csv(ruta)
        if len(df) <= C.EMA_TENDENCIA:
            continue
        datos[p] = motor.indicadores(df)
        rf = os.path.join(datos_dir, f"{p}_funding.csv.gz")
        if os.path.exists(rf):
            f = pd.read_csv(rf)
            if len(f):
                fin[p] = f
    return datos, fin


def hacer_correlacion(datos_dir, pares=None):
    """Correlacion de retornos diarios de los ultimos N dias, solo con dias ya cerrados."""
    cierres = {}
    for p in (pares or C.PARES):
        ruta = os.path.join(datos_dir, f"{p}_1d.csv.gz")
        if os.path.exists(ruta):
            d = pd.read_csv(ruta)
            cierres[p] = pd.Series(d["close"].to_numpy(), index=pd.to_datetime(d["open_time"], unit="ms"))
    if not cierres:
        return None
    ret = pd.DataFrame(cierres).pct_change()
    cache = {}

    def corr(a, b, t_ms):
        dia = pd.Timestamp(t_ms, unit="ms").normalize()
        clave = (min(a, b), max(a, b), dia)
        if clave not in cache:
            if a not in ret or b not in ret:
                cache[clave] = 0.0
            else:
                v = ret.loc[ret.index < dia, [a, b]].tail(C.CORRELACION_DIAS).dropna()
                cache[clave] = float(v[a].corr(v[b])) if len(v) >= 10 else 0.0
        return cache[clave]
    return corr


def rachas_perdedoras(pnls):
    mejor, actual, veces5 = 0, 0, 0
    for x in pnls:
        if x < 0:
            actual += 1
            if actual == 5:
                veces5 += 1
            mejor = max(mejor, actual)
        else:
            actual = 0
    return mejor, veces5


def metricas(res: motor.Resultado, capital: float) -> dict:
    ops = res.operaciones
    pnls = np.array([o["pnl"] for o in ops]) if ops else np.array([])
    s = res.saldo_diario if res.saldo_diario is not None else pd.Series([capital])
    s = s.asfreq("D").ffill() if len(s) > 1 else s
    pico = s.cummax()
    caida = (pico - s)
    ret = s.pct_change().dropna()
    ret = ret[np.isfinite(ret)]
    sr = float(ret.mean() / ret.std()) if len(ret) > 2 and ret.std() > 0 else 0.0
    ganadas = pnls[pnls > 0].sum() if len(pnls) else 0.0
    perdidas = -pnls[pnls < 0].sum() if len(pnls) else 0.0
    mejor_racha, veces5 = rachas_perdedoras(pnls)
    return {
        "operaciones": int(len(pnls)),
        "acierto_pct": round(100 * float((pnls > 0).mean()), 1) if len(pnls) else 0.0,
        "neto_usd": round(float(res.saldo_final - capital), 2),
        "rend_pct": round(100 * float(res.saldo_final / capital - 1), 1),
        "factor_ganancia": round(float(ganadas / perdidas), 2) if perdidas > 0 else None,
        "r_promedio": round(float(np.mean([o["r"] for o in ops])), 3) if ops else 0.0,
        "peor_caida_usd": round(float(caida.max()), 2),
        "peor_caida_pct": round(100 * float((caida / pico).max()), 1),
        "racha_perdedora_max": int(mejor_racha),
        "veces_5_perdidas_seguidas": int(veces5),
        "sharpe_diario": sr,
        "sharpe_anual": round(sr * math.sqrt(365), 2),
        "dias": int(len(ret)),
        "asimetria": float(ret.skew()) if len(ret) > 3 else 0.0,
        "curtosis": float(ret.kurt() + 3) if len(ret) > 3 else 3.0,
        "comisiones_usd": round(float(sum(o["comisiones"] for o in ops)), 2),
        "financiacion_usd": round(float(sum(o["financiacion"] for o in ops)), 2),
        "omitidas_minimo": res.omitidas_minimo,
        "omitidas_margen": res.omitidas_margen,
        "omitidas_financiacion": res.omitidas_financiacion,
        "omitidas_correlacion": res.omitidas_correlacion,
        "segundas_entradas": int(sum(1 for o in ops if o.get("segunda"))),
        "bajo_20_usd": int(sum(1 for o in ops if o["nocional"] < 20)),
        "apal_promedio": round(float(np.mean([o["apal"] for o in ops])), 1) if ops else 0.0,
        "fecha_revision_12": res.fecha_revision,
        "saldo_en_revision": None if res.saldo_en_revision is None else round(res.saldo_en_revision, 2),
        "fecha_corte_30": res.fecha_corte,
        "liquidaciones": int(sum(1 for o in ops if o["motivo"] == "liquidacion")),
    }


def prob_media_cuenta(pnls, capital, n=10000, semilla=7):
    """Barajando el orden de las operaciones: que tan seguido el saldo cae a la mitad o a cero."""
    if len(pnls) == 0:
        return 0.0, 0.0
    rng = np.random.default_rng(semilla)
    p = np.array(pnls)
    mitad = cero = 0
    for _ in range(n):
        camino = capital + np.cumsum(rng.permutation(p))
        m = camino.min()
        mitad += m <= capital / 2
        cero += m <= 0
    return round(100 * mitad / n, 1), round(100 * cero / n, 1)


def sharpe_deflactado(sr, srs_todas, t, asim, curt):
    """Bailey y Lopez de Prado (2014). sr y srs en unidades diarias."""
    srs = [x for x in srs_todas if np.isfinite(x)]
    n = len(srs)
    if n < 2 or t < 3:
        return None
    var = float(np.var(srs, ddof=1))
    g = 0.5772156649
    sr0 = math.sqrt(var) * ((1 - g) * N.inv_cdf(1 - 1 / n) + g * N.inv_cdf(1 - 1 / (n * math.e)))
    den = 1 - asim * sr + (curt - 1) / 4 * sr ** 2
    if den <= 0:
        return None
    return round(N.cdf((sr - sr0) * math.sqrt(t - 1) / math.sqrt(den)), 3)


def btc_comprar_y_mantener(datos_dir, desde, hasta):
    ruta = os.path.join(datos_dir, "BTCUSDT_1d.csv.gz")
    if not os.path.exists(ruta):
        return None
    df = pd.read_csv(ruta)
    t0 = pd.Timestamp(desde, tz="UTC").timestamp() * 1000
    t1 = pd.Timestamp(hasta, tz="UTC").timestamp() * 1000
    d = df[(df.open_time >= t0) & (df.open_time < t1)]
    return round(100 * (d.close.iloc[-1] / d.open.iloc[0] - 1), 1) if len(d) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datos", default="datos")
    ap.add_argument("--salida", default="resultados")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    capital = motor.riesgo.Reglas().capital_inicial
    tiers = json.load(open(os.path.join(os.path.dirname(__file__), "tramos_apalancamiento.json")))
    mmr = {p: v["mmr"] for p, v in tiers.items()}
    max_apal = {p: v["max_apal"] for p, v in tiers.items()}

    corr = hacer_correlacion(a.datos)
    filas = []
    operaciones = {}
    for tf in C.TEMPORALIDADES:
        datos, fin = cargar(a.datos, tf)
        print(f"{tf}: {len(datos)} pares con datos", flush=True)
        for salida in C.SALIDAS:
          for seg in C.SEGUNDA_ENTRADA:
            if seg and salida == "fija":
                continue  # con meta fija el stop nunca llega a la entrada: seria la misma prueba
            for tramo, (desde, hasta) in (("elegir", C.TRAMO_ELEGIR), ("validar", C.TRAMO_VALIDAR)):
                r = motor.simular(datos, fin, tf, salida, desde, hasta, mmr, max_apal,
                                  segunda=seg, correlacion=corr)
                m = metricas(r, capital)
                m.update({"temporalidad": tf, "salida": salida, "segunda": seg, "tramo": tramo})
                pm, pc = prob_media_cuenta([o["pnl"] for o in r.operaciones], capital)
                m["prob_caer_a_la_mitad_pct"], m["prob_caer_a_cero_pct"] = pm, pc
                filas.append(m)
                operaciones[f"{tf}_{salida}_{'dos' if seg else 'una'}_{tramo}"] = r.operaciones
                print(f"  {tf} {salida} segunda={seg} {tramo}: {m['operaciones']} ops, neto {m['neto_usd']}, "
                      f"caida {m['peor_caida_usd']}", flush=True)

    tabla = pd.DataFrame(filas)
    eleg = tabla[tabla.tramo == "elegir"].copy()
    srs = eleg["sharpe_diario"].tolist()
    eleg["sharpe_deflactado"] = [
        sharpe_deflactado(r.sharpe_diario, srs, r.dias, r.asimetria, r.curtosis) for r in eleg.itertuples()]
    tabla = tabla.merge(eleg[["temporalidad", "salida", "segunda", "sharpe_deflactado"]],
                        on=["temporalidad", "salida", "segunda"], how="left")

    aptas = eleg[(eleg.operaciones >= 30) & (eleg.neto_usd > 0)]
    ganadora = None
    if len(aptas):
        g = aptas.sort_values("sharpe_diario", ascending=False).iloc[0]
        ganadora = {"temporalidad": g.temporalidad, "salida": g.salida, "segunda": bool(g.segunda)}
    val = None
    if ganadora:
        val = tabla[(tabla.tramo == "validar") & (tabla.temporalidad == ganadora["temporalidad"])
                    & (tabla.salida == ganadora["salida"])
                    & (tabla.segunda == ganadora["segunda"])].iloc[0].to_dict()
    pasa = bool(val and val["neto_usd"] > 0 and val["peor_caida_usd"] < 12)

    resumen = {
        "variantes_probadas": int(len(eleg)),
        "ganadora": ganadora,
        "pasa_a_simulado_en_vivo": pasa,
        "btc_mantener_pct_elegir": btc_comprar_y_mantener(a.datos, *C.TRAMO_ELEGIR),
        "btc_mantener_pct_validar": btc_comprar_y_mantener(a.datos, *C.TRAMO_VALIDAR),
        "validacion_ganadora": val,
    }
    tabla.to_csv(os.path.join(a.salida, "comparacion.csv"), index=False)
    json.dump({"resumen": resumen, "tabla": tabla.to_dict(orient="records")},
              open(os.path.join(a.salida, "resultados.json"), "w"), indent=1, default=str)
    json.dump(operaciones, open(os.path.join(a.salida, "operaciones.json"), "w"), default=str)

    cols = ["temporalidad", "salida", "segunda", "tramo", "operaciones", "acierto_pct", "neto_usd", "rend_pct",
            "factor_ganancia", "peor_caida_usd", "racha_perdedora_max", "veces_5_perdidas_seguidas",
            "prob_caer_a_la_mitad_pct", "sharpe_anual", "sharpe_deflactado", "omitidas_minimo",
            "omitidas_correlacion", "omitidas_financiacion", "segundas_entradas", "peor_caida_pct",
            "bajo_20_usd", "comisiones_usd", "financiacion_usd", "fecha_revision_12", "fecha_corte_30"]
    md = ["# Comparacion por temporalidad", "", "```", json.dumps(resumen, indent=1, default=str), "```",
          "", tabla[cols].to_string(index=False)]
    open(os.path.join(a.salida, "reporte.md"), "w").write("\n".join(md))
    print("RESUMEN_JSON " + json.dumps(resumen, default=str))
    print("TABLA_CSV_INICIO")
    print(tabla[cols].to_csv(index=False))
    print("TABLA_CSV_FIN")


if __name__ == "__main__":
    main()
