"""Segunda verificacion de la comparacion: revisa cada operacion contra las reglas.

Falla (codigo 1) si alguna regla se rompe. Uso: python verificar.py --resultados ../resultados
"""
import argparse
import json
import os
import sys

import config_prueba as C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--resultados", default="resultados")
    a = ap.parse_args()
    ops = json.load(open(os.path.join(a.resultados, "operaciones.json")))
    res = json.load(open(os.path.join(a.resultados, "resultados.json")))
    tabla = {(f["temporalidad"], f["salida"], "dos" if f["segunda"] in (True, "True") else "una", f["tramo"]): f
             for f in res["tabla"]}
    problemas = []
    peor_normal = 0.0
    for clave, lista in ops.items():
        tf, salida, seg, tramo = clave.split("_")
        fila = tabla[(tf, salida, seg, tramo)]
        neto = sum(o["pnl"] for o in lista)
        if abs(neto - fila["neto_usd"]) > 0.02:
            problemas.append(f"{clave}: la suma de operaciones {neto:.2f} no cuadra con el neto {fila['neto_usd']}")
        por_moneda_abiertas = {}
        for o in lista:
            if o["apal"] > C.TECHO_APALANCAMIENTO:
                problemas.append(f"{clave}: apalancamiento {o['apal']} pasa el tope")
            if o["motivo"] == "stop":
                peor_normal = min(peor_normal, o["pnl"])
                # perdida en stop normal: 3 dolares mas costos y financiacion, con margen de 10%
                if o["pnl"] < -(C.RIESGO_USD * 1.10) + min(0.0, o["financiacion"]):
                    problemas.append(f"{clave}: perdida de {o['pnl']:.2f} en un stop normal ({o['par']} {o['entrada_t']})")
            if seg == "una" and o.get("segunda"):
                problemas.append(f"{clave}: segunda entrada en una variante que no la permite")
            if salida == "fija" and o["motivo"] in ("meta_mitad",):
                problemas.append(f"{clave}: cierre a mitad en meta fija")
    print(f"Combinaciones revisadas: {len(ops)}; operaciones: {sum(len(v) for v in ops.values())}")
    print(f"Peor perdida en un stop normal: {peor_normal:.2f} USD")
    saltos = [o for v in ops.values() for o in v if o["motivo"] in ("stop_salto", "liquidacion")]
    print(f"Salidas por salto de precio: {sum(o['motivo']=='stop_salto' for o in saltos)}; "
          f"liquidaciones: {sum(o['motivo']=='liquidacion' for o in saltos)}; "
          f"peor perdida por salto: {min([o['pnl'] for o in saltos], default=0):.2f} USD")
    if problemas:
        print("PROBLEMAS:")
        print("\n".join(problemas[:50]))
        sys.exit(1)
    print("VERIFICACION_OK: todas las operaciones cumplen las reglas")


if __name__ == "__main__":
    main()
