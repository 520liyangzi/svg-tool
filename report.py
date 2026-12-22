"""Self-contained HTML report. SVG previews are supplied as sanitized image data URLs."""
from collections import Counter
import json
from html import escape
import re


def _pane(doc, side, preview):
    stats = doc["summary"]
    canvas = stats.get("canvas", {})
    size = " × ".join(str(canvas.get(k) or "–") for k in ("width", "height"))
    filename = escape(str(stats["file"]))
    count = sum(stats.get("event_types", {}).values())
    cards = [(stats.get("icon_count", 0), "图元实例"),
             (stats.get("event_groups", 0), "事件组"),
             (count, "事件配置"),
             (stats.get("text_count", 0), "文本节点")]
    stats_html = "".join('<div><b>%s</b> %s</div>' % (escape(str(x)), y) for x, y in cards)
    if preview and re.fullmatch(r"data:image/svg\+xml;base64,[a-zA-Z0-9+/=\n]+", preview):
        figure = (f'<button type="button" class="view" aria-label="放大图 {side}">'
                  f'<img src="{escape(preview)}" alt="图 {side} 静态预览">'
                  '<span class="zoom">＋ 放大</span></button>')
    else:
        figure = '<div class="view empty">无静态预览</div>'
    return f'''<section class="pane">
      <header><span class="tag {side}">{side}</span><strong>{filename}</strong><small>{escape(size)}</small></header>
      {figure}
      <div class="cards">{stats_html}</div></section>'''


def _index(doc):
    summary = doc["summary"]
    layers = {}
    for section in ("icons", "texts"):
        for item in doc[section]:
            key = item.get("layer_key") or ""
            if key not in layers:
                layers[key] = {"layer_key": key, "layer_label": item.get("layer_label") or "",
                               "icons": {}, "texts": Counter()}
            group = layers[key]
            if section == "texts":
                group["texts"][item["text"]] += 1
            else:
                entry = group["icons"].setdefault(item["icon"], {"n": 0, "states": Counter()})
                entry["n"] += 1
                entry["states"][item.get("state") or "other"] += 1
    events = [{k: e.get(k) for k in ("uid", "type", "key", "label", "icons", "owner",
                                     "layer_key", "layer_label")}
              for e in doc["events"]]
    return {"summary": summary, "layers": list(layers.values()), "events": events,
            "checks": doc.get("checks", [])}


def render_report(a, b, diff, preview_a=None, preview_b=None):
    """Return a complete UTF-8 document. Render user-controlled fields only as text."""
    payload = json.dumps([_index(a), _index(b), diff], ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False)
    payload = payload.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    notes = " ".join(escape(str(doc["summary"].get("annotation") or "")) for doc in (a, b)).strip()
    if notes:
        notes = '<p class="annotation">' + notes + '</p>'
    return (_HEAD + _pane(a, "A", preview_a) + _pane(b, "B", preview_b) + '</div>' + notes +
            _MIDDLE + payload + _END)


