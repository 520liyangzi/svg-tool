'use strict';
// Keep the original document, its subset and the template input separate.
function visibleResult(s){return s&&(s.scope||s.result)}
function groupRequest(s){
  return s.scope?{...requestImage(s),group:s.scope.data.summary.scope.uid,reveal:s.scope.reveal}:requestImage(s);
}
function templateBody(s){
  if(!s.scope||!s.syncGroup)return s.body;
  const item=selected(s),group=s.body[item.group];
  return [{...group,data:[{...group.data[item.num],image:s.scope.svg}]}];
}
function analysisName(s){
  return 'analysis-'+active+(s.scope?'-'+s.scope.data.summary.scope.uid:'');
}
function saveAnalysis(){
  const s=current();download(analysisName(s)+'.json',pretty(visibleResult(s).data));
}
function resetGroups(s){
  s.scope=null;s.syncGroup=false;s.groupVersion=(s.groupVersion||0)+1;
  s.groupMap=null;
}
function drawGroups(s){
  const tree=s&&s.result&&s.result.data.group_tree;
  const scope=s&&s.scope&&s.scope.data.summary.scope;
  $('groupBar').hidden=!tree||!tree.length;
  $('svgTitle').textContent=scope?'SVG 分组 · '+scope.uid:'SVG 原图';
  $('saveJSON').textContent=scope?'导出本组 JSON':'导出解析 JSON';
  $('saveReport').textContent=scope?'下载本组报告':'下载单图报告';
  $('layerTabs').textContent='';$('crumbs').textContent='';
  $('groupActions').hidden=!scope;
  $('showAll').setAttribute('aria-pressed',String(!scope));
  if(!tree||!tree.length)return;
  if(!s.groupMap)s.groupMap=new Map(tree.map(g=>[g.uid,g]));
  $('groupTotal').textContent=tree.length;
  const layers=tree.filter(g=>g.is_layer);
  // Large drawings remain searchable via the paginated tree.
  for(const g of layers.slice(0,40)){
    const b=text('button',g.label);
    b.title=g.uid+' · '+g.path;b.dataset.uid=g.uid;
    b.setAttribute('aria-pressed',String(!!scope&&scope.uid===g.uid));
    b.onclick=()=>chooseGroup(g.uid);
    $('layerTabs').append(b);
  }
  if(layers.length>40){
    const more=text('button','其余 '+(layers.length-40)+' 层…');
    more.onclick=()=>showTree(true);$('layerTabs').append(more);
  }
  if(!scope)return;
  $('revealField').hidden=!scope.hidden;
  $('reveal').checked=s.scope.reveal;
  $('syncGroup').checked=!!s.syncGroup;
  const chain=[];
  for(let g=s.groupMap.get(scope.uid);g;g=s.groupMap.get(g.parent))chain.unshift(g);
  for(const g of chain){
    const self=g.uid===scope.uid;
    const crumb=text(self?'span':'button',g.uid+' · '+g.label);
    crumb.className=self?'current':'plain';crumb.title=g.path;
    if(!self)crumb.onclick=()=>chooseGroup(g.uid);
    if(g.depth>1)$('crumbs').append(text('small','›'));
    $('crumbs').append(crumb);
  }
  $('crumbs').scrollLeft=$('crumbs').scrollWidth;
}
async function chooseGroup(uid,reveal=false){
  const s=current(),version=++s.groupVersion;
  if($('groupDialog').open)$('groupDialog').close();
  const wasSynced=s.scope&&s.syncGroup;
  try{
    status(uid?'正在提取 '+uid+'…':'',true);
    const result=uid?await api('group',{...requestImage(s),group:uid,reveal}):null;
    if(s!==current()||version!==s.groupVersion)return;
    s.scope=result;
    if(!uid)s.syncGroup=false;
    status();offset=0;$('search').value='';changeZoom(1);
    showStatic(visibleResult(s));
    if(wasSynced||s.syncGroup)renderHTML();
    if(result&&result.data.summary.scope.hidden&&!reveal){
      status('该组或其上级在原图中隐藏。勾选“显示隐藏组”可在独立图中临时显示。',true);
    }
  }catch(e){
    if(s===current()&&version===s.groupVersion){drawGroups(s);status(errString(e))}
  }
}
let collapsed=new Set(),treeLimit=150;
function showTree(onlyTop=false){
  $('groupSearch').value='';treeLimit=150;
  const s=current(),tree=s.result.data.group_tree;
  collapsed=new Set(tree.filter(g=>onlyTop||g.depth>=2).map(g=>g.uid));
  if(!onlyTop&&s.scope){
    let g=s.groupMap.get(s.scope.data.summary.scope.uid);
    for(;g;g=s.groupMap.get(g.parent))collapsed.delete(g.uid);
  }
  drawTree();openDialog('groupDialog');$('treeRows').scrollTop=0;
  $('groupSearch').focus();
  const selectedRow=$('treeRows').querySelector('.focus');
  if(selectedRow)selectedRow.scrollIntoView({block:'nearest'});
}
function drawTree(){
  const s=current(),rows=$('treeRows'),old=rows.scrollTop;
  const scope=s.scope&&s.scope.data.summary.scope;
  const query=$('groupSearch').value.trim().toLowerCase();
  const fragment=document.createDocumentFragment();
  let matched=0,skipDepth=null;
  for(const g of s.result.data.group_tree){
    if(query){
      if(![g.uid,g.path,g.label,g.original_id,g.class_name].some(x=>x&&x.toLowerCase().includes(query)))continue;
    }else{
      if(skipDepth&&g.depth>skipDepth)continue;
      skipDepth=collapsed.has(g.uid)?g.depth:null;
    }
    if(++matched>treeLimit)continue;
    const row=document.createElement('div');
    row.className='groupRow'+(scope&&g.uid===scope.uid?' focus':'');
    row.style.setProperty('--indent',Math.min(12,g.depth-1)*18+'px');
    const foldable=g.children.length&&!query;
    const fold=text('button',foldable?(collapsed.has(g.uid)?'›':'⌄'):'·');
    fold.className='fold';fold.disabled=!foldable;
    fold.setAttribute('aria-label','展开或收起 '+g.uid);
    if(foldable)fold.setAttribute('aria-expanded',String(!collapsed.has(g.uid)));
    fold.onclick=()=>{
      if(collapsed.has(g.uid))collapsed.delete(g.uid);else collapsed.add(g.uid);
      drawTree();
    };
    const b=document.createElement('button');b.className='choose';b.dataset.uid=g.uid;
    const name=document.createElement('span');name.className='name';
    const label=g.label;
    const title=text('strong',label+(g.hidden?' · 隐藏':''));
    title.insertBefore(text('code',g.uid),title.firstChild);
    const path=[];
    if(query){
      for(let a=s.groupMap.get(g.parent);a;a=s.groupMap.get(a.parent))path.unshift(a.label);
    }
    name.append(title,text('small','第 '+g.depth+' 层　'+(path.length?path.join(' › ')+'　':'')+g.path));
    const summary=g.stats, own=g.direct;
    const counts=text('span',summary.groups+' 子组　'+summary.icons+' 图元　'+summary.events+' 事件　'+summary.texts+' 文本　'+summary.links+' 连线');
    counts.className='counts';
    counts.append(text('small','直属 '+own.groups+' 子组 · '+own.icons+' 图元 · '+own.events+' 事件 · '+own.texts+' 文本 · '+own.links+' 连线'));
    b.append(name,counts);
    b.title=label+' · '+g.path+' · '+summary.shapes+' 图形（直属 '+own.shapes+'）';b.onclick=()=>chooseGroup(g.uid);
    row.append(fold,b);fragment.append(row);
  }
  if(!matched)fragment.append(text('p','没有匹配的分组。请更换关键字。'));
  rows.textContent='';rows.append(fragment);rows.scrollTop=old;
  $('moreGroups').hidden=matched<=treeLimit;
  $('treeCount').textContent='显示 '+Math.min(treeLimit,matched)+' / '+matched+' 组';
  $('collapseAll').disabled=$('expandAll').disabled=!!query;
}
function initGroups(){
  $('showAll').onclick=()=>chooseGroup(null);
  $('browseGroups').onclick=()=>showTree();
  $('expandAll').onclick=()=>{collapsed.clear();drawTree()};
  $('collapseAll').onclick=()=>{
    collapsed=new Set(current().groupMap.keys());drawTree();$('treeRows').scrollTop=0;
  };
  $('groupSearch').oninput=()=>{treeLimit=150;drawTree();$('treeRows').scrollTop=0};
  $('moreGroups').onclick=()=>{treeLimit+=150;drawTree()};
  $('groupDialog').addEventListener('close',()=>{$('treeRows').textContent=''});
  $('reveal').onchange=()=>chooseGroup(current().scope.data.summary.scope.uid,$('reveal').checked);
  $('syncGroup').onchange=()=>{current().syncGroup=$('syncGroup').checked;renderHTML()};
  $('groupJson').onclick=saveAnalysis;
  $('groupSvg').onclick=()=>{
    const s=current();download(analysisName(s)+'.svg',s.scope.svg,'image/svg+xml');
  };
  $('groupSource').onclick=()=>{
    const result=current().scope;
    $('xmlText').value=result.xml;$('xmlPath').textContent=result.data.summary.scope.path;
    $('copyXml').textContent='复制';openDialog('sourceDialog');
  };
  $('sourceDialog').addEventListener('close',()=>{$('xmlText').value=''});
  $('copyXml').onclick=async()=>{
    $('xmlText').select();
    try{await navigator.clipboard.writeText($('xmlText').value);$('copyXml').textContent='已复制'}
    catch(_){$('copyXml').textContent='已选中，请手动复制'}
  };
  $('layerDemo').onclick=async()=>{
    if(current()&&!confirm('临时显示分层示例？刷新可恢复已保存的记录。'))return;
    try{
      const v=++loadVersion,t=++templateVersion,key=active;
      const [svg,html]=await Promise.all(['layers.svg','interactive.html'].map(getExample));
      if(v!==loadVersion||t!==templateVersion||key!==active)return;
      slots[key]=makeSlot(JSON.stringify(Topo.fromImages([svg])),'layers.svg',['layers.svg']);
      slots[key].demo=true;
      if(!template)template={html,name:'interactive.html · 演示模板'};
      activate(key,false);
      status('两层在相同位置绘制。点组名切换，勾选“HTML 只看本组”后点击右侧合分波器。',true);
    }catch(e){status(errString(e))}
  };
}
