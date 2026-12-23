import os, requests
import yfinance as yf
import pandas as pd

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT  = os.environ["TELEGRAM_CHAT_ID"]

SYMBOL, INTERVAL, PERIOD = "GC=F", "15m", "5d"

def send(text):
    requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"chat_id": CHAT, "text": text, "parse_mode": "HTML"},
        timeout=20,
    )

def main():
    df = yf.download(SYMBOL, period=PERIOD, interval=INTERVAL, progress=False)
    if df.empty or len(df) < 30:
        return
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df["ema9"]  = df["Close"].ewm(span=9,  adjust=False).mean()
    df["ema21"] = df["Close"].ewm(span=21, adjust=False).mean()
    delta = df["Close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    df["rsi"] = 100 - (100 / (1 + gain / loss))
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

    if prev["ema9"] <= prev["ema21"] and last["ema9"] > last["ema21"] and rsi > 50:
        send(f"🟢 <b>XAUUSD COMPRA</b>\nPrecio: {price:.2f}\nSL: {price-1.5*atr:.2f}\nTP: {price+3*atr:.2f}\nRSI: {rsi:.1f}")
    elif prev["ema9"] >= prev["ema21"] and last["ema9"] < last["ema21"] and rsi < 50:
        send(f"🔴 <b>XAUUSD VENTA</b>\nPrecio: {price:.2f}\nSL: {price+1.5*atr:.2f}\nTP: {price-3*atr:.2f}\nRSI: {rsi:.1f}")
    else:
        gap = abs(float(last["ema9"]) - float(last["ema21"]))
        prev_gap = abs(float(prev["ema9"]) - float(prev["ema21"]))
        if gap < 0.15 * atr and prev_gap >= 0.15 * atr:
            send(f"⚠️ <b>Posible señal XAUUSD</b>\nLas medias se están acercando.\nPrecio: {price:.2f}\nRSI: {rsi:.1f}")

if __name__ == "__main__":
    main()
