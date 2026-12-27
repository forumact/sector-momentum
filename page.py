"""Builds docs/index.html. Shows percentages only: no rupee amounts or quantities."""
import html, json
from pathlib import Path
OUT = Path(__file__).parent / "docs/index.html"
N = {"AUTO": "Auto", "BANK": "Bank", "FMCG": "FMCG", "IT": "IT", "METAL": "Metal", "PHARMA": "Pharma", "GOLD": "Gold ETF"}
e = html.escape
pc = lambda x: f"{x*100:+.1f}%"
CSS = """:root{--bg:#f6f7f4;--fg:#18211c;--mut:#5c6a61;--card:#fff;--line:#d9dfd8;--ac:#0b6b4a;--bad:#a8382a}
@media(prefers-color-scheme:dark){:root{--bg:#101512;--fg:#e6ece7;--mut:#9aa89f;--card:#18201b;--line:#2c3831;--ac:#52c497;--bad:#f08a7a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.65 "Noto Sans Tamil",system-ui,sans-serif}
main{max-width:820px;margin:auto;padding:32px 16px 64px}h1{font-size:1.7rem;line-height:1.3;margin:0 0 4px}h2{font-size:1.2rem;margin:40px 0 12px}
.m{color:var(--mut)}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px;margin-top:20px}
.big{font-size:1.5rem;font-weight:700;color:var(--ac)}.pick{display:flex;justify-content:space-between;gap:12px;border-top:1px solid var(--line);padding:10px 0}
.w{overflow-x:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line)}td.n,th.n{text-align:right}
.neg{color:var(--bad)}li{margin:6px 0}.win td{font-weight:700;color:var(--ac)}"""

def num(x):
    return f'<td class="n{" neg" if x < 0 else ""}">{pc(x)}</td>'

def build(state):
    h = state["history"]
    if h:
        c = h[-1]; w = 100 / len(c["picks"])
        picks = "".join(f'<div class="pick"><b>{e(p["symbol"])}</b><span>{w:.0f}% · கடந்த மாதம் {pc(p["ret"])}</span></div>' for p in c["picks"])
        rank = "".join(f'<tr{" class=win" if s == c["winner"] else ""}><td>{i}</td><td>{N[s]}</td>{num(r)}</tr>'
                       for i, (s, r) in enumerate(sorted(c["rank"].items(), key=lambda x: -x[1]), 1))
        warn = "".join(f'<p class="neg">⚠️ {e(x)}</p>' for x in c["warnings"])
        top = f'''<section class="card"><div class="m">{c["month"]} மாத முடிவு · விலை தேதி {c["asof"]}</div><div class="big">{N[c["winner"]]}</div>{picks}{warn}</section>
<h2>துறை வரிசை</h2><div class="w"><table><tr><th>#</th><th>துறை</th><th class="n">ஒரு மாத வருமானம்</th></tr>{rank}</table></div>'''
        rows = "".join(f'<tr><td>{x["month"]}</td><td>{N[x["winner"]]}</td><td>{e(", ".join(p["symbol"] for p in x["picks"]))}</td><td class="n">{x["index"]:.1f}</td></tr>' for x in reversed(h))
        hist = f'<h2>இதுவரை</h2><p class="m">தொடக்கம் = 100. கட்டணம், வரி கழிக்கப்படவில்லை.</p><div class="w"><table><tr><th>மாதம்</th><th>துறை</th><th>தேர்வு</th><th class="n">மதிப்பு</th></tr>{rows}</table></div>'
    else:
        top = '<section class="card"><b>முதல் கணக்கு இன்னும் வரவில்லை.</b><br><span class="m">மாதத்தின் கடைசி வர்த்தக நாள் இரவு தானாக வரும்.</span></section>'
        hist = ""
    bt = [("Monthly + Gold", "₹23.8 லட்சம்", "₹14.1 லட்சம்", "-39%"), ("Monthly", "₹14.9 லட்சம்", "₹8.3 லட்சம்", "-64%"), ("Quarterly", "₹2.3 லட்சம்", "₹1.9 லட்சம்", "-76%"), ("Nifty 50 ETF", "₹2.7 லட்சம்", "–", "-36%")]
    btr = "".join(f'<tr><td>{a}</td><td class="n">{b}</td><td class="n">{c}</td><td class="n">{d}</td></tr>' for a, b, c, d in bt)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(f'''<!doctype html><html lang="ta"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sector Momentum</title><style>{CSS}</style></head><body><main>
<h1>Sector Momentum + Gold</h1><p class="m">மாதத்துக்கு ஒரு முறை தானாகக் கணக்கிடப்படும் விதிமுறை</p>
{top}
<h2>விதிகள்</h2><ol>
<li>மாதத்தின் கடைசி வர்த்தக நாளில் Auto, Bank, FMCG, IT, Metal, Pharma, Gold ETF ஆகியவற்றின் ஒரு மாத வருமானத்தை ஒப்பிடு.</li>
<li>ஒரு துறை முதலிடம் என்றால், அதில் அதிகம் ஏறிய 2 பங்குகள், தலா 50%.</li>
<li>தங்கம் முதலிடம் என்றால், Gold ETF 100%.</li>
<li>தினசரி வர்த்தகம் ₹1 கோடிக்குக் குறைவான பங்குகளைத் தவிர்.</li>
<li>அடுத்த வர்த்தக நாள் காலையில் மாற்று. அடுத்த மாதக் கடைசியில் மீண்டும் செய்.</li></ol>
{hist}
<h2>Backtest: ₹1 லட்சம், 2018–2025</h2><div class="w"><table><tr><th>முறை</th><th class="n">செலவுக்கு முன்</th><th class="n">செலவுக்குப் பின்</th><th class="n">பெரிய சரிவு</th></tr>{btr}</table></div>
<ul><li>Nifty தவிர, சரிவு செலவுக்குப் பின் கணக்கிடப்பட்டது. வருமான வரி சேர்க்கப்படவில்லை.</li><li>இன்றைய துறைப் பட்டியலைப் பழைய வருடங்களுக்கும் பயன்படுத்தியதால், லாபம் மிகையாகத் தெரியும்.</li><li>சிறந்த 5 மாதங்களை நீக்கினால், ₹14.1 லட்சம் ₹4.3 லட்சமாகக் குறையும்.</li></ul>
<p class="m">இது கற்றலுக்கான விதிமுறைக் கணக்கு; முதலீட்டு ஆலோசனை அல்ல. விலை: Yahoo Finance.</p>
</main></body></html>''', encoding="utf-8")
