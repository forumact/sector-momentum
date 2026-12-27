"""Monthly sector momentum: rank 6 NSE sectors + gold, hold the top sector's 2 best stocks (or gold).

Privacy: this repository, its page and its logs are public. The page follows a MODEL portfolio of
Rs 50,000 (MODEL below). An optional CAPITAL secret changes the amount for Telegram only.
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
def signal(month, today, get=fetch, final=True):
    start = (month - 1).start_time.date() - dt.timedelta(days=7)
    idx = get(list(CFG["indices"].values()), start)
    rank, dates = {}, {}
    for s, t in CFG["indices"].items():
        r = closes(idx[t], month) if t in idx else None
        if r is None:
            raise NotReady(f"no price for {s}")
        rank[s], dates[s] = float(r[0] / r[1] - 1), r[2]
    if len(set(dates.values())) != 1:
        raise NotReady("sector prices end on different dates")
    asof = dates["GOLD"]
    if final and (month.end_time.date() - asof).days > 6:
        raise NotReady("prices stop too early in the month")
    if final and today.month == month.month and today.year == month.year and is_trading_day(today) and asof != today:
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
            table.append({"symbol": n, "ret": float(r[0] / r[1] - 1)})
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
# state["months"] holds one record per portfolio month:
#   month   "2027-01"             the month the stocks are held
#   signal  result of the previous month end
#   fill    {date, open, close, mult}   opening prices on the first trading day after the signal
#   mark    {date, price, mult}         latest closing prices, frozen at the month's end
# mult corrects quantities for a split or bonus since the last fill.
MODEL = 50000

def fee(sym, amount, side):
    """Estimated Zerodha delivery charges."""
    x = amount * 0.0000317
    return 1.18 * x + (0 if sym == "GOLDBEES" else amount * 0.001) + (amount * 0.00015 if side == "buy" else 15.34)

def order(hold, cash, picks, price):
    """Whole-share orders to move from hold to equal amounts of picks at the given prices."""
    value = cash + sum(h["qty"] * price[s] for s, h in hold.items())
    target = {s: math.floor(value * 0.997 / len(picks) / price[s]) for s in picks}
    sells = [(s, h["qty"] - target.get(s, 0)) for s, h in hold.items() if h["qty"] > target.get(s, 0)]
    buys = [(s, q - (hold[s]["qty"] if s in hold else 0)) for s, q in target.items() if q > (hold[s]["qty"] if s in hold else 0)]
    return value, target, sells, buys

def split(hold, mult):
    for s, m in (mult or {}).items():
        if s in hold and m != 1:
            hold[s] = {"qty": round(hold[s]["qty"] * m), "buy": hold[s]["buy"] / m}

def replay(months, capital):
    """Rebuild every month's trades, holdings and profit for any starting amount."""
    cash, hold, out, before = float(capital), {}, [], float(capital)
    for r in months:
        picks = [p["symbol"] for p in r["signal"]["picks"]]
        v = {"month": r["month"], "winner": r["signal"]["winner"], "signal": r["signal"], "start": before}
        if not r["fill"]:
            price = {**r["signal"]["held_price"], **{p["symbol"]: p["price"] for p in r["signal"]["picks"]}}
            value, target, sells, buys = order(hold, cash, picks, price)
            v.update(status="plan", price=price, target=target, sells=sells, buys=buys, value=value)
            out.append(v); break
        f = r["fill"]
        split(hold, f["mult"])
        _, target, sells, buys = order(hold, cash, picks, f["open"])
        done, charges = [], 0.0
        for s, q in sells:
            amt = q * f["open"][s]; c = fee(s, amt, "sell"); cash += amt - c; charges += c
            done.append({"symbol": s, "qty": q, "buy": hold[s]["buy"], "sell": f["open"][s], "pnl": q * (f["open"][s] - hold[s]["buy"]) - c})
            hold[s]["qty"] -= q
        hold = {s: h for s, h in hold.items() if h["qty"]}
        bought = []
        for s, q in buys:
            p = f["open"][s]; c = fee(s, q * p, "buy"); cash -= q * p + c; charges += c
            o = hold.get(s, {"qty": 0, "buy": 0})
            hold[s] = {"qty": o["qty"] + q, "buy": (o["qty"] * o["buy"] + q * p) / (o["qty"] + q)}
            bought.append({"symbol": s, "qty": q, "price": p})
        m = r["mark"] or {"date": f["date"], "price": f["close"], "mult": {}}
        view = {s: dict(h) for s, h in hold.items()}
        split(view, m["mult"])
        rows = [{"symbol": s, "qty": h["qty"], "buy": h["buy"], "now": m["price"][s], "value": h["qty"] * m["price"][s],
                 "pnl": h["qty"] * (m["price"][s] - h["buy"])} for s, h in view.items()]
        value = cash + sum(x["value"] for x in rows)
        v.update(status="held", date=m["date"], fill_date=f["date"], sold=done, bought=bought, charges=charges,
                 holdings=rows, cash=cash, value=value, pnl=value - before)
        before = value
        out.append(v)
    return out

