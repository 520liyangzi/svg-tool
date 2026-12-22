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
button,select,summary{cursor:pointer}nav,#counts{display:flex;flex-wrap:wrap;gap:6px}nav input{flex:1;min-width:130px}
button:hover,summary:hover{color:#2362ae;background:#f7faff}
details{border-top:1px solid #dde7ed}summary{overflow-wrap:anywhere;padding:12px 4px}
#list{max-height:70vh;overflow:auto}code{color:#125796;margin-right:8px;font-weight:600}
pre{font:12px/1.6 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f7fa;padding:10px;border-radius:6px}
#counts button{font-size:12px}#number{margin:10px 0;display:block}small{display:block;margin:9px 0}
@media(max-width:780px){main{grid-template-columns:100%}body{padding:12px}aside,section{padding:12px}}
</style><body><header><b>SVG　/　拓扑结构解析</b><h1>"""


BODY = r"""
<small>点击预览放大。静态图仅展示成对状态中的 static 分支，图元统计含全部状态。坐标采用 SVG 用户坐标。</small>
<h3>按模板查看</h3><div id="counts"></div><p id="anno"></p></aside>
<section><nav><select id="cat" aria-label="分类"></select>
<input id="q" placeholder="搜索编号、模板、事件或文本"><button id="clear">清空</button></nav>
<small id="number"></small><div id="list"></div></section></main>
<script type="application/json" id="json">"""
SCRIPT = r"""</script><script>
const $=id=>document.getElementById(id),model=JSON.parse($('json').textContent),s=model.summary;
$('stats').textContent=s.icon_count+' 个图元　 ·　'+s.event_groups+' 组事件绑定　 ·　'+s.event_count+' 条事件　 ·　'+s.text_count+' 个文本节点';
$('anno').textContent=s.annotation||'';
const photo=document.querySelector('img'); photo.onclick=()=>photo.classList.toggle('expanded');
document.onkeydown=e=>{if(e.key==='Escape')photo.classList.remove('expanded')};
for(const [k,title] of Object.entries({events:'事件',icons:'图元',texts:'文本',links:'连线候选',shapes:'图形',groups:'分组',checks:'检查'})){
 $('cat').add(new Option(title+'　'+model[k].length,k));
}
let exact='';
function show(){
 const name=$('cat').value,q=$('q').value.toLowerCase().trim();
 const rows=model[name].filter(r=>(!exact||r.icon===exact)&&(!q||JSON.stringify(r).toLowerCase().includes(q)));
 $('number').textContent=(exact?exact+'　':'')+'共 '+rows.length+' 条，展开查看字段、关联编号及原始节点路径';
 const list=$('list');list.textContent='';
 for(const r of rows){
 const d=document.createElement('details'),h=document.createElement('summary'),u=document.createElement('code');
 u.textContent=r.uid||r.level;h.append(u);
 const label=name==='events'?[r.type,r.key,r.key===r.label?'':r.label]:name==='icons'?[r.icon,r.state,(r.events||[]).join(' ')]:name==='texts'?[r.text,r.anchor]:[r.code,r.message,r.tag,r.start,r.end,r.original_id,r.state];
 h.append(document.createTextNode(label.filter(Boolean).join('　·　').slice(0,180)));d.append(h);
 d.ontoggle=()=>{if(d.open&&d.childElementCount===1){const p=document.createElement('pre');p.textContent=JSON.stringify(r,null,2);d.append(p)}};list.append(d)
 }
 list.scrollTop=0;
}
for(const [icon,count] of Object.entries(s.icons)){const btn=document.createElement('button');btn.textContent=icon+' × '+count;btn.onclick=()=>{$('cat').value='icons';$('q').value='';exact=icon;show()};$('counts').append(btn)}
$('q').oninput=show;$('cat').onchange=$('clear').onclick=()=>{exact='';$('q').value='';show()};show();
</script></body></html>"""
