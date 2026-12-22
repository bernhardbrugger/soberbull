"""The dashboard's CSS: the base sheet, the Minimal look and the layout rules (plain CSS, no script)."""

from __future__ import annotations

CSS = """
:root{color-scheme:dark light;--bg:#05080b;--panel:#0a1015;--panel2:#0e161d;--line:#1b2832;
--line2:#2a3d4b;--text:#d5e0e8;--muted:#6f8796;--accent:#2ee6d0;--accent-ink:#031512;
--ok:#3ddc84;--warn:#ffb000;--bad:#ff5d5d;--info:#5aa7ff;
--mono:"Cascadia Mono","JetBrains Mono","SF Mono",ui-monospace,Consolas,monospace}
@media (prefers-color-scheme:light){:root{--bg:#eef2f5;--panel:#ffffff;--panel2:#f6f9fb;
--line:#d3dde4;--line2:#b5c4cf;--text:#0f1c25;--muted:#586d7b;--accent:#007d70;--accent-ink:#ffffff;
--ok:#12803f;--warn:#a86400;--bad:#b3261e;--info:#1f5fae}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:13.5px/1.6 var(--mono);
font-variant-numeric:tabular-nums;min-height:100vh;
background-image:radial-gradient(900px 380px at 50% -140px,color-mix(in srgb,var(--accent) 11%,transparent),transparent),
linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px);
background-size:auto,48px 48px,48px 48px;background-position:0 0,-1px -1px,-1px -1px;
background-attachment:fixed}
a{color:var(--accent);text-decoration:none;border-bottom:1px dotted var(--line2)}
a:hover{border-bottom-color:var(--accent)}
a:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid var(--accent);
outline-offset:3px}
header{position:sticky;top:0;z-index:5;border-bottom:1px solid var(--line);
background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(10px)}
.bar{max-width:1120px;margin:0 auto;padding:0 20px;display:flex;gap:28px;align-items:center;
flex-wrap:wrap;min-height:50px}
.brand{font:700 15px/1 var(--mono);letter-spacing:.32em;color:var(--text)}
.brand span{color:var(--accent)}
nav{display:flex;gap:0;flex:1;align-self:stretch}
nav a{display:flex;align-items:center;color:var(--muted);border:0;padding:0 16px;
font-size:11.5px;letter-spacing:.14em;text-transform:uppercase;border-bottom:2px solid transparent}
nav a:hover{color:var(--text)}
nav a.on{color:var(--accent);border-bottom-color:var(--accent);
background:linear-gradient(transparent,color-mix(in srgb,var(--accent) 8%,transparent))}
.local{font-size:11px;letter-spacing:.08em;color:var(--muted);display:flex;align-items:center;gap:8px}
.local::before{content:"";width:6px;height:6px;border-radius:50%;background:var(--ok);
box-shadow:0 0 8px var(--ok);animation:pulse 2.4s ease-in-out infinite}
@keyframes pulse{50%{opacity:.35}}
@media (prefers-reduced-motion:reduce){.local::before{animation:none}}
main{max-width:1120px;margin:0 auto;padding:34px 20px 70px}
h1{font:600 20px/1.2 var(--mono);letter-spacing:.14em;text-transform:uppercase;margin:0 0 6px}
h1::before{content:"// ";color:var(--accent)}
h2{font:600 11.5px/1.3 var(--mono);letter-spacing:.2em;text-transform:uppercase;color:var(--muted);
margin:36px 0 12px;display:flex;align-items:center;gap:12px}
h2::after{content:"";flex:1;height:1px;background:var(--line)}
.sub{color:var(--muted);margin:0 0 26px;max-width:760px}
.f .sub{margin:0;align-self:center;flex:1;min-width:240px}
.kpis{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));margin:0 0 22px}
.kpi{position:relative;background:linear-gradient(var(--panel2),var(--panel));
border:1px solid var(--line);border-radius:2px;padding:14px 18px 14px 20px;overflow:hidden}
.kpi::after{content:"";position:absolute;left:0;top:0;bottom:0;width:2px;background:var(--accent)}
.kpi.warn::after{background:var(--warn)}.kpi.bad::after{background:var(--bad)}
.kpi h3{margin:0 0 10px;font-size:10.5px;font-weight:600;text-transform:uppercase;
letter-spacing:.18em;color:var(--muted)}
.kpi .num{font:300 38px/1 var(--mono);letter-spacing:-.03em}
.kpi.warn .num{color:var(--warn)}.kpi.bad .num{color:var(--bad)}
.kpi .unit{font-size:13px;color:var(--muted);margin-left:5px;letter-spacing:0}
.kpi p{margin:8px 0 0;color:var(--muted);font-size:12px}
.split{display:grid;gap:16px;grid-template-columns:minmax(0,2fr) minmax(0,1fr);align-items:start}
@media (max-width:880px){.split{grid-template-columns:minmax(0,1fr)}}
.split h2:first-child{margin-top:0}
.spark{width:112px;height:26px;display:block}
.spark polyline{fill:none;stroke-width:1.5;vector-effect:non-scaling-stroke;stroke-linejoin:round}
.spark.up polyline{stroke:var(--ok)}.spark.down polyline{stroke:var(--bad)}
.spark.flat polyline{stroke:var(--accent)}.spark.flat .fill{fill:var(--accent)}
.spark .fill{stroke:none;opacity:.13}.spark.up .fill{fill:var(--ok)}.spark.down .fill{fill:var(--bad)}
.tiles{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(210px,1fr))}
.tile{display:block;border:1px solid var(--line);padding:13px 16px;border-radius:2px;
background:var(--panel);color:var(--text);transition:border-color .15s,background .15s}
.tile:hover{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 6%,var(--panel))}
.tile b{display:block;letter-spacing:.16em;text-transform:uppercase;font-size:11px;
color:var(--accent);margin-bottom:4px}
.tile span{color:var(--muted);font-size:12px}
.list{margin:0;padding:0;list-style:none}
.list li{padding:9px 0;border-bottom:1px solid var(--line)}
.list li:last-child{border-bottom:0}
.tiles+.sub{margin-top:24px}
.src-grid.ask{grid-template-columns:repeat(auto-fit,minmax(290px,1fr));margin-bottom:8px}
.src-grid.one{grid-template-columns:minmax(0,1fr)}
.askform{display:grid;gap:10px;margin-top:10px}.askform input,.askform select{width:100%}
.askform button{justify-self:start}
#result{scroll-margin-top:120px;margin-top:8px}
.news{list-style:none;margin:6px 0 0;padding:0}
.news li{padding:9px 0;border-bottom:1px solid var(--line)}.news li:last-child{border-bottom:0}
.meta{font-family:var(--mono);color:var(--muted);font-size:11.5px;margin-top:3px}
.tape{position:relative;overflow:hidden;white-space:nowrap;border-top:1px solid var(--line);
font-size:11.5px;letter-spacing:.04em;color:var(--muted)}
.tape::before,.tape::after{content:"";position:absolute;top:0;bottom:0;width:70px;z-index:1;
pointer-events:none}
.tape::before{left:0;background:linear-gradient(90deg,var(--bg),transparent)}
.tape::after{right:0;background:linear-gradient(270deg,var(--bg),transparent)}
.tape-track{display:inline-flex;padding:6px 0}
.tape-set{display:inline-flex;gap:38px;padding-right:38px}
.tape .q b{color:var(--text);margin-right:8px;letter-spacing:.08em}
.tape i{font-style:normal;margin-left:2px}.tape i.up{color:var(--ok)}.tape i.down{color:var(--bad)}
header::after{content:"";position:absolute;left:0;bottom:-1px;height:1px;width:28%;opacity:0;
background:linear-gradient(90deg,transparent,var(--accent),transparent)}
.src,.kpi,.tile{transition:border-color .2s,transform .2s,background .2s}
.src:hover,.kpi:hover{border-color:var(--line2);transform:translateY(-1px)}
tbody tr,tr{transition:background .15s}
html{scroll-behavior:smooth}
@view-transition{navigation:auto}
header{view-transition-name:site-header}
@media (prefers-reduced-motion:no-preference){
@keyframes tape{to{transform:translateX(-50%)}}
.tape-track{animation:tape 55s linear infinite}.tape:hover .tape-track{animation-play-state:paused}
@keyframes glow{0%{left:0;opacity:0}10%,90%{opacity:.9}100%{left:72%;opacity:0}}
header::after{animation:glow 7s ease-in-out infinite}
@keyframes reveal{from{clip-path:inset(0 100% 0 0)}}
.spark{animation:reveal 1.1s cubic-bezier(.3,.6,.2,1) both}
tr:nth-child(3) .spark{animation-delay:.08s}tr:nth-child(4) .spark{animation-delay:.16s}
tr:nth-child(5) .spark{animation-delay:.24s}tr:nth-child(6) .spark{animation-delay:.32s}
tr:nth-child(7) .spark{animation-delay:.4s}tr:nth-child(8) .spark{animation-delay:.48s}}
@media (prefers-reduced-motion:reduce){
.tape{white-space:normal}.tape-set[aria-hidden]{display:none}.tape-set{flex-wrap:wrap;padding:6px 20px}
html{scroll-behavior:auto}
.src,.kpi,.tile,tbody tr,button,.skip{transition:none!important}
.src:hover,.kpi:hover,.tile:hover{transform:none!important}
::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation:none!important}}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}
.chips .chip{color:var(--text);border-color:var(--line2);font-size:11.5px}
.formgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;align-items:end}
.grp{font-weight:600;margin:18px 0 6px;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.06em}
.formgrid input,.formgrid select,.formgrid textarea{width:100%}
.formgrid textarea{min-height:84px;font:inherit;padding:8px 10px;resize:vertical}
.formgrid .wide{grid-column:1/-1}
.list li .mono{float:right}
.src-grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(330px,1fr))}
.src{position:relative;border:1px solid var(--line);background:linear-gradient(var(--panel2),var(--panel));
border-radius:2px;padding:14px 16px 14px 20px}
.src::before{content:"";position:absolute;left:0;top:0;bottom:0;width:2px;background:var(--ok)}
.src.todo::before{background:var(--warn)}
.src .head{display:flex;justify-content:space-between;gap:10px;align-items:flex-start;margin-bottom:6px}
.src h4{margin:0;font:600 13.5px var(--mono);letter-spacing:.04em}
.src p{margin:6px 0;color:var(--muted);font-size:12.5px}
.src p.hint{margin:8px 0 10px}
.src .f{margin:8px 0 4px}.src .f label{flex:1;min-width:150px}.src .f input{width:100%}
.src form+form{margin-top:6px;display:block}.src details{margin:6px 0 10px}
.count{letter-spacing:.06em;text-transform:none;font-weight:400;color:var(--muted)}
.list .mono{color:var(--muted)}
@media (prefers-reduced-motion:no-preference){
@keyframes rise{from{opacity:0;transform:translateY(8px)}}
.kpi,.tile,.card,table,.note{animation:rise .55s cubic-bezier(.2,.7,.2,1) both}
.kpi:nth-child(2),.tile:nth-child(2){animation-delay:.06s}
.kpi:nth-child(3),.tile:nth-child(3){animation-delay:.12s}
.kpi:nth-child(4),.tile:nth-child(4){animation-delay:.18s}}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(250px,1fr))}
.card{position:relative;background:linear-gradient(var(--panel2),var(--panel));
border:1px solid var(--line);border-radius:2px;padding:16px 18px}
.card::before,.card::after{content:"";position:absolute;width:9px;height:9px;
border:1px solid var(--accent);opacity:.8}
.card::before{top:-1px;left:-1px;border-right:0;border-bottom:0}
.card::after{right:-1px;bottom:-1px;border-left:0;border-top:0}
.card h3{margin:0 0 8px;font-size:11px;font-weight:600;text-transform:uppercase;
letter-spacing:.18em;color:var(--muted)}
.big{font:300 34px/1.1 var(--mono);color:var(--accent);letter-spacing:-.02em;
text-shadow:0 0 22px color-mix(in srgb,var(--accent) 35%,transparent)}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);
border-radius:2px;font-size:12.5px}
th,td{text-align:left;padding:9px 14px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:10.5px;text-transform:uppercase;letter-spacing:.16em;color:var(--muted);
font-weight:600;background:var(--panel2)}
tbody tr:hover td,tr:hover>td{background:color-mix(in srgb,var(--accent) 5%,transparent)}
tr:last-child td{border-bottom:0}
code,pre,.mono{font-family:var(--mono);font-size:12.5px}
code{color:var(--accent)}
pre{background:var(--panel);border:1px solid var(--line);border-left:2px solid var(--accent);
border-radius:2px;padding:16px 18px;overflow:auto;white-space:pre-wrap;word-break:break-word;
line-height:1.7}
.chip{display:inline-block;font:600 10.5px var(--mono);letter-spacing:.1em;text-transform:uppercase;
padding:1px 8px;border-radius:2px;border:1px solid var(--line2);color:var(--muted)}
.ok{color:var(--ok);border-color:color-mix(in srgb,var(--ok) 55%,transparent);
background:color-mix(in srgb,var(--ok) 10%,transparent)}
.bad{color:var(--warn);border-color:color-mix(in srgb,var(--warn) 55%,transparent);
background:color-mix(in srgb,var(--warn) 10%,transparent)}
.exp{color:var(--info);border-color:color-mix(in srgb,var(--info) 55%,transparent);
background:color-mix(in srgb,var(--info) 10%,transparent)}
form{display:inline}
.f{display:flex;gap:10px;flex-wrap:wrap;align-items:end;margin:10px 0}
label{display:flex;flex-direction:column;font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;
color:var(--muted);gap:5px}
input,select{background:var(--bg);color:var(--text);border:1px solid var(--line2);
border-radius:2px;padding:8px 10px;font:13px var(--mono);letter-spacing:0;text-transform:none;
min-width:0}
input:focus,select:focus{outline:0;border-color:var(--accent);
box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 18%,transparent)}
button{background:transparent;color:var(--accent);border:1px solid var(--accent);border-radius:2px;
padding:8px 16px;font:600 11px var(--mono);letter-spacing:.16em;text-transform:uppercase;cursor:pointer;
transition:background .15s,color .15s,box-shadow .15s}
button:hover{background:var(--accent);color:var(--accent-ink);
box-shadow:0 0 18px color-mix(in srgb,var(--accent) 40%,transparent)}
button.ghost{color:var(--muted);border-color:var(--line2)}
button.ghost:hover{background:var(--panel2);color:var(--text);box-shadow:none;border-color:var(--text)}
details summary{cursor:pointer;color:var(--muted);letter-spacing:.06em}
details summary:hover{color:var(--accent)}
.note{border:1px solid var(--line);border-left:2px solid var(--info);background:var(--panel);
border-radius:2px;padding:11px 16px;margin:12px 0}
.note.err{border-left-color:var(--bad)}.note.good{border-left-color:var(--ok)}
footer{max-width:1120px;margin:0 auto;padding:0 20px 44px;color:var(--muted);font-size:11px;
letter-spacing:.06em}
::selection{background:var(--accent);color:var(--accent-ink)}
"""

