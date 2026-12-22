"""Single-file local viewer. No project data or external JS libraries required."""
from html import escape
import json


def render_single(data, image):
    encoded = json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    encoded = encoded.replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    return (HEAD+escape(data["summary"]["file"])+'</h1><div id="stats"></div></header>'
            +'<main><aside><img alt="静态 SVG" src="'+escape(image)+'">'+BODY+encoded+SCRIPT)


HEAD = r"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';img-src data:;script-src 'unsafe-inline';style-src 'unsafe-inline';base-uri 'none'">
<title>SVG 结构解析</title>
<style>
*{box-sizing:border-box}body{margin:auto;padding:24px;max-width:1580px;color:#142f48;background:#f4f7fa;font:14px/1.6 system-ui,"Microsoft Yahei",sans-serif}
header{margin:0 0 18px}h1{font-size:22px;overflow-wrap:anywhere;margin:4px 0}b{font-size:12px;letter-spacing:.1em;color:#06786c}
#stats,small,p{color:#50657b}main{display:grid;grid-template-columns:minmax(0,45fr) minmax(0,55fr);gap:16px}
aside,section{min-width:0;border:1px solid #dae3eb;background:white;padding:18px;border-radius:14px}
img{width:100%;max-height:48vh;display:block;background:#f7f8fc;border-radius:6px;cursor:zoom-in}
img.expanded{position:fixed;inset:0;height:100vh;max-height:none;object-fit:contain;z-index:10;cursor:zoom-out}
select,input,button{font:inherit;padding:7px 10px;border-radius:7px;background:white;border:1px solid #ced9e5;color:inherit}
button,select,summary{cursor:pointer}nav,#counts,#scope{display:flex;flex-wrap:wrap;gap:6px}
nav input,#group{flex:1;min-width:130px}#scope{align-items:center}#scope[hidden]{display:none}
#context,#stats{overflow-wrap:anywhere}button:disabled{opacity:.5;cursor:default}
button:hover,summary:hover{color:#2362ae;background:#f7faff}
details{border-top:1px solid #dde7ed}summary{overflow-wrap:anywhere;padding:12px 4px}
#list{max-height:70vh;overflow:auto}code{color:#125796;margin-right:8px;font-weight:600}
pre{font:12px/1.6 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f7fa;padding:10px;border-radius:6px}
#counts button{font-size:12px;overflow-wrap:anywhere}#number{margin:10px 0;display:block}small{display:block;margin:9px 0}
@media(max-width:780px){main{grid-template-columns:100%}body{padding:12px}aside,section{padding:12px}
#scope{justify-content:space-between}#group{order:1;flex-basis:100%;width:100%}}
</style><body><header><b>SVG　/　拓扑结构解析</b><h1>"""


BODY = r"""
<small>点击放大。静态预览固定为报告原图，成对状态仅显示 static。分组筛选会更新统计、模板和列表，含全部状态。坐标采用 SVG 用户坐标。</small>
<h3>按模板查看</h3><div id="counts"></div><p id="anno"></p></aside>
<section>
<div id="scope"><label for="group">分组范围</label><select id="group"></select><button id="up">上一级</button></div>
<small id="context"></small>
<nav><select id="cat" aria-label="分类"></select>
<input id="q" aria-label="搜索" placeholder="搜索编号、模板、事件或文本"><button id="clear">清空搜索</button></nav>
<small id="number"></small><div id="list"></div></section></main>
<script type="application/json" id="json">"""
SCRIPT = r"""</script><script>
const $=id=>document.getElementById(id),model=JSON.parse($('json').textContent),s=model.summary;
$('anno').textContent=s.annotation||'';
const photo=document.querySelector('img'); photo.onclick=()=>photo.classList.toggle('expanded');
document.onkeydown=e=>{if(e.key==='Escape')photo.classList.remove('expanded')};
const tree=model.group_tree||[], byUid=new Map(tree.map(g=>[g.uid,g]));
const categories={events:'事件',icons:'图元',texts:'文本',links:'连线候选',shapes:'图形',groups:'容器节点',checks:'检查'};
const group=$('group'), cat=$('cat'), base=s.scope&&byUid.get(s.scope.uid);
const groupLabel=g=>g.uid+'　'+g.label+(g.hidden?'（隐藏）':'');
if(tree.length){
 categories.group_tree='分组层级';
 if(!base)group.add(new Option('全部分组及组外内容',''));
 const choices=document.createDocumentFragment();
 for(const g of tree){
  const indent='　'.repeat(Math.max(0,g.depth-(base?base.depth:1)));
  choices.append(new Option(indent+'第 '+g.depth+' 层 · '+groupLabel(g)+'　'+g.stats.icons+' 图元 / '+g.stats.events+' 事件',g.uid));
 }
 group.append(choices);
 group.value=base?base.uid:'';
}else $('scope').hidden=true;
let scoped={},exact='';
function scopeChanged(){
 const g=byUid.get(group.value);
 const matches=path=>path===g.path||path.startsWith(g.path+'/');
 const previous=cat.value;
 cat.textContent='';
 for(const [k,title] of Object.entries(categories)){
  scoped[k]=g?model[k].filter(r=>matches(r.path)||(k==='checks'&&r.paths&&r.paths.some(matches))):model[k];
  cat.add(new Option(title+'　'+scoped[k].length,k));
 }
 cat.value=previous||Object.keys(categories).find(k=>scoped[k].length)||'events';
 $('up').disabled=!g||g===base;
 $('context').textContent=g?g.path+'　·　直接子组 '+g.children.length+'，本组直属图元 '+g.direct.icons+'、事件 '+g.direct.events+'、文本 '+g.direct.texts+'。下方列表包含子组。':'';
 const owners=new Set(scoped.events.map(e=>e.owner));
 const stats=[scoped.icons.length+' 个图元',owners.size+' 组事件绑定',scoped.events.length+' 条事件',scoped.texts.length+' 个文本节点'];
 if(tree.length)stats.unshift(scoped.group_tree.length+' 个 g 分组');
 if(!g&&tree.length)stats.unshift(tree.filter(r=>r.is_layer).length+' 个顶层分组');
 if(g)stats.unshift(groupLabel(g));
 $('stats').textContent=stats.join('　·　');
 const counts=new Map();
 for(const r of scoped.icons)counts.set(r.icon,(counts.get(r.icon)||0)+1);
 $('counts').textContent=counts.size?'':'当前范围没有图元';
 for(const [icon,count] of counts){
  const btn=document.createElement('button');
  btn.textContent=icon+' × '+count;
  btn.onclick=()=>{cat.value='icons';$('q').value='';exact=icon;show()};
  $('counts').append(btn);
 }
 resetSearch();
}
function resetSearch(){exact='';$('q').value='';show()}
function show(){
 const name=cat.value,q=$('q').value.toLowerCase().trim();
 const rows=scoped[name].filter(r=>(!exact||r.icon===exact)&&(!q||JSON.stringify(r).toLowerCase().includes(q)));
 $('number').textContent=(exact?exact+'　':'')+'共 '+rows.length+' 条，展开查看字段、关联编号及原始节点路径';
 const list=$('list');list.textContent='';
 for(const r of rows){
 const d=document.createElement('details'),h=document.createElement('summary'),u=document.createElement('code');
 u.textContent=r.uid||r.level;h.append(u);
 const label=name==='group_tree'?['第 '+r.depth+' 层',r.label,r.stats.icons+' 图元',r.stats.events+' 事件',r.stats.texts+' 文本',r.hidden?'隐藏':'']:
  name==='events'?[r.type,r.key,r.key===r.label?'':r.label]:name==='icons'?[r.icon,r.state,(r.events||[]).join(' ')]:name==='texts'?[r.text,r.anchor]:[r.code,r.message,r.tag,r.start,r.end,r.original_id,r.attrs&&r.attrs.class,r.state];
 if(!group.value&&r.layer_label&&r.layer!==r.uid)label.unshift(r.layer_label);
 h.append(document.createTextNode(label.filter(Boolean).join('　·　').slice(0,180)));d.append(h);
 d.ontoggle=()=>{
  if(!d.open||d.childElementCount!==1)return;
  if(name!=='checks'&&byUid.has(r.uid)&&group.value!==r.uid){
   const select=document.createElement('button');select.textContent='只看这个分组';
   select.onclick=()=>{group.value=r.uid;scopeChanged()};
   d.append(select);
  }
  const p=document.createElement('pre');p.textContent=JSON.stringify(r,null,2);d.append(p);
 };
 list.append(d);
 }
 list.scrollTop=0;
}
$('up').onclick=()=>{const g=byUid.get(group.value);group.value=byUid.has(g.parent)?g.parent:'';scopeChanged()};
group.onchange=scopeChanged;
$('q').oninput=show;cat.onchange=$('clear').onclick=resetSearch;scopeChanged();
</script></body></html>"""
