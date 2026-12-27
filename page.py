"""Builds docs/index.html for the model portfolio."""
import html
from pathlib import Path
OUT = Path(__file__).parent / "docs/index.html"
N = {"AUTO": "Auto", "BANK": "Bank", "FMCG": "FMCG", "IT": "IT", "METAL": "Metal", "PHARMA": "Pharma", "GOLD": "Gold ETF"}
MON = ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"]
e = html.escape
pc = lambda x: f"{x*100:+.1f}%"
mon = lambda s: f"{MON[int(s[5:7]) - 1]} {s[:4]}"
day = lambda s: f"{int(s[8:10])} {MON[int(s[5:7]) - 1]} {s[:4]}"
CSS = """:root{--bg:#f6f7f4;--fg:#18211c;--mut:#5c6a61;--card:#fff;--line:#d9dfd8;--ac:#0b6b4a;--bad:#a8382a}
@media(prefers-color-scheme:dark){:root{--bg:#101512;--fg:#e6ece7;--mut:#9aa89f;--card:#18201b;--line:#2c3831;--ac:#52c497;--bad:#f08a7a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.65 "Noto Sans Tamil",system-ui,sans-serif}
main{max-width:860px;margin:auto;padding:32px 16px 64px}h1{font-size:1.7rem;line-height:1.3;margin:0 0 4px}h2{font-size:1.2rem;margin:40px 0 12px}h3{font-size:1rem;margin:18px 0 6px}
.m{color:var(--mut)}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px;margin-top:20px}
.big{font-size:1.5rem;font-weight:700;color:var(--ac)}.sum{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:16px;margin-top:20px}.sum b{display:block;font-size:1.3rem;font-variant-numeric:tabular-nums}
.w{overflow-x:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap}td.n,th.n{text-align:right}
.neg{color:var(--bad)}.pos{color:var(--ac)}li{margin:6px 0}.win td{font-weight:700;color:var(--ac)}
details{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:10px 0;padding:0 16px}summary{cursor:pointer;padding:14px 0;font-weight:600}details[open]{padding-bottom:14px}summary span{font-weight:400}"""

