import os, time, requests
from datetime import datetime
from zoneinfo import ZoneInfo
import yfinance as yf
import pandas as pd

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT  = os.environ["TELEGRAM_CHAT_ID"]
EVENT = os.environ.get("GITHUB_EVENT_NAME", "")

SYMBOLS = {
    "XAUUSD": "GC=F",
    "BTCUSD": "BTC-USD",
    "ETHUSD": "ETH-USD",
}
INTERVAL, PERIOD = "15m", "5d"
NY = ZoneInfo("America/New_York")

def send(text):
    for intento in range(3):
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                json={"chat_id": CHAT, "text": text, "parse_mode": "HTML"},
                timeout=20,
            )
            if r.status_code == 200:
                return True
        except Exception as e:
            print("Error enviando:", e)
        time.sleep(3)
    return False

def analizar(nombre, ticker):
    df = yf.download(ticker, period=PERIOD, interval=INTERVAL, progress=False)
    if df.empty or len(df) < 60:
        return
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df["ema9"]   = df["Close"].ewm(span=9,   adjust=False).mean()
    df["ema21"]  = df["Close"].ewm(span=21,  adjust=False).mean()
    df["ema50"]  = df["Close"].ewm(span=50,  adjust=False).mean()
    df["ema200"] = df["Close"].ewm(span=200, adjust=False).mean()

    delta = df["Close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    df["rsi"] = 100 - (100 / (1 + gain / loss))

    df["macd"]    = df["Close"].ewm(span=12, adjust=False).mean() - df["Close"].ewm(span=26, adjust=False).mean()
    df["macdsig"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["macdhist"] = df["macd"] - df["macdsig"]

    df["bb_mid"] = df["Close"].rolling(20).mean()
    df["bb_std"] = df["Close"].rolling(20).std()
    df["bb_up"]  = df["bb_mid"] + 2 * df["bb_std"]
    df["bb_lo"]  = df["bb_mid"] - 2 * df["bb_std"]

    tr = pd.concat([
        df["High"] - df["Low"],
        (df["High"] - df["Close"].shift()).abs(),
        (df["Low"]  - df["Close"].shift()).abs(),
    ], axis=1).max(axis=1)
    df["atr"] = tr.rolling(14).mean()

    last, prev = df.iloc[-2], df.iloc[-3]
    price, atr, rsi = float(last["Close"]), float(last["atr"]), float(last["rsi"])
    if atr <= 0 or pd.isna(rsi):
        return

    hora = datetime.now(NY).strftime("%H:%M")

    if EVENT == "workflow_dispatch":
        send(
            f"✅ <b>PRUEBA DE CONEXIÓN</b>\n"
            f"Esto NO es una señal, es solo una prueba.\n"
            f"Activo: {nombre}\n"
            f"Precio actual: {price:.2f}\n"
            f"RSI: {rsi:.1f} | MACD: {float(last['macdhist']):.2f}\n"
            f"Hora NY: {hora}"
        )

    tend_alc = price > float(last["ema200"]) and float(last["ema50"]) > float(last["ema200"])
    tend_baj = price < float(last["ema200"]) and float(last["ema50"]) < float(last["ema200"])

    cruce_alc = prev["ema9"] <= prev["ema21"] and last["ema9"] > last["ema21"]
    cruce_baj = prev["ema9"] >= prev["ema21"] and last["ema9"] < last["ema21"]

    if cruce_alc and rsi > 50 and tend_alc and float(last["macdhist"]) > 0 and price < float(last["bb_up"]):
        sl = price - 1.5 * atr
        tp = price + 3 * atr
        send(
            f"🟢 <b>SEÑAL DE COMPRA — {nombre}</b>\n"
            f"━━━━━━━━━━━━━━\n"
            f"👉 <b>Qué hacer:</b> COMPRAR\n"
            f"💰 <b>Precio de entrada:</b> {price:.2f}\n"
            f"🛑 <b>Stop Loss</b> (salir si baja): {sl:.2f}\n"
            f"🎯 <b>Take Profit</b> (salir si sube): {tp:.2f}\n"
            f"📊 <b>Por qué:</b> cruce de medias al alza, RSI {rsi:.1f}, MACD positivo\n"
            f"⏰ Hora NY: {hora}"
        )
    elif cruce_baj and rsi < 50 and tend_baj and float(last["macdhist"]) < 0 and price > float(last["bb_lo"]):
        sl = price + 1.5 * atr
        tp = price - 3 * atr
        send(
            f"🔴 <b>SEÑAL DE VENTA — {nombre}</b>\n"
            f"━━━━━━━━━━━━━━\n"
            f"👉 <b>Qué hacer:</b> VENDER\n"
            f"💰 <b>Precio de entrada:</b> {price:.2f}\n"
            f"🛑 <b>Stop Loss</b> (salir si sube): {sl:.2f}\n"
            f"🎯 <b>Take Profit</b> (salir si baja): {tp:.2f}\n"
            f"📊 <b>Por qué:</b> cruce de medias a la baja, RSI {rsi:.1f}, MACD negativo\n"
            f"⏰ Hora NY: {hora}"
        )
    else:
        gap = abs(float(last["ema9"]) - float(last["ema21"]))
        prev_gap = abs(float(prev["ema9"]) - float(prev["ema21"]))
        if gap < 0.15 * atr and prev_gap >= 0.15 * atr:
            send(
                f"⚠️ <b>AVISO PREVIO — {nombre}</b>\n"
                f"Las medias se están acercando. Puede formarse una señal pronto.\n"
                f"Precio: {price:.2f}\n"
                f"RSI: {rsi:.1f}\n"
                f"⏰ Hora NY: {hora}"
            )

def main():
    for nombre, ticker in SYMBOLS.items():
        try:
            analizar(nombre, ticker)
        except Exception as e:
            print(nombre, "error:", e)

if __name__ == "__main__":
    main()
