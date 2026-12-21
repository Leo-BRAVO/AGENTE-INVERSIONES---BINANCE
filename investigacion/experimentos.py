"""Ronda 2 de la busqueda: nuevas versiones, con registro de todo lo probado.

Cada version se corre en el tramo para elegir (2022 a 2025) y en validacion (2026), en los
22 pares de la prueba. El Sharpe deflactado cuenta TODAS las variantes probadas desde la ronda 1.
Los pares reservados solo se miran para la unica candidata que pase los criterios.

Uso: python experimentos.py --datos ../datos --reserva ../datos_reserva --salida ../resultados2
"""
from __future__ import annotations

import argparse
import json
import os

import pandas as pd

import comparar as K
import config_prueba as C
import motor


def ronda1():
    for tf in C.TEMPORALIDADES:
        for salida in C.SALIDAS:
            for seg in C.SEGUNDA_ENTRADA:
                if seg and salida == "fija":
                    continue
                yield {"id": f"r1_{tf}_{salida}_{'dos' if seg else 'una'}", "ronda": 1, "familia": "cruce",
                       "param": None, "tf": tf, "salida": salida, "segunda": seg}


def ronda2():
    base = {"ronda": 2, "familia": "cruce", "param": None, "tf": "2h", "salida": "mitad", "segunda": False}
    for r in (1.0, 2.0):
        yield {**base, "id": f"r2_base_riesgo{int(r)}", "riesgo": r}
    yield {**base, "id": "r2_base_una_posicion", "max_pos": 1}
    for tf in ("2h", "4h", "6h", "1d"):
        for salida in ("mitad", "sigue"):
            yield {**base, "id": f"r2_cruce_btc_{tf}_{salida}", "tf": tf, "salida": salida, "regimen": True}
    for tf in ("4h", "6h", "1d"):
        for salida in ("mitad", "sigue"):
            for reg in (False, True):
                yield {**base, "id": f"r2_ruptura20_{tf}_{salida}{'_btc' if reg else ''}", "familia": "ruptura",
                       "param": 20, "tf": tf, "salida": salida, "regimen": reg}
    for n in (30, 90):
        yield {**base, "id": f"r2_momento{n}_1d_sigue", "familia": "momento", "param": n, "tf": "1d",
               "salida": "sigue"}


def ronda3():
    base = {"ronda": 3, "familia": "cruce", "param": None, "tf": "2h", "salida": "mitad", "segunda": False}
    yield {**base, "id": "r3_base_pausa_macro", "pausa": True}
    yield {**base, "id": "r3_ruptura20_4h_mitad_pausa_macro", "familia": "ruptura", "param": 20, "tf": "4h",
           "pausa": True}
    yield {**base, "id": "r3_combinacion_tres_a_1usd", "combo": True, "tf": "combo"}
    yield {**base, "id": "r3_combinacion_tres_a_1usd_pausa_macro", "combo": True, "tf": "combo", "pausa": True}


def ronda4():
    import posiciones
    bases = [
        {"ronda": 4, "familia": "cruce", "param": None, "tf": "2h", "salida": "mitad", "segunda": False,
         "riesgo": 2.0, "nombre": "base2h"},
        {"ronda": 4, "familia": "ruptura", "param": 20, "tf": "4h", "salida": "mitad", "segunda": False,
         "riesgo": 2.0, "nombre": "ruptura4h"},
    ]
    yield {**bases[1], "id": "r4_ruptura4h_riesgo2_sin_filtro"}
    for b in bases:
        for f in posiciones.FILTROS:
            yield {**b, "id": f"r4_{b['nombre']}_riesgo2_{f}", "filtro": f}