def tbl(head, rows):
    h = "".join(f'<th{" class=n" if i else ""}>{x}</th>' for i, x in enumerate(head))
    b = "".join("<tr>" + "".join(f'<td{" class=n" if i else ""}>{x}</td>' for i, x in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="w"><table><tr>{h}</tr>{b}</table></div>'

def build(state, now=None):
    import datetime as dt
    import strategy as S
    now = now or dt.datetime.now()
    rs = S.rs
    money = lambda x: f'<span class="{"neg" if x < 0 else "pos"}">{"+" if x > 0 else ""}{rs(x)}</span>'
    both = lambda x, base: money(x) + (f' <span class="{"neg" if x < 0 else "pos"}">({pc(x / base)})</span>' if base else "")
    months = state["months"]
    views = S.replay(months, S.MODEL) if months else []
    held = [v for v in views if v["status"] == "held"]
    plan = S.plan_view(months, S.MODEL) if months and not months[-1]["fill"] else None
    cur = held[-1] if held else None

    # 1. what to do now
    if plan:
        r = lambda L: tbl(["பங்கு", "எண்ணிக்கை", "விலை (தோராயம்)", "தொகை"], [[e(s), q, f"{plan['price'][s]:,.2f}", rs(q * plan["price"][s])] for s, q in L])
        act = f'<section class="card"><div class="m">{mon(plan["month"])}: முதலீடு செய்ய வேண்டிய துறை</div><div class="big">{N[plan["winner"]]}</div><p class="m">விலை தேதி {day(plan["signal"]["asof"])}. அடுத்த வர்த்தக நாள் காலையில் மாற்றவும்.</p>'
        act += (f'<h3>🔴 விற்க</h3>{r(plan["sells"])}' if plan["sells"] else "") + (f'<h3>🟢 வாங்க</h3>{r(plan["buys"])}' if plan["buys"] else "")
        act += "" if plan["sells"] or plan["buys"] else "<p>✅ மாற்றம் தேவையில்லை.</p>"
        zero = [s for s, q in plan["target"].items() if q == 0]
        act += f'<p class="neg">⚠️ ஒரு பங்கின் விலையே ஒதுக்கீட்டை விட அதிகம், எனவே வாங்க முடியாது: {e(", ".join(zero))}</p>' if zero else ""
        act += "".join(f'<p class="neg">⚠️ {e(w)}</p>' for w in plan["signal"]["warnings"]) + "</section>"
    else:
        nd = S.next_date(now.date())
        if nd < now.date() or (nd == now.date() and months and months[-1]["month"] > str(now.date())[:7]):
            nd = S.next_date((now.date().replace(day=1) + dt.timedelta(days=32)))
        t = "இப்போது மாற்றம் எதுவும் தேவையில்லை" if cur else "முதல் முதலீடு இன்னும் தொடங்கவில்லை"
        act = f'<section class="card"><b>{t}</b><br><span class="m">அடுத்த முடிவு: {day(nd.isoformat())} இரவு</span></section>'

    # 2. current holdings
    hold = ""
    if cur:
        tot = cur["value"] - S.MODEL
        hold = f'''<h2>தற்போதைய holdings</h2><p class="m">{day(cur["date"])} இறுதி விலை · துறை: {N[cur["winner"]]}</p>
{tbl(["பங்கு", "லாபம்/நஷ்டம்", "எண்ணிக்கை", "வாங்கிய விலை", "இப்போதைய விலை", "மதிப்பு"], [[e(x["symbol"]), both(x["pnl"], x["qty"] * x["buy"]), x["qty"], f'{x["buy"]:,.2f}', f'{x["now"]:,.2f}', rs(x["value"])] for x in cur["holdings"]])}
<div class="sum"><div class="m">மொத்த மதிப்பு<b>{rs(cur["value"])}</b></div><div class="m">இந்த மாதம்<b>{both(cur["pnl"], cur["start"])}</b></div><div class="m">தொடக்கத்திலிருந்து<b>{both(tot, S.MODEL)}</b></div><div class="m">மீதிப் பணம்<b>{rs(cur["cash"])}</b></div></div>'''

    # 3. provisional ranking
    prev = ""
    p = state.get("preview")
    if p and not plan:
        rk = "".join(f'<tr{" class=win" if s == p["winner"] else ""}><td>{i}. {N[s]}</td><td class="n">{pc(x)}</td></tr>' for i, (s, x) in enumerate(sorted(p["rank"].items(), key=lambda k: -k[1]), 1))
        prev = f'''<h2>இந்த மாதம் இதுவரை எந்தத் துறை முன்னணி?</h2><p class="m">{day(p["asof"])} வரை. <b>இது முடிவு அல்ல</b>; மாதக் கடைசியில் மாறலாம். இதை வைத்து வாங்க வேண்டாம்.</p>
<div class="w"><table><tr><th>துறை</th><th class="n">வருமானம்</th></tr>{rk}</table></div><p class="m">இப்போது முன்னணிப் பங்குகள்: {e(", ".join(x["symbol"] for x in p["picks"]))}</p>'''

    # 4. month by month
    log = ""
    for v in reversed(held):
        b = tbl(["பங்கு", "எண்ணிக்கை", "வாங்கிய விலை", "தொகை"], [[e(x["symbol"]), x["qty"], f'{x["price"]:,.2f}', rs(x["qty"] * x["price"])] for x in v["bought"]]) if v["bought"] else "<p>புதிதாக எதுவும் வாங்கவில்லை.</p>"
        s = tbl(["பங்கு", "லாபம்/நஷ்டம்", "எண்ணிக்கை", "வாங்கிய விலை", "விற்ற விலை"], [[e(x["symbol"]), both(x["pnl"], x["qty"] * x["buy"]), x["qty"], f'{x["buy"]:,.2f}', f'{x["sell"]:,.2f}'] for x in v["sold"]]) if v["sold"] else "<p>எதுவும் விற்கவில்லை.</p>"
        log += f'''<details{" open" if v is cur else ""}><summary>{mon(v["month"])} · {N[v["winner"]]} · {e(", ".join(x["symbol"] for x in v["holdings"]))} <span>{both(v["pnl"], v["start"])}</span></summary>
<p class="m">மாற்றிய தேதி {day(v["fill_date"])} · தொடக்க மதிப்பு {rs(v["start"])} → {day(v["date"])} மதிப்பு {rs(v["value"])} · கட்டணம் {rs(v["charges"])}</p><h3>🔴 விற்றது</h3>{s}<h3>🟢 வாங்கியது</h3>{b}</details>'''
    log = f"<h2>மாதவாரி விவரம்</h2>{log or '<p class=m>முதல் மாதம் தொடங்கியதும் இங்கே வரும்.</p>'}"

    bt = tbl(["முறை", "செலவுக்கு முன்", "செலவுக்குப் பின்", "பெரிய சரிவு"], [["Monthly + Gold", "₹23.8 லட்சம்", "₹14.1 லட்சம்", "-39%"], ["Monthly", "₹14.9 லட்சம்", "₹8.3 லட்சம்", "-64%"], ["Quarterly", "₹2.3 லட்சம்", "₹1.9 லட்சம்", "-76%"], ["Nifty 50 ETF", "₹2.7 லட்சம்", "–", "-36%"]])
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(f'''<!doctype html><html lang="ta"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sector Momentum</title><style>{CSS}</style></head><body><main>
<h1>Sector Momentum + Gold</h1><p class="m">{rs(S.MODEL)} மாதிரி portfolio. ஒவ்வொரு வர்த்தக நாள் இரவும் தானாகப் புதுப்பிக்கப்படும்.</p>
{act}{hold}{log}{prev}
<h2>விதிகள்</h2><ol>
<li>மாதத்தின் கடைசி வர்த்தக நாளில் Auto, Bank, FMCG, IT, Metal, Pharma, Gold ETF ஆகியவற்றின் ஒரு மாத வருமானத்தை ஒப்பிடு.</li>
<li>ஒரு துறை முதலிடம் என்றால், அதில் அதிகம் ஏறிய 2 பங்குகள், தலா 50%.</li>
<li>தங்கம் முதலிடம் என்றால், Gold ETF 100%.</li>
<li>தினசரி வர்த்தகம் ₹1 கோடிக்குக் குறைவான பங்குகளைத் தவிர்.</li>
<li>அடுத்த வர்த்தக நாள் காலையில் மாற்று. அடுத்த மாதக் கடைசியில் மீண்டும் செய்.</li></ol>
<h2>Backtest: ₹1 லட்சம், 2018–2025</h2>{bt}
<ul><li>Nifty தவிர, சரிவு செலவுக்குப் பின் கணக்கிடப்பட்டது. வருமான வரி சேர்க்கப்படவில்லை.</li><li>இன்றைய துறைப் பட்டியலைப் பழைய வருடங்களுக்கும் பயன்படுத்தியதால், லாபம் மிகையாகத் தெரியும்.</li><li>சிறந்த 5 மாதங்களை நீக்கினால், ₹14.1 லட்சம் ₹4.3 லட்சமாகக் குறையும்.</li></ul>
<p class="m">Holdings காலைத் தொடக்க விலையில் வாங்கியதாகவும், கட்டணம் தோராயமாகவும் கணக்கிடப்படுகிறது; உங்கள் Kite கணக்குடன் சிறிது மாறலாம். இது கற்றலுக்கான விதிமுறைக் கணக்கு; முதலீட்டு ஆலோசனை அல்ல. விலை: Yahoo Finance.</p>
</main></body></html>''', encoding="utf-8")
