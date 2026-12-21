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


def correr(exp, datos_tf, fin, mmr, max_apal, corr, regimen, tramo):
    desde, hasta = tramo
    return motor.simular(datos_tf, fin, exp["tf"], exp["salida"], desde, hasta, mmr, max_apal,
                         segunda=exp["segunda"], correlacion=corr,
                         riesgo_usd=exp.get("riesgo"), regimen=regimen if exp.get("regimen") else None,
                         max_posiciones=exp.get("max_pos"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datos", default="datos")
    ap.add_argument("--reserva", default="datos_reserva")
    ap.add_argument("--salida", default="resultados2")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    capital = motor.riesgo.Reglas().capital_inicial
    tiers = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tramos_apalancamiento.json")))
    mmr = {p: v["mmr"] for p, v in tiers.items()}
    max_apal = {p: v["max_apal"] for p, v in tiers.items()}
    corr = K.hacer_correlacion(a.datos)
    regimen = hacer_regimen(a.datos)

    experimentos = list(ronda1()) + list(ronda2())
    crudos, fins, cache = {}, {}, {}
    filas = []
    for exp in experimentos:
        tf = exp["tf"]
        if tf not in crudos:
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
        clave = (tf, exp["familia"], exp["param"])
        if clave not in cache:
            cache[clave] = {p: motor.indicadores(df, exp["familia"], exp["param"]) for p, df in crudos[tf].items()}
        for tramo, rango in (("elegir", C.TRAMO_ELEGIR), ("validar", C.TRAMO_VALIDAR)):
            r = correr(exp, cache[clave], fins[tf], mmr, max_apal, corr, regimen, rango)
            m = K.metricas(r, capital)
            m.update({k: exp.get(k) for k in ("id", "ronda", "familia", "param", "tf", "salida", "segunda",
                                              "riesgo", "regimen", "max_pos")})
            m["tramo"] = tramo
            m["omitidas_regimen"] = r.omitidas_regimen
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
    if pasa and os.path.isdir(a.reserva):
        exp = next(e for e in experimentos if e["id"] == candidata)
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
        r = correr(exp, datos_r, fin_r, mmr, max_apal, corr_r, regimen, C.TRAMO_RESERVA)
        reserva = K.metricas(r, capital)

    resumen = {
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
            "sharpe_deflactado", "omitidas_regimen", "omitidas_minimo", "fecha_revision_12"]
    print("RESUMEN2_JSON " + json.dumps(resumen, default=str))
    print("TABLA2_CSV_INICIO")
    print(tabla[cols].to_csv(index=False))
    print("TABLA2_CSV_FIN")


if __name__ == "__main__":
    main()
