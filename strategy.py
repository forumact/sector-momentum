"""Monthly sector momentum: rank 6 NSE sectors + gold, hold the top sector's 2 best stocks (or gold).

Privacy: this repository and its logs are public. Rupee amounts and quantities go ONLY to Telegram.
"""
import datetime as dt, html, json, math, os, sys, time, urllib.parse, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd

ROOT = Path(__file__).parent
CFG = json.loads((ROOT / "data/config.json").read_text())
STATE = ROOT / "data/state.json"
SECTORS = list(CFG["members"])
TA = {"AUTO": "Auto", "BANK": "Bank", "FMCG": "FMCG", "IT": "IT", "METAL": "Metal", "PHARMA": "Pharma", "GOLD": "Gold ETF"}


class NotReady(Exception):
    """Data is missing or not final yet; try again on the next run."""


# ---------- dates ----------
def is_trading_day(d):
    return d.weekday() < 5 and d.isoformat() not in CFG["holidays"]

def month_finished(d):
    n = d + dt.timedelta(days=1)
    while n.month == d.month:
        if is_trading_day(n):
            return False
        n += dt.timedelta(days=1)
    return True

def target_month(now):
    """Month to calculate now, or None when there is nothing to do."""
    d = now.date()
    if month_finished(d) and now.hour >= 18:
        return pd.Period(d, "M")
    if d.day <= 5:
        return pd.Period(d, "M") - 1
    return None


# ---------- prices ----------
def fetch(tickers, start):
    import yfinance as yf
    out = {}
    for _ in range(3):
        need = [t for t in tickers if t not in out]
        if not need:
            break
        raw = yf.download(need, start=start, auto_adjust=False, group_by="ticker", progress=False, threads=4)
        for t in need:
            try:
                f = raw[t][["Open", "Close", "Volume"]].dropna(subset=["Close"])
            except KeyError:
                continue
            if len(f):
                f.index = pd.to_datetime(f.index).tz_localize(None).normalize()
                out[t] = f
        time.sleep(3)
    return out

def closes(f, month):
    """(close at end of month, close at end of previous month, last date), using only that month's data."""
    p = f.index.to_period("M")
    a, b = f[p == month], f[p == month - 1]
    if a.empty or b.empty:
        return None
    return a.Close.iloc[-1], b.Close.iloc[-1], a.index[-1].date()


# ---------- signal ----------
def signal(month, today, get=fetch):
    start = (month - 1).start_time.date() - dt.timedelta(days=7)
    idx = get(list(CFG["indices"].values()), start)
    rank, dates = {}, {}
    for s, t in CFG["indices"].items():
        r = closes(idx[t], month) if t in idx else None
        if r is None:
            raise NotReady(f"no price for {s}")
        rank[s], dates[s] = r[0] / r[1] - 1, r[2]
    if len(set(dates.values())) != 1:
        raise NotReady("sector prices end on different dates")
    asof = dates["GOLD"]
    if (month.end_time.date() - asof).days > 6:
        raise NotReady("prices stop too early in the month")
    if today.month == month.month and today.year == month.year and is_trading_day(today) and asof != today:
        raise NotReady("today's closing prices are not published yet")
    win = max(rank, key=rank.get)
    warn, table = [], []
    if win == "GOLD":
        picks = [{"symbol": "GOLDBEES", "ret": rank[win]}]
    else:
        names = CFG["members"][win]
        px = get([n + ".NS" for n in names], start)
        missing = []
        for n in names:
            f = px.get(n + ".NS")
            r = closes(f, month) if f is not None else None
            if r is None or r[2] != asof:
                missing.append(n)
                continue
            g = f[f.index <= pd.Timestamp(asof)]
            if (g.Close * g.Volume).tail(21).median() < CFG["min_daily_turnover"]:
                continue
            day = g.Close.pct_change()[g.index.to_period("M") == month]
            if day.abs().max() > 0.25:
                warn.append(f"{n}: ஒரே நாளில் 25%-க்கு மேல் மாற்றம். Demerger/split உள்ளதா எனப் பாருங்கள்.")
            table.append({"symbol": n, "ret": r[0] / r[1] - 1})
        if len(missing) > max(2, 0.25 * len(names)):
            raise NotReady(f"prices missing for {len(missing)} stocks in {win}")
        if missing:
            warn.append("விலை கிடைக்காததால் ஒப்பிடப்படவில்லை: " + ", ".join(missing))
        table.sort(key=lambda x: -x["ret"])
        picks = table[:2]
        if len(picks) < 2:
            raise NotReady("fewer than two usable stocks")
    return {"month": str(month), "asof": asof.isoformat(), "rank": rank, "winner": win,
            "picks": picks, "table": table[:5], "warnings": warn}


