"""The look of the desk: a 12-column grid, the edit frames, the toolbox, drag and resize."""

DESK_CSS = """
:root{--hh:92px}  /* the height of the sticky header with its ticker: what sticks below it clears it */
.desk{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:4px 24px;position:relative}
.w{grid-column:span var(--span,12);min-width:0}
.updaterow .grow{flex:1}
.button{display:inline-block;padding:9px 16px;border-radius:999px;background:var(--accent);
color:var(--accent-ink);border:0}.button.ghost{background:var(--panel2);color:var(--text)}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
/* edit mode */
.editwrap{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:24px;align-items:start}
.editbar{position:sticky;top:var(--hh);z-index:30;display:flex;gap:14px;align-items:center;flex-wrap:wrap;
background:var(--panel);border-radius:16px;padding:10px 16px;margin:6px 0 14px;
box-shadow:0 6px 24px rgba(0,0,0,.10)}.editbar .editbtns{display:flex;gap:10px;align-items:center;
flex:1}.editbar .editbtns[hidden]{display:none}.editbar button{min-height:32px;padding:3px 14px}
.editbar .button{margin-left:auto}.tickbox{display:flex;gap:6px;align-items:center;font-size:14px}
.savestate{font-size:13px;color:var(--muted);margin-left:auto}.savestate.saving{opacity:.7}
.savestate.error{color:var(--bad,#d93025);font-weight:600}
.w.editing{position:relative;background:var(--panel);border-radius:18px;margin:6px 0;
border:1px solid var(--line);transition:border-color .15s,box-shadow .15s}
.w.editing:hover,.w.editing:focus-within{border-color:var(--line2);box-shadow:0 8px 26px rgba(0,0,0,.09)}
.wbar{display:flex;align-items:center;gap:10px;padding:7px 10px 7px 8px;
border-bottom:1px solid var(--line);user-select:none}
.wgrip{display:grid;grid-template-columns:repeat(2,4px);gap:3px;padding:9px 8px;border-radius:8px;
cursor:grab;touch-action:none}.wgrip i{width:4px;height:4px;border-radius:50%;background:var(--muted)}
.wgrip:hover,.wgrip:focus-visible{background:var(--panel2);outline:none}
.wgrip:focus-visible{box-shadow:0 0 0 2px var(--accent)}
.wtitle{flex:1;min-width:0;font-weight:600;font-size:13px;white-space:nowrap;overflow:hidden;
text-overflow:ellipsis}
.w[data-span="3"] .wwidths,.w[data-span="4"] .wwidths,.w[data-span="5"] .wwidths{display:none}.wctls{display:flex;gap:8px;align-items:center}
.wctl{display:inline-block;margin:0}.wctl button{min-height:28px;padding:2px 10px}
.wwidths{display:inline-flex;border:1px solid var(--line2);border-radius:999px;overflow:hidden}
.wwidths .wctl button{border:0;border-radius:0;background:transparent;min-width:36px}
.wwidths .wctl.on button{background:var(--accent);color:var(--accent-ink)}
.wdel button{border-radius:999px}
.wbody{position:relative;padding:12px 16px 14px;pointer-events:none}
.desk.compact .w.editing .wbody{max-height:230px;overflow:hidden}
.desk.compact .w.editing .wbody::after{content:"";position:absolute;left:0;right:0;bottom:0;
height:64px;background:linear-gradient(transparent,var(--panel))}
.w.editing .wbody>h2:first-child{display:none}
.dnd .nojs,.w-clone .nojs{display:none}
.wres{position:absolute;top:0;bottom:0;right:-13px;width:26px;display:flex;align-items:center;
justify-content:center;cursor:ew-resize;touch-action:none;z-index:6}
.wres::before{content:"";width:5px;height:38px;border-radius:3px;background:var(--line2);
opacity:.0;transition:background .15s,height .15s,opacity .15s}
.w.editing:hover .wres::before,.wres:focus-visible::before{opacity:1}
.wres:hover::before,.wres:focus-visible::before,.w.resizing .wres::before{background:var(--accent);
height:64px}.wres:focus-visible{outline:none}
.w.resizing::after{content:attr(data-span) " / 12";position:absolute;right:22px;top:50px;
background:var(--accent);color:var(--accent-ink);border-radius:999px;padding:2px 10px;font-size:12px;
font-weight:600;z-index:7}
/* while dragging */
body.dragging-now{user-select:none;cursor:grabbing}
.desk.guides::before{content:"";position:absolute;inset:0;pointer-events:none;z-index:0;
background:repeating-linear-gradient(to right,
color-mix(in srgb,var(--accent) 6%,transparent) 0,
color-mix(in srgb,var(--accent) 6%,transparent) calc((100% - 11 * 24px) / 12),
transparent calc((100% - 11 * 24px) / 12),transparent calc((100% - 11 * 24px) / 12 + 24px))}
.desk .w{position:relative;z-index:1}
.w.ph.editing{border:2px dashed var(--accent);background:color-mix(in srgb,var(--accent) 7%,var(--bg));
border-radius:18px;min-height:96px;box-shadow:none}.w.ph>*{visibility:hidden}
.w.ph.new::before{content:"Drop to add " attr(data-title);visibility:visible;position:absolute;
inset:0;display:grid;place-items:center;color:var(--accent);font-weight:600}
.w.w-clone.editing{position:fixed;z-index:1000;pointer-events:none;border-radius:18px;
overflow:hidden;margin:0;background:var(--panel);border:1px solid var(--accent);
box-shadow:0 22px 60px rgba(0,0,0,.30);max-height:150px;opacity:.97;transform-origin:20px 20px}
.w-clone .wbody::after{content:"";position:absolute;left:0;right:0;bottom:0;height:50px;
background:linear-gradient(transparent,var(--panel))}
.w.fresh{animation:wfresh 1.1s ease-out}
@keyframes wfresh{0%{box-shadow:0 0 0 3px var(--accent)}100%{box-shadow:0 0 0 0 transparent}}
/* the toolbox */
.toolbox{position:sticky;top:calc(var(--hh) + 80px);max-height:calc(100vh - var(--hh) - 100px);
overflow:auto;
background:var(--panel);border-radius:18px;padding:6px 14px 14px;border:2px solid transparent;
transition:border-color .15s,background .15s}
.toolbox.drop-remove{border-color:var(--bad,#d93025);
background:color-mix(in srgb,var(--bad,#d93025) 9%,var(--panel))}
.toolbox.drop-remove::after{content:"Release to take it off your desk";position:sticky;bottom:0;
display:block;text-align:center;padding:10px;font-weight:600;color:var(--bad,#d93025)}
.toolsearch{width:100%;margin:4px 0 10px}
.toolcat summary{cursor:pointer;font-weight:600;color:var(--muted);text-transform:uppercase;
font-size:12px;letter-spacing:.06em;padding:8px 0}.toolcat[hidden]{display:none}
.tools{display:grid;gap:8px;margin-bottom:6px}
.tool{display:grid;gap:4px;padding:10px 12px;border-radius:12px;background:var(--panel2);
transition:transform .12s,box-shadow .12s}.tool b{font-size:14px}.tool .meta{line-height:1.35}
.tool .tstate{margin-top:2px}.tool[hidden]{display:none}.tool.on{opacity:.55}
.dnd .tool:not(.on){cursor:grab;touch-action:none}
.dnd .tool:not(.on):hover{transform:translateY(-1px);box-shadow:0 6px 16px rgba(0,0,0,.10)}
.toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%);z-index:2000;display:flex;
gap:14px;align-items:center;background:var(--text);color:var(--bg);border-radius:999px;
padding:10px 18px;box-shadow:0 12px 40px rgba(0,0,0,.3)}.toast[hidden]{display:none}
.toast button{background:transparent;color:var(--accent-ink);background:var(--accent);border:0;
border-radius:999px;min-height:28px;padding:2px 14px}
@media (max-width:980px){.editwrap{grid-template-columns:1fr}
.toolbox{position:static;max-height:none}}
@media (max-width:760px){.w{grid-column:1/-1}.wres{display:none}}
@media (prefers-reduced-motion:reduce){.w.fresh{animation:none}}
/* the way around a long page */
.jump{position:sticky;top:var(--hh);z-index:4;display:flex;justify-content:flex-start;
gap:6px;overflow-x:auto;padding:8px 2px;
margin:2px 0 12px;scrollbar-width:none;background:color-mix(in srgb,var(--bg) 97%,transparent);
backdrop-filter:blur(10px)}.jump::-webkit-scrollbar{display:none}
.jump a{flex:0 0 auto;padding:5px 13px;border-radius:999px;background:var(--panel2);
color:var(--text);border:0;font-size:13px}
.jump a:hover,.jump a:focus-visible{background:color-mix(in srgb,var(--accent) 22%,var(--panel2))}
.w{scroll-margin-top:calc(var(--hh) + 56px)}
details.src[id]{scroll-margin-top:calc(var(--hh) + 16px)}
.tickbox{flex-direction:row}
@media (max-width:720px){.jump{top:0}.w{scroll-margin-top:56px}.editbar{top:0}
.editbar{gap:8px 10px;padding:10px 12px}.editbar strong{flex:1 1 100%}
.editbar .editbtns{flex-wrap:wrap;gap:8px}.editbar .button{margin-left:0;flex:1 1 100%;text-align:center}
.wbar .wtitle{flex:1 1 0;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
/* views: named layouts of a page */
.views{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;margin:4px 0 10px}
.views form{margin:0;display:inline-flex;gap:6px;align-items:center}
.vchip{padding:5px 14px;min-height:0;border-radius:999px;background:var(--panel2);color:var(--text);
border:1px solid transparent;font:inherit;font-size:13px;cursor:pointer}
.vchip:hover{background:color-mix(in srgb,var(--accent) 16%,var(--panel2))}
.vchip.on{background:var(--accent);color:var(--accent-ink);font-weight:600}
.vnew input{min-height:34px;padding:4px 12px;width:170px;border-radius:999px;font-size:13px}
.vnew button,.views .ghost{min-height:34px;padding:3px 14px;font-size:13px}
@media (max-width:720px){.vnew{flex:1 1 100%}.vnew input{flex:1;width:auto}}
/* one reading order on every page: where you stand, what needs a look, the details, the evidence */
.lvl{grid-column:1/-1;display:flex;align-items:center;gap:10px;margin:26px 0 2px;color:var(--muted);
font:600 12px var(--mono);letter-spacing:.14em;text-transform:uppercase}
.lvl b{display:inline-grid;place-items:center;width:22px;height:22px;border-radius:50%;
background:var(--accent);color:var(--accent-ink);font-size:12px;letter-spacing:0}
.lvl::after{content:"";flex:1;height:1px;background:var(--line)}
.lvl:first-child{margin-top:6px}
/* a service's own colour and mark */
.bmark{display:inline-grid;place-items:center;flex:0 0 auto;border-radius:30%;background:var(--b);
vertical-align:middle;box-shadow:0 1px 0 rgba(0,0,0,.12)}
.bmark svg{display:block}
.brandh{display:flex;align-items:center;gap:10px}
.w[data-brand]{background:color-mix(in srgb,var(--b) 6%,var(--panel));border-radius:20px;
padding:6px 20px 14px;border-left:4px solid var(--b);margin-bottom:12px}
.w[data-brand] .tablewrap table,.w[data-brand] .tablewrap{background:transparent}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .bmark[data-brand="x"]{background:#e7e9ea}
:root:not([data-theme="light"]) .bmark[data-brand="x"] path{stroke:#0f1419}}
/* the hero: one number and one line */
.hero{margin:6px 0 16px}
.herotop{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:10px 24px}
.herolabel{display:block;font:600 12px var(--mono);letter-spacing:.14em;text-transform:uppercase;
color:var(--muted)}
.heronum{display:block;font-size:clamp(38px,6vw,60px);font-weight:700;letter-spacing:-.02em;line-height:1.05}
.heronum small{font-size:.4em;font-weight:500;color:var(--muted);letter-spacing:0}
.herosub{display:block;color:var(--muted);font-size:13px;margin-top:2px}
.delta{font-size:20px;font-weight:600}.delta i{font-style:normal;font-size:.8em}
.delta small{font-size:13px;font-weight:400;color:var(--muted)}
.delta.pos{color:var(--ok)}.delta.neg{color:var(--bad)}
.ranges{display:flex;justify-content:flex-start;gap:6px;margin:10px 0 2px}
.herolink{margin:4px 0 0;font-size:14px}
.ranges a{padding:4px 12px;border-radius:999px;background:var(--panel2);color:var(--text);border:0;
font-size:13px}
.ranges a.on{background:var(--accent);color:var(--accent-ink);font-weight:600}
.fresh{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;margin:0 0 14px;font-size:13px;color:var(--muted)}
.fresh .when b{color:var(--text)}.fresh .ago{color:var(--muted)}.fresh form{margin:0}
.fresh .button,.fresh button{padding:5px 14px;font-size:13px}
.fresh progress{width:90px;height:6px;vertical-align:middle}
.ranges.kinds{flex-wrap:wrap;margin:10px 0 14px}.ranges.kinds small{opacity:.7;margin-left:5px}
.herochart{margin-top:6px}
/* simple motion: lines draw, bars grow, cards lift. Switched off when you ask for less motion. */
@media (prefers-reduced-motion:no-preference){
@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
@keyframes areain{from{opacity:0}}
@keyframes grow{from{transform:scaleX(0)}}
@keyframes popin{from{opacity:0;transform:scale(.6)}}
.chart .draw{stroke-dasharray:1;stroke-dashoffset:0;animation:draw 1.3s cubic-bezier(.3,.6,.2,1) both}
.chart .area{animation:areain 1.6s ease-out both}
.shares .sbar i,.mini i{transform-origin:left;animation:grow .9s cubic-bezier(.2,.7,.2,1) both}
.lvl,.hero .heronum,.delta{animation:rise .6s cubic-bezier(.2,.7,.2,1) both}
.bmark{animation:popin .45s cubic-bezier(.3,1.4,.5,1) both}
.kpis>*:nth-child(2),.tiles>*:nth-child(2){animation-delay:.06s}
.kpis>*:nth-child(3),.tiles>*:nth-child(3){animation-delay:.12s}
.kpis>*:nth-child(4),.tiles>*:nth-child(4){animation-delay:.18s}
.kpis>*:nth-child(5),.tiles>*:nth-child(5){animation-delay:.24s}
.kpi,.tile,.card,.w[data-brand]{transition:transform .18s ease,box-shadow .18s ease}
.kpi:hover,.tile:hover,.card:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(0,0,0,.10)}
}
/* posts of followed accounts, and what is trending */
.xposts{list-style:none;margin:6px 0 10px;padding:0}
.xpost{padding:12px 0;border-top:1px solid var(--line)}.xpost:first-child{border-top:0}
.xpost p{margin:4px 0 6px;overflow-wrap:anywhere}
.xpost .chips{display:flex;flex-wrap:wrap;gap:6px}
.chip.tick{text-decoration:none;color:var(--accent);
background:color-mix(in srgb,var(--accent) 16%,transparent)}
.trendgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px;margin:8px 0}
.trendcol{background:color-mix(in srgb,var(--b) 8%,var(--panel));border-radius:16px;
border-top:3px solid var(--b);padding:12px 16px}
.trendcol h3{margin:0 0 2px;font-size:16px}
.trendlist{list-style:none;margin:6px 0 0;padding:0}
.trendlist li{padding:5px 0;border-top:1px solid var(--line);display:flex;gap:10px;align-items:baseline}
.trendlist li:first-child{border-top:0}.trendlist .rk{width:1.6em;color:var(--muted);text-align:right}
/* a chart is drawn twice, wide and narrow; a phone shows the narrow one with readable labels */
.chart.sm{display:none}
@media (max-width:720px){.chart:not(.sm){display:none}.chart.sm{display:block}
.chartbox{padding:8px 6px 2px}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.kpi{padding:14px 14px}.kpi .num{font-size:30px}.kpi h3{margin-bottom:6px}
.w[data-brand]{padding:2px 14px 12px;border-radius:16px}}
.w[data-brand]>h2:first-child{margin-top:16px}
/* the import preview: air between the table, what was left out and the buttons */
.tablewrap+details.src{margin-top:14px}.updaterow fieldset{flex:1 1 100%;border:0;padding:0;margin:0}
/* a page that reloads itself while data arrives must not replay its entrance animations */
.live *,.live ::before,.live ::after{animation:none!important}
/* fetch progress: the native bar, in the accent colour, small */
.job progress,p.sub progress{accent-color:var(--accent);width:140px;height:8px;vertical-align:middle}
.job progress+.meta{margin-left:6px}
/* search: a small box in the header, the big one and the matches on /search */
.hsearch{margin:0;flex:0 1 170px;min-width:120px}
.hsearch input{width:100%;min-height:34px;padding:6px 14px;border-radius:999px;font-size:13px}
@media (max-width:720px){.hsearch{order:2;flex:1 1 100%}.hsearch input{min-height:44px}}
.bigsearch{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;margin:14px 0 22px}
.bigsearch label{flex:1 1 100%;font-size:12.5px;color:var(--muted)}
.bigsearch input{flex:1 1 260px;font-size:16px;min-height:44px}
ul.hits{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:8px}
.hit{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;justify-content:space-between;
padding:12px 16px;border:1px solid var(--line);border-radius:14px;background:var(--panel)}
.hit .who{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;min-width:0;flex:1 1 260px}
.hit .who b{font-family:var(--mono);letter-spacing:.04em}.hit .nm{color:var(--muted)}
.hit .acts{display:flex;gap:8px;align-items:center}.hit .acts form{margin:0}
form.worldform{margin:22px 0 4px}
.job .acts{display:flex;gap:8px;margin:10px 0 0}
.lead-card>h2{margin:14px 0 10px}
.mv-short{margin:0;padding-left:20px;display:grid;gap:8px;line-height:1.5}
.lead-card .mv-short{padding-bottom:4px}
.mv-chart.chartbox{padding:12px 10px 6px}
.mv-key{display:flex;flex-wrap:wrap;gap:6px 18px;margin:6px 0 18px;font-size:13px;color:var(--muted)}
.mv-key i{display:inline-block;width:14px;height:4px;border-radius:2px;margin-right:6px;vertical-align:middle}
.mv-key i.band{height:12px;background:var(--accent);opacity:.25}
.mv-key i.mv-mkt,.mv-split .mv-mkt{background:var(--warn)}.mv-key i.mv-own,.mv-split .mv-own{background:var(--accent)}
.mv-split{display:flex;height:22px;border-radius:11px;overflow:hidden;background:var(--panel);margin:8px 0 6px}
.mv-split div{min-width:3px}
.mv-movers{list-style:none;margin:8px 0 18px;padding:0;display:grid;gap:2px}
.mv-movers li{display:grid;grid-template-columns:minmax(64px,110px) 1fr minmax(96px,150px);gap:10px;align-items:center;padding:3px 0;font-size:13.5px}
.mv-movers .nm{font-family:var(--mono);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mv-movers .bar{position:relative;height:14px;background:var(--panel);border-radius:7px}
.mv-movers .bar::after{content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:var(--line)}
.mv-movers .bar i{position:absolute;top:0;bottom:0;border-radius:7px;opacity:.45}
.mv-movers .bar i.big{opacity:1}.mv-movers .bar i.neg{background:var(--bad)}.mv-movers .bar i.pos{background:var(--ok)}
.mv-movers .val{text-align:right;font-variant-numeric:tabular-nums}.mv-movers .val em{font-style:normal;color:var(--muted);font-size:12px}
.mv-movers li.me{background:var(--panel);border-radius:10px;padding:5px 8px;margin:2px -8px}
.mv-split .lab-noise,.mv-key i.lab-noise{background:var(--muted);opacity:.4}
.mv-gaps{margin:6px 0 0;padding-left:20px}
@media (max-width:520px){.mv-movers li{grid-template-columns:70px 1fr 92px;gap:6px}}
.mm-head{margin:18px 0 0;font-size:15px}
ul.moments{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}
ul.moments a{display:grid;grid-template-columns:1fr auto;gap:2px 12px;align-items:center;padding:10px 14px;border:1px solid var(--line);border-radius:14px;background:var(--panel);color:var(--text);text-decoration:none;min-height:44px}
ul.moments a:hover{border-color:var(--accent)}ul.moments a:focus-visible{outline:none;box-shadow:0 0 0 2px var(--accent)}
ul.moments small{grid-column:1;color:var(--muted)}ul.moments a>span{grid-column:2;grid-row:1 / span 2;color:var(--accent);font-size:13px}
.lg.dot{width:9px;height:9px;border-radius:50%;background:var(--panel);border:2px solid var(--text);box-sizing:border-box}
svg a.mk{cursor:pointer}svg a.mk:focus-visible{outline:none}svg a.mk:focus-visible circle.moment{stroke:var(--accent)}
svg a.mk:hover circle.moment{stroke:var(--accent)}
@media (max-width:520px){ul.moments{grid-template-columns:1fr}}
.indbar{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;margin:4px 0 2px}
.indlead{font-size:13px;color:var(--muted);font-weight:500;margin-right:4px}
.indt{position:relative;display:inline-flex;margin:0;cursor:pointer}
.indt input{position:absolute;opacity:0;width:100%;height:100%;margin:0;cursor:pointer}
.indt span{display:inline-flex;align-items:center;gap:6px;min-height:36px;padding:0 14px;border:1px solid var(--line);border-radius:999px;background:var(--panel);font-size:13.5px;color:var(--text)}
.indt span i{display:inline-block;width:14px;height:3px;border-radius:2px}
.indt:hover span{border-color:var(--accent)}
.indt input:checked+span{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
.indt input:focus-visible+span{box-shadow:0 0 0 2px var(--accent)}
.indt.off{cursor:not-allowed;opacity:.5}.indt.off input{cursor:not-allowed}
.indwrap .ind{display:none}.indwrap .rsi-strip{display:none}
.indwrap:has(#ind-sma50:checked) .ind-sma50,.indwrap:has(#ind-sma200:checked) .ind-sma200,.indwrap:has(#ind-band:checked) .ind-band{display:inline}
.indwrap:has(#ind-rsi:checked) .rsi-strip{display:block}
.rsi-strip{margin-top:6px}
.indnote{margin:4px 0 0}
.cmp-form{margin:10px 0 6px}.cmp-form label{display:block;font-size:13px;color:var(--muted);margin-bottom:4px}
.cmp-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.cmp-row input{flex:1 1 220px;min-width:0;font-size:16px;min-height:44px;text-transform:uppercase}
.cmp-row button,.cmp-row .button{min-height:44px}
.cmp-add{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;margin:8px 0;font-size:13px;color:var(--muted)}
.cmp-add .chip{text-decoration:none;color:var(--text)}.cmp-add .chip:hover{border-color:var(--accent)}
ul.cmp-list{list-style:none;margin:6px 0 0;padding:0;display:grid;gap:6px;grid-template-columns:repeat(auto-fit,minmax(250px,1fr))}
.cmp-list li{display:grid;grid-template-columns:14px auto 1fr auto;gap:2px 10px;align-items:center;padding:8px 12px;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
.cmp-list i{width:14px;height:4px;border-radius:2px}.cmp-list b{font-family:var(--mono);letter-spacing:.04em}
.cmp-list span{font-variant-numeric:tabular-nums}.cmp-list small{color:var(--muted);grid-column:2 / span 3}
.cmp-list a.cmp-x{grid-column:4;grid-row:1;font-size:13px;min-height:32px;display:inline-flex;align-items:center}
.cmp-list a.cmp-x:focus-visible{outline:none;box-shadow:0 0 0 2px var(--accent);border-radius:6px}
.f.stackf{flex-direction:column;align-items:stretch;max-width:640px}
.f.stackf label{display:flex;flex-direction:column;gap:4px}
.f.stackf button{align-self:flex-start}
.mv-sub{font-size:15px;font-weight:600;color:var(--muted);margin:14px 0 4px}
.f.askbox{align-items:end}.f.askbox label{flex:1 1 220px}.f.askbox button{flex:none;width:auto;height:auto;min-height:44px;padding:0 24px;border-radius:999px}
.tdhero{background:var(--panel);border-radius:20px;padding:22px 24px 20px;margin:10px 0 14px}
.tdnum{margin:0;font-size:clamp(40px,9vw,64px);font-weight:600;letter-spacing:-.03em;line-height:1;font-variant-numeric:tabular-nums}
.tdnum i{font-style:normal;font-size:.5em;vertical-align:.25em}.tdnum small{font-size:16px;font-weight:400;letter-spacing:0;color:var(--muted);margin-left:8px}
.tdnum.pos{color:var(--ok)}.tdnum.neg{color:var(--bad)}
.tdline{margin:12px 0 0;font-size:20px;line-height:1.4;max-width:42em}.tdstale{margin:8px 0 0}
.tdask{margin-top:6px}.tdchips{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 22px}
.tdrow{display:grid;grid-template-columns:6.5em 5em minmax(0,1fr);gap:2px 12px;align-items:baseline}
.tdrow .sym,.tdidea .sym{font-weight:700}.tdchg{font-weight:600;font-variant-numeric:tabular-nums}
.tdchg.pos{color:var(--ok)}.tdchg.neg{color:var(--bad)}.tdfacts{color:var(--muted);font-size:13.5px}
.tdflags,.tdwhy{grid-column:3}.tdflags:empty{display:none}.tdflags .chip{margin:2px 4px 2px 0}
.tdahead{display:grid;grid-template-columns:9em minmax(0,1fr) auto;gap:12px;align-items:baseline}
.tdwhen{font-weight:600}.tdwhen small{display:block;font-weight:400;color:var(--muted)}
.tdidea{display:grid;grid-template-columns:6.5em minmax(0,1fr);gap:2px 12px;align-items:baseline}
.tdidea .tdfacts,.tdidea small{grid-column:2}.tdnews{display:flex;flex-wrap:wrap;gap:4px 8px;align-items:baseline}
.tdnews span:not(.chip){flex:1 1 18em;min-width:0;overflow-wrap:anywhere}
.morelist li{padding:0}.morelist a{display:grid;gap:2px;padding:12px 4px;border:0;border-radius:12px}
.morelist a:hover,.morelist a:focus-visible{background:var(--panel)}.morelist b{font-size:16px}.morelist span{color:var(--muted)}
@media (max-width:520px){.tdrow{grid-template-columns:5.5em 1fr}.tdrow .tdfacts,.tdflags,.tdwhy{grid-column:1/-1}
.tdahead{grid-template-columns:1fr;gap:2px}.tdahead .chip{justify-self:start}.tdidea{grid-template-columns:1fr}.tdidea .tdfacts,.tdidea small{grid-column:1}.tdline{font-size:18px}}
.watching{margin:20px 0 8px;line-height:2}.watching .sub{margin-left:6px}
.manage>summary{padding:2px 0}.manage[open]>summary{margin-bottom:12px}
.peerlist li{padding:0}label.check.peer{padding:10px 0;font-size:15px;gap:12px;cursor:pointer}
.peer input{flex:none;width:18px;height:18px}.peername{flex:1;min-width:0;overflow-wrap:anywhere}.peername small{display:block;color:var(--muted);font-size:13px}
/* Today as a desk: a wide card grid, charts in CSS and SVG only */
body.wide .bar,body.wide main,body.wide footer{max-width:1380px}
.tdgrid{display:grid;gap:16px;align-items:start;grid-template-columns:minmax(0,1fr);margin:6px 0 18px}
.tdcell{background:var(--panel);border-radius:20px;padding:20px 22px;min-width:0}
.tdcell>h2:first-child{margin-top:0}.tdcell .chartbox{background:transparent;padding:4px 0 0;margin:6px 0 4px}
.tdmain .tdnum{margin-top:2px}.tdmain .ranges{margin-top:14px}
.tdfig .kpis{grid-template-columns:repeat(2,minmax(0,1fr));margin:0}
.tdfig .kpi{background:var(--bg)}.tdfig .kpi .num{font-size:30px;white-space:nowrap}.tdfig .kpi .unit{font-size:14px}
.tdlist2{list-style:none;margin:0;padding:0}
.tdm{display:grid;grid-template-columns:8.2em 4.6em minmax(0,1fr) 96px;gap:2px 14px;align-items:center;padding:12px 0;border-top:1px solid var(--line)}
.tdm:first-child{border-top:0}.tdm .tdfacts,.tdm .tdflags{grid-column:2/-1}.tdflags:empty{display:none}
.tdmsym{display:inline-flex;align-items:center;gap:10px;color:inherit;border:0}.tdmsym b{font-size:15px}
.tdm .spark{width:96px;height:30px}
.av{flex:none;display:inline-grid;place-items:center;width:30px;height:30px;border-radius:50%;font-size:11px;font-weight:700;letter-spacing:.02em;background:hsl(var(--h) 55% 90%);color:hsl(var(--h) 55% 28%)}
@media (prefers-color-scheme:dark){.av{background:hsl(var(--h) 32% 24%);color:hsl(var(--h) 70% 84%)}}
.dv{position:relative;height:12px;border-radius:6px;background:var(--bg)}
.dv:before{content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:var(--line)}
.dv i{position:absolute;top:0;bottom:0;border-radius:6px;min-width:3px}
.dv i.pos{left:50%;background:var(--ok)}.dv i.neg{right:50%;background:var(--bad)}
.mtiles{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.mtile{display:grid;gap:2px;padding:12px 14px;border-radius:14px;background:var(--bg);min-width:0}
.mlabel{font-size:12.5px;color:var(--muted);line-height:1.25}.mval{font-size:22px;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
.mchg{font-size:12.5px;color:var(--muted)}.mtile .spark{width:100%;height:34px;margin-top:4px}
.tdnews{display:grid;grid-template-columns:30px minmax(0,1fr) auto;gap:12px;align-items:start}
.tdnt{overflow-wrap:anywhere}.tdnt small{display:block}
.tdcards{list-style:none;margin:0;padding:0;display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(240px,1fr))}
.tdcard{display:grid;gap:6px;padding:16px;border-radius:16px;background:var(--bg);align-content:start}
.tdcname{font-weight:600}.tdcard .tdfacts{font-size:13.5px}
.tdcol{display:grid;gap:16px;align-content:start;min-width:0}
.reason{padding:14px 0;border-top:1px solid var(--line);scroll-margin-top:calc(var(--hh) + 12px)}
.reason:first-of-type{border-top:0;padding-top:0}
.reason h3{display:flex;align-items:center;gap:14px;margin:0}.reason h3 .tdchg{font-size:16px}
.reason p{margin:8px 0 0}.reason .tdwhy{font-size:14px}.rverdict{font-size:16px;line-height:1.45;max-width:46em}
.rsplit,.rlist{list-style:none;margin:12px 0 0;padding:0}
.rsplit li{display:grid;grid-template-columns:5em 4.6em minmax(0,1fr) minmax(0,1.1fr);gap:2px 14px;align-items:center;padding:4px 0}
.rlist li{display:grid;grid-template-columns:11.5em minmax(0,1fr) auto;gap:2px 14px;align-items:start;padding:10px 0;border-top:1px solid var(--line)}
.rwhen{display:grid;gap:4px;justify-items:start;font-size:13.5px;color:var(--muted);font-variant-numeric:tabular-nums}
.ind{padding:14px 0;border-top:1px solid var(--line)}.ind:first-of-type{border-top:0;padding-top:0}
.ihead{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px}.ihead h2,.ihead h3{margin:0}.ihead .spark{width:96px;height:28px}
.ihead .tdchg small{margin-left:5px;font-weight:400;font-size:12.5px;color:var(--muted)}
.ithemes .chip.lasts{background:color-mix(in srgb,var(--accent) 16%,transparent);color:var(--text)}
.indnew{grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr))}.indnew .tdcard{background:var(--panel)}.indnew form{display:grid;gap:12px;margin-top:6px}.indnew button{justify-self:start}
.ifaces{display:flex;align-items:center;margin-left:auto}.ifaces a{border:0;margin-left:-6px;border-radius:50%}.ifaces a:focus-visible,.ifaces a:hover{position:relative;z-index:1}
.ihead~.tdfacts{margin:6px 0 0}
.ithemes,.istories{list-style:none;margin:12px 0 0;padding:0}
.ithemes li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;align-items:center;padding:8px 0}
.ithemes b{font-size:14.5px}.istrip,.ithemes .tdfacts{grid-column:1/-1}
.istrip{display:grid;grid-template-columns:repeat(30,minmax(0,1fr));gap:3px}
.istrip i{height:14px;border-radius:3px;background:var(--bg)}
.istrip .l1{background:color-mix(in srgb,var(--accent) 35%,var(--bg))}.istrip .l2{background:color-mix(in srgb,var(--accent) 65%,var(--bg))}.istrip .l3{background:var(--accent)}
.istories li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 14px;align-items:start;padding:9px 0;border-top:1px solid var(--line)}
.indcell{margin:0 0 16px}.indcell .manage{margin-top:14px}.indcell .manage form+form{margin-top:12px}
.icols{display:grid;gap:8px 36px;grid-template-columns:minmax(0,1fr)}.icols h3{margin:18px 0 0;font-size:15px}
@media (min-width:900px){.icols{grid-template-columns:repeat(2,minmax(0,1fr))}}
.idgrid{display:grid;gap:16px;margin:14px 0 10px;align-items:start;grid-template-columns:repeat(auto-fill,minmax(min(100%,360px),1fr))}
.idea{display:grid;gap:10px}.idea .manage summary{font-size:14.5px}.idea p,.idea form{margin:0}.idea form button{justify-self:start}
.idhead{display:flex;align-items:center;gap:12px;min-width:0}.idhead h2,.idhead h3{margin:0;font-size:18px;line-height:1.2;min-width:0;flex:1}
.idhead small{display:block;font-size:13px;font-weight:400;letter-spacing:0;color:var(--muted);overflow-wrap:anywhere}
.idscore{color:var(--muted);font-size:14px;white-space:nowrap}.idscore b{font-size:28px;letter-spacing:-.02em;color:var(--text);font-variant-numeric:tabular-nums}
.pips{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:4px}
.pips i{height:8px;border-radius:4px;box-sizing:border-box;border:1px solid var(--muted)}
.pips .yes{background:var(--accent);border-color:var(--accent)}.pips .na{border-style:dashed}
.idchart{display:block;width:100%;height:auto}.idchart polyline{fill:none;stroke:var(--accent);stroke-width:2;stroke-linejoin:round}
.idchart line{stroke:var(--muted);stroke-width:1.5;stroke-dasharray:5 4}.idchart circle{fill:var(--text);stroke:var(--panel);stroke-width:2}
.idcap{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:13px;color:var(--muted)}.idcap b{color:var(--text);font-variant-numeric:tabular-nums}
.idcap span:before{content:"";display:inline-block;vertical-align:middle;margin-right:6px;width:14px;border-top:2px solid var(--accent)}
.idcap .paid:before{border-top:2px dashed var(--muted)}.idcap .dot:before{width:8px;height:8px;border:0;border-radius:50%;background:var(--text)}
.idchecks,.idtrack{list-style:none;margin:0;padding:0}
.idchecks li{display:grid;grid-template-columns:18px minmax(0,1fr);gap:8px;padding:7px 0;border-top:1px solid var(--line);align-items:start}
.idchecks i{font-style:normal;font-weight:700;text-align:center;color:var(--muted)}.idchecks .yes i{color:var(--accent)}
.idchecks b{font-size:14.5px;font-weight:600}.idchecks .no b,.idchecks .na b{font-weight:400}.idchecks small{display:block}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.idtrack li{display:grid;grid-template-columns:minmax(0,15em) minmax(0,1fr) minmax(0,1.2fr);gap:4px 16px;align-items:center;padding:9px 0;border-top:1px solid var(--line)}
.idtrack{max-width:980px;margin:14px 0 0}.half{position:relative;height:12px;border-radius:6px;background:var(--panel);overflow:hidden}
.half i{position:absolute;inset:0 auto 0 0;background:var(--accent);border-radius:6px}.half:after{content:"";position:absolute;left:50%;top:0;bottom:0;width:2px;background:var(--text)}
@media (max-width:640px){.idtrack li{grid-template-columns:1fr}}
@media (min-width:1100px){
.tdgrid{grid-template-columns:repeat(12,minmax(0,1fr))}
.tdmain{grid-column:span 8}.tdfig{grid-column:span 4}.tdleft{grid-column:span 7}.tdright{grid-column:span 5}.td-ideas{grid-column:1/-1}
}
@media (max-width:520px){.tdm{grid-template-columns:7em 4.2em minmax(0,1fr);gap:2px 10px}.tdm .spark{display:none}
.rsplit li{grid-template-columns:5em 4.2em minmax(0,1fr)}.rsplit .tdfacts{grid-column:2/-1}
.rlist li{grid-template-columns:minmax(0,1fr) auto}.rwhen{grid-column:1/-1;display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.tdcell{padding:16px}.mtile{padding:10px 12px}.mval{font-size:19px}.mtile .spark{height:26px}}
/* the Overview: every widget is a card, and what is inside follows the card's width */
:root{--s1:#257de0;--s2:#f47230;--s3:#00b894;--s4:#f2a600;--s5:#ee7fac}
@media (prefers-color-scheme:dark){:root{--s1:#338ced;--s2:#e76624;--s3:#00a888;--s4:#d28e05;--s5:#e24d8b}}
.deskhead{display:flex;flex-wrap:wrap;align-items:center;gap:10px 18px;margin:0 0 6px}
.deskhead h1{flex:1 1 auto;margin:0}.deskhead .views{margin:0}
.desk.cards:not([data-csrf]){gap:16px}
.desk.cards .w{container-type:inline-size}
.desk.cards .w:hover,.desk.cards .w:focus-within{z-index:3}
.desk.cards .w:not(.editing){background:var(--panel);border:0;border-radius:20px;padding:20px 22px;margin:0}
.desk.cards h2{margin:22px 0 12px}.desk.cards .w>h2:first-child{margin-top:0}
.desk.cards h3{margin:18px 0 4px;font-size:15px}
.desk.cards .sub{font-size:15px;margin:0 0 12px;max-width:none}
.desk.cards .meta{margin-bottom:0}
.desk.cards .hero{margin:0}.desk.cards .chartbox{background:transparent;padding:4px 0 0}
.desk.cards .tablewrap,.desk.cards .tablewrap table,.desk.cards .tablewrap th,.desk.cards .tablewrap td{background:var(--panel)}
.desk.cards .tablewrap{border-radius:0}.desk.cards .wl td:first-child,.desk.cards .wl th:first-child{padding-left:0}
.desk.cards .tdahead{grid-template-columns:6.2em minmax(0,1fr) auto}
.unusual{display:block;color:var(--muted);font-size:12.5px}
.desk.cards .glance{grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));margin:0}
.gcard{display:grid;gap:8px;align-content:start}.gcard .gnum{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 10px;margin:0}
.gcard .gnum b{font-size:22px;letter-spacing:-.02em}.gcard .gnum .meta{margin:0 0 0 auto;font-size:12.5px}
.gcard .spark{width:100%;height:46px}.gcard .greasons{list-style:none;padding:0}.gcard .gwhy{margin:0}
.desk.cards .gcard,.desk.cards .ctxcard{background:var(--bg);border-left:0}
.desk.cards .chgs{gap:4px;margin:0}
.desk.cards .chg{background:transparent;border-left:0;border-radius:0;padding:12px 0 0;border-top:1px solid var(--line)}
.desk.cards .chg:first-child{border-top:0;padding-top:0}.chead .meta{margin-left:auto}
.desk.cards .src{background:transparent;border:0;box-shadow:none;transform:none;padding:10px 0 0}
.desk.cards .ctxgrid{grid-template-columns:repeat(auto-fill,minmax(136px,1fr));gap:10px;margin:0 0 6px}
.ctxcard .spark{width:100%;height:28px;margin-top:8px;align-self:end}.desk.cards .clabel{min-height:0}.desk.cards .cval{font-size:19px;line-height:1.25}.desk.cards .ctxcard{display:grid;align-content:start;justify-items:start}
.desk.cards .cchg{margin:0}.desk.cards .ctxcard .chip{font-size:11px;padding:1px 7px;white-space:nowrap}
.sbs .cmp-list{grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:0 18px}
.sbs .cmp-list li{border:0;border-radius:0;padding:8px 0;background:transparent}.sbs .cmp-list span{text-align:right;font-weight:600}
@container (min-width:860px){.sbs{display:grid;grid-template-columns:minmax(0,1fr) 210px;gap:28px;align-items:center}
.sbs .cmp-list{grid-template-columns:minmax(0,1fr)}.sbs .cmp-list li+li{border-top:1px solid var(--line)}}
@container (max-width:420px){.gcard{grid-template-columns:minmax(0,1fr) 104px;gap:6px 12px}.gcard>*{grid-column:1/-1}
.gcard .gnum{grid-column:1}.gcard .spark{grid-column:2;height:36px}.gcard .gnum .meta{margin:0;flex-basis:100%}}
@container (max-width:560px){.chart:not(.sm){display:none}.chart.sm{display:block}
.crow{grid-template-columns:minmax(0,1fr);gap:2px}.cact{flex-direction:row;align-items:flex-start}}
.hynew>div{display:grid;gap:22px 40px;margin-top:12px}.hynew textarea{width:100%;min-height:92px;box-sizing:border-box;font-family:inherit;font-size:15.5px;font-weight:400;line-height:1.45;border:0;border-radius:12px;padding:10px 14px;background:var(--bg);color:var(--text);resize:vertical}.hynew textarea:focus-visible{outline:2px solid var(--accent);outline-offset:1px}.hynew{margin-top:14px}.hyask{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 0}
.hynew pre{white-space:pre-wrap;font-size:12.5px;margin:0}.hynew .manage{margin-top:12px}.hynew .manage summary{font-size:13px}
.hyform{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;align-items:end;align-content:start}
.hyform label{display:grid;gap:5px;min-width:0;margin:0}.hyform select,.hyform input{width:100%;min-width:0;box-sizing:border-box}
.hyform .w2{grid-column:span 2}.hyform .w3{grid-column:span 3}.hyform button{grid-column:1/-1;justify-self:start}
.hyform:has(:is([value=down_days],[value=up_days],[value=high],[value=low],[value=above],[value=below],[value=weekday],[value^=insider_],[value=earnings],[value=filing]):checked) .fx{display:none}
.hyform:has(:is([value^=rsi_],[value=volume],[value^=insider_],[value=earnings],[value=filing]):checked) .fn{display:none}
@media (min-width:900px){.hynew>div{grid-template-columns:minmax(0,1fr) minmax(0,1.15fr)}}
@media (max-width:560px){.hyform{grid-template-columns:repeat(2,minmax(0,1fr))}.hyform>label:first-of-type,.hyform .w3{grid-column:1/-1}}
.hyideas{margin:14px 0 16px}.hyideas ul{list-style:none;margin:12px 0;padding:0}.hyideas li{padding:10px 0;border-top:1px solid var(--line)}
.hyideas label{align-items:flex-start}.hyideas small{display:block;color:var(--muted);font-size:14px;margin-top:2px}
.hygrid{margin-top:16px}.hysay{font-size:18px;font-weight:600;line-height:1.35;letter-spacing:-.01em}.idea blockquote{margin:0;padding:0 0 0 12px;border-left:3px solid var(--line);color:var(--muted);font-size:14.5px}
.hychart{width:100%;height:auto;display:block}.hychart line{stroke:var(--line)}.hychart .mark{stroke:var(--text);stroke-dasharray:3 4}
.hychart .yes{fill:var(--accent)}.hychart .no{fill:var(--muted);opacity:.55}
.hykey{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:var(--muted)}.hykey span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;background:var(--accent)}
.hykey .no::before{background:var(--muted);opacity:.55}.hykey .mark::before{width:0;border-left:2px dashed var(--text);border-radius:0;background:none;vertical-align:-1px}
.hyparts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:14px 22px}.hyparts>div{display:grid;gap:6px;align-content:start;justify-items:start}
/* what could come next */
.olgrid{display:grid;gap:16px;align-items:start;margin:14px 0 18px}.olcell{margin:14px 0 16px}
.olrows,.ollist{list-style:none;margin:16px 0 0;padding:0}.olrows li{padding:12px 0;border-top:1px solid var(--line)}.olrows li:first-child{border-top:0;padding-top:0}
.olrows .tdfacts{margin:6px 0 0;font-size:14.5px}
.olstrip{position:relative;height:44px;margin-top:8px}.olstrip i{position:absolute}
.olstrip .band{top:4px;bottom:4px;border-radius:6px;background:color-mix(in srgb,var(--muted) 18%,transparent)}.olstrip .zero{left:50%;top:0;bottom:0;width:1px;background:var(--muted)}
.olstrip .dot{top:50%;width:11px;height:11px;margin:-6px 0 0 -6px;box-sizing:border-box;border-radius:50%;background:var(--accent);border:1px solid var(--panel)}.olstrip .r0{margin-top:-14px}.olstrip .r2{margin-top:3px}
.olstrip .mean{top:0;bottom:0;width:3px;margin-left:-1.5px;border-radius:2px;background:var(--text)}
.hykey .band::before{background:color-mix(in srgb,var(--muted) 30%,transparent)}.hykey .avg::before{width:3px;height:12px;background:var(--text);vertical-align:-2px}
.olaxis{display:flex;justify-content:space-between;margin:2px 0 10px;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.ollean{margin:4px 0 0;font-size:30px;font-weight:700;letter-spacing:-.02em}.ollean span{font-size:22px}
.olwhy{margin:16px 0 0;display:grid;gap:12px}.olwhy dt{font-size:13px;color:var(--muted)}.olwhy dd{margin:2px 0 0;line-height:1.45}.olwhy dt+dd{margin-top:-10px}
#ai pre{white-space:pre-wrap;font-size:12.5px;margin:0}#ai .manage{margin-top:14px}#ai .manage summary{font-size:13px}#ai form{margin-top:14px}#ai form+.meta{margin-top:12px}
.olscore{position:relative;height:12px;margin:14px 0 6px;border-radius:6px;background:var(--bg)}.olscore i{display:block;height:100%;border-radius:6px;background:var(--accent)}
.olscore::after{content:"";position:absolute;left:50%;top:-3px;bottom:-3px;width:2px;background:var(--text)}
.ollist li{display:grid;grid-template-columns:7.4em minmax(0,1fr) auto;gap:4px 14px;align-items:center;padding:11px 0;border-top:1px solid var(--line)}
.olsay small{display:block;margin-top:2px}.olend{display:grid;gap:3px;justify-items:end;font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums}
.olnext{padding:10px 14px;border-radius:12px;background:var(--bg);line-height:1.5}.olnext .chip{margin:0 4px}
.olgrid>div{display:contents}.olgrid>div:first-child>section:last-child{order:1}.olgrid>div:last-child>section:last-child{order:2}
@media (min-width:980px){.olgrid{grid-template-columns:minmax(0,1.5fr) minmax(0,1fr)}.olgrid>div{display:grid;gap:16px}}
.ollist.solo li{grid-template-columns:minmax(0,1fr) auto}
@media (max-width:560px){.ollist li{grid-template-columns:minmax(0,1fr) auto}.ollist .olsay{grid-column:1/-1;order:3}
.ollist.solo .olend{grid-column:1/-1;order:4;display:flex;align-items:center;justify-content:flex-start;gap:8px}}
.vogrid,.vogrid>div{display:grid;gap:16px;align-items:start;align-content:start;min-width:0}.vogrid{margin:14px 0 18px}
@media (min-width:980px){.vogrid{grid-template-columns:minmax(0,1.5fr) minmax(0,1fr)}}
.vohead{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;margin-bottom:10px}.vohead>span:last-child{color:var(--muted);font-size:14.5px}
.ollist.solo li:has(.voq){align-items:start}.voq{display:block;margin:8px 0;line-height:1.45}.olsay .voagainst{margin:0 0 6px;font-size:13.5px;line-height:1.45}
.vorec,.vonames,.vosrc{list-style:none;margin:12px 0 0;padding:0}:is(.vorec,.vonames,.vosrc) li{padding:12px 0;border-top:1px solid var(--line)}
.vorec small,.vosrc small{display:block;color:var(--muted);font-size:13.5px;line-height:1.45}.vorec .olscore{margin:10px 0 8px}.vonames li{display:flex;justify-content:space-between;align-items:center;gap:12px}
.vosrc small{margin:4px 0 10px}.vosrc form{margin:0}
/* a symbol's page */
.symhead{gap:10px 14px;margin-bottom:10px}.symhead .av{width:44px;height:44px;font-size:15px}
.symhead h1 small{display:inline-block;margin-left:12px;font-size:17px;font-weight:400;letter-spacing:0;color:var(--muted)}
.symacts{display:flex;flex-wrap:wrap;gap:8px}.symback{margin:18px 0 0;font-size:15px}
.symprice{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 18px}.symprice .delta{margin:0;font-size:24px}
.desk.cards .w[data-widget=sym_status]:not(.editing){background:none;padding:0}
[data-widget=sym_status] .kpis{grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:16px;margin:0}
[data-widget=sym_status] .kpi{padding:18px 20px;background:var(--panel)}[data-widget=sym_status] .kpi .num{font-size:30px;white-space:nowrap}[data-widget=sym_status] .kpi .unit{font-size:14px}
.yrange{display:block;position:relative;height:6px;border-radius:3px;margin:12px 0 0;background:var(--line)}
.yrange i{position:absolute;top:-4px;width:14px;height:14px;margin-left:-7px;border-radius:50%;background:var(--accent);border:2px solid var(--panel);box-sizing:border-box}
.desk.cards ul.moments{grid-template-columns:minmax(0,1fr);margin-bottom:12px}.desk.cards ul.moments a{background:var(--bg);border-color:transparent}
.desk.cards ul.moments a:hover{border-color:var(--accent)}
.days{margin:0 0 16px}.dbars{display:flex;align-items:flex-end;gap:2px;height:110px}
.dbars i{flex:1;min-height:0;border-radius:4px 4px 0 0;background:color-mix(in srgb,var(--muted) 45%,var(--panel))}.dbars .now{background:var(--accent);min-height:4px}
.daxis{display:grid;grid-template-columns:1fr auto 1fr;border-top:1px solid var(--line);padding-top:4px;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}.daxis span:last-child{text-align:right}
.days figcaption{margin-top:8px;font-size:14.5px;line-height:1.45}
.desk.cards :is([data-widget=sym_insiders],[data-widget=sym_attention]) :is(td,th){padding:10px 14px 10px 0}
.desk.cards :is([data-widget=sym_insiders],[data-widget=sym_attention]) :is(td,th):last-child{padding-right:0}
[data-widget=sym_insiders] .mono{white-space:nowrap}[data-widget=sym_attention] .num-r{white-space:nowrap}[data-widget=sym_after] .src+.sub{margin-top:14px}
.thesis+.thesis{margin-top:20px;padding-top:20px;border-top:1px solid var(--line)}.thesis>.meta:first-child{margin-top:0}
[data-widget=sym_chart] .ranges{margin:14px 0 10px}
[data-widget=sym_after] summary{color:var(--text);letter-spacing:0;font-weight:400;line-height:1.45}
@container (max-width:520px){[data-widget=sym_status] .kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}[data-widget=sym_status] .kpi{padding:14px 16px}[data-widget=sym_status] .kpi:last-child:nth-child(odd){grid-column:1/-1}
[data-widget=sym_attention] .spark{width:64px}
[data-widget=sym_insiders] :is(table,tbody){display:block}[data-widget=sym_insiders] tr:has(th){display:none}
[data-widget=sym_insiders] tr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;padding:12px 0;border-top:1px solid var(--line)}
.desk.cards [data-widget=sym_insiders] td{padding:0;border:0}[data-widget=sym_insiders] td:nth-child(2){order:-2}[data-widget=sym_insiders] td:nth-child(4){order:-1}
[data-widget=sym_insiders] td:nth-child(3){text-align:right}[data-widget=sym_insiders] td:last-child{grid-column:1/-1}}
@media (max-width:760px){.deskhead.symhead h1{flex:1 1 0}.symacts{flex:1 1 100%;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none}.symacts .button{flex:none}}
@media (max-width:760px){.desk.cards .w:not(.editing){padding:16px}.deskhead h1{flex-basis:100%}}
@media (prefers-reduced-motion:reduce){.tape{overflow-x:auto;white-space:nowrap}.tape-set{flex-wrap:nowrap}}
/* what matters now: three facts and the scale of usual days */
.pulse{display:grid;gap:16px;margin:8px 0 14px;background:var(--panel);border-radius:20px;padding:20px 22px}
.pulse h2{margin:0 0 12px}.pulse h3{margin:4px 0 8px;font-size:15px}.pulse .meta{margin:8px 0 0}
.pfs{list-style:none;margin:0;padding:0;display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr))}
.pf{background:var(--bg);border-radius:14px;padding:14px 16px;display:flex;flex-direction:column;gap:4px;min-width:0}
.pf p{margin:0}.pfhead{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:17px;font-variant-numeric:tabular-nums}
.pftitle{font-weight:600;font-size:17px;line-height:1.3;overflow-wrap:anywhere}.pfdetail{color:var(--muted);font-size:14px;line-height:1.4}
.pfgo{margin-top:auto;padding-top:6px;font-size:14px}.pfquiet{font-size:17px;margin:0}
.swfield{position:relative;height:calc(var(--lanes)*40px + 8px);border-radius:12px;
background:linear-gradient(90deg,color-mix(in srgb,var(--bad) 12%,transparent),transparent 27%,color-mix(in srgb,var(--text) 9%,transparent) 29% 71%,transparent 73%,color-mix(in srgb,var(--ok) 12%,transparent))}
.swfield::after{content:"";position:absolute;left:50%;top:0;bottom:0;border-left:1px dashed var(--line2)}
.sw{position:absolute;z-index:1;top:calc(var(--lane)*40px + 6px);transform:translateX(-50%);display:grid;justify-items:center;gap:2px;color:var(--text);font-size:12px;font-weight:600;line-height:1.2;text-decoration:none}
.sw i{width:14px;height:14px;border-radius:50%;background:var(--muted);box-shadow:0 0 0 3px var(--panel)}
.sw.neg i{background:var(--bad);box-shadow:0 0 0 3px var(--panel),0 0 14px 4px color-mix(in srgb,var(--bad) 55%,transparent)}
.sw.pos i{background:var(--ok);box-shadow:0 0 0 3px var(--panel),0 0 14px 4px color-mix(in srgb,var(--ok) 55%,transparent)}
.sw.calm span{color:var(--muted)}.sw:hover span,.sw:focus-visible span{color:var(--accent)}
.sw:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:8px}
.swaxis{display:grid;grid-template-columns:1fr auto 1fr;font-size:12px;color:var(--muted);margin-top:4px}.swaxis span:last-child{text-align:right}
@media (min-width:980px){.pulse:has(.pscale){grid-template-columns:minmax(0,1.9fr) minmax(0,1fr);gap:28px}}
/* the sober chart: neutral line, the trail of an ordinary day, light only where it was left */
.halo{fill:var(--text);fill-opacity:.1}.lit{fill:none;stroke-width:3.4;stroke-linecap:round}
.lit.up{stroke:var(--ok);filter:drop-shadow(0 0 4px var(--ok))}.lit.down{stroke:var(--bad);filter:drop-shadow(0 0 4px var(--bad))}
.level line{stroke:var(--warn);stroke-width:1.2;stroke-dasharray:2 4}.level text,.mword{paint-order:stroke;stroke:var(--panel);stroke-width:4px;stroke-linejoin:round}
.level text{fill:var(--warn)}.mword{fill:var(--text);font-weight:600}
.lasttag rect{fill:var(--text)}.lasttag text{fill:var(--panel);font-weight:600}
.stem{opacity:0}g:hover>.stem,.mk:hover .stem,.mk:focus-visible .stem{opacity:.6}
.ckey{margin:4px 6px 8px}.ckey i{display:inline-block;vertical-align:middle;margin-right:6px;border-radius:4px}
.ckhalo{width:18px;height:10px;background:color-mix(in srgb,var(--text) 16%,transparent)}.ckey .ckhot{width:18px;height:4px;margin-left:4px;background:linear-gradient(90deg,var(--ok) 50%,var(--bad) 50%)}
.symswing{max-width:460px;margin:10px 0 4px}.symswing .swfield{height:30px}.symswing .sw{top:8px}
.rangerow{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 16px}
.period{margin:0;font-weight:600;font-variant-numeric:tabular-nums}.period small{color:var(--muted);font-weight:400}
.symmenu{position:relative}.symmenu summary{list-style:none;cursor:pointer}.symmenu summary::-webkit-details-marker{display:none}
.symmenu>div{position:absolute;right:0;top:calc(100% + 8px);z-index:9;display:grid;gap:6px;min-width:210px;padding:10px;background:var(--panel);border:1px solid var(--line2);border-radius:16px;box-shadow:0 12px 36px rgba(0,0,0,.28)}
a.brand{color:var(--text);text-decoration:none}
@media (max-width:760px){.symacts:has(.symmenu){overflow:visible}.symmenu>div{right:auto;left:0}}
@media (prefers-reduced-motion:no-preference){.chart .lit{animation:areain .8s ease-out 1s both}.sw i{animation:popin .45s cubic-bezier(.3,1.4,.5,1) both}}
"""