_HEAD = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SVG 拓扑图对比</title>
<style>
*{box-sizing:border-box}
:root{color-scheme:light;--ink:#122438;--light:#576b7c;--line:#dbe3eb;--blue:#225aaf;--teal:#05796c}
body{margin:0;font:14px/1.55 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft Yahei",sans-serif;background:#f3f6fa;color:var(--ink)}
button,select,input{font:inherit;color:inherit}button,select,summary{cursor:pointer}button{border:0;background:transparent}button:focus-visible,select:focus-visible,input:focus-visible,summary:focus-visible{outline:3px solid #7aa7e6;outline-offset:1px}
small,.sub{font-size:12px;color:var(--light)}.wrap{max-width:1440px;margin:auto;padding:0 3.5%}
.top{background:white;border-bottom:1px solid var(--line)}
.top .wrap,.pane header,.row,.actions,.cards,nav,.toolbar,.filters,.foot{display:flex;align-items:center;gap:12px}
.top .wrap{height:70px}
.brand{width:34px;height:34px;border-radius:9px;background:#16334f;color:#fff;padding:6px;flex:none}
h1{margin:0;font-size:21px;letter-spacing:.015em;font-weight:700}.top small{margin-left:4px;padding-left:16px;border-left:1px solid var(--line)}
.actions,.pane header small,.foot .next{margin-left:auto;flex-shrink:0}
.btn,select,input{border:1px solid #ced9e5;background:#fff;padding:7px 12px;border-radius:7px;font-size:13px;min-height:36px}
.btn:hover,select:hover{background:#f2f6fb}.btn:disabled{opacity:.48;cursor:auto}
main{padding-bottom:30px!important}.preview{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;margin-top:20px}
.pane,.panel{background:white;border:1px solid var(--line);border-radius:13px;overflow:hidden;box-shadow:0 2px 4px #10263c05}
.pane header{padding:13px 18px;gap:10px}.pane strong{overflow-wrap:anywhere;font-size:15px}
.tag{display:inline-flex;align-items:center;justify-content:center;font-weight:700;width:24px;height:24px;flex:none;border-radius:6px}
.A{background:#e6efff;color:var(--blue)}.B{background:#daf4ee;color:var(--teal)}
.view{width:100%;padding:0;display:block;background:#f7f8fc;position:relative;overflow:hidden;text-align:center;cursor:zoom-in}
.view img{display:block;margin:auto;width:100%;height:clamp(207px,20vw,308px);object-fit:contain}
.view.empty{padding:70px 0;color:var(--light);cursor:default}
.zoom{position:absolute;right:10px;bottom:10px;font-size:12px;border:1px solid #dde4ed;background:#ffffffed;padding:3px 7px;border-radius:6px;color:#496079}
.view:hover .zoom{color:var(--blue);border-color:#a3bfec}
.cards{padding:12px 9px;justify-content:space-between;gap:0}.cards div{flex:1;font-size:12px;text-align:center;color:var(--light);border-right:1px solid var(--line)}.cards div:last-child{border:none}.cards b{font-size:18px;vertical-align:baseline;color:var(--ink);padding-right:4px}
.annotation{padding:8px 13px;background:#e4edf9;color:#2c537f;font-size:13px;border-radius:7px;margin:12px 0 0}.note{margin:10px 3px 18px;font-size:12px;color:var(--light)}.note b{font-weight:600}
nav{gap:22px;overflow-x:auto;padding:0 20px;border-bottom:1px solid var(--line)}nav button{white-space:nowrap;padding:15px 0 13px;border-bottom:3px solid transparent;color:#536880;font-size:14px;font-weight:600}nav button:hover,nav button.on{color:#1559a9}nav button.on{border-bottom-color:#2067c6}
nav span{font-size:12px;background:#f1f4f8;margin-left:6px;padding:1px 6px;border-radius:6px}
nav .on span{background:#e7f1ff}
.toolbar{justify-content:space-between;padding:15px 20px;flex-wrap:wrap;gap:8px 14px}.toolbar .sub{flex:1;min-width:250px}
.filters{gap:8px;flex-wrap:wrap;max-width:100%}input{max-width:100%;width:218px}
#layer{max-width:min(270px,100%)}small.layer{color:var(--blue);overflow-wrap:anywhere}
[hidden]{display:none!important}.scroll{overflow-x:auto}
table{font-size:13px;text-align:left;width:100%;border-spacing:0;table-layout:fixed}
td,th{padding:11px 20px;border-top:1px solid #e8edf3;overflow-wrap:anywhere;vertical-align:top}
th{color:#53677c;font-weight:600;font-size:12px;background:#f6f8fb}
tbody tr:hover{background:#fafcfe}.key,pre,.mono{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}
.key{font-size:13px;color:#213f62}.key small{font-family:inherit;font-size:11px}
.strip{font-weight:600;min-width:58px;font-size:12px;display:inline-block;padding:3px 9px;text-align:center;border-radius:6px}
.added{color:#006b58;background:#e4f6ef}.removed{color:#a03745;background:#fceced}.modified{color:#965213;background:#fef1d9}.same{color:#516477;background:#edf1f6}
details summary{color:#274d79;overflow-wrap:anywhere}details[open] summary{margin-bottom:10px;font-weight:600}
.detailsgrid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.detailsgrid pre{min-width:0;margin:0;background:#f4f7fa;padding:10px;border-radius:5px;font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:260px;overflow:auto}
.field{margin:12px 0 4px;font-size:12px;color:var(--light);overflow-wrap:anywhere}
.eventval{font-size:14px}.eventval small,.key small,td .sub{display:block;margin-top:3px}
.num{font-size:16px;font-weight:650}.meter{height:4px;border-radius:4px;margin-top:5px;background:#3675c9}.meter.teal{background:#18a28e}
.empty{padding:36px 20px;text-align:center;color:var(--light)}.foot{border-top:1px solid var(--line);padding:12px 20px}.foot .next{display:flex;gap:6px}
dialog{width:min(1200px,96vw);border:0;padding:14px;border-radius:14px;background:white;max-height:96vh}dialog::backdrop{background:#0c2139bf}
dialog .row{justify-content:space-between;margin-bottom:12px}dialog img{display:block;width:100%;height:auto;max-height:76vh;object-fit:contain}dialog .scroll{background:#f7f8fc}dialog img.wide{max-height:none;width:145%;min-width:950px}
@media(max-width:920px){.wrap{padding:0 16px}.preview{gap:10px}.cards div{font-size:11px}.cards b{display:block}.top small{display:none}td,th{padding:10px 12px}.pane header small{display:none}.pane strong{font-size:14px}}
@media(max-width:680px){.wrap{padding:0 10px}h1{font-size:17px}.top .wrap{gap:9px;height:56px}.brand{width:28px;height:28px}.preview{grid-template-columns:minmax(0,1fr);margin-top:12px}.view img{height:clamp(165px,48vw,245px)}.pane header{padding:9px 12px}.pane header small{display:block}.cards{padding:6px 4px}.cards b{font-size:15px}nav{gap:16px;padding:0 12px}.toolbar{padding:10px 12px}.filters{width:100%}.filters input{flex:1;min-width:130px}.foot{padding:10px;gap:4px}.foot .btn{padding:4px 7px}.note{font-size:11px}table{min-width:570px}.top .btn{font-size:12px;padding:5px 9px}.detailsgrid{grid-template-columns:1fr}}
@media print{.top .wrap{height:58px}body{background:white}.preview{grid-template-columns:1fr 1fr}.actions,.zoom,.filters,.foot .next,nav button:not(.on){display:none}.panel,.scroll{overflow:visible}tr{break-inside:avoid}}
</style>
</head><body>
<header class="top"><div class="wrap">
<svg class="brand" viewBox="0 0 24 24" fill="none" aria-hidden="true" stroke="currentColor" stroke-width="1.8"><path d="M5 9v6m4 4h6m0-14H9m10 4v6"/><rect x="2" y="2" width="6" height="6" rx="1.6"/><rect x="2" y="16" width="6" height="6" rx="1.6"/><rect x="16" y="2" width="6" height="6" rx="1.6"/><circle cx="19" cy="19" r="3" fill="#64d9c8" stroke="#64d9c8"/></svg>
<h1>SVG 拓扑图对比</h1><small>图 A → 图 B　/　静态结构分析</small>
<div class="actions"><button class="btn" id="download">导出差异 JSON</button></div></div></header>
<main class="wrap"><div class="preview">'''

_MIDDLE = r'''
<p class="note"><b>读图提示</b>　预览按静态分支显示。图元统计包含 static 和 active 两套状态，不能直接当作设备数。对比方向为 A → B，差异本身不代表业务错误。仅 A 或仅 B 表示未配对，未必是实际删除或新增的设备。</p>
<section class="panel">
<nav id="tabs" aria-label="对比视图"></nav>
<div class="toolbar"><div class="sub" id="help"></div>
<div class="filters">
<select id="layer" aria-label="图层"></select>
<select id="section" aria-label="差异类别"></select>
<select id="filter" aria-label="差异状态"></select>
<input type="search" id="q" placeholder="搜索名称、内容或编号" aria-label="搜索">
</div></div>
<div class="scroll" id="results" aria-live="polite"><noscript>请使用启用了 JavaScript 的浏览器打开本地报告，以查看对比明细。</noscript></div>
<div class="foot"><small id="range"></small><div class="next"><button class="btn" id="prev">上一页</button><button class="btn" id="next">下一页</button></div></div>
</section>
<p class="note">按事件 ID 或标题对照配置。自动推定的图元匹配需结合原图复核。报告未执行 Canvas 点击，也未校验接口返回或业务预期。</p>
</main>
<dialog id="modal"><div class="row"><strong id="cap"></strong><div class="actions"><button class="btn" id="wide">放大</button><button class="btn" id="close">关闭</button></div></div><div class="scroll"><img alt="放大预览" id="big"></div></dialog>
<script type="application/json" id="data">'''
_END = r'''</script>
<script>
"use strict";
const $=id=>document.getElementById(id);
const [a,b,diff]=JSON.parse($('data').textContent);
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e};
const labels=new Map(Object.entries({icons:'图元',events:'事件',texts:'文本',links:'连线',shapes:'图形',canvas:'画布',structure:'结构',templates:'模板',checks:'检查'}));
const methods=new Map(Object.entries({canvas:"根画布",event_key:"相同事件类型和唯一键",event_owner:"事件所属节点及数组序号",stable:"稳定标识和状态",stable_role:"稳定标识和模板",stable_path:"稳定标识和节点路径",event_role:"事件键、模板和状态",endpoints:"显式连线端点",geometry:"几何位置相同（推断）",same_text:"唯一同名文本（推断）",role:"剩余模板唯一（推断）",path:"同类节点路径（推断）",unmatched:"未找到唯一配对",document:"文档结构"}));
const stateNames=new Map([['static','静态'],['active','激活'],['other','未分支']]);
const names=new Map(Object.entries({added:'仅 B',removed:'仅 A',modified:'变化',same:'一致'}));
const val=x=>x===undefined?'—':typeof x==='string'?x:JSON.stringify(x,null,2);
const text=x=>x==null?'—':String(x);
const events=d=>d.events.filter(e=>e.type==='messageTip');
function pairTips(){
 const index=new Map();
 for(const [side,doc] of [['a',a],['b',b]]) for(const e of events(doc)){
  const key=e.key==null||e.key===''?side+'/'+e.uid:String(e.key);
  const layer_key=e.layer_key||'',pair=JSON.stringify([layer_key,key]);
  if(!index.has(pair))index.set(pair,{key,layer_key,layer_label:e.layer_label,a:[],b:[]});
  index.get(pair)[side].push(e);
 }
 return [...index.values()].map(g=>{
  const {key,layer_key,layer_label,a:left,b:right}=g;
  const kind=!left.length?'added':!right.length?'removed':val(left.map(x=>x.label))===val(right.map(x=>x.label))?'same':'modified';
  return {key,layer_key,layer_label,left,right,kind};
 });
}
const rank={modified:0,removed:1,added:2,same:3};
const byStatus=(x,y)=>rank[x.kind]-rank[y.kind];
const tips=pairTips().sort(byStatus);
function counts(x,y){
 const v=new Map(Object.entries(x)),w=new Map(Object.entries(y));
 return [...new Set([...v.keys(),...w.keys()])].map(key=>{
  const p=v.get(key),q=w.get(key),left=p?.n??p??0,right=q?.n??q??0;
  return {key,left,right,p,q,kind:!left?'added':!right?'removed':left===right?'same':'modified'};
 }).sort((x,y)=>byStatus(x,y)||Math.abs(y.right-y.left)-Math.abs(x.right-x.left));
}
function layerCounts(section){
 const x=new Map(a.layers.map(l=>[l.layer_key,l])),y=new Map(b.layers.map(l=>[l.layer_key,l]));
 const result=[];
 for(const layer_key of new Set([...x.keys(),...y.keys()])){
  const left=x.get(layer_key),right=y.get(layer_key),layer_label=(left||right).layer_label;
  for(const r of counts(left?.[section]||{},right?.[section]||{}))result.push({...r,layer_key,layer_label});
 }
 return result;
}
const icons=layerCounts('icons'),texts=layerCounts('texts');
const maxOf=rows=>rows.reduce((n,r)=>Math.max(n,r.left,r.right),1);
const checks=[...a.checks.map(r=>({...r,side:'A'})),...b.checks.map(r=>({...r,side:'B'}))];
const views=[
 {id:'tips',name:'提示对照',rows:tips,desc:'在同一图层内按 messageTip ID 对照提示文字。',heads:['状态','提示 ID','A · 提示文字','B · 提示文字'],widths:[14,32,27,27]},
 {id:'icons',name:'图元统计',rows:icons,desc:'分层统计各 data-icon 模板的实例数。位置、状态等变化见差异明细。',heads:['数量变化','图元类型','A · 实例','B · 实例'],widths:[16,32,26,26],max:maxOf(icons)},
 {id:'texts',name:'文本统计',rows:texts,desc:'分层统计各文本内容的出现次数。位置或属性变化见差异明细。',heads:['数量变化','文本内容','A · 次数','B · 次数'],widths:[16,32,26,26],max:maxOf(texts)},
 {id:'changes',name:'差异明细',rows:diff.changes,desc:'展开记录查看匹配依据与字段变化。缺少稳定标识时，自动匹配仅供核对。',heads:['状态','类别','对比对象及字段','节点 A → B'],widths:[12,12,56,20]},
 {id:'checks',name:'基础检查',rows:checks,desc:'可疑配置与解析限制按图列出，请结合原始 SVG 复核。',heads:['图','级别','检查项','说明及位置'],widths:[9,14,25,52]}
].filter(v=>v.id!=='tips'||v.rows.length);
// Keep the chosen layer even when that layer has no rows on the next tab.
const layerOptions=new Map();
for(const v of views)for(const r of v.rows){
 if(v.id!=='checks')layerOptions.set(JSON.stringify(r.layer_key||''),r.layer_label||'未分层 / 整图');
}
$('layer').append(new Option('全部图层',''));
for(const [id,title] of layerOptions)$('layer').add(new Option(title,id));
function statusCell(tr,kind){
 const td=tr.insertCell();td.append(node('span',names.get(kind)||kind,'strip '+kind));
}
function renderTip(td,items){
 if(!items.length)td.textContent='—';
 for(const e of items){
  const part=node('div',text(e.label),'eventval');
  part.append(node('small',[e.uid,...(e.icons||[])].join(' · '),'mono'));td.append(part);
 }
}
function renderCount(td,n,entry,max){
 td.append(node('span',n,'num'));
 if(n){const line=node('div',null,'meter'+(td.cellIndex===3?' teal':''));line.style.width=100*n/max+'%';td.append(line)}
 if(entry?.states){
  const states=Object.entries(entry.states).map(([key,v])=>(stateNames.get(key)||key)+' × '+v);
  if(states.length)td.append(node('small',states.join(' · '),'sub'));
 }
}
function renderChange(tr,r){
 statusCell(tr,r.kind);
 tr.insertCell().textContent=labels.get(r.section)||r.section;
 const block=node('details'),title=node('summary',text(r.label));
 if(r.layer_label)title.append(node('small',r.layer_label,'sub layer'));
 const fields=r.changes||[];
 if(fields.length)title.append(node('small',fields.slice(0,3).map(c=>c.field).join(' · ').slice(0,120)+(fields.length>3?' …':''),'sub mono'));
 block.append(title);
 block.ontoggle=()=>{
  if(!block.open||block.childElementCount>1)return;
  block.append(node('small','匹配依据　'+(methods.get(r.match)||r.match||'未配对')));
  for(const [side,where] of [["A",r.before_path],["B",r.after_path]])if(where)block.append(node("small",side+"  "+where,"sub mono"));
  for(const x of fields.length?fields:[{field:'记录',before:r.before,after:r.after}]){
   block.append(node('div',text(x.field),'field mono'));
   const grid=node('div',null,'detailsgrid');
   grid.append(node('pre','A  '+val(x.before)),node('pre','B  '+val(x.after)));block.append(grid);
  }
 };
 tr.insertCell().append(block);tr.insertCell().append(node('span',text(r.before_uid)+' → '+text(r.after_uid),'key'));
}
function row(tr,r,v){
 if(v.id==='tips'){
  statusCell(tr,r.kind);const td=tr.insertCell();td.append(node('span',r.key,'key'));
  if(r.layer_label)td.append(node('small',r.layer_label,'sub layer'));
  renderTip(tr.insertCell(),r.left);renderTip(tr.insertCell(),r.right);
 }else if(v.id==='icons'||v.id==='texts'){
  const delta=r.right-r.left,tag=delta>0?'added':delta<0?'removed':'same';
  tr.insertCell().append(node('span',delta>0?'+'+delta:delta===0?'持平':String(delta),'strip '+tag));
  const td=tr.insertCell();td.append(node('span',r.key||'（空文本）',v.id==='icons'?'key':''));
  if(r.layer_label)td.append(node('small',r.layer_label,'sub layer'));
  renderCount(tr.insertCell(),r.left,r.p,v.max);renderCount(tr.insertCell(),r.right,r.q,v.max);
 }else if(v.id==='changes')renderChange(tr,r);
 else{
  tr.insertCell().append(node('span',r.side,'tag '+r.side));tr.insertCell().textContent=r.level;
  tr.insertCell().append(node('span',r.code,'key'));
  const last=tr.insertCell();last.append(node('div',r.message),node('small',r.path,'sub mono'));
 }
}
let page=0,current=views[0];const size=30;
function show(){
 const v=current,q=$('q').value.trim().toLowerCase(),filter=$('filter').value,sect=$('section').value;
 const layer=$('layer').hidden?'':$('layer').value;
 const rows=v.rows.filter(r=>(!layer||JSON.stringify(r.layer_key||'')===layer)&&(!filter||r.kind===filter)&&(!sect||r.section===sect)&&(!q||JSON.stringify(r).toLowerCase().includes(q)));
 const total=rows.length,base=page*size;
 const table=node('table'),head=table.createTHead().insertRow(),body=table.createTBody();
 v.heads.forEach((h,i)=>{const cell=node('th',h);cell.style.width=v.widths[i]+'%';head.append(cell)});
 for(const r of rows.slice(base,base+size))row(body.insertRow(),r,v);
 $('results').textContent='';$('results').append(total?table:node('div',v.rows.length?'没有符合条件的记录':v.id==='checks'?'未发现基础检查异常':'没有差异记录','empty'));
 $('range').textContent=total?(base+1)+'–'+Math.min(base+size,total)+' / '+total+' 条':'0 条';
 $('prev').disabled=!page;$('next').disabled=base+size>=total;
}
function selectView(v){
 current=v;page=0;$('q').value='';$('help').textContent=v.desc;
 $('layer').hidden=layerOptions.size<2||v.id==='checks';
 for(const el of $('tabs').children){const active=el.dataset.id===v.id;el.classList.toggle('on',active);el.setAttribute('aria-pressed',String(active))}
 for(const [id,key,prompt] of [['filter','kind','全部状态'],['section','section','全部类别']]){
  const option=$(id);option.textContent='';option.append(new Option(prompt,''));
  const values=[...new Set(v.rows.map(r=>r[key]).filter(Boolean))];
  for(const value of values)option.add(new Option((id==='filter'?names:labels).get(value)||value,value));
  option.hidden=values.length<2;
 }
 show();
}
for(const v of views){
 const btn=node('button',v.name);btn.dataset.id=v.id;btn.append(node('span',v.rows.length));btn.onclick=()=>selectView(v);$('tabs').append(btn);
}
for(const id of ['q','section','filter','layer'])$(id).oninput=()=>{page=0;show()};
$('prev').onclick=()=>{page--;show()};$('next').onclick=()=>{page++;show()};
$('download').onclick=()=>{
 const file=new Blob([JSON.stringify(diff,null,2)],{type:'application/json'});
 const link=node('a');link.href=URL.createObjectURL(file);link.download='svg_diff.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000)
};
for(const el of document.querySelectorAll('button.view')){
 el.onclick=()=>{
  $('big').src=el.querySelector('img').src;$('big').className='';$('wide').textContent='放大';
  $('cap').textContent=el.closest('section').querySelector('strong').textContent;
  $('modal').showModal();
 };
}
$('wide').onclick=()=>{$('wide').textContent=$('big').classList.toggle('wide')?'适应窗口':'放大'};
$('close').onclick=()=>$('modal').close();
selectView(views[0]);
</script></body></html>'''
