'use strict';
const $=id=>document.getElementById(id);
const slots={A:null,B:null};
let active='A', template=null, liveHTML='', comparison=null, zoom=1;
let category='events', offset=0, templateVersion=0, loadVersion=0, renderVersion=0;
const pageSize=20;
const categories={events:'事件',icons:'图元',texts:'文本',links:'连线',shapes:'图形',group_tree:'分组',checks:'检查'};
const current=()=>slots[active];
const selected=s=>s.entries[s.index];
const requestImage=s=>({svg:selected(s).svg,name:selected(s).name});
const text=(tag,value)=>{const el=document.createElement(tag);el.textContent=value;return el};
const fileSize=32*1024*1024;
const errString=e=>e.message==='Failed to fetch'?'连接失败，请确认本地启动窗口仍在运行。':e.message;
const setTitle=(id,t)=>{$(id).textContent=t;$(id).title=t;};
function status(message='',info=false){
  $('status').hidden=!message;$('status').textContent=message;$('status').className=info?'info':'';
}
function openDialog(id){
  $(id).showModal(); document.body.classList.add('modal');
}
document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());
document.querySelectorAll('dialog').forEach(d=>d.onclose=()=>document.body.classList.remove('modal'));
$('help').onclick=()=>openDialog('instructions');
function download(name,content,mime='application/json'){
  const url=URL.createObjectURL(new Blob([content],{type:mime+';charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download=name;
  document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
const pretty=obj=>JSON.stringify(obj,null,2);
async function api(name,data,isZip=false){
  const type=isZip?'application/octet-stream':'application/json';
  const r=await fetch('/api/'+name,{method:'POST',headers:{'Content-Type':type},body:isZip||typeof data==='string'?data:JSON.stringify(data)});
  if (!r.ok) throw Error((await r.json()).error||'解析失败');
  return name==='single'?r.text():r.json();
}
async function getExample(name){
  const r=await fetch('/examples/'+name);
  if(!r.ok) throw Error('未找到示例，请确认工程已完整解压。');
  return r.text();
}
function makeSlot(input,source,names=[]){
  const s=Topo.readBody(input);
  s.source=source;s.index=0;s.result=null;resetGroups(s);
  s.entries.forEach((e,i)=>e.name=names[i]||('group-'+(e.group+1)+'-image-'+(e.num+1)+'.svg'));
  return s;
}
function label(e,i){return [i+1+' · '+(e.tag||'分组 '+(e.group+1)),e.subTag||e.name].join(' / ')}
function updateUI(){
  const s=current();
  for(const key of ['A','B']){
    const b=$('slot'+key);
    b.classList.toggle('ready',!!slots[key]);
    b.setAttribute('aria-pressed',String(key===active));
    b.title=slots[key]?slots[key].source:'导入图 '+key;
  }
  setTitle('source',s?s.source+' · '+s.entries.length+' 张图':'支持 SVG、ZIP 和 JSON');
  $('clear').hidden=$('metaBtn').hidden=!s;
  $('jsonBtn').querySelector('span').textContent=s?'输入 / 编辑 JSON':'手动输入 JSON';
  localRecords.refreshLabel();
  $('picker').textContent='';
  if(s) s.entries.forEach((e,i)=>$('picker').add(new Option(label(e,i),String(i))));
  $('picker').hidden=!s||s.entries.length<2;
  if(s)$('picker').value=s.index;
  $('photo').hidden=true;
  $('photo').removeAttribute('src');
  $('noSVG').hidden=!!s;
  $('downloadSVG').disabled=!s;
  setTitle('imageInfo',!s?'静态预览 · 仅显示图形':s.entries.length>1?selected(s).path:selected(s).name);
  $('stats').textContent='';
  $('noData').hidden=false;$('noData').textContent=s?'正在解析当前 SVG…':'导入后可查看事件、图元、文本、连线和检查结果。';
  $('details').hidden=true;$('records').textContent='';
  $('saveJSON').disabled=$('saveReport').disabled=true;
  $('search').value='';category='events';offset=0;
  changeZoom(1);
  if(s&&s.result) showStatic(visibleResult(s));else drawGroups(null);
}
function showStatic(result){
  drawGroups(current());
  $('photo').src=result.preview;$('photo').hidden=false;
  $('noSVG').hidden=true;$('noData').hidden=true;
  $('details').hidden=false;$('saveJSON').disabled=$('saveReport').disabled=false;
  const m=result.data.summary;
  $('stats').textContent=m.icon_count+' 个图元　·　'+m.event_count+' 条事件　·　'+m.text_count+' 个文本节点';
  if(m.checks.recovered_data_info>0){
    $('stats').textContent+='　·　已恢复 '+m.checks.recovered_data_info+' 处 data-info，HTML 交互可勾选“兼容 data-info”';
  }
  category=m.event_count?'events':m.icon_count?'icons':m.text_count?'texts':'group_tree';
  showRecords();
}
async function inspect(s){
  const index=s.index;
  try{
    const result=await api('inspect',requestImage(s));
    if(s.index!==index||s.result)return;
    s.result=result;
    if(s===current()) showStatic(result);
  }catch(e){
    if(current()===s&&s.index===index){
      $('noData').textContent='SVG 解析失败，检查 '+selected(s).path+'.image 后再试。';
      $('noSVG').hidden=false;status(errString(e));
    }
  }
}
function showSlot(){
  const s=current();updateUI();renderHTML();
  if(s&&!s.result)inspect(s);
}
function activate(key,remember=true){
  if(current())current().groupVersion++;
  active=key;status();showSlot();
  if(remember)localRecords.write({action:'activate',slot:key});
}
$('slotA').onclick=()=>activate('A');
$('slotB').onclick=()=>activate('B');
$('picker').onchange=()=>{
  const s=current(),resync=s.scope&&s.syncGroup;
  s.index=Number($('picker').value);s.result=null;resetGroups(s);
  localRecords.rememberImage(active,s);
  if(resync)renderHTML();
  status();updateUI();inspect(s); // Preserve the template's own navigation and state.
};
$('clear').onclick=()=>{
  loadVersion++;slots[active]=null;activate(active,false);
  localRecords.write({action:'assign',slot:active,id:null});
};
function changeZoom(factor){
  zoom=Math.max(1,Math.min(6,factor));
  $('photo').style.width=$('photo').style.height=zoom*100+'%';
  $('fit').textContent=zoom===1?'适应':Math.round(zoom*100)+'%';
  $('plus').disabled=!current()||zoom>=6;$('minus').disabled=zoom===1;
}
$('photo').onclick=()=>changeZoom(zoom===1?2:1);
$('plus').onclick=()=>changeZoom(zoom+.5);
$('minus').onclick=()=>changeZoom(zoom-.5);
$('fit').onclick=()=>changeZoom(1);
function expand(panel){
  const on=panel.classList.toggle('enlarged');
  document.body.classList.toggle('expanded',on);
}
document.querySelectorAll('.enlarge').forEach(b=>b.onclick=()=>expand(b.closest('.panel')));
document.addEventListener('keydown',e=>{
  const panel=document.querySelector('.enlarged');
  if(e.key==='Escape'&&panel)expand(panel);
});
function showRecords(){
  const result=visibleResult(current()),data=result&&result.data;
  if(!data)return;
  $('tabs').textContent='';
  Object.keys(categories).forEach(key=>{
    const b=text('button',categories[key]);
    b.append(text('span',data[key].length));b.setAttribute('aria-pressed',String(key===category));
    b.onclick=()=>{category=key;offset=0;$('search').value='';showRecords()};$('tabs').append(b);
  });
  const q=$('search').value.trim().toLowerCase();
  const items=q?data[category].filter(row=>JSON.stringify(row).toLowerCase().includes(q)):data[category];
  const list=$('records');list.textContent='';
  for(const r of items.slice(offset,offset+pageSize)){
    const detail=document.createElement('details'),head=document.createElement('summary');
    const title=r.type||r.code||(category==='group_tree'&&r.label)||(category==='icons'?r.icon:r.tag)||'';
    const desc=category==='group_tree'?('第 '+r.depth+' 层 · '+r.stats.icons+' 图元 · '+r.stats.events+' 事件 · '+r.path):
      category==='checks'?r.message:category==='texts'?r.text:
      category==='events'?[r.key,r.label!==r.key?r.label:null,(r.icons||[]).slice(0,6).join(', ')].filter(Boolean).join(' · '):
      [r.state,r.original_id,r.bbox&&r.bbox.join(', '),r.start&&r.start+' → '+r.end,r.path].filter(Boolean).join(' · ');
    head.append(text('code',r.uid||r.level),text('strong',title),text('small',[r.layer_label,r.group_uid,desc].filter(Boolean).join(' · ').slice(0,240)));
    detail.append(head);
    detail.ontoggle=()=>{
      if(!detail.open||detail.children.length!==1)return;
      const uid=category==='group_tree'?r.uid:r.group_uid;
      if(uid){
        const focus=text('button','只看分组 '+uid);focus.className='plain';
        focus.onclick=()=>chooseGroup(uid);detail.append(focus);
      }
      detail.append(text('pre',pretty(r)));
    };
    list.append(detail);
  }
  $('range').textContent=items.length?(offset+1)+'–'+Math.min(items.length,offset+pageSize)+' / '+items.length+' 条':'没有匹配记录';
  $('prev').disabled=offset===0;$('next').disabled=offset+pageSize>=items.length;
}
$('search').oninput=()=>{offset=0;showRecords()};
$('prev').onclick=()=>{offset-=pageSize;showRecords()};
$('next').onclick=()=>{offset+=pageSize;showRecords()};

// The preview and HTML download share one rendering. Never edit the slot or group SVG.
async function renderHTML(){
  const s=current(), frame=$('live'), version=++renderVersion;
  liveHTML='';frame.hidden=true;frame.removeAttribute('srcdoc');$('noHTML').hidden=false;
  $('compatStatus').textContent='';
  $('tplBtn').textContent=template?'更换模板':'上传模板';
  $('unsetTpl').hidden=!template;
  $('downloadLive').disabled=$('refresh').disabled=true;
  setTitle('templateInfo',template?template.name+(s&&s.scope&&s.syncGroup?' · '+s.scope.data.summary.scope.uid:'')+
    (template.createdAt?' · '+localRecords.dateLabel(template.createdAt):''):'仅加载可信、资源已内嵌的模板');
  $('tplPrompt').textContent=template?'模板已就绪':'拖入前台 HTML 模板';
  $('tplDesc').textContent=template?'导入 SVG 或 JSON 后可交互预览':'上传一次后在本机自动保留';
  $('chooseTemplate').textContent=template?'导入数据':'选择 HTML';
  if(!s||!template)return;
  try{
    let body=templateBody(s);
    if($('compat').checked){
      body=body.map(group=>({...group,data:group.data.map(item=>({...item}))}));
      let recovered=0,invalid=0;
      $('tplPrompt').textContent='正在处理 data-info…';
      $('tplDesc').textContent='取消勾选可切回原始数据';
      for(const group of body)for(const item of group.data){
        const result=await api('compat',{svg:item.image});
        if(version!==renderVersion)return;
        item.image=result.svg;
        recovered+=result.recovered;invalid+=result.invalid;
      }
      $('compatStatus').textContent='已恢复 '+recovered+' 处 · 未恢复 '+invalid+' 处';
    }
    liveHTML=Topo.interpolate(template.html,body,$('mode').value==='literal');
    const policy='<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\' \'unsafe-eval\' blob: data:; style-src \'unsafe-inline\' data:; img-src data: blob:; font-src data: blob:; worker-src blob:; media-src data: blob:; base-uri \'none\'; form-action \'none\'">';
    const doc=liveHTML.match(/^\s*<!doctype[^>]*>/i);
    $('noHTML').hidden=true;frame.hidden=false;
    frame.srcdoc=(doc?doc[0]:'<!doctype html>')+policy+liveHTML.slice(doc?doc[0].length:0);
    $('downloadLive').disabled=$('refresh').disabled=false;
  }catch(e){
    if(version!==renderVersion)return;
    $('tplPrompt').textContent='交互预览失败';
    $('tplDesc').textContent=errString(e);
    $('refresh').disabled=false;
  }
}
function useTemplate(html,name,uploaded=false,render=true){
  if(!html.includes(Topo.TOKEN))throw Error('模板缺少 '+Topo.TOKEN+'，原模板已保留。');
  const next=template={html,name,uploaded};status();if(render)renderHTML();
  if(uploaded)localRecords.write({action:'template',name,html},saved=>{
    next.createdAt=saved.createdAt;
    if(template===next)setTitle('templateInfo',next.name+' · '+localRecords.dateLabel(next.createdAt));
  });
}
$('mode').onchange=()=>{
  renderHTML();localRecords.write({action:'mode',mode:$('mode').value});
};
$('compat').onchange=renderHTML;
$('refresh').onclick=renderHTML;
$('tplBtn').onclick=()=>$('template').click();
$('chooseTemplate').onclick=()=>(template?$('file'):$('template')).click();
$('unsetTpl').onclick=async()=>{
  const saved=template&&(template.uploaded||template.createdAt);
  if(saved&&!confirm('移除本机保存的 HTML 模板？如有目录模板，将重新加载。'))return;
  const v=++templateVersion;
  if(saved&&!await localRecords.write({action:'template',html:null}))return;
  if(v!==templateVersion)return;
  template=null;status();renderHTML();
  if(saved)await defaultTemplate();
  localRecords.refreshLabel();
};
async function loadTemplate(file){
  const v=++templateVersion;
  try{
    if(!/\.html?$/i.test(file.name)||file.size>fileSize)throw Error('请选择 32 MiB 以内的 HTML 模板。');
    const html=await file.text();if(v===templateVersion)useTemplate(html,file.name,true);
  }catch(e){status(errString(e))}
}
$('template').onchange=e=>{const file=e.target.files[0];e.target.value='';if(file)loadTemplate(file)};
async function defaultTemplate(render=true){
  const v=templateVersion;
  try {
    const response=await fetch('/api/template');
    if(response.status===204)return;
    const res=await response.json();
    if(v!==templateVersion)return;
    if(!response.ok)throw Error(res.error);
    useTemplate(res.html,'templates/topology.html',false,render);
  }catch(e){status(errString(e))}
}

async function importFiles(files){
  if(!files.length)return;
  const key=active,v=++loadVersion;
  try{
    const templates=files.filter(f=>/\.html?$/i.test(f.name));
    if(templates.length>1)throw Error('一次请选择一个 HTML 模板。');
    if(templates.length)await loadTemplate(templates[0]);
    const rest=files.filter(f=>!templates.includes(f));
    if(!rest.length)return;
    const json=rest.some(f=>/\.json$/i.test(f.name));
    if(json&&rest.length!==1)throw Error('请单独导入一个 JSON 文件。');
    let s;
    if(json){
      if(rest[0].size>64*1024*1024)throw Error('JSON 文件超过 64 MiB。');
      s=makeSlot(await rest[0].text(),rest[0].name);
    } else {
      const svgs=[],names=[];
      for(const file of rest){
        if(/\.zip$/i.test(file.name)){
          if(file.size>34*1024*1024)throw Error('ZIP 文件超过 34 MiB。');
          const {name,svg}=await api('zip',file,true);names.push(name);svgs.push(svg);
        } else if(/\.svg$/i.test(file.name)){
          if(file.size>fileSize)throw Error('单张图超过 32 MiB。');
          names.push(file.name);svgs.push(await file.text());
        } else throw Error('支持 SVG、单图 ZIP、JSON 文件或 HTML 模板。');
      }
      s=makeSlot(JSON.stringify(Topo.fromImages(svgs)),rest.map(f=>f.name).join('、'),names);
    }
    if(v===loadVersion){
      slots[key]=s;status();
      localRecords.save(key,s,json?'json':rest.every(f=>/\.zip$/i.test(f.name))?'zip':'svg');
      if(active===key)showSlot();
      if(active===key)localRecords.write({action:'activate',slot:key});
    }
  }catch(e){status(errString(e))}
}
$('file').onchange=e=>{const files=Array.from(e.target.files);e.target.value='';importFiles(files)};
$('importBtn').onclick=$('uploadA').onclick=()=>$('file').click();
for(const id of ['dropSVG','dropHTML']){
  const el=$(id);
  el.ondragover=e=>{e.preventDefault();el.classList.add('over')};
  el.ondragleave=()=>el.classList.remove('over');
  el.ondrop=async e=>{
    e.preventDefault();el.classList.remove('over');
    const files=Array.from(e.dataTransfer.files);await ready;importFiles(files);
  };
}
window.addEventListener('dragover',e=>e.preventDefault());
window.addEventListener('drop',e=>e.preventDefault());

function addItem(legend,record={}){
  const row=document.createElement('div');
  row.className='row optional';row.record=record||{};
  for (const k of legend?['icon','text']:['text']){
    const field=document.createElement(k==='icon'?'textarea':'input');
    field.placeholder=k==='icon'?'icon · 图标原文':'text · 显示内容';
    field.setAttribute('aria-label',field.placeholder);
    field.value=row.record[k]||'';field.dataset.key=k;row.append(field);
  }
  const del=text('button','移除');del.className='plain';del.onclick=()=>row.remove();
  row.append(del);$(legend?'legendList':'infoList').append(row);
}
function readItems(id){
  return Array.from($(id).children,row=>{
    const obj={...row.record};
    for(const f of row.querySelectorAll('[data-key]')) obj[f.dataset.key]=f.value;
    return obj;
  }).filter(obj=>Object.values(obj).some(Boolean));
}
$('metaBtn').onclick=()=>{
  const s=current(),e=selected(s),group=s.body[e.group],frame=group.data[e.num];
  $('targetMeta').textContent='图 '+active+' · '+e.path+' · '+e.name;
  $('tagInput').value=group.tag||'';$('subInput').value=frame.subTag||'';
  $('legendList').textContent=$('infoList').textContent='';
  (group.legend||[]).forEach(r=>addItem(true,r));
  (frame.additionalInfo||[]).forEach(r=>addItem(false,r));
  openDialog('meta');
};
$('addLegend').onclick=()=>addItem(true);
$('addInfo').onclick=()=>addItem(false);
$('saveMeta').onclick=()=>{
  const s=current(),e=selected(s),group=s.body[e.group],frame=group.data[e.num];
  group.tag=$('tagInput').value;frame.subTag=$('subInput').value;
  group.legend=readItems('legendList');frame.additionalInfo=readItems('infoList');
  for(const item of s.entries)if(item.group===e.group)item.tag=group.tag;
  e.subTag=frame.subTag;$('meta').close();status();
  localRecords.save(active,s,'edit');showSlot();
};
function editorError(msg=''){$('editorMsg').hidden=!msg;$('editorMsg').textContent=msg}
$('jsonBtn').onclick=()=>{
  $('jsonTitle').textContent='图 '+active+' · 输入 JSON';editorError();
  $('recordName').value='';
  $('bodyInput').value=current()?pretty(current().body):'';openDialog('editor');$('bodyInput').focus();
};
$('editor').addEventListener('close',()=>{$('bodyInput').value='';$('recordName').value=''});
$('manualBtn').onclick=()=>{
  $('bodyInput').value='';$('recordName').value='';editorError();$('bodyInput').focus();
};
$('bodyInput').onkeydown=e=>{
  if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();bodyAction('apply')}
};
function bodyAction(action){
  editorError();
  try{
    const input=$('bodyInput').value,s=makeSlot(input,'JSON 数据');
    if(action==='apply'){
      s.source=$('recordName').value.trim()||[s.entries[0].tag,s.entries[0].subTag].filter(Boolean).join(' / ').slice(0,200)||'手动输入 JSON';
      loadVersion++;slots[active]=s;$('editor').close();
      localRecords.save(active,s,'manual');activate(active);
    }else if(action==='format')$('bodyInput').value=pretty(s.body);
    else download('topoData-'+active+'.json',pretty(s.body));
  }catch(e){editorError(errString(e))}
}
$('apply').onclick=()=>bodyAction('apply');
$('format').onclick=()=>bodyAction('format');
$('downloadBody').onclick=()=>bodyAction('download');
$('fill').onclick=async()=>{
  try{
    const svg=await getExample('before.svg');
    $('bodyInput').value=pretty([{tag:'链路示例',legend:[{icon:'',text:'端口'}],data:[
      {image:svg,subTag:'端口视图',additionalInfo:[{text:'点击 P1 查看损耗'}]}]}]);editorError();
  } catch(e){editorError(errString(e))}
};
$('demo').onclick=async()=>{
  if((slots.A||slots.B)&&!confirm('临时显示示例图 A 和图 B？刷新可恢复已保存的记录。'))return;
  try{
    const v=++loadVersion,t=++templateVersion;
    const [a,b,html]=await Promise.all(['before.svg','after.svg','interactive.html'].map(getExample));
    if(v!==loadVersion||t!==templateVersion)return;
    slots.A=makeSlot(JSON.stringify(Topo.fromImages([a])),'before.svg',['before.svg']);
    slots.B=makeSlot(JSON.stringify(Topo.fromImages([b])),'after.svg',['after.svg']);
    slots.A.demo=slots.B.demo=true;
    if(!template)template={html,name:'interactive.html · 演示模板'};
    activate('A',false);
    status('点击右侧 P1 查看提示。切换到图 B 或对比 A / B，查看一处提示文字变化。',true);
  }catch(e){status(errString(e))}
};
$('downloadLive').onclick=()=>download('topology-'+active+'.html',liveHTML,'text/html');
$('downloadSVG').onclick=()=>download(selected(current()).name,selected(current()).svg,'image/svg+xml');
$('saveJSON').onclick=saveAnalysis;
$('saveReport').onclick=async()=>{
  const s=current();
  try{download(analysisName(s)+'.html',await api('single',groupRequest(s)),'text/html')}
  catch(e){status(errString(e))}
};
$('compare').onclick=async()=>{
  if(!slots.A||!slots.B){
    const key=!slots.A?'A':'B';activate(key);status('请先导入图 '+key+'，再点击对比。',true);return;
  }
  $('compare').disabled=true;
  try{
    status('正在对比图 A 和图 B…',true);
    comparison=await api('compare',{a:requestImage(slots.A),b:requestImage(slots.B)});
    $('diffView').srcdoc=comparison.html;openDialog('compareDialog');status();
  }catch(e){status(errString(e))}
  finally{$('compare').disabled=false}
};
$('getDiff').onclick=()=>download('diff.json',pretty(comparison.diff));
$('getReport').onclick=()=>download('diff.html',comparison.html,'text/html');
$('compareDialog').addEventListener('close',()=>{$('diffView').removeAttribute('srcdoc');comparison=null});
initGroups();
const ready=localRecords.init();
