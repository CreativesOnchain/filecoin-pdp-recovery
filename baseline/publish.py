"""Build a standalone historical reviewer page and machine-readable results from verified observations."""
import json
from pathlib import Path
import recovery

root = Path(__file__).resolve().parent
rows = recovery.replay()
observations = []
for h in recovery.HEIGHTS:
    items = [v for v in rows if v["epoch"] == h]
    observations.append(dict(epoch=h,utc=items[0]["utc"],total=len(items),
                             rail_changed=sum(v["current_rail"]!=v["initial_rail"] for v in items),
                             advanced=sum(v["state"]=="advanced" for v in items),
                             unchanged_ids=[v["dataset"] for v in items if v["state"]=="unchanged"],
                             cases=items))
data = dict(chain_id=314, historical_only=True,
            sample="25 selected data sets at four providers. Compare each checkpoint with 1 December 2026.",
            limitations="No HTTP, settlement or event-level proof verdict. Not a population estimate.",
            observations=observations)
(root/"pilot.json").write_text(json.dumps(data, indent=2)+"\n",encoding="utf-8")

html="""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Filecoin PDP recovery checks · December 2026</title>
<style>
*{box-sizing:border-box}body{font:16px/1.5 system-ui,sans-serif;color:#173449;margin:0;border-top:6px solid #006c61}
main{max-width:1060px;margin:auto;padding:32px clamp(15px,4vw,40px) 48px}
h1,h2{letter-spacing:-.025em;margin:0 0 8px}h1{font-size:clamp(27px,4vw,43px);line-height:1.15}h2{font-size:21px}
header{display:flex;justify-content:space-between;flex-wrap:wrap;gap:9px;margin-bottom:32px}
header span{font:600 13px/1.6 ui-monospace,monospace;color:#00685a;letter-spacing:.06em}
nav{display:flex;gap:18px;font-size:14px}a{color:#14589a;text-underline-offset:3px}
p{max-width:79ch;margin:0 0 20px}article{padding:20px 0 16px;border-top:1px solid #cadae3}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;margin:12px 0 18px}
button{background:#eff5f7;border:1px solid #cedde4;color:inherit;border-radius:5px;padding:10px 14px;
text-align:left;cursor:pointer;font:600 15px/1.5 system-ui}button:hover{border-color:#08695c}
button[aria-pressed=true]{background:#14374e;color:white;border-color:#14374e}
button small{display:block;font-size:12px;font-weight:400}strong{color:#8c400e}
#summary{font-size:17px;margin-bottom:4px}#details,footer{color:#476073;font-size:14px}
.filters{display:flex;align-items:center;gap:18px;flex-wrap:wrap;font-size:14px;margin:14px 0}
select{font:inherit;min-height:34px;border-radius:4px;padding:3px 8px;background:white;color:inherit;margin-left:4px}
input{accent-color:#07665d}#count{margin-left:auto;color:#476073}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font:14px/1.4 system-ui;font-variant-numeric:tabular-nums;white-space:nowrap}
td,th{padding:11px 9px;text-align:right;border-bottom:1px solid #d5e1e5}td:first-child,th:first-child,td:last-child,th:last-child{text-align:left}th{background:#edf3f6}
tr.flag{background:#fff7ed}td:last-child{color:#00685a;font-weight:650}tr.flag td:last-child{color:#94400d}
footer{border-top:1px solid #d1dfe3;padding-top:22px}footer p{max-width:96ch}
@media(max-width:630px){.grid{grid-template-columns:repeat(2,1fr)}.filters{gap:9px}#count{margin-left:0}nav{margin-top:4px}header{margin-bottom:24px}td,th{padding:9px 6px}main{padding-top:20px}}
</style>
<main>
<header><span>FILECOIN MAINNET &nbsp; / &nbsp; DEC 2026</span>
<nav><a href="pilot.csv" download>CSV</a><a href="pilot.json" download>JSON</a><a href="README.md">Method</a><a href="SHA256SUMS">Checksums</a></nav></header>
<h1>Did existing data sets resume proving?</h1>
<p>This historical check compares 25 selected data sets at four providers with their December 1 records. An unchanged value warrants a closer look. An advancing value alone cannot confirm an accepted proof.</p>
<article><h2>Last-proven field by checkpoint</h2>
<div class="grid" id="tabs"></div><div aria-live="polite"><p id="summary"></p><p id="details"></p></div>
<div class="filters"><label>Provider <select id="provider"><option value="0">All four</option><option value="1">1</option><option value="2">2</option><option value="36">36 · Cello</option><option value="37">37 · Bass</option></select></label>
<label><input id="only" type="checkbox" checked> Show unchanged only</label><span id="count"></span></div>
<div class="scroll"><table><thead><tr><th>Data set</th><th>Provider</th><th>Rail IDs</th><th>Dec 1 last-proven</th><th>Selected last-proven</th><th>Field</th></tr></thead><tbody id="body"></tbody></table></div></article>
<footer><h2>How to interpret this check</h2>
<p>For Cello, data set 1493 advanced while 1477, 1492 and 1607 did not move between December 1 and 7. The <a href="https://github.com/filecoin-project/curio/issues/1714#issuecomment-7515038223">operator reported intervening</a> on those three. The December 13 records show that all five flagged values across both affected providers had since advanced.</p>
<p>Each date uses the same data set IDs. Nineteen came from a payment rail scan around a reported case and six came from public incident reports. This selection cannot estimate network failure rates. A live flag only shows that the data set exists outside cleanup. The record does not establish retrieval, payout or data loss.</p>
<p>Run <code>python recovery.py</code> to verify the packaged observations. See the <a href="proof851/README.md">evidence for data set 851</a> and the <a href="https://github.com/FilOzone/tpm-utils/issues/86">provider review</a>.</p></footer>
</main>
<script>
const series=__SERIES__;
let pos=3;
const el=id=>document.getElementById(id), fmt=x=>x.toLocaleString('en-US');
for(let i=1;i<series.length;i++){
 const item=series[i],b=document.createElement('button');
 b.innerHTML='Dec '+Number(item.utc.slice(8,10))+'<small>'+item.unchanged_ids.length+' unchanged out of 25</small>';
 b.onclick=()=>{pos=i;render()};el('tabs').append(b)
}
function render(){
 const item=series[pos],provider=Number(el('provider').value);
 Array.from(el('tabs').children).forEach((b,i)=>b.setAttribute('aria-pressed',String(pos===i+1)));
 const cases=item.cases.filter(r=>!provider||r.provider===provider);
 const selected=cases.filter(r=>!el('only').checked||r.state==='unchanged');
 const changed=cases.filter(r=>r.initial_rail!==r.current_rail).length;
 const stale=cases.filter(r=>r.state==='unchanged').length;
 el('summary').textContent=stale+' of '+cases.length+' last-proven values unchanged. '+changed+' of '+cases.length+' payment rail IDs changed.';
 el('details').textContent=item.utc+' UTC · Block '+fmt(item.epoch)+' · Compared with block 6,594,000';
 el('count').textContent=selected.length+' rows shown';
 el('body').innerHTML=selected.map(r=>'<tr class="'+(r.state==='unchanged'?'flag':'')+'">'+
 [r.dataset,r.provider,r.initial_rail===r.current_rail?r.current_rail:r.initial_rail+' → '+r.current_rail,fmt(r.initial_last),fmt(r.last),r.state].map(t=>'<td>'+t+'</td>').join('')+'</tr>').join('');
 if(!selected.length)el('body').innerHTML='<tr><td colspan="6">No unchanged values. Clear the checkbox to see all records.</td></tr>';
}
el('only').onchange=el('provider').onchange=render;render();
</script></html>"""
(root/"index.html").write_text(html.replace("__SERIES__",json.dumps(observations)),encoding="utf-8")