def ronda5():
    """Pedido de Leo: buscar versiones que acierten 70% a 85% de las operaciones."""
    base = {"ronda": 5, "segunda": False, "riesgo": 2.0, "param": None}
    for tf in ("1h", "2h", "4h", "1d"):
        yield {**base, "id": f"r5_reversion_{tf}", "familia": "reversion", "tf": tf, "salida": "senal",
               "stop_atr": 2.5}
    for r in (0.5, 1.0):
        yield {**base, "id": f"r5_cruce2h_meta_{str(r).replace('.', '_')}r", "familia": "cruce", "tf": "2h",
               "salida": "fija", "toma_r": r}


def hacer_pausa():
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    import numpy as np
    ny = ZoneInfo("America/New_York")
    ev = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "eventos_macro.csv"), comment="#")
    tiempos = []
    for r in ev.itertuples():
        h, m = (int(x) for x in r.hora_ny.split(":"))
        d = datetime.strptime(r.fecha, "%Y-%m-%d").replace(hour=h, minute=m, tzinfo=ny)
        tiempos.append(int(d.timestamp() * 1000))
    tiempos = np.array(sorted(tiempos))
    margen = C.PAUSA_MACRO_HORAS * 3_600_000

    def en_pausa(t_ms):
        k = np.searchsorted(tiempos, t_ms)
        cerca = [tiempos[j] for j in (k - 1, k) if 0 <= j < len(tiempos)]
        return any(abs(t_ms - x) <= margen for x in cerca)
    return en_pausa


def combinar(resultados, capital):
    r = motor.Resultado()
    for x in resultados:
        r.operaciones += x.operaciones
        r.omitidas_minimo += x.omitidas_minimo
        r.omitidas_margen += x.omitidas_margen
        r.omitidas_correlacion += x.omitidas_correlacion
        r.omitidas_regimen += x.omitidas_regimen
    r.operaciones.sort(key=lambda o: o["salida_t"])
    curvas = [x.saldo_diario.asfreq("D").ffill() - capital for x in resultados if x.saldo_diario is not None]
    if curvas:
        total = pd.concat(curvas, axis=1).ffill().fillna(0).sum(axis=1) + capital
        r.saldo_diario = total
        r.saldo_final = float(total.iloc[-1])
        perdida = capital - total
        rev = total.index[perdida >= 12.0]
        if len(rev):
            r.fecha_revision = rev[0].strftime("%Y-%m-%d")
            r.saldo_en_revision = float(total.loc[rev[0]])
    else:
        r.saldo_final = capital
    return r


def hacer_regimen(datos_dir):
    ruta = os.path.join(datos_dir, "BTCUSDT_1d.csv.gz")
    d = pd.read_csv(ruta)
    ema = d["close"].ewm(span=200, adjust=False).mean()
    arriba = pd.Series((d["close"] > ema).to_numpy(), index=d["open_time"].to_numpy())
    dias = arriba.index.to_numpy()
    valores = arriba.to_numpy()
    import numpy as np

    def permitido(lado, t_ms):
        # ultimo dia ya cerrado antes de t
        k = np.searchsorted(dias, t_ms - 86_400_000, side="right") - 1
        if k < 0:
            return False
        return bool(valores[k]) if lado == 1 else not bool(valores[k])
    return permitido


FILTROS_PAR = {}


