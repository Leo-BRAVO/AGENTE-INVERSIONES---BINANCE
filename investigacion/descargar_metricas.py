"""Descarga el archivo publico de posiciones y flujo de futuros de Binance (metrics, cada 5 minutos).

Columnas: interes abierto, ratio de los mayores operadores (cuentas y posiciones), ratio de todas
las cuentas y ratio de volumen comprador contra vendedor. Solo datos publicos, sin claves.
Uso: python descargar_metricas.py --desde 2021-11-01 --hasta 2026-11-30 --salida ../datos_metricas
"""
import argparse
import io
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import config_prueba as C
from descargar_datos import bajar

BASE = "https://data.binance.vision/data/futures/um/daily/metrics"


def dia(par, d):
    c = bajar(f"{BASE}/{par}/{par}-metrics-{d}.zip")
    if c is None:
        return None
    with zipfile.ZipFile(io.BytesIO(c)) as z:
        return pd.read_csv(io.StringIO(z.read(z.namelist()[0]).decode()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2021-11-01")
    ap.add_argument("--hasta", default="2026-11-30")
    ap.add_argument("--salida", default="datos_metricas")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    dias = [d.strftime("%Y-%m-%d") for d in pd.date_range(a.desde, a.hasta, freq="D")]
    for par in C.PARES:
        ruta = os.path.join(a.salida, f"{par}_metricas.csv.gz")
        if os.path.exists(ruta):
            print(f"{par}: ya estaba", flush=True)
            continue
        with ThreadPoolExecutor(max_workers=32) as ex:
            partes = [p for p in ex.map(lambda d: dia(par, d), dias) if p is not None and len(p)]
        if not partes:
            print(f"{par}: sin datos", flush=True)
            continue
        df = pd.concat(partes, ignore_index=True)
        df["t"] = pd.to_datetime(df["create_time"], utc=True).astype("int64") // 10**6
        cols = {"sum_open_interest_value": "oi", "sum_toptrader_long_short_ratio": "top_pos",
                "count_toptrader_long_short_ratio": "top_cuentas", "count_long_short_ratio": "multitud",
                "sum_taker_long_short_vol_ratio": "flujo"}
        df = df[["t"] + list(cols)].rename(columns=cols)
        for c in cols.values():
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df = df.drop_duplicates("t").sort_values("t")
        df.to_csv(ruta, index=False)
        print(f"{par}: {len(df)} filas, {len(partes)} dias", flush=True)


if __name__ == "__main__":
    main()
