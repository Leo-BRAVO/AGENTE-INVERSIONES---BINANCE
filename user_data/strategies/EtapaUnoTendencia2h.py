"""Etapa 1: tendencia en velas de 2 horas, sin IA, en simulado.

Version elegida por la comparacion historica del 21-12-2026 (investigacion/), con las mismas reglas:
- Entrada: cruce de EMA 20 sobre EMA 50 a favor de la EMA 200, al alza o a la baja.
- Stop inicial a 2 ATR del precio de entrada.
- En la meta (2 veces el riesgo) cierra la mitad; el resto sigue con un stop a 3 ATR del
  maximo (o minimo) desde la entrada, que solo se mueve a favor.

En la prueba historica gano en 2022 a 2025 y en 2026, pero en 2026 cayo 88% en el camino:
NO esta lista para dinero real. EXPERIMENTAL. NO ES ASESORIA FINANCIERA.
"""
from datetime import datetime, timezone
from pathlib import Path
import sys

import talib.abstract as ta
import pandas as pd
from pandas import DataFrame

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, stoploss_from_absolute

sys.path.insert(0, str(Path(__file__).parent))
from riesgo import (  # noqa: E402
    NIVELES_CONSENSO, Reglas, correlacion_alta, elegir_apalancamiento, estado_perdidas,
    tamano_posicion,
)

REGLAS = Reglas()
NIVEL_ETAPA_UNO = "alto"   # decision de Leo (21-12-2026): 3 dolares de riesgo y techo x10 desde el simulado
ATR_STOP = 2.0          # stop inicial
RELACION_GANANCIA = 2.0 # meta para cerrar la mitad
ATR_SIGUE = 3.0         # distancia del stop que sigue al precio


