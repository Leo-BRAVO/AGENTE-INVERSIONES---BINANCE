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

## Estrategia base (etapa 1)

- Tendencia en velas de 1 hora: EMA 50 contra EMA 200.
- Entrada en velas de 5 minutos: cruce de EMA 9 y EMA 21 a favor de la tendencia.
- Stop a 1,5 veces el ATR; toma de ganancia a 2 veces el riesgo.

## Pruebas

```
pip install freqtrade pytest
pytest -q tests
```

GitHub Actions corre estas pruebas en cada cambio. El bot **no** corre en GitHub Actions: sus reglas limitan Actions a desarrollar y probar.

## Correr el simulado

Ver [GUIA_ORACLE.md](GUIA_ORACLE.md).