def px_for(syms, start, get):
    px = get([s + ".NS" for s in syms], start)
    miss = [s for s in syms if s + ".NS" not in px]
    if miss:
        raise NotReady("no price for " + ", ".join(miss))
    return {s: px[s + ".NS"] for s in syms}

def ratio(f, date, stored):
    """Quantity multiplier since date: 1 unless the price history was re-based by a split or bonus."""
    old = f[f.index <= pd.Timestamp(date)]
    if old.empty:
        raise NotReady("price history starts too late")
    m = stored / float(old.Close.iloc[-1])
    return 1 if abs(m - 1) < 0.02 else m

def update_prices(months, now, get=fetch):
    """Record opening-day purchases and the latest closing prices."""
    if not months:
        return
    r, prev = months[-1], months[-2] if len(months) > 1 else None
    new = [p["symbol"] for p in r["signal"]["picks"]]
    today = pd.Timestamp(now.date())
    if not r["fill"]:
        old = [p["symbol"] for p in prev["signal"]["picks"]] if prev else []
        base = prev["fill"]["date"] if prev else r["signal"]["asof"]
        px = px_for(sorted(set(old + new)), dt.date.fromisoformat(base) - dt.timedelta(days=10), get)
        lo = pd.Timestamp(r["not_before"])
        days = [f[(f.index >= lo) & (f.index <= today)].index for f in px.values()]
        if any(len(d) == 0 for d in days) or (today.date() == days[0][0].date() and now.hour < 16):
            return
        if len({d[0] for d in days}) != 1:
            raise NotReady("first trading day differs between stocks")
        d = days[0][0]
        r["fill"] = {"date": d.date().isoformat(), "open": {s: float(f.Open[d]) for s, f in px.items()},
                     "close": {s: float(px[s].Close[d]) for s in new},
                     "mult": {s: ratio(px[s], prev["fill"]["date"], prev["fill"]["close"][s]) for s in old} if prev else {}}
        if any(not math.isfinite(x) or x <= 0 for x in r["fill"]["open"].values()):
            r["fill"] = None
            raise NotReady("opening price is missing")
    f0 = r["fill"]
    px = px_for(new, dt.date.fromisoformat(f0["date"]) - dt.timedelta(days=10), get)
    end = min(today, pd.Period(r["month"], "M").end_time.normalize())
    if today.date() <= end.date() and now.hour < 16:
        end = today - pd.Timedelta(days=1)  # do not use a half-finished day
    cut = {s: f[f.index <= end] for s, f in px.items()}
    last = {f.index[-1] for f in cut.values()}
    if len(last) != 1:
        raise NotReady("holdings have different last dates")
    d = last.pop().date().isoformat()
    if d >= f0["date"]:
        r["mark"] = {"date": d, "price": {s: float(f.Close.iloc[-1]) for s, f in cut.items()},
                     "mult": {s: ratio(f, f0["date"], f0["close"][s]) for s, f in cut.items()}}

def new_month(month, now, months, get=fetch):
    """Month-end result for `month`, stored as the plan for the following month."""
    sig = signal(month, now.date(), get)
    held = [p["symbol"] for p in months[-1]["signal"]["picks"]] if months else []
    if months and (not months[-1]["mark"] or months[-1]["mark"]["date"] != sig["asof"]):
        raise NotReady("closing prices of the current holdings are not final")
    names = [p["symbol"] for p in sig["picks"]]
    px = px_for(names, dt.date.fromisoformat(sig["asof"]) - dt.timedelta(days=10), get)
    for p in sig["picks"]:
        f = px[p["symbol"]]
        p["price"] = float(f[f.index <= pd.Timestamp(sig["asof"])].Close.iloc[-1])
    sig["held_price"] = {s: months[-1]["mark"]["price"][s] for s in held}
    # Never pretend to have bought before the result existed.
    first = now.date() + dt.timedelta(days=1 if now.hour >= 9 else 0)
    return {"month": str(month + 1), "signal": sig, "not_before": first.isoformat(), "fill": None, "mark": None, "notified": False}

def plan_view(months, capital):
    """replay() up to a waiting plan, with quantities already corrected for splits."""
    v = replay(months, capital)
    p = v[-1]
    if len(v) > 1:
        q = {x["symbol"]: {"qty": x["qty"], "buy": x["buy"]} for x in v[-2]["holdings"]}
        picks = [x["symbol"] for x in p["signal"]["picks"]]
        p["value"], p["target"], p["sells"], p["buys"] = order(q, v[-2]["cash"], picks, p["price"])
    return p

def rs(x):
    s = str(int(round(abs(x))))
    if len(s) > 3:
        h, t = s[:-3], s[-3:]
        g = []
        while h:
            g.insert(0, h[-2:]); h = h[:-2]
        s = ",".join(g) + "," + t
    return ("-" if x < 0 else "") + "₹" + s

