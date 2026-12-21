"""Reglas de la prueba historica, fijadas ANTES de ver resultados (21-12-2026).

No se cambian despues de mirar el tramo de validacion. Cualquier cambio es una prueba nueva
y suma al numero de variantes probadas.
"""

# Pares perpetuos USDT con historia desde 2021. Incluye dos que Binance ya retiro
# (FTT en 2022 y MATIC en 2024) para no inflar resultados mirando solo sobrevivientes.
PARES = [
    "BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT",
    "AVAXUSDT", "LINKUSDT", "DOTUSDT", "LTCUSDT", "BCHUSDT", "TRXUSDT", "ATOMUSDT",
    "NEARUSDT", "FILUSDT", "ETCUSDT", "UNIUSDT", "AAVEUSDT", "XLMUSDT",
    "FTTUSDT", "MATICUSDT",
]

# Binance no tiene vela de 3 horas en futuros; se usan 6 horas y diaria en su lugar.
TEMPORALIDADES = ["30m", "1h", "2h", "4h", "6h", "1d"]
SALIDAS = ["fija", "sigue", "mitad"]

TRAMO_ELEGIR = ("2022-01-01", "2026-01-01")      # se elige la mejor variante aca
TRAMO_VALIDAR = ("2026-01-01", "2026-12-01")     # no se mira para elegir

# Senal unica para todas las temporalidades (una sola familia, sin optimizar).
EMA_RAPIDA, EMA_LENTA, EMA_TENDENCIA = 20, 50, 200
ATR_PERIODO = 14
STOP_ATR = 2.0            # stop inicial a 2 ATR
TOMA_R = 2.0              # meta a 2 veces el riesgo
SIGUE_ATR = 3.0           # el stop que sigue va a 3 ATR del maximo (o minimo) desde la entrada
ESPERA_VELAS = 2          # velas sin volver a entrar al mismo par tras cerrar

# Riesgo pedido por Leo el 21-12-2026: 3 dolares por operacion y tope x10.
RIESGO_USD = 3.0
TECHO_APALANCAMIENTO = 10.0
MAX_POSICIONES = 2

# Costos (supuesto): 0,05% por lado tomador, 0,02% creador en la meta, 0,05% de deslizamiento en stops.
COMISION_TOMADOR = 0.0005
COMISION_CREADOR = 0.0002
DESLIZAMIENTO_STOP = 0.0005
DESLIZAMIENTO_ENTRADA = 0.0005

# Financiacion cara: no se entra si la ultima tasa cobra mas de 0,05% por periodo en el sentido
# de la operacion (lo normal es 0,01%). Igual se cobra la financiacion real en cada operacion.
FINANCIACION_MAX = 0.0005

# Monedas que se mueven igual: no se abre una moneda distinta si su correlacion diaria de los
# ultimos 30 dias con una posicion abierta pasa de 0,8.
CORRELACION_MAX = 0.8
CORRELACION_DIAS = 30

# Segunda entrada en la misma moneda (pedido de Leo, 21-12-2026): solo en el mismo sentido, con una
# senal de suma (nuevo maximo o minimo de 20 velas a favor de la tendencia), cuando la primera ya va ganando y su stop esta en el precio de entrada o mejor,
# sin pasar de 3 dolares de riesgo total en esa moneda. Cuenta como una de las 2 posiciones.
SEGUNDA_ENTRADA = [False, True]
RUPTURA_VELAS = 20

# Nocional minimo por orden. BTC 100 y ETH 20 verificados en la investigacion del 21-12-2026;
# el resto 5 es supuesto. El reporte muestra cuantas operaciones quedaron bajo 20.
NOCIONAL_MINIMO = {"BTCUSDT": 100.0, "ETHUSDT": 20.0}
NOCIONAL_MINIMO_DEFECTO = 5.0


# ---------------- Ronda 2 (fijada el 21-12-2026, antes de correrla) ----------------
# Pares reservados: NO se usan para elegir ni para ajustar nada. Solo se miran una vez, al final,
# para la unica candidata que pase la validacion 2026. Todos listados en futuros antes de 2022.
PARES_RESERVA = [
    "EOSUSDT", "ALGOUSDT", "VETUSDT", "THETAUSDT", "XTZUSDT", "SANDUSDT", "MANAUSDT",
    "AXSUSDT", "GALAUSDT", "CRVUSDT", "EGLDUSDT", "ICPUSDT", "CHZUSDT", "GRTUSDT",
    "SNXUSDT", "MKRUSDT", "ZECUSDT", "DASHUSDT", "COMPUSDT", "KSMUSDT",
]
TRAMO_RESERVA = ("2022-01-01", "2026-12-01")

# Criterio para pasar (todas): validacion 2026 con ganancia neta, peor caida menor a 12 dolares,
# y Sharpe deflactado de al menos 0,95 contando todas las variantes probadas desde la ronda 1.
# Si pasa, se mira una sola vez en los pares reservados: ganancia neta y caida menor a 12.
DSR_MINIMO = 0.95
CAIDA_MAXIMA_USD = 12.0


# ---------------- Ronda 3 (fijada el 21-12-2026, antes de correrla) ----------------
# Pausa macro: no se abren posiciones desde 6 horas antes hasta 6 horas despues del dato de
# inflacion de EE.UU. (IPC) y del comunicado de la Reserva Federal. Fechas en eventos_macro.csv.
PAUSA_MACRO_HORAS = 6
# Combinacion: tres estrategias distintas a la vez, 1 dolar de riesgo y 1 posicion cada una
# (como maximo 3 dolares en riesgo al mismo tiempo). Se suman sus resultados dia a dia; es una
# aproximacion: cada una lleva su propio margen.
COMBINACION = [
    {"familia": "cruce", "param": None, "tf": "2h", "salida": "mitad"},
    {"familia": "ruptura", "param": 20, "tf": "6h", "salida": "mitad"},
    {"familia": "momento", "param": 30, "tf": "1d", "salida": "sigue"},
]