APPLE_CSS = """
:root{color-scheme:light dark;--bg:#f5f5f7;--panel:#fff;--panel2:#fff;--line:rgba(0,0,0,.08);
--line2:rgba(0,0,0,.16);--text:#1d1d1f;--muted:#6e6e73;--accent:#0071e3;--accent-ink:#fff;
--ok:#1e8e3e;--bad:#d93025;--warn:#b25400;--info:#0071e3;
--shadow:0 1px 2px rgba(0,0,0,.04),0 10px 30px rgba(0,0,0,.05);
--mono:-apple-system,BlinkMacSystemFont,"SF Pro Text","SF Pro Display","Segoe UI Variable Text",
"Segoe UI",system-ui,sans-serif;--code:ui-monospace,"SF Mono",SFMono-Regular,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#000;--panel:#1c1c1e;--panel2:#1c1c1e;
--line:rgba(255,255,255,.1);--line2:rgba(255,255,255,.2);--text:#f5f5f7;--muted:#98989d;
--accent:#2997ff;--accent-ink:#fff;--ok:#30d158;--bad:#ff453a;--warn:#ff9f0a;--info:#2997ff;
--shadow:0 0 0 1px rgba(255,255,255,.08)}}
body{background:var(--bg);background-image:none;font:400 15px/1.5 var(--mono);letter-spacing:-.01em;
-webkit-font-smoothing:antialiased}
a{color:var(--accent);border-bottom:0}a:hover{text-decoration:underline;border-bottom:0}
::selection{background:color-mix(in srgb,var(--accent) 30%,transparent);color:inherit}
header{background:color-mix(in srgb,var(--bg) 72%,transparent);
backdrop-filter:saturate(180%) blur(22px);border-bottom:1px solid var(--line)}
header::after{display:none}
.bar{max-width:1080px;min-height:56px;gap:18px;padding:0 24px}
.brand{font:600 17px/1 var(--mono);letter-spacing:-.02em;text-transform:lowercase}
.brand span{color:var(--text);font-weight:400}
.brand .logo{width:24px;height:24px;margin:-6px 7px -6px 0;vertical-align:middle}
nav{align-self:center;flex:1;justify-content:center;gap:2px;flex-wrap:wrap}
nav a{padding:6px 9px;border-radius:980px;border-bottom:0;font:500 13.5px var(--mono);
letter-spacing:0;text-transform:none;color:var(--muted);background-image:none}
nav a:hover{color:var(--text);background:color-mix(in srgb,var(--text) 6%,transparent)}
nav a.on{color:var(--text);background:color-mix(in srgb,var(--text) 9%,transparent);
background-image:none}
.local{font-size:12px;letter-spacing:0}.local::before{box-shadow:none;animation:none}
.tape{border-top:1px solid var(--line);font-size:12.5px}
main{max-width:1080px;padding:52px 24px 100px}
h1{font:700 40px/1.1 var(--mono);letter-spacing:-.035em;text-transform:none;margin:0 0 10px}
h1::before{content:none}
h2{font:600 22px/1.25 var(--mono);letter-spacing:-.02em;text-transform:none;color:var(--text);
margin:52px 0 16px;display:block}
h2::after{display:none}.split h2:first-child{margin-top:0}
.sub{font-size:17px;color:var(--muted);max-width:660px;margin:0 0 38px;line-height:1.45}
.count{font-size:14px;color:var(--muted);font-weight:400;letter-spacing:0}
.card,.kpi,.src,.tile,.note,.out,table,pre{background:var(--panel);border:0;border-radius:20px;
box-shadow:var(--shadow)}
.card::before,.card::after,.kpi::after,.src::before{display:none}
.kpis,.src-grid,.tiles,.grid{gap:16px}
.kpi{padding:22px 24px;overflow:visible}
.kpi h3{font:500 13px var(--mono);letter-spacing:0;text-transform:none;color:var(--muted);
margin:0 0 16px}
.kpi .num{font:600 44px/1 var(--mono);letter-spacing:-.04em;text-shadow:none}
.kpi.warn .num{color:var(--warn)}.kpi.bad .num{color:var(--bad)}
.kpi .unit{font-size:16px;font-weight:400;letter-spacing:0;margin-left:6px}
.kpi p{font-size:13px;margin:10px 0 0}
.src{padding:20px 22px}
.src.todo{box-shadow:var(--shadow),inset 0 0 0 1.5px color-mix(in srgb,var(--warn) 55%,transparent)}
.src h4{font:600 16px var(--mono);letter-spacing:-.01em}
.src p,.src p.hint{font-size:14px}
.tile{padding:20px 22px}
.tile b{font:600 17px var(--mono);letter-spacing:-.015em;text-transform:none;color:var(--text);
margin-bottom:6px}
.tile span{font-size:14px}.tile:hover{transform:translateY(-2px);background:var(--panel);
box-shadow:var(--shadow)}
.note{padding:15px 20px;margin:14px 0}.note.err{background:color-mix(in srgb,var(--bad) 9%,var(--panel))}
.note.good{background:color-mix(in srgb,var(--ok) 9%,var(--panel))}
table{border-collapse:separate;border-spacing:0;overflow:hidden;font-size:14px}
th{background:transparent;font:500 12px var(--mono);letter-spacing:0;text-transform:none;
color:var(--muted);padding:15px 20px 12px;border-bottom:1px solid var(--line)}
td{padding:15px 20px;border-bottom:1px solid var(--line)}tr:last-child td{border-bottom:0}
tbody tr:hover td,tr:hover>td{background:color-mix(in srgb,var(--text) 3%,transparent)}
.chip{border:0;border-radius:980px;padding:2px 10px;font:500 12px var(--mono);letter-spacing:0;
text-transform:none;background:color-mix(in srgb,var(--text) 7%,transparent);color:var(--muted)}
.ok{background:color-mix(in srgb,var(--ok) 15%,transparent);color:var(--ok)}
.bad{background:color-mix(in srgb,var(--bad) 14%,transparent);color:var(--bad)}
.exp{background:color-mix(in srgb,var(--info) 14%,transparent);color:var(--info)}
.chips .chip{color:var(--text);font-size:12.5px}
button{background:var(--accent);color:var(--accent-ink);border:0;border-radius:980px;padding:9px 18px;
font:500 14px var(--mono);letter-spacing:0;text-transform:none;box-shadow:none}
button:hover{background:var(--accent);filter:brightness(1.1);color:var(--accent-ink);box-shadow:none}
button.ghost{background:color-mix(in srgb,var(--text) 8%,transparent);color:var(--text)}
button.ghost:hover{background:color-mix(in srgb,var(--text) 13%,transparent);
color:var(--text);filter:none;border:0}
button[disabled]{opacity:.35;cursor:default}
input,select{background:color-mix(in srgb,var(--text) 5%,transparent);border:1px solid transparent;
border-radius:12px;padding:10px 13px;font:400 15px var(--mono);letter-spacing:0;color:var(--text)}
input:focus,select:focus{border-color:var(--accent);
box-shadow:0 0 0 4px color-mix(in srgb,var(--accent) 22%,transparent)}
label{font:500 12px var(--mono);letter-spacing:0;text-transform:none;color:var(--muted)}
details summary{color:var(--accent)}details summary:hover{color:var(--accent);text-decoration:underline}
code{background:color-mix(in srgb,var(--text) 7%,transparent);color:var(--text);padding:1px 6px;
border-radius:6px;font-family:var(--code)}
pre,.mono{font-family:inherit}pre{padding:18px 22px;font:13.5px/1.65 var(--code);border-left:0}
.mono{font-size:inherit;font-variant-numeric:tabular-nums}
.list li{border-bottom:1px solid var(--line)}.meta{font-family:inherit;font-size:12.5px}
.spark .fill{opacity:.1}
footer{max-width:1080px;font-size:12px;letter-spacing:0;padding:0 24px 56px}
.skin{margin:10px 0 0;display:flex;align-items:center;gap:8px;font-size:12px}
.skin button{padding:4px 12px;font-size:12px}
"""