# ---------- model portfolio ----------
def revalue(prev, asof, get=fetch):
    """Growth of the previous picks, bought at the next trading day's open; plus split-adjusted signal prices."""
    d0 = pd.Timestamp(prev["asof"])
    syms = [p["symbol"] for p in prev["picks"]]
    px = get([s + ".NS" for s in syms], d0.date() - dt.timedelta(days=5))
    growth, info = [], {}
    for s in syms:
        f = px.get(s + ".NS")
        if f is None:
            raise NotReady(f"no price for current holding {s}")
        f = f[f.index <= pd.Timestamp(asof)]
        old, new = f[f.index <= d0], f[f.index > d0]
        if old.empty or new.empty:
            raise NotReady(f"incomplete price for current holding {s}")
        growth.append(new.Close.iloc[-1] / new.Open.iloc[0])
        info[s] = {"signal_close": float(old.Close.iloc[-1]), "now": float(new.Close.iloc[-1])}
    return sum(growth) / len(growth), info

def last_prices(sig, get=fetch):
    px = get([p["symbol"] + ".NS" for p in sig["picks"]], dt.date.fromisoformat(sig["asof"]) - dt.timedelta(days=10))
    out = {}
    for p in sig["picks"]:
        f = px.get(p["symbol"] + ".NS")
        if f is None:
            raise NotReady(f"no price for {p['symbol']}")
        out[p["symbol"]] = float(f[f.index <= pd.Timestamp(sig["asof"])].Close.iloc[-1])
    return out

def rs(x):
    s = str(int(round(abs(x))))
    if len(s) > 3:
        h, t = s[:-3], s[-3:]
        g = []
        while h:
            g.insert(0, h[-2:]); h = h[:-2]
        s = ",".join(g) + "," + t
    return ("-" if x < 0 else "") + "₹" + s

def message(sig, prev, info, prices, capital, url):
    value = capital * sig["index"] / 100
    target = {s: math.floor(value / len(prices) / p) for s, p in prices.items()}
    held = {}
    if prev:
        pv = capital * prev["index"] / 100
        held = {s: math.floor(pv / len(info) / i["signal_close"]) for s, i in info.items()}
    now = {**{s: i["now"] for s, i in info.items()}, **prices}
    e = html.escape
    L = [f"<b>📊 மாதாந்திர Portfolio மாற்றம் ({sig['month']})</b>", f"விலை தேதி: {sig['asof']}", "",
         f"🏆 முதலிடம்: <b>{TA[sig['winner']]}</b> ({sig['rank'][sig['winner']]:+.1%})",
         f"மாதிரி portfolio மதிப்பு: <b>{rs(value)}</b> (கட்டணம், வரிக்கு முன்)", ""]
    sells = [(s, held[s] - target.get(s, 0)) for s in held if held[s] > target.get(s, 0)]
    buys = [(s, target[s] - held.get(s, 0)) for s in target if target[s] > held.get(s, 0)]
    if sells:
        L.append("<b>🔴 விற்க:</b>")
        L += [f"• {e(s)}: {q} பங்கு × {now[s]:,.2f} ≈ {rs(q * now[s])}" for s, q in sells]
    if buys:
        L.append("<b>🟢 வாங்க:</b>")
        L += [f"• {e(s)}: {q} பங்கு × {now[s]:,.2f} ≈ {rs(q * now[s])}" for s, q in buys]
    if not sells and not buys:
        L.append("✅ மாற்றம் தேவையில்லை.")
    L += ["", "<b>📌 மாற்றத்துக்குப் பின் இருக்க வேண்டியது:</b>"]
    L += [f"• {e(s)}: {q} பங்கு ≈ {rs(q * prices[s])}" for s, q in target.items()]
    L.append(f"• மீதிப் பணம் ≈ {rs(value - sum(q * prices[s] for s, q in target.items()))}")
    zero = [s for s, q in target.items() if q == 0]
    if zero:
        L.append("⚠️ ஒரு பங்கின் விலையே ஒதுக்கீட்டை விட அதிகம்: " + e(", ".join(zero)))
    L += ["⚠️ " + e(w) for w in sig["warnings"]]
    L += ["", "அடுத்த வர்த்தக நாள் காலையில் Kite-ல் நீங்களே order போட வேண்டும். உங்கள் உண்மையான holdings-உடன் ஒப்பிட்டுப் பாருங்கள்.",
          "இது விதிமுறைக் கணக்கு; முதலீட்டு ஆலோசனை அல்ல."]
    if url:
        L.append(url)
    return "\n".join(L)

