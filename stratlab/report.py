"""Generate a single self-contained static HTML gallery (no external requests, works from file://)."""
import json

from . import data as D
from . import service
from . import strategies as S

FOOTER = ("Backtests are NOT predictions. The data shown here is SYNTHETIC (a seeded random generator), not a real market. "
          "Costs are modelled simply (fees + slippage in bps). Parameters that look good on history are often overfit. "
          "Not financial advice. This project does not trade.")


def _sample(seq, k):
    if len(seq) <= k:
        return list(range(len(seq)))
    idx = sorted({round(i * (len(seq) - 1) / (k - 1)) for i in range(k)})
    return idx


def build_cards(seed=42, bars=750, strategies=None, symbols=None, costs=None, max_points=300, max_trades=150):
    symbols = symbols or list(D.SYNTHETIC_SYMBOLS)
    costs = costs or service.clean_costs()
    cards = []
    for sym in symbols:
        data = service.load_data("synthetic", seed, None, bars, symbol=sym)
        idx = _sample(data.close, max_points)
        bh0 = data.close[0]
        for name in strategies or S.names():
            r = service.run(name, data, None, costs)
            st = S.get(name)
            eq0 = r["equity"][0]
            cards.append({
                "id": "%s__%s" % (name, sym), "strategy": name, "title": st.title, "family": st.family,
                "description": st.description, "symbol": sym, "synthetic": True, "source": data.source,
                "bars": len(data), "range": [data.dates[0], data.dates[-1]], "params": r["params"],
                "metrics": r["metrics"], "dates": [data.dates[i] for i in idx],
                "eq": [round(r["equity"][i] / eq0, 4) for i in idx],
                "bh": [round(data.close[i] / bh0, 4) for i in idx],
                "trades": [{"side": t["side"], "in": t["entry_date"], "out": t["exit_date"], "pin": round(t["entry_price"], 2),
                            "pout": round(t["exit_price"], 2), "pnl": round(t["pnl"], 2), "why": t["reason"]}
                           for t in r["trades"][:max_trades]],
                "trades_total": len(r["trades"]),
            })
    return cards


def render(cards, meta=None):
    payload = {"cards": cards, "costs": (meta or {}).get("costs"), "footer": FOOTER}
    blob = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return _TEMPLATE.replace("/*__DATA__*/null", blob).replace("__FOOTER__", FOOTER)


def build_html(seed=42, bars=750, strategies=None, symbols=None, costs=None):
    costs = costs or service.clean_costs()
    cards = build_cards(seed, bars, strategies, symbols, costs)
    return render(cards, {"costs": costs})