# Density comes after the look so it wins.
LAYOUT_CSS = """
html,body{overflow-x:clip}
.tape{contain:paint}.tape-track{will-change:transform}
.tape.still .tape-track{display:flex;animation:none;width:100%}
.tape.still .tape-set{width:100%;justify-content:space-between;padding-right:0;gap:12px}
.layout{position:relative;font-size:12px}
.layout summary{cursor:pointer;list-style:none;color:var(--muted);padding:6px 4px;border:0}
.layout summary::-webkit-details-marker{display:none}
.layout summary::after{content:" \\25BE"}
.layout[open] summary{color:var(--text)}
.layout form{position:absolute;right:0;top:100%;z-index:9;min-width:230px;padding:14px 16px;
display:grid;grid-template-columns:auto 1fr;gap:10px 14px;align-items:center;
background:var(--panel);border:1px solid var(--line2);border-radius:12px;
box-shadow:0 12px 36px rgba(0,0,0,.28)}
.layout label{margin:0}.layout select{padding:5px 8px;font-size:12.5px;border-radius:8px}
.layout button{grid-column:1/-1;justify-self:end;padding:6px 16px;font-size:12.5px}
.d-compact main{padding:26px 22px 56px}
.d-compact h1{font-size:26px;margin:0 0 4px}
.d-compact h2{font-size:15px;margin:24px 0 9px}
.d-compact .sub{font-size:13.5px;margin:0 0 14px}
.d-compact .kpi{padding:11px 15px}.d-compact .kpi .num{font-size:26px}
.d-compact .kpi h3{margin-bottom:6px}
.d-compact td{padding:6px 12px}.d-compact th{padding:8px 12px 6px}
.d-compact .src,.d-compact .tile,.d-compact .note{padding:10px 14px}
.d-compact .list li{padding:5px 0}.d-compact .news li{padding:6px 0}
.status{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;font-size:13px;
color:var(--muted);margin:0 0 6px}.status b{color:var(--text);font-weight:600}
.ctx{width:100%}.ctx td{padding-top:6px;padding-bottom:6px}
.num-r{text-align:right;font-variant-numeric:tabular-nums}
.muted{color:var(--muted)}
.kpi.ok .num{color:var(--ok)}
.kpis.five{grid-template-columns:repeat(5,minmax(0,1fr))}
.kpis.five .kpi{padding:16px 16px}.kpis.five .kpi .num{font-size:32px}.kpis.five .kpi h3{margin-bottom:10px}
@media (max-width:980px){.kpis.five{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}}
.shares{list-style:none;margin:0;padding:0;display:grid;gap:14px}
.shares li{display:grid;grid-template-columns:minmax(84px,max-content) 1fr;gap:6px 16px;align-items:center}
.shares .sn{display:flex;align-items:center;gap:8px;font-weight:600;text-decoration:none}.shares .sn i{width:10px;height:10px;border-radius:50%;flex:none}
.shares .sr{display:grid;grid-template-columns:minmax(0,1fr) 3.2em 6.5em;align-items:center;gap:8px;margin:2px 0}
.shares .sbar{height:12px;border-radius:6px;background:var(--line);overflow:hidden}.shares .sbar i{display:block;height:100%;border-radius:6px;background:var(--accent)}
.shares .sr+.sr .sbar i{background:color-mix(in srgb,var(--accent) 45%,var(--line))}.shares .sr.hot .sbar i{background:var(--warn)}
.tablewrap+.kpis{margin-top:20px}
.hits+.updaterow{margin-top:16px}
.needs{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:6px}.needs li{display:grid;grid-template-columns:1.4em minmax(0,1fr);gap:0 6px;align-items:baseline}.needs .what{overflow-wrap:anywhere}
.needs .mark{text-align:center;color:var(--muted)}.needs .done .mark{color:var(--ok)}.needs .done{color:var(--muted)}
.timeline{list-style:none;margin:6px 0 0;padding:0 0 0 18px;border-left:2px solid var(--line)}
.timeline li{position:relative;padding:0 0 18px 14px}.timeline li::before{content:"";position:absolute;left:-25px;top:6px;width:10px;height:10px;border-radius:50%;background:var(--accent);border:2px solid var(--bg)}
.timeline .tlhead{display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:13px;color:var(--muted)}.timeline time{font-variant-numeric:tabular-nums;font-weight:600;color:var(--text)}
.formgrid#note+.sub,.timeline+.sub{margin-top:14px}
.timeline .tlbody{margin:4px 0 0;overflow-wrap:anywhere}
.shares+.sub{margin-top:18px}
.shares b{text-align:right;font-variant-numeric:tabular-nums}.shares small{color:var(--muted);font-size:12px}
@media (max-width:520px){.shares li{grid-template-columns:1fr}}
.lead{list-style:none;margin:0;padding:0}.lead li{padding:9px 0;font-size:16px;line-height:1.45;border-bottom:1px solid var(--line)}.lead li:last-child{border-bottom:0}
.lead-card{background:var(--panel);border-radius:20px;padding:6px 24px;margin:10px 0 4px}
.mini{display:inline-block;width:54px;height:7px;border-radius:4px;background:var(--line);vertical-align:middle;margin-right:8px;overflow:hidden}.mini i{display:block;height:100%;background:var(--accent)}.mini.hot i{background:var(--warn)}
.flags .chip{margin-right:4px;margin-bottom:3px;display:inline-block}
td.flags{white-space:normal;min-width:11em}
.corr th,.corr td{padding:7px 12px;text-align:center;font-size:13px}
.pos{color:var(--ok)}.neg{color:var(--bad)}
.chartbox{background:var(--panel);border-radius:20px;padding:10px 10px 4px;margin:8px 0 6px;overflow:hidden}.chart{width:100%;height:auto;display:block}
.lg{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle;background:var(--muted)}.lg.line{background:var(--text)}
.lg.dash{background:repeating-linear-gradient(90deg,var(--muted) 0 4px,transparent 4px 7px)}
.tablewrap{overflow-x:auto;border-radius:20px}
.wl{width:100%}.wl td,.wl th{white-space:nowrap;padding-left:12px;padding-right:12px}
.wl td.wrap,.wl th.wrap{white-space:normal;min-width:118px}
.wl td.flags{white-space:normal;min-width:11em;max-width:20em}
.wl td:first-child,.wl th:first-child{padding-left:20px}
.wl .spark{width:92px;min-width:92px}
.two{display:grid;gap:8px 36px;grid-template-columns:minmax(0,1fr) minmax(0,1fr);align-items:start}
@media (max-width:880px){.two{grid-template-columns:minmax(0,1fr)}}
.two h2:first-child{margin-top:34px}
.heat{position:relative;width:100%;aspect-ratio:16/9;min-height:300px;container-type:size;
border-radius:16px;overflow:hidden;background:var(--panel)}
.heat a.tile{text-decoration:none;color:inherit;position:absolute;box-sizing:border-box;border:2px solid var(--panel);
border-radius:0;padding:0;text-align:left;color:var(--text);cursor:pointer;overflow:hidden;
box-shadow:none;transform:none;background-image:none}
.heat button.tile:hover{filter:brightness(1.12)}
.heat .tile .sym{position:absolute;left:10px;top:8px;font:600 clamp(12px,14cqmin,34px)/1 var(--mono);
letter-spacing:0;text-transform:none}
.heat .tile .chg{position:absolute;left:10px;top:calc(8px + clamp(12px,14cqmin,34px) + 6px);
font:500 clamp(11px,8cqmin,18px)/1 var(--mono)}
.heat .tile .meta{position:absolute;left:10px;bottom:8px;font:400 clamp(10px,6cqmin,12px)/1 var(--mono);
color:var(--muted)}
.heat .tile .spark{position:absolute;left:0;right:0;bottom:24px;width:100%;height:30%;opacity:.5}
.heat .tile .spark polyline{stroke:var(--text);stroke-width:1.2;fill:none}
.heat .tile .spark .fill{display:none}
.src:target{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 28%,transparent)}
label.check{flex-direction:row;align-items:center;gap:8px;text-transform:none;letter-spacing:0;
font-size:13px;color:var(--text)}
label.check input{width:auto;accent-color:var(--accent)}
.jobs{display:grid;gap:10px;margin:0 0 8px}
.job{border:1px solid var(--line);border-radius:12px;padding:12px 16px;background:var(--panel)}
.job.fetching{border-color:var(--accent);
box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--accent) 35%,transparent)}
.job .head{display:flex;justify-content:space-between;gap:10px;align-items:center}
.job ul{margin:6px 0 0;padding-left:18px;color:var(--muted);font-size:12.5px}
.skip{position:fixed;left:12px;top:-80px;z-index:20;padding:9px 14px;border-radius:10px;
background:var(--accent);color:var(--accent-ink);transition:top .15s}
.skip:focus{top:12px}
@media (max-width:720px){
header{position:static}
.bar{gap:8px 12px;padding:0 14px}.brand{margin:14px 0}
nav{order:3;flex:1 1 100%;flex-wrap:nowrap;justify-content:flex-start;overflow-x:auto;
scroll-snap-type:x proximity;
padding-bottom:5px;-webkit-overflow-scrolling:touch}
nav a{flex:0 0 auto;min-height:44px;padding:9px 13px;scroll-snap-align:start}
.layout form{position:fixed;left:14px;right:14px;top:auto;min-width:0}
.formgrid{grid-template-columns:minmax(0,1fr)}.f{align-items:stretch}
input,select,button{min-height:44px}
.tablewrap .wl th:first-child,.tablewrap .wl td:first-child{position:sticky;left:0;z-index:2;
background:var(--panel)}
}
.kv li{display:flex;justify-content:space-between;gap:16px;align-items:baseline}
.kv li>span{text-align:right}
.own{margin:6px 0;padding:6px 16px;border-left:3px solid var(--line);font-size:16px;line-height:1.5}
.term{border-bottom:1px dotted var(--muted);cursor:help;position:relative}
.term:focus{outline:2px solid var(--accent);outline-offset:2px;border-radius:2px}
.term:hover::after,.term:focus::after{content:attr(data-tip);position:absolute;left:0;top:100%;
z-index:30;width:max-content;max-width:min(300px,80vw);margin-top:6px;padding:9px 12px;
background:var(--panel);color:var(--text);border:1px solid var(--line2);border-radius:12px;
box-shadow:0 8px 24px rgba(0,0,0,.25);font:400 13px/1.45 var(--mono);letter-spacing:0;
text-transform:none;white-space:normal;text-align:left}
footer a{color:inherit}
.glance{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px;margin:12px 0 6px}
.gcard{background:var(--panel);border-radius:18px;padding:14px 16px 12px;border-left:5px solid var(--line2)}
.gcard.look{border-left-color:var(--bad,#d93025)}.gcard.check{border-left-color:#e8a317}
.gcard.fine{border-left-color:var(--ok,#1e8e3e)}
.ghead{display:flex;justify-content:space-between;align-items:center;gap:8px}
.ghead b{font-size:18px}.ghead a{border:0;color:inherit}
.gpill{font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;padding:3px 9px;
border-radius:999px;background:var(--panel2);color:var(--text)}
.gpill.look{background:rgba(217,48,37,.16);color:var(--bad,#d93025)}
.gpill.check{background:rgba(232,163,23,.18);color:#b87a00}
.gpill.fine{background:rgba(30,142,62,.16);color:var(--ok,#1e8e3e)}
.gnum{font-size:15px;margin:6px 0 4px;font-variant-numeric:tabular-nums}
.greasons{margin:0;padding-left:18px;font-size:14px;line-height:1.45}
.greasons li{margin:2px 0}.gwhy{display:inline-block;margin-top:8px;font-size:13px}
.ahead .when{display:inline-block;min-width:92px;font-weight:600}
.ctxgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px;margin:6px 0 10px}
.ctxcard{background:var(--panel);border-radius:16px;padding:12px 14px}
.clabel{font-size:13px;color:var(--muted);line-height:1.3;min-height:34px}
.cval{font-size:24px;font-weight:600;font-variant-numeric:tabular-nums;margin:4px 0 2px}
.cchg{font-size:13px;color:var(--muted);margin-bottom:6px;min-height:18px}
.chat{margin:8px 0 14px}.msg{border-radius:16px;padding:10px 16px;margin:10px 0;background:var(--panel)}
.msg.you{background:var(--panel2);margin-right:15%}.msg.ai{border-left:4px solid var(--accent);margin-left:6%}
.msg p{margin:6px 0}.proposal{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:10px 0;
padding:10px 14px;border:1px dashed var(--line2);border-radius:14px}
.proposal a.button{border:0}.scope{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:6px 18px}
label.check{display:flex;gap:8px;align-items:center;font-size:14px}fieldset{border:1px solid var(--line);
border-radius:14px;margin:10px 0;padding:10px 14px}legend{font-size:13px;color:var(--muted);padding:0 6px}
form.inline{display:inline-block;margin:10px 0}.askform.wide{display:block}
.updaterow{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:2px 0 6px}
.updaterow form{display:inline-block;margin:0}
.chgs{display:grid;gap:14px;margin:10px 0}
.chg{background:var(--panel);border-radius:18px;padding:12px 18px 6px;border-left:5px solid var(--line2)}
.chg.look{border-left-color:var(--bad,#d93025)}.chg.check{border-left-color:#e8a317}
.chg.fine{border-left-color:var(--ok,#1e8e3e)}
.chead{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.chead b{font-size:18px}
.chead a{border:0;color:inherit}.crows{list-style:none;margin:6px 0 0;padding:0}
.crow{display:grid;grid-template-columns:92px 1fr auto;gap:14px;align-items:start;padding:10px 0;
border-top:1px solid var(--line)}.crow.info{opacity:.86}
.ckind{font-size:12px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);
padding-top:3px}.crow.attention .ckind{color:var(--bad,#d93025)}
.ctitle{font-weight:600}.cdetail{color:var(--muted);font-size:14px;line-height:1.45}
.cact{display:flex;flex-direction:column;gap:4px;align-items:flex-end;font-size:13px}
@media (max-width:720px){.crow{grid-template-columns:1fr}.cact{flex-direction:row;align-items:flex-start}}
"""