def telegram(text):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        raise SystemExit("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID secrets are not set")
    body = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", body, timeout=30) as r:
            ok = json.load(r).get("ok")
    except Exception as ex:  # never print the URL: it contains the token
        raise SystemExit(f"Telegram send failed: {type(ex).__name__} {getattr(ex, 'code', '')}")
    if not ok:
        raise SystemExit("Telegram rejected the message")


# ---------- main ----------
def calculate(month, today, hist, get=fetch):
    prev = hist[-1] if hist else None
    sig = signal(month, today, get)
    info, index = {}, 100.0
    if prev:
        g, info = revalue(prev, sig["asof"], get)
        index = prev["index"] * g
    sig["index"] = index
    return sig, prev, info, last_prices(sig, get)

def main():
    import page
    mode = sys.argv[1] if len(sys.argv) > 1 else "run"
    now = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    state = json.loads(STATE.read_text())
    hist = state["history"]
    capital = float((os.environ.get("CAPITAL") or "100000").replace(",", ""))
    url = os.environ.get("PAGE_URL", "")
    if mode == "page":
        page.build(state); return
    if mode == "check":
        # Prices only: no Telegram and no change to the saved result.
        m = pd.Period(now.date(), "M") - 1
        names = [n + ".NS" for v in CFG["members"].values() for n in v]
        px = fetch(names, m.start_time.date() - dt.timedelta(days=10))
        print("no price:", [n for n in names if n not in px] or "none")
        s = signal(m, now.date())
        print(s["month"], s["asof"], s["winner"], {k: round(v * 100, 2) for k, v in s["rank"].items()})
        print([(t["symbol"], round(t["ret"] * 100, 2)) for t in s["table"]], s["warnings"])
        return
    if mode == "test":
        # Full trial on the last completed month. Sends Telegram, changes nothing.
        m = pd.Period(now.date(), "M") - 1
        sig, prev, info, prices = calculate(m, now.date(), [h for h in hist if h["month"] < str(m)], fetch)
        telegram("🧪 <b>சோதனை மட்டும். இதை வைத்து வாங்க வேண்டாம்.</b>\n\n" + message(sig, prev, info, prices, capital, url))
        print("test message sent"); return
    m = target_month(now)
    if m is None or (hist and hist[-1]["month"] >= str(m)):
        print("nothing to do"); page.build(state); return
    # A failed month-end is retried until the 5th. Do not start a brand-new portfolio late for an old month.
    try:
        sig, prev, info, prices = calculate(m, now.date(), hist, fetch)
    except NotReady as ex:
        print("not ready:", ex)
        if now.day <= 5 and state.get("alerted") != str(m):
            telegram(f"⚠️ {m} மாதக் கணக்கை முடிக்க முடியவில்லை. 5-ஆம் தேதி வரை தானாக மீண்டும் முயலும். அதுவரை எதையும் மாற்ற வேண்டாம்.")
            state["alerted"] = str(m); STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False))
        page.build(state); return
    telegram(message(sig, prev, info, prices, capital, url))
    hist.append(sig)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False))
    page.build(state)
    print("sent signal for", m)

if __name__ == "__main__":
    main()
