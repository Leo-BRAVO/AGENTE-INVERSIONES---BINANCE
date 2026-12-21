"""Descarga velas y tasas de financiacion del archivo publico de Binance (data.binance.vision).

Solo lee datos publicos. No usa claves ni la API de operaciones.
Uso: python descargar_datos.py --desde 2021-05 --hasta 2026-11 --salida datos
"""
import argparse
import io
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pandas as pd

import config_prueba as C
from config_prueba import TEMPORALIDADES

BASE = "https://data.binance.vision/data/futures/um/monthly"
COLS_VELAS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
              "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]


def meses(desde: str, hasta: str):
    return [p.strftime("%Y-%m") for p in pd.period_range(desde, hasta, freq="M")]


def bajar(url: str):
    req = Request(url, headers={"User-Agent": "agente-inversiones-investigacion"})
    try:
        with urlopen(req, timeout=60) as r:
            return r.read()
    except HTTPError as e:
        if e.code == 404:
            return None
        raise


def leer_zip(contenido: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        nombre = z.namelist()[0]
        texto = z.read(nombre).decode()
    primera = texto.split("\n", 1)[0]
    tiene_encabezado = not primera.split(",")[0].strip().lstrip("-").isdigit()
    return pd.read_csv(io.StringIO(texto), header=0 if tiene_encabezado else None)


def a_ms(serie: pd.Series) -> pd.Series:
    s = serie.astype("int64")
    return s.where(s < 10**14, s // 1000)  # algunos archivos nuevos vienen en microsegundos


def velas(par: str, tf: str, lista_meses) -> pd.DataFrame:
    partes = []
    for m in lista_meses:
        c = bajar(f"{BASE}/klines/{par}/{tf}/{par}-{tf}-{m}.zip")
        if c is None:
            continue
        df = leer_zip(c)
        df = df.iloc[:, :12]
        df.columns = COLS_VELAS
        partes.append(df[["open_time", "open", "high", "low", "close", "quote_volume"]])
    if not partes:
        return pd.DataFrame()
    df = pd.concat(partes, ignore_index=True)
    df["open_time"] = a_ms(df["open_time"])
    for c in ["open", "high", "low", "close", "quote_volume"]:
        df[c] = df[c].astype(float)
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def financiacion(par: str, lista_meses) -> pd.DataFrame:
    partes = []
    for m in lista_meses:
        c = bajar(f"{BASE}/fundingRate/{par}/{par}-fundingRate-{m}.zip")
        if c is None:
            continue
        df = leer_zip(c)
        df = df.iloc[:, [0, -1]] if df.shape[1] >= 3 else df.iloc[:, :2]
        df.columns = ["calc_time", "rate"]
        partes.append(df)
    if not partes:
        return pd.DataFrame(columns=["calc_time", "rate"])
    df = pd.concat(partes, ignore_index=True)
    df["calc_time"] = a_ms(df["calc_time"])
    df["rate"] = df["rate"].astype(float)
    return df.drop_duplicates("calc_time").sort_values("calc_time").reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2021-05")
    ap.add_argument("--hasta", default="2026-11")
    ap.add_argument("--salida", default="datos")
    ap.add_argument("--grupo", default="prueba", choices=["prueba", "reserva"])
    a = ap.parse_args()
    PARES = C.PARES if a.grupo == "prueba" else C.PARES_RESERVA
    os.makedirs(a.salida, exist_ok=True)
    lm = meses(a.desde, a.hasta)

    trabajos = [(p, tf) for p in PARES for tf in TEMPORALIDADES]

    def hacer_velas(t):
        p, tf = t
        ruta = os.path.join(a.salida, f"{p}_{tf}.csv.gz")
        if os.path.exists(ruta):
            return f"{p} {tf}: ya estaba"
        df = velas(p, tf, lm)
        if df.empty:
            return f"{p} {tf}: sin datos"
        df.to_csv(ruta, index=False)
        return f"{p} {tf}: {len(df)} velas"

    def hacer_fin(p):
        ruta = os.path.join(a.salida, f"{p}_funding.csv.gz")
        if os.path.exists(ruta):
            return f"{p} financiacion: ya estaba"
        df = financiacion(p, lm)
        df.to_csv(ruta, index=False)
        return f"{p} financiacion: {len(df)} registros"

    with ThreadPoolExecutor(max_workers=12) as ex:
        for r in ex.map(hacer_velas, trabajos):
            print(r, flush=True)
        for r in ex.map(hacer_fin, PARES):
            print(r, flush=True)


if __name__ == "__main__":
    main()
