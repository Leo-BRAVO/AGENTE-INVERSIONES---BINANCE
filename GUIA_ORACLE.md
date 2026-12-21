# Guía: correr el simulado en Oracle Cloud gratis

Etapa 1, solo simulado. Crear la cuenta, poner la tarjeta y aceptar los términos de Oracle lo haces tú.

## Antes de empezar: elige bien la región

- Las máquinas gratis solo se crean en la **región principal** de la cuenta, y esa región **no se puede cambiar** después ([Oracle](https://docs.oracle.com/iaas/Content/GSG/Reference/faq.htm)).
- Binance rechaza su API de futuros desde Estados Unidos, y retiró los futuros en Alemania, Italia y Países Bajos ([anuncio de Binance](https://www.binance.com/en/support/announcement/f72d0fff2bd24b488213fa30284dd4cd)).
- Recomendación (opinión, no verificado con Binance): **Chile Central (Santiago)**, y como segunda opción **Colombia Central (Bogotá)**. Evita EE.UU., Fráncfort, Ámsterdam y São Paulo.

## 1. Crear la cuenta

1. Entra a oracle.com/cloud/free y crea la cuenta con la región elegida.
2. Oracle hace una **retención temporal** en tu tarjeta para verificarla; no es un cobro y tu banco la libera en unos 3 a 5 días ([Oracle](https://www.oracle.com/cloud/free/faq/)).
3. **Nunca aprietes "Upgrade" ni pases a "Pay As You Go".** Al terminar los 30 días de prueba, los recursos "Always Free" siguen funcionando sin cobro ([Oracle](https://docs.oracle.com/iaas/Content/FreeTier/freetier.htm)). Pasar a pago no tiene vuelta atrás.

## 2. Crear la máquina

1. Menú **Compute > Instances > Create instance**.
2. Imagen: **Ubuntu 24.04** (la de Canonical, versión para ARM / aarch64).
3. Forma: **VM.Standard.A1.Flex** con **2 OCPU y 12 GB de RAM**, que es todo el límite gratis ([Oracle](https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm)); no lo pases. Freqtrade recomienda como mínimo 2 GB de RAM y 2 núcleos ([Freqtrade](https://www.freqtrade.io/en/stable/#hardware-requirements)).
4. Si sale "Out of host capacity", prueba otra zona de disponibilidad o reintenta más tarde, varias veces si hace falta. **No bajes a la forma VM.Standard.E2.1.Micro**: tiene 1 GB de RAM, por debajo de lo que recomienda Freqtrade.
5. Descarga la llave SSH que te ofrece y guárdala.
6. Anota la **IP pública** de la máquina.

## 3. Entrar a la máquina

Desde la consola de Oracle puedes usar **Cloud Shell**, o desde cualquier terminal:

```
ssh -i ruta/a/tu-llave.key ubuntu@IP_PUBLICA
```

## 4. Primero, probar que Binance responde (obligatorio)

```
curl -s https://fapi.binance.com/fapi/v1/ping
```

Si responde `{}`, sigue. Si responde un error de "restricted location", **no sigas**: esa región no sirve para futuros y avísame.

## 5. Instalar Docker y bajar el código

```
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker ubuntu
exit
```

Vuelve a entrar por SSH y luego:

```
git clone https://github.com/Leo-BRAVO/AGENTE-INVERSIONES---BINANCE.git
cd AGENTE-INVERSIONES---BINANCE
cp .env.example .env
docker compose pull
docker compose up -d
docker compose logs -f
```

Para salir de los registros: `Ctrl + C` (el bot sigue corriendo).

## 6. Avisos por Telegram (opcional)

1. En Telegram, abre **@BotFather**, escribe `/newbot` y sigue los pasos. Te da un **token**.
2. Escríbele cualquier mensaje a tu bot nuevo.
3. En el navegador abre `https://api.telegram.org/botTOKEN/getUpdates` (cambia TOKEN por el tuyo) y copia el número de `"chat":{"id": ...}`.
4. En la máquina: `nano .env`, pon `FREQTRADE__TELEGRAM__ENABLED=true`, el token y el chat id. Guarda.
5. `docker compose up -d` para reiniciar.

Comandos útiles en Telegram: `/status` (posiciones abiertas), `/profit` (resultado), `/stop` (detiene el bot).

## 7. Cosas a saber

- **No pongas claves de Binance** en la etapa 1. El archivo `.env` nunca se sube a GitHub.
- **El stop en Binance no se prueba en simulado:** Freqtrade simula el stop puesto en el exchange, pero no lo envía. Recién se verifica en la etapa con claves, con la primera operación real.
- **Monedas:** el bot usa una lista fija de 10 monedas (está en `user_data/config.json` y en el README). Para cambiarla, se edita ese archivo y se reinicia con `docker compose up -d`.
- **No abras puertos** en la red de Oracle: el bot no necesita que nadie entre desde afuera.
- **Inactividad:** Oracle puede recuperar máquinas gratis si en 7 días la CPU, la red y la memoria quedan bajo 20% ([Oracle](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)). Este bot usa poco, así que puede pasar. Respalda cada semana el archivo `user_data/simulado.sqlite`, que tiene el historial de operaciones simuladas.
- **Actualizar el código:** `git pull` y luego `docker compose up -d`.
- **Apagar todo:** `docker compose down`.
