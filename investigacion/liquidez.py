"""Ordena los pares de la prueba por volumen diario promedio en futuros (archivo publico de Binance).

Uso: python liquidez.py --meses 2026-09 2026-10 2026-11
"""
import argparse

import pandas as pd

import config_prueba as C
from descargar_datos import velas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meses", nargs="+", default=["2026-09", "2026-10", "2026-11"])
    a = ap.parse_args()
    filas = []
    for p in C.PARES:
        df = velas(p, "1d", a.meses)
        if df.empty:
            filas.append({"par": p, "dias": 0, "volumen_diario_musd": 0.0, "rango_diario_pct": None})
            continue
        filas.append({
            "par": p, "dias": len(df),
            "volumen_diario_musd": round(df["quote_volume"].mean() / 1e6, 1),
            "rango_diario_pct": round(float(((df["high"] - df["low"]) / df["open"]).mean() * 100), 2),
        })
    t = pd.DataFrame(filas).sort_values("volumen_diario_musd", ascending=False)
    print(f"Meses: {', '.join(a.meses)}")
    print("LIQUIDEZ_CSV_INICIO")
    print(t.to_csv(index=False))
    print("LIQUIDEZ_CSV_FIN")


if __name__ == "__main__":
    main()
