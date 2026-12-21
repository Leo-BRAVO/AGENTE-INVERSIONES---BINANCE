"""Filtros de entrada con datos de posiciones y flujo de otros operadores (ronda 4).

Solo se usan valores publicados ANTES de la entrada: se toma el ultimo dato con hora menor a la
apertura de la vela de entrada menos 5 minutos.
- seguir_grandes: largo solo si el ratio de posiciones de los mayores operadores esta sobre su
  mediana de 30 dias; corto solo si esta bajo.
- contra_multitud: largo solo si el ratio de todas las cuentas esta bajo su mediana de 30 dias
  (la mayoria esta menos comprada que lo normal); corto solo si esta sobre.
- flujo_a_favor: largo solo si el ratio comprador/vendedor de las ultimas 2 horas supera 1; corto si es menor.
- dinero_entrando: solo si el interes abierto subio en las ultimas 2 horas.
Si falta el dato (hay huecos en el archivo), el filtro no bloquea: la entrada sigue como en la base.
"""
import os

import numpy as np
import pandas as pd

FILTROS = ["seguir_grandes", "contra_multitud", "flujo_a_favor", "dinero_entrando"]


def preparar(dir_metricas, pares):
    tablas = {}
    for p in pares:
        ruta = os.path.join(dir_metricas, f"{p}_metricas.csv.gz")
        if not os.path.exists(ruta):
            continue
        d = pd.read_csv(ruta)
        idx = pd.to_datetime(d["t"], unit="ms", utc=True)
        d.index = idx
        out = pd.DataFrame(index=idx)
        out["top_pos"] = d["top_pos"]
        out["top_med"] = d["top_pos"].rolling("30D", min_periods=1000).median()
        out["multitud"] = d["multitud"]
        out["mult_med"] = d["multitud"].rolling("30D", min_periods=1000).median()
        out["flujo_2h"] = d["flujo"].rolling("2h", min_periods=12).mean()
        out["oi_cambio_2h"] = d["oi"] / d["oi"].shift(freq="2h").reindex(idx).to_numpy() - 1
        tablas[p] = (d["t"].to_numpy(), out.to_numpy(), list(out.columns))
    return tablas


def hacer_filtro(tablas, nombre):
    def permitido(par, lado, t_ms):
        if par not in tablas:
            return True
        ts, vals, cols = tablas[par]
        k = np.searchsorted(ts, t_ms - 5 * 60_000, side="right") - 1
        if k < 0:
            return True
        v = dict(zip(cols, vals[k]))
        if nombre == "seguir_grandes":
            a, b = v["top_pos"], v["top_med"]
            if not (np.isfinite(a) and np.isfinite(b)):
                return True
            return bool((a > b) if lado == 1 else (a < b))
        if nombre == "contra_multitud":
            a, b = v["multitud"], v["mult_med"]
            if not (np.isfinite(a) and np.isfinite(b)):
                return True
            return bool((a < b) if lado == 1 else (a > b))
        if nombre == "flujo_a_favor":
            a = v["flujo_2h"]
            return True if not np.isfinite(a) else bool((a > 1) if lado == 1 else (a < 1))
        if nombre == "dinero_entrando":
            a = v["oi_cambio_2h"]
            return True if not np.isfinite(a) else bool(a > 0)
        raise ValueError(nombre)
    return permitido