_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>strategy-lab gallery</title>
<style>
:root{--bg:#0e1116;--panel:#161b22;--panel2:#1c232c;--line:#2a323d;--text:#e6edf3;--mute:#8b98a8;--accent:#4fb3a5;--pos:#4fb3a5;--neg:#e5766a;--warn:#e0b04a;--bh:#7d8aa0}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{padding:22px 24px 8px;max-width:1280px;margin:0 auto}
h1{margin:0;font-size:22px;letter-spacing:.2px} h1 span{color:var(--accent)}
.sub{color:var(--mute);margin-top:4px}
.banner{margin:12px 0 0;padding:8px 12px;border:1px solid #5a4a1c;background:#2a2411;color:var(--warn);border-radius:8px;font-size:13px}
.bar{max-width:1280px;margin:0 auto;padding:10px 24px;display:flex;flex-wrap:wrap;gap:10px;align-items:end}
.bar label{display:flex;flex-direction:column;font-size:11px;color:var(--mute);gap:3px;text-transform:uppercase;letter-spacing:.5px}
input,select,button{background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:8px;padding:7px 9px;font:inherit}
input[type=number]{width:90px} input[type=search]{width:200px}
input:focus,select:focus,button:focus-visible,.card:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.count{margin-left:auto;color:var(--mute)}
main{max-width:1280px;margin:0 auto;padding:6px 24px 24px;display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;cursor:pointer;transition:border-color .15s,transform .15s}
.card:hover{border-color:var(--accent);transform:translateY(-2px)}
.card h3{margin:0;font-size:14.5px;min-height:2.6em;display:flex;align-items:center}
.row{display:flex;justify-content:space-between;align-items:center;gap:8px}
.meta{color:var(--mute);font-size:12px;margin-top:2px}
.chip{white-space:nowrap;display:inline-block;padding:1px 8px;border-radius:99px;font-size:11px;border:1px solid var(--line);color:var(--mute)}
.chip.syn{color:var(--warn);border-color:#5a4a1c}
.spark{display:block;width:100%;height:64px;margin:10px 0 8px}
.kv{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
.kv div{background:var(--panel2);border-radius:8px;padding:6px 8px}
.kv b{display:block;font-size:13px;font-variant-numeric:tabular-nums} .kv small{color:var(--mute);font-size:10px;text-transform:uppercase;letter-spacing:.4px}
.pos{color:var(--pos)} .neg{color:var(--neg)}
.empty{grid-column:1/-1;text-align:center;color:var(--mute);padding:40px}
footer{max-width:1280px;margin:0 auto;padding:10px 24px 40px;color:var(--mute);font-size:12px;border-top:1px solid var(--line)}
dialog{background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:14px;padding:0;width:min(980px,96vw);max-height:92vh}
dialog::backdrop{background:rgba(0,0,0,.65)}
.dh{padding:16px 20px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:12px}
.dh h2{margin:0;font-size:18px}
.db{padding:16px 20px;overflow:auto;max-height:76vh}
.chart{width:100%;height:auto;display:block;background:var(--panel2);border-radius:10px;margin:8px 0}
.legend{font-size:12px;color:var(--mute)} .legend i{display:inline-block;width:14px;height:3px;vertical-align:middle;margin:0 5px 0 12px;border-radius:2px}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line)} th{color:var(--mute);font-weight:500}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:20px} @media(max-width:760px){.cols{grid-template-columns:1fr}}
h4{margin:16px 0 6px;color:var(--mute);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.5px}
</style>
</head>
<body>
<header>
<h1><span>strategy</span>-lab <small style="color:var(--mute);font-weight:400">gallery</small></h1>
<div class="sub">Local backtests of simple strategies. Click a card for the equity curve, drawdown, metrics and trades.</div>
<div class="banner" id="banner"></div>
</header>
<div class="bar">
<label>Search<input type="search" id="q" placeholder="name, family, symbol"></label>
<label>Symbol<select id="fsym"><option value="">All</option></select></label>
<label>Family<select id="ffam"><option value="">All</option></select></label>
<label>Min Sharpe<input type="number" id="fsh" step="0.1" placeholder="any"></label>
<label>Max drawdown %<input type="number" id="fdd" step="1" min="0" placeholder="any"></label>
<label>Sort<select id="sort">
<option value="sharpe">Sharpe (high first)</option><option value="total_return">Return (high first)</option>
<option value="max_drawdown">Drawdown (low first)</option><option value="trades">Trades (most first)</option><option value="name">Name (A-Z)</option></select></label>
<div class="count" id="count"></div>
</div>
<main id="grid"></main>
<footer id="foot">__FOOTER__</footer>
<dialog id="dlg"><div class="dh"><div><h2 id="dt"></h2><div class="meta" id="dm"></div></div><button id="dx" aria-label="Close">Close</button></div><div class="db" id="dbody"></div></dialog>
<script>
"use strict";
var DATA = /*__DATA__*/null;
var $ = function(id){return document.getElementById(id)};
function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]})}
function pct(v,d){return v==null?"n/a":(v*100).toFixed(d==null?1:d)+"%"}
function num(v,d){return v==null?"n/a":v.toFixed(d==null?2:d)}
function cls(v){return v>0?"pos":(v<0?"neg":"")}
function spark(eq){
  var W=260,H=64,mn=Math.min.apply(null,eq),mx=Math.max.apply(null,eq),r=(mx-mn)||1,p=[];
  for(var i=0;i<eq.length;i++)p.push((i/(eq.length-1)*W).toFixed(1)+","+(H-3-(eq[i]-mn)/r*(H-6)).toFixed(1));
  var up=eq[eq.length-1]>=eq[0],c=up?"var(--pos)":"var(--neg)";
  return '<svg class="spark" viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none" role="img" aria-label="equity curve"><polygon points="0,'+H+' '+p.join(" ")+' '+W+','+H+'" fill="'+c+'" opacity=".12"/><polyline points="'+p.join(" ")+'" fill="none" stroke="'+c+'" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>';
}
function chart(series,opts){
  var W=900,H=opts.h,L=52,R=10,T=10,B=22,all=[];
  series.forEach(function(s){all=all.concat(s.v)});
  var mn=opts.min!=null?opts.min:Math.min.apply(null,all),mx=opts.max!=null?opts.max:Math.max.apply(null,all),r=(mx-mn)||1,n=series[0].v.length,out="";
  for(var g=0;g<=4;g++){var y=T+(H-T-B)*g/4,val=mx-r*g/4;out+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+y+'" y2="'+y+'" stroke="var(--line)"/><text x="'+(L-6)+'" y="'+(y+4)+'" fill="var(--mute)" font-size="11" text-anchor="end">'+opts.fmt(val)+'</text>'}
  var ds=opts.dates;[0,Math.floor(n/2),n-1].forEach(function(i,k){out+='<text x="'+(L+(W-L-R)*i/(n-1))+'" y="'+(H-6)+'" fill="var(--mute)" font-size="11" text-anchor="'+(k==0?"start":k==2?"end":"middle")+'">'+esc(ds[i])+'</text>'});
  series.forEach(function(s){
    var p=s.v.map(function(v,i){return (L+(W-L-R)*i/(n-1)).toFixed(1)+","+(T+(H-T-B)*(1-(v-mn)/r)).toFixed(1)}).join(" ");
    if(s.area)out+='<polygon points="'+L+','+(T+(H-T-B)*(1-(0-mn)/r))+' '+p+' '+(W-R)+','+(T+(H-T-B)*(1-(0-mn)/r))+'" fill="'+s.color+'" opacity=".18"/>';
    out+='<polyline points="'+p+'" fill="none" stroke="'+s.color+'" stroke-width="'+(s.w||1.8)+'"'+(s.dash?' stroke-dasharray="5 4"':'')+'/>';
  });
  return '<svg class="chart" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+esc(opts.label)+'">'+out+'</svg>';
}
function dd(eq){var pk=eq[0];return eq.map(function(e){pk=Math.max(pk,e);return e/pk-1})}
var cards=DATA.cards;
function init(){
  var syms={},fams={};cards.forEach(function(c){syms[c.symbol]=1;fams[c.family]=1});
  Object.keys(syms).sort().forEach(function(s){$("fsym").insertAdjacentHTML("beforeend",'<option>'+esc(s)+'</option>')});
  Object.keys(fams).sort().forEach(function(s){$("ffam").insertAdjacentHTML("beforeend",'<option>'+esc(s)+'</option>')});
  var cs=DATA.costs?(" Costs: "+DATA.costs.fee_bps+" bps fee + "+DATA.costs.slippage_bps+" bps slippage per fill."):"";
  $("banner").textContent="SYNTHETIC DATA - every curve here comes from a seeded random generator, not a real market. A backtest is not a prediction."+cs;
  ["q","fsym","ffam","fsh","fdd","sort"].forEach(function(id){$(id).addEventListener("input",render)});
  $("dx").onclick=function(){$("dlg").close()};
  render();
  if(location.hash.length>1)detail(decodeURIComponent(location.hash.slice(1)));
}
function render(){
  var q=$("q").value.toLowerCase(),sy=$("fsym").value,fa=$("ffam").value,sh=parseFloat($("fsh").value),mdd=parseFloat($("fdd").value),so=$("sort").value;
  var list=cards.filter(function(c){
    if(sy&&c.symbol!==sy)return false;if(fa&&c.family!==fa)return false;
    if(!isNaN(sh)&&c.metrics.sharpe<sh)return false;
    if(!isNaN(mdd)&&c.metrics.max_drawdown*100>mdd)return false;
    if(q&&(c.title+" "+c.strategy+" "+c.family+" "+c.symbol).toLowerCase().indexOf(q)<0)return false;return true});
  list.sort(function(a,b){
    if(so==="name")return a.title.localeCompare(b.title)||a.symbol.localeCompare(b.symbol);
    if(so==="max_drawdown")return a.metrics.max_drawdown-b.metrics.max_drawdown;
    return b.metrics[so]-a.metrics[so]});
  $("count").textContent=list.length+" of "+cards.length+" strategies";
  var h="";
  list.forEach(function(c){var m=c.metrics;
    h+='<article class="card" tabindex="0" data-id="'+esc(c.id)+'"><div class="row"><h3>'+esc(c.title)+'</h3><span class="chip">'+esc(c.family)+'</span></div>'
     +'<div class="meta">'+esc(c.symbol)+' &middot; '+c.bars+' daily bars &middot; <span class="chip syn">synthetic</span></div>'
     +spark(c.eq)
     +'<div class="kv"><div><small>Return</small><b class="'+cls(m.total_return)+'">'+pct(m.total_return)+'</b></div>'
     +'<div><small>Sharpe</small><b>'+num(m.sharpe)+'</b></div>'
     +'<div><small>Max DD</small><b class="neg">-'+pct(m.max_drawdown)+'</b></div>'
     +'<div><small>Trades</small><b>'+m.trades+'</b></div></div>'
     +'<div class="meta" style="margin-top:8px">Buy &amp; hold '+pct(m.buy_hold_return)+'</div></article>'});
  $("grid").innerHTML=h||'<div class="empty">No strategies match these filters.</div>';
  [].forEach.call(document.querySelectorAll(".card"),function(el){
    var open=function(){detail(el.getAttribute("data-id"))};
    el.addEventListener("click",open);el.addEventListener("keydown",function(e){if(e.key==="Enter"||e.key===" "){e.preventDefault();open()}})});
}
function detail(id){
  var c=cards.filter(function(x){return x.id===id})[0];if(!c)return;var m=c.metrics;
  $("dt").textContent=c.title+" - "+c.symbol;
  $("dm").textContent=c.family+" | "+c.range[0]+" to "+c.range[1]+" | SYNTHETIC data ("+c.source+")";
  var rows=[["Total return",pct(m.total_return)],["Buy & hold (gross)",pct(m.buy_hold_return)],["CAGR",pct(m.cagr)],["Volatility (ann.)",pct(m.volatility)],
    ["Sharpe (rf=0)",num(m.sharpe)],["Sortino (rf=0)",num(m.sortino)],["Calmar",num(m.calmar)],["Max drawdown","-"+pct(m.max_drawdown)],["Ulcer index",pct(m.ulcer_index)],["Longest drawdown",m.max_drawdown_duration_bars+" bars"],
    ["Trades",m.trades],["Win rate",pct(m.win_rate,0)],["Profit factor",num(m.profit_factor)],["Exposure",pct(m.exposure,0)]];
  var t='<table>'+rows.map(function(r){return '<tr><th>'+esc(r[0])+'</th><td>'+esc(r[1])+'</td></tr>'}).join("")+'</table>';
  var ps=Object.keys(c.params).map(function(k){return '<tr><th>'+esc(k)+'</th><td>'+esc(c.params[k])+'</td></tr>'}).join("")||'<tr><td>no parameters</td></tr>';
  var tr=c.trades.slice(0,100).map(function(x){return '<tr><td>'+esc(x.side)+'</td><td>'+esc(x["in"])+'</td><td>'+esc(x.out)+'</td><td>'+x.pin+'</td><td>'+x.pout+'</td><td class="'+cls(x.pnl)+'">'+x.pnl+'</td><td>'+esc(x.why)+'</td></tr>'}).join("");
  var eqc=chart([{v:c.bh,color:"var(--bh)",dash:true,w:1.4},{v:c.eq,color:"var(--accent)"}],{h:260,dates:c.dates,fmt:function(v){return v.toFixed(2)+"x"},label:"Equity curve"});
  var ddc=chart([{v:dd(c.eq),color:"var(--neg)",area:true}],{h:150,dates:c.dates,min:Math.min(-0.01,Math.min.apply(null,dd(c.eq))),max:0,fmt:function(v){return (v*100).toFixed(0)+"%"},label:"Drawdown"});
  $("dbody").innerHTML='<div class="legend">Equity (start = 1.0)<i style="background:var(--accent)"></i>strategy<i style="background:var(--bh)"></i>buy &amp; hold (gross)</div>'+eqc
   +'<h4>Drawdown</h4>'+ddc+'<div class="cols"><div><h4>Metrics</h4>'+t+'</div><div><h4>Parameters</h4><table>'+ps+'</table><h4>About</h4><p class="meta">'+esc(c.description)+'</p></div></div>'
   +'<h4>Trades ('+c.trades_total+' total'+(c.trades_total>100?', first 100 shown':'')+')</h4><div style="overflow:auto"><table><tr><th>Side</th><th>Entry</th><th>Exit</th><th>In px</th><th>Out px</th><th>Net PnL</th><th>Exit reason</th></tr>'+(tr||'<tr><td colspan="7">no completed trades</td></tr>')+'</table></div>'
   +'<p class="meta" style="margin-top:14px">'+esc(DATA.footer)+'</p>';
  $("dlg").showModal();
}
init();
</script>
</body>
</html>
"""
