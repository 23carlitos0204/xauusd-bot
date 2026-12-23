import os, time, requests
from datetime import datetime, timezone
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

def pct(x):
    return f"{x:+.2f}%" if x is not None else "n/d"

def evento_cercano():
    try:
        r = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", timeout=20)
        eventos = r.json()
        ahora = datetime.now(timezone.utc)
        for e in eventos:
            if e.get("country") != "USD" or e.get("impact") != "High":
                continue
            try:
                fecha = datetime.fromisoformat(e["date"])
            except Exception:
                continue
            if fecha.tzinfo is None:
                fecha = fecha.replace(tzinfo=timezone.utc)
            if abs((fecha - ahora).total_seconds()) / 60 <= 30:
                return e.get("title", "Evento")
        return None
    except Exception as ex:
        print("Calendario error:", ex)
        return None

def cambio(ticker):
    try:
        d = yf.download(ticker, period="2d", interval="1h", progress=False)
        if d.empty:
            return None
        if isinstance(d.columns, pd.MultiIndex):
            d.columns = d.columns.get_level_values(0)
        first, last = float(d["Close"].iloc[0]), float(d["Close"].iloc[-1])
        return (last - first) / first * 100 if first else None
    except Exception:
        return None

def fear_greed():
    try:
        r = requests.get("https://api.alternative.me/fng/?limit=1", timeout=20)
        v = r.json()["data"][0]
        return int(v["value"]), v["value_classification"]
    except Exception:
        return None, None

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

    ev = evento_cercano()
    if ev:
        print(f"{nombre}: evento cercano ({ev}), no se envia senal")
        return

    dxy = cambio("DX-Y.NYB")
    tnx = cambio("^TNX")
    nasdaq = cambio("^IXIC")
    fg_val, fg_txt = fear_greed()

    tend_alc = price > float(last["ema200"]) and float(last["ema50"]) > float(last["ema200"])
    tend_baj = price < float(last["ema200"]) and float(last["ema50"]) < float(last["ema200"])

    cruce_alc = prev["ema9"] <= prev["ema21"] and last["ema9"] > last["ema21"]
    cruce_baj = prev["ema9"] >= prev["ema21"] and last["ema9"] < last["ema21"]

    if nombre == "XAUUSD":
        macro_ok_alc = (dxy is None or dxy <= 0.3) and (tnx is None or tnx <= 0.3)
        macro_ok_baj = (dxy is None or dxy >= -0.3) and (tnx is None or tnx >= -0.3)
    else:
        macro_ok_alc = (nasdaq is None or nasdaq >= -0.5) and (fg_val is None or fg_val < 80)
        macro_ok_baj = (nasdaq is None or nasdaq <= 0.5) and (fg_val is None or fg_val > 20)

    if cruce_alc and rsi > 50 and tend_alc and float(last["macdhist"]) > 0 and price < float(last["bb_up"]) and macro_ok_alc:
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
            f"🌍 <b>Contexto:</b> DXY {pct(dxy)} | 10Y {pct(tnx)} | Nasdaq {pct(nasdaq)}\n"
            f"⏰ Hora NY: {hora}"
        )
    elif cruce_baj and rsi < 50 and tend_baj and float(last["macdhist"]) < 0 and price > float(last["bb_lo"]) and macro_ok_baj:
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
            f"🌍 <b>Contexto:</b> DXY {pct(dxy)} | 10Y {pct(tnx)} | Nasdaq {pct(nasdaq)}\n"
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
