# AGENTE-INVERSIONES---BINANCE

Sistema experimental de trading en futuros de Binance, construido sobre [Freqtrade](https://github.com/freqtrade/freqtrade).

**Etapa 1: solo simulado.** No usa dinero real, no usa claves de Binance y todavía no tiene agentes de IA. Es la línea base contra la que se medirá la versión con agentes.

> Proyecto experimental. No es asesoría financiera. Operar con apalancamiento puede hacerte perder todo el capital.

## Reglas de riesgo (en `user_data/strategies/riesgo.py`)

| Regla | Valor |
| --- | --- |
| Capital | 30 USDT, una sola recarga |
| Riesgo máximo por operación | 3 USDT con costos, también en el simulado |
| Apalancamiento máximo | x10, también en el simulado; baja solo si el stop es ancho |
| Liquidación | siempre al menos al doble de distancia que el stop |
| Margen máximo por operación | el menor entre 12 USDT y 40% del saldo |
| Posiciones a la vez | 2 |
| Pausa diaria | al perder 6 USDT en el día |
| Revisión humana | al perder 12 USDT en total |
| Corte definitivo | al perder los 30 USDT |
| Margen | aislado, nunca cruzado |
| Stop | puesto en el exchange en cada operación |
| Monedas | lista fija de 10 perpetuos USDT con más volumen (ver abajo) |
| Monedas parecidas | no abre una moneda si sus retornos diarios de 30 días tienen correlación mayor a 0,8 con una ya abierta |
| Sentido | opera al alza y a la baja según la tendencia |

## Lista de monedas

BTC, ETH, SOL, XRP, NEAR, DOGE, BNB, UNI, ADA y LINK, en perpetuos USDT. Son las 10 de mayor volumen diario promedio en futuros de Binance entre septiembre y noviembre de 2026, según el archivo público de Binance (`investigacion/liquidez.py`), dentro de los 22 pares usados en la prueba histórica. La profundidad del libro de órdenes no está medida.

## Estrategia base (etapa 1)

`EtapaUnoTendencia2h`, elegida por la comparación histórica (`investigacion/`):

- Velas de 2 horas. Entra cuando la EMA 20 cruza la EMA 50 a favor de la EMA 200, al alza o a la baja.
- Stop inicial a 2 veces el ATR.
- En la meta (2 veces el riesgo) cierra la mitad; el resto sigue con un stop a 3 ATR del mejor precio desde la entrada, que solo se mueve a favor.

En la prueba con datos de Binance ganó en 2022 a 2025 y en 2026, pero en 2026 llegó a caer 88% en el camino. **No está lista para dinero real**; el simulado sirve para comparar en vivo contra lo que predijo la prueba. La versión anterior de 5 minutos (`EtapaUnoRiesgoFijo`) queda solo como referencia.

## Pruebas

```
pip install freqtrade pytest
pytest -q tests
```

GitHub Actions corre estas pruebas en cada cambio. El bot **no** corre en GitHub Actions: sus reglas limitan Actions a desarrollar y probar.

## Correr el simulado

Ver [GUIA_ORACLE.md](GUIA_ORACLE.md).