def correr(exp, datos_tf, fin, mmr, max_apal, corr, regimen, tramo, pausa=None):
    desde, hasta = tramo
    return motor.simular(datos_tf, fin, exp["tf"], exp["salida"], desde, hasta, mmr, max_apal,
                         segunda=exp["segunda"], correlacion=corr,
                         riesgo_usd=exp.get("riesgo"), regimen=regimen if exp.get("regimen") else None,
                         max_posiciones=exp.get("max_pos"), pausa=pausa if exp.get("pausa") else None,
                         filtro_par=FILTROS_PAR.get(exp.get("filtro")),
                         toma_r=exp.get("toma_r"), stop_atr=exp.get("stop_atr"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datos", default="datos")
    ap.add_argument("--reserva", default="datos_reserva")
    ap.add_argument("--salida", default="resultados2")
    ap.add_argument("--metricas", default="datos_metricas")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    capital = motor.riesgo.Reglas().capital_inicial
    tiers = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tramos_apalancamiento.json")))
    mmr = {p: v["mmr"] for p, v in tiers.items()}
    max_apal = {p: v["max_apal"] for p, v in tiers.items()}
    corr = K.hacer_correlacion(a.datos)
    regimen = hacer_regimen(a.datos)

    pausa = hacer_pausa()
    experimentos = list(ronda1()) + list(ronda2()) + list(ronda3())
    if os.path.isdir(a.metricas):
        import posiciones
        tablas = posiciones.preparar(a.metricas, C.PARES)
        print(f"Metricas de posiciones: {len(tablas)} pares", flush=True)
        for f in posiciones.FILTROS:
            FILTROS_PAR[f] = posiciones.hacer_filtro(tablas, f)
        experimentos += list(ronda4())
    experimentos += list(ronda5())
    crudos, fins, cache = {}, {}, {}
    filas = []

    def asegurar(tf):
        if tf in crudos:
            return
        crudos[tf], fins[tf] = {}, {}
        for p in C.PARES:
            ruta = os.path.join(a.datos, f"{p}_{tf}.csv.gz")
            if os.path.exists(ruta):
                df = pd.read_csv(ruta)
                if len(df) > C.EMA_TENDENCIA:
                    crudos[tf][p] = df
            rf = os.path.join(a.datos, f"{p}_funding.csv.gz")
            if os.path.exists(rf):
                f = pd.read_csv(rf)
                if len(f):
                    fins[tf][p] = f

    def ind(tf, familia, param):
        asegurar(tf)
        clave = (tf, familia, param)
        if clave not in cache:
            cache[clave] = {p: motor.indicadores(df, familia, param) for p, df in crudos[tf].items()}
        return cache[clave]

    for exp in experimentos:
        for tramo, rango in (("elegir", C.TRAMO_ELEGIR), ("validar", C.TRAMO_VALIDAR)):
            if exp.get("combo"):
                partes = []
                for comp in C.COMBINACION:
                    e2 = {**exp, **comp, "riesgo": 1.0, "max_pos": 1}
                    partes.append(correr(e2, ind(comp["tf"], comp["familia"], comp["param"]), fins[comp["tf"]],
                                         mmr, max_apal, corr, regimen, rango, pausa))
                r = combinar(partes, capital)
            else:
                tf = exp["tf"]
                r = correr(exp, ind(tf, exp["familia"], exp["param"]), fins[tf], mmr, max_apal, corr,
                           regimen, rango, pausa)
            m = K.metricas(r, capital)
            m.update({k: exp.get(k) for k in ("id", "ronda", "familia", "param", "tf", "salida", "segunda",
                                              "riesgo", "regimen", "max_pos", "pausa", "combo", "filtro",
                                              "toma_r", "stop_atr")})
            m["tramo"] = tramo
            m["omitidas_regimen"] = r.omitidas_regimen
            m["omitidas_pausa"] = r.omitidas_pausa
            m["omitidas_filtro"] = r.omitidas_filtro
            pm, pc = K.prob_media_cuenta([o["pnl"] for o in r.operaciones], capital)
            m["prob_caer_a_la_mitad_pct"], m["prob_caer_a_cero_pct"] = pm, pc
            filas.append(m)
        print(f"{exp['id']}: elegir {filas[-2]['neto_usd']} / validar {filas[-1]['neto_usd']} "
              f"(caida {filas[-1]['peor_caida_usd']})", flush=True)

    tabla = pd.DataFrame(filas)
    eleg = tabla[tabla.tramo == "elegir"].copy()
    srs = eleg["sharpe_diario"].tolist()
    eleg["sharpe_deflactado"] = [K.sharpe_deflactado(r.sharpe_diario, srs, r.dias, r.asimetria, r.curtosis)
                                 for r in eleg.itertuples()]
    tabla = tabla.merge(eleg[["id", "sharpe_deflactado"]], on="id", how="left")

    aptas = eleg[(eleg.operaciones >= 30) & (eleg.neto_usd > 0)]
    candidata = aptas.sort_values("sharpe_diario", ascending=False).iloc[0]["id"] if len(aptas) else None
    val = tabla[(tabla.tramo == "validar") & (tabla.id == candidata)].iloc[0].to_dict() if candidata else None
    dsr = float(eleg.loc[eleg.id == candidata, "sharpe_deflactado"].iloc[0]) if candidata else None
    pasa = bool(val and val["neto_usd"] > 0 and val["peor_caida_usd"] < C.CAIDA_MAXIMA_USD
                and dsr is not None and dsr >= C.DSR_MINIMO)

    reserva = None
    exp_c = next((e for e in experimentos if e["id"] == candidata), None)
    if pasa and os.path.isdir(a.reserva) and exp_c and not exp_c.get("combo"):
        exp = exp_c
        datos_r, fin_r = {}, {}
        for p in C.PARES_RESERVA:
            ruta = os.path.join(a.reserva, f"{p}_{exp['tf']}.csv.gz")
            if os.path.exists(ruta):
                df = pd.read_csv(ruta)
                if len(df) > C.EMA_TENDENCIA:
                    datos_r[p] = motor.indicadores(df, exp["familia"], exp["param"])
            rf = os.path.join(a.reserva, f"{p}_funding.csv.gz")
            if os.path.exists(rf):
                fin_r[p] = pd.read_csv(rf)
        corr_r = K.hacer_correlacion(a.reserva, C.PARES_RESERVA)
        r = correr(exp, datos_r, fin_r, mmr, max_apal, corr_r, regimen, C.TRAMO_RESERVA, pausa)
        reserva = K.metricas(r, capital)

    altas = eleg[(eleg.acierto_pct >= 70) & (eleg.operaciones >= 30)]
    resumen_aciertos = []
    for r in altas.itertuples():
        v = tabla[(tabla.tramo == "validar") & (tabla.id == r.id)].iloc[0]
        resumen_aciertos.append({"id": r.id, "acierto_elegir": r.acierto_pct, "neto_elegir": r.neto_usd,
                                 "acierto_validar": v.acierto_pct, "neto_validar": v.neto_usd,
                                 "caida_validar": v.peor_caida_usd})
    resumen = {
        "versiones_con_70_o_mas_de_acierto": resumen_aciertos,
        "variantes_probadas_en_total": int(len(eleg)),
        "candidata": candidata,
        "sharpe_deflactado_candidata": dsr,
        "validacion_candidata": val,
        "pasa_criterios": pasa,
        "reserva_mirada": reserva is not None,
        "resultado_reserva": reserva,
    }
    tabla.to_csv(os.path.join(a.salida, "experimentos.csv"), index=False)
    pd.DataFrame(experimentos).to_csv(os.path.join(a.salida, "registro_variantes.csv"), index=False)
    json.dump({"resumen": resumen}, open(os.path.join(a.salida, "resumen.json"), "w"), indent=1, default=str)
    cols = ["id", "tramo", "operaciones", "acierto_pct", "neto_usd", "factor_ganancia", "peor_caida_usd",
            "racha_perdedora_max", "prob_caer_a_la_mitad_pct", "prob_caer_a_cero_pct", "sharpe_anual",
            "sharpe_deflactado", "omitidas_regimen", "omitidas_pausa", "omitidas_filtro", "omitidas_minimo", "fecha_revision_12"]
    print("RESUMEN2_JSON " + json.dumps(resumen, default=str))
    print("TABLA2_CSV_INICIO")
    print(tabla[cols].to_csv(index=False))
    print("TABLA2_CSV_FIN")


if __name__ == "__main__":
    main()