class EtapaUnoTendencia2h(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "2h"
    can_short = True
    use_custom_stoploss = True
    stoploss = -0.30          # respaldo; el stop real lo fija custom_stoploss
    minimal_roi = {"0": 100}  # sin salida por porcentaje: salen el stop y la mitad en la meta
    process_only_new_candles = True
    position_adjustment_enable = True  # para cerrar la mitad en la meta
    startup_candle_count = 250

    @property
    def protections(self):
        return [
            {"method": "CooldownPeriod", "stop_duration_candles": 2},
        ]

    def informative_pairs(self):
        # velas diarias de toda la lista, para medir si dos monedas se mueven igual
        pares = self.dp.current_whitelist() if self.dp else []
        return [(p, "1d") for p in pares]

    def _cierres_diarios(self, pair: str, hasta):
        df = self.dp.get_pair_dataframe(pair, "1d") if self.dp else None
        if df is None or df.empty:
            return None
        df = df.loc[df["date"] < hasta]  # solo dias ya cerrados
        return df.set_index("date")["close"]

    def _choca_por_correlacion(self, pair: str, current_time) -> str | None:
        propia = self._cierres_diarios(pair, current_time)
        if propia is None:
            return None
        for t in Trade.get_trades_proxy(is_open=True):
            if t.pair == pair:
                continue
            otra = self._cierres_diarios(t.pair, current_time)
            if otra is None:
                continue
            juntas = propia.to_frame("a").join(otra.to_frame("b"), how="inner").dropna()
            if correlacion_alta(juntas["a"].tolist(), juntas["b"].tolist(), REGLAS):
                return t.pair
        return None

    # ---------- indicadores ----------
    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema20"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        arriba = dataframe["ema20"] > dataframe["ema50"]
        cruce_arriba = arriba & ~arriba.shift(1, fill_value=False)
        cruce_abajo = ~arriba & arriba.shift(1, fill_value=False)
        hay_volumen = dataframe["volume"] > 0
        dataframe.loc[cruce_arriba & (dataframe["close"] > dataframe["ema200"]) & hay_volumen,
                      ["enter_long", "enter_tag"]] = (1, "tendencia_alcista")
        dataframe.loc[cruce_abajo & (dataframe["close"] < dataframe["ema200"]) & hay_volumen,
                      ["enter_short", "enter_tag"]] = (1, "tendencia_bajista")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe  # salidas solo por stop y por la mitad en la meta

    # ---------- utilidades ----------
    def _ultima_vela(self, pair: str):
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        return None if df is None or df.empty else df.iloc[-1]

    def _dist_stop(self, pair: str, precio: float) -> float:
        vela = self._ultima_vela(pair)
        if vela is None or not vela["atr"] or precio <= 0:
            return 0.0
        return ATR_STOP * float(vela["atr"]) / precio

    def _perdidas(self, ahora: datetime) -> tuple[float, float]:
        cerradas = Trade.get_trades_proxy(is_open=False)
        total = sum(t.close_profit_abs or 0 for t in cerradas)
        inicio_dia = ahora.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        hoy = sum(t.close_profit_abs or 0 for t in cerradas
                  if t.close_date_utc and t.close_date_utc >= inicio_dia)
        return max(0.0, -total), max(0.0, -hoy)

    # ---------- riesgo ----------
    def leverage(self, pair, current_time, current_rate, proposed_leverage, max_leverage,
                 entry_tag, side, **kwargs) -> float:
        _, techo = NIVELES_CONSENSO[NIVEL_ETAPA_UNO]
        dist = self._dist_stop(pair, current_rate)
        x = elegir_apalancamiento(dist, techo, REGLAS) if dist > 0 else 1.0
        return min(x, max_leverage)

    def custom_stake_amount(self, pair, current_time, current_rate, proposed_stake, min_stake,
                            max_stake, leverage, entry_tag, side, **kwargs) -> float:
        riesgo_usd, _ = NIVELES_CONSENSO[NIVEL_ETAPA_UNO]
        dist = self._dist_stop(pair, current_rate)
        saldo = self.wallets.get_total_stake_amount() if self.wallets else REGLAS.capital_inicial
        t = tamano_posicion(riesgo_usd, dist, leverage, saldo, REGLAS)
        margen = t["margen"]
        if min_stake and margen < min_stake:
            return 0  # el minimo del exchange obligaria a arriesgar de mas: no se entra
        return min(margen, max_stake)

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force, current_time,
                            entry_tag, side, **kwargs) -> bool:
        perdida_total, perdida_hoy = self._perdidas(current_time)
        estado = estado_perdidas(perdida_total, perdida_hoy, REGLAS)
        if estado != "ok":
            self.dp.send_msg(f"Entrada bloqueada en {pair}: {estado} "
                             f"(perdida total {perdida_total:.2f}, hoy {perdida_hoy:.2f})")
            return False
        if self._dist_stop(pair, rate) <= 0:
            return False
        if any(t.is_open and t.stop_loss is None for t in Trade.get_trades_proxy(is_open=True)):
            return False
        parecida = self._choca_por_correlacion(pair, current_time)
        if parecida:
            self.dp.send_msg(f"Entrada bloqueada en {pair}: se mueve casi igual que {parecida}, ya abierta")
            return False
        self.dp.send_msg(f"Aviso: entrada simulada {side} en {pair} a {rate:.6g} ({entry_tag})")
        return True

    def _vela_de_entrada(self, pair: str, trade: Trade):
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if df is None or df.empty:
            return None
        # la vela de la senal es la ultima cerrada antes de la vela en que se entro
        vela_entrada = pd.Timestamp(trade.open_date_utc).floor(self.timeframe)
        previas = df.loc[df["date"] < vela_entrada]
        return None if previas.empty else previas.iloc[-1]

    def custom_stoploss(self, pair, trade: Trade, current_time, current_rate, current_profit,
                        after_fill, **kwargs) -> float | None:
        vela = self._vela_de_entrada(pair, trade)
        if vela is None or not vela["atr"]:
            return None
        lado = -1 if trade.is_short else 1
        precio_stop = trade.open_rate - lado * ATR_STOP * float(vela["atr"])
        if trade.nr_of_successful_exits >= 1:
            # ya cerro la mitad: el stop sigue al precio desde el mejor punto, solo a favor
            nuevo = self._stop_que_sigue(pair, trade)
            if nuevo is not None and (nuevo - precio_stop) * lado > 0:
                precio_stop = nuevo
        return stoploss_from_absolute(precio_stop, current_rate, is_short=trade.is_short,
                                      leverage=trade.leverage)

    def _stop_que_sigue(self, pair: str, trade: Trade):
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if df is None or df.empty:
            return None
        vela_entrada = pd.Timestamp(trade.open_date_utc).floor(self.timeframe)
        desde = df.loc[df["date"] >= vela_entrada]  # velas cerradas desde la vela de entrada
        if desde.empty or not df["atr"].iloc[-1]:
            return None
        atr = float(df["atr"].iloc[-1])
        if trade.is_short:
            return float(desde["low"].min()) + ATR_SIGUE * atr
        return float(desde["high"].max()) - ATR_SIGUE * atr

    def adjust_trade_position(self, trade: Trade, current_time, current_rate, current_profit,
                              min_stake, max_stake, current_entry_rate, current_exit_rate,
                              current_entry_profit, current_exit_profit, **kwargs):
        if trade.has_open_orders or trade.nr_of_successful_exits >= 1:
            return None
        vela = self._vela_de_entrada(trade.pair, trade)
        if vela is None or not vela["atr"]:
            return None
        meta = RELACION_GANANCIA * ATR_STOP * float(vela["atr"])
        llego = (current_rate <= trade.open_rate - meta) if trade.is_short else (
            current_rate >= trade.open_rate + meta)
        if llego:
            return -(trade.stake_amount / 2), "mitad_en_la_meta"
        return None