def message(months, capital, url):
    p = plan_view(months, capital); sig = p["signal"]; e = html.escape
    line = lambda s, q: f"• {e(s)}: {q} பங்கு × {p['price'][s]:,.2f} ≈ {rs(q * p['price'][s])}"
    L = [f"<b>📊 {p['month']} மாத Portfolio</b>", f"விலை தேதி: {sig['asof']}", "",
         f"🏆 முதலிடம்: <b>{TA[sig['winner']]}</b> ({sig['rank'][sig['winner']]:+.1%})",
         f"மாதிரி மதிப்பு: <b>{rs(p['value'])}</b> · மொத்த லாபம்/நஷ்டம்: <b>{rs(p['value'] - capital)}</b>", ""]
    if p["sells"]:
        L += ["<b>🔴 விற்க:</b>"] + [line(s, q) for s, q in p["sells"]]
    if p["buys"]:
        L += ["<b>🟢 வாங்க:</b>"] + [line(s, q) for s, q in p["buys"]]
    if not p["sells"] and not p["buys"]:
        L.append("✅ மாற்றம் தேவையில்லை.")
    L += ["", "<b>📌 மாற்றத்துக்குப் பின் இருக்க வேண்டியது:</b>"] + [line(s, q) for s, q in p["target"].items()]
    zero = [s for s, q in p["target"].items() if q == 0]
    if zero:
        L.append("⚠️ ஒரு பங்கின் விலையே ஒதுக்கீட்டை விட அதிகம்: " + e(", ".join(zero)))
    L += ["⚠️ " + e(w) for w in sig["warnings"]]
    L += ["", "அடுத்த வர்த்தக நாள் காலையில் Kite-ல் நீங்களே order போட வேண்டும். உங்கள் உண்மையான holdings-உடன் ஒப்பிட்டுப் பாருங்கள்.",
          "இது விதிமுறைக் கணக்கு; முதலீட்டு ஆலோசனை அல்ல."]
    return "\n".join(L + ([url] if url else []))

def telegram(text):
    """True when sent. Never prints the token or the message: logs are public."""
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("::warning::Telegram secrets are not set, so no message was sent")
        return False
    body = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", body, timeout=30) as r:
            if json.load(r).get("ok"):
                return True
        print("::error::Telegram rejected the message")
    except Exception as ex:
        print(f"::error::Telegram send failed: {type(ex).__name__} {getattr(ex, 'code', '')}")
    return False


# ---------- main ----------
def step(state, now, capital, url, get=fetch, send=telegram):
    """One scheduled run."""
    months = state["months"]
    try:
        update_prices(months, now, get)
    except NotReady as ex:
        print("prices not ready:", ex)
    m = target_month(now)
    if m is not None and not (months and months[-1]["month"] >= str(m + 1)):
        try:
            months.append(new_month(m, now, months, get))
            print("new result for", m + 1)
        except NotReady as ex:
            print("month end not ready:", ex)
            if now.day <= 5 and state.get("alerted") != str(m):
                if send(f"⚠️ {m} மாதக் கணக்கை முடிக்க முடியவில்லை. 5-ஆம் தேதி வரை தானாக மீண்டும் முயலும். அதுவரை எதையும் மாற்ற வேண்டாம்."):
                    state["alerted"] = str(m)
    if months and not months[-1]["fill"] and not months[-1]["notified"]:
        months[-1]["notified"] = bool(send(message(months, capital, url)))
    # Provisional ranking for the running month (page only)
    state["preview"] = None
    if not (months and not months[-1]["fill"]):
        cur = pd.Period(now.date(), "M")
        try:
            p = signal(cur, now.date(), get, final=False)
            state["preview"] = {k: p[k] for k in ("month", "asof", "rank", "winner", "picks")}
        except NotReady as ex:
            print("preview not ready:", ex)

def next_date(d):
    """Last trading day of d's month."""
    e = pd.Period(d, "M").end_time.date()
    while not is_trading_day(e):
        e -= dt.timedelta(days=1)
    return e

def main():
    import page
    mode = sys.argv[1] if len(sys.argv) > 1 else "run"
    now = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    state = json.loads(STATE.read_text())
    capital = float((os.environ.get("CAPITAL") or str(MODEL)).replace(",", ""))
    url = os.environ.get("PAGE_URL", "")
    if mode == "page":
        page.build(state, now); return
    if mode == "check":
        m = pd.Period(now.date(), "M") - 1
        names = [n + ".NS" for v in CFG["members"].values() for n in v]
        px = fetch(names, m.start_time.date() - dt.timedelta(days=10))
        print("no price:", [n for n in names if n not in px] or "none")
        s = signal(m, now.date())
        print(s["month"], s["asof"], s["winner"], [(t["symbol"], round(float(t["ret"]) * 100, 2)) for t in s["table"]], s["warnings"])
        mode = "run"
    if mode == "test":
        # Trial message from the last completed month, as a fresh start. Changes nothing.
        rec = new_month(pd.Period(now.date(), "M") - 1, now, [], fetch)
        if not telegram("🧪 <b>சோதனை மட்டும். இதை வைத்து வாங்க வேண்டாம்.</b>\n\n" + message([rec], capital, url)):
            raise SystemExit(1)
        print("test message sent"); return
    step(state, now, capital, url)
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False, default=float))
    page.build(state, now)

if __name__ == "__main__":
    main()
