'use strict';

// The service may choose a new port at every launch. The local server owns the
// durable state. Never serialize parsed previews, injected HTML, or group copies.
const localRecords=(()=>{
  const pageSize=15;
  const kindNames={svg:'SVG',zip:'ZIP',json:'JSON 文件',manual:'手动输入',edit:'字段编辑'};
  let writes=Promise.resolve(), pending=0, page=0, request=0, timer;
  function dateLabel(value){
    const d=new Date(value),two=n=>String(n).padStart(2,'0');
    return d.getFullYear()+'-'+two(d.getMonth()+1)+'-'+two(d.getDate())+' '+
      two(d.getHours())+':'+two(d.getMinutes())+':'+two(d.getSeconds());
  }
  function displayTime(element,value){
    element.hidden=!value;
    element.dateTime=value||'';
    element.textContent=value?dateLabel(value):'';
  }
  function showTotal(total){
    $('historyTotal').textContent=String(total);$('historyTotal').hidden=!total;
  }
  function refreshLabel(){
    const s=current();
    displayTime($('recordTime'),s&&s.record&&s.record.createdAt);
    const state=$('persistStatus');
    if(!$('storageError').hidden){
      state.dataset.state='error';state.textContent='本机存储异常';
    }else if(pending){
      state.dataset.state='saving';state.textContent='正在保存…';
    }else{
      state.dataset.state='saved';
      state.textContent=s&&s.demo?'示例 · 临时预览':s||template&&template.createdAt?'已保存到本机':'本机自动保存';
    }
  }
  function storageError(error){
    $('storageError').textContent='本机记录操作失败，部分更改可能未保存。'+errString(error);
    $('storageError').hidden=false;
  }

  // Serialize fast imports, picker changes, clears and template replacements.
  // Snapshot mutable data at the time of the action, before waiting on the queue.
  function write(payload,after){
    const value=typeof payload==='function'?payload:JSON.stringify(payload);
    pending++;refreshLabel();
    writes=writes.then(async()=>{
      const reply=await api('history',typeof value==='function'?value():value);
      if(after)after(reply);
      return true;
    }).catch(error=>{storageError(error);return false}).finally(()=>{
      pending--;refreshLabel();
    });
    return writes;
  }
  function save(slot,s,kind){
    // Picker writes queued before the next edit must bind the earlier snapshot.
    const record={};
    s.record=record;s.demo=false;
    return write({action:'save',slot,kind,source:s.source,body:s.body,
                  names:s.entries.map(e=>e.name),index:s.index},reply=>{
      Object.assign(record,reply);
      showTotal(reply.total);
    });
  }
  function rememberImage(slot,s){
    if(s.demo)return;
    const {index,record}=s;
    write(()=>{
      if(!record||!record.id)throw Error('当前图尚未成功保存。');
      return {action:'assign',slot,id:record.id,index};
    });
  }
  function fromRecord(row,index=0){
    const s=makeSlot(JSON.stringify(row.body),row.source,row.names);
    s.record={id:row.id,createdAt:row.createdAt};
    s.index=index<s.entries.length?index:0;
    return s;
  }
  async function restore(){
    // Avoid accepting an import while the old workspace is still loading.
    const controls=Array.from(document.querySelectorAll('button,input,select')).filter(el=>!el.disabled);
    controls.forEach(el=>el.disabled=true);
    try{
      const state=await api('history',{action:'state'});
      showTotal(state.total);
      active=state.active;$('mode').value=state.mode;
      if(state.template)template=state.template;
      await Promise.all(['A','B'].map(async key=>{
        const slot=state.slots[key];
        if(!slot)return;
        try{slots[key]=fromRecord(await api('history',{action:'get',id:slot.id}),slot.index)}
        catch(error){storageError(error)}
      }));
    }catch(error){storageError(error)}
    finally{
      if(!template)await defaultTemplate(false);
      controls.forEach(el=>el.disabled=false);
      showSlot();
    }
  }
  function historyError(message=''){
    $('historyError').textContent=message;$('historyError').hidden=!message;
  }
  function recordRow(item){
    const row=document.createElement('div');row.className='historyRow';
    const summary=document.createElement('div');summary.className='historySummary';
    const title=text('strong',item.source);title.title=item.source;title.className='ellipsis';
    const details=document.createElement('div');details.className='row';
    const time=document.createElement('time');time.className='historyTime';displayTime(time,item.createdAt);
    const format=text('span',kindNames[item.kind]);format.className='kind';
    details.append(time,format,text('span',item.count+' 张图'),text('span','#'+item.id));
    summary.append(title,details);
    const actions=document.createElement('div');actions.className='row historyActions';
    for(const slot of ['A','B']){
      const b=text('button','打开到 '+slot);b.dataset.open=slot;
      b.onclick=()=>perform(async()=>{
        const s=fromRecord(await api('history',{action:'get',id:item.id}));
        if(!await write({action:'assign',slot,id:item.id}))throw Error('无法恢复该记录，请检查本机存储。');
        loadVersion++;slots[slot]=s;activate(slot);
        $('historyDialog').close();
      });
      actions.append(b);
    }
    const saveJson=text('button','下载 JSON');saveJson.className='plain';
    saveJson.onclick=()=>perform(async()=>{
      const data=await api('history',{action:'get',id:item.id});
      download('topoData-'+item.id+'.json',pretty(data.body));
    });
    const del=text('button','删除');del.className='plain';del.dataset.delete=item.id;
    del.onclick=()=>{
      if(!confirm('删除本机记录 #'+item.id+'「'+item.source+'」？正在使用这条记录的图也会清空。此操作无法撤销。'))return;
      perform(async()=>{
        const result=await api('history',{action:'delete',id:item.id});
        showTotal(result.total);
        let changed=false;
        for(const key of ['A','B']){
          if(slots[key]&&slots[key].record&&slots[key].record.id===item.id){
            slots[key]=null;changed=true;
          }
        }
        if(changed)showSlot();
        await list();
      });
    };
    actions.append(saveJson,del);row.append(summary,actions);return row;
  }
  async function perform(fn){
    const dialog=$('historyDialog');
    if(dialog.getAttribute('aria-busy')==='true')return;
    dialog.setAttribute('aria-busy','true');historyError();
    try{await fn()}catch(error){historyError(errString(error))}
    finally{dialog.removeAttribute('aria-busy')}
  }
  async function list(){
    const v=++request,query=$('historySearch').value.trim(),container=$('historyList');
    const offset=page*pageSize;
    historyError();
    try{
      await writes;
      const result=await api('history',{action:'list',query,offset,limit:pageSize});
      if(v!==request||!$('historyDialog').open)return;
      if(page&&offset>=result.total){page=Math.max(0,Math.ceil(result.total/pageSize)-1);return list()}
      if(!query)showTotal(result.total);
      container.textContent='';
      for(const item of result.items)container.append(recordRow(item));
      if(!result.total)container.append(text('p',query?'没有找到相关记录。':'导入文件或保存手动输入的 JSON 后，记录会显示在这里。'));
      container.scrollTop=0;
      $('historyRange').textContent=result.total?(offset+1)+'–'+(offset+result.items.length)+' / '+result.total+' 条':'共 0 条';
      $('historyPrev').disabled=!page;$('historyNext').disabled=offset+result.items.length>=result.total;
    }catch(error){if(v===request)historyError(errString(error))}
  }
  function init(){
    $('historyBtn').onclick=()=>{
      page=0;$('historySearch').value='';$('historyList').textContent='';$('historyRange').textContent='正在加载…';
      openDialog('historyDialog');list();$('historySearch').focus();
    };
    $('historySearch').oninput=()=>{
      request++;clearTimeout(timer);page=0;timer=setTimeout(list,140);
    };
    $('historyPrev').onclick=()=>{page=Math.max(page-1,0);list()};
    $('historyNext').onclick=()=>{page++;list()};
    $('historyDialog').addEventListener('close',()=>{clearTimeout(timer);request++;$('historyList').textContent=''});
    window.addEventListener('beforeunload',event=>{
      if(pending){event.preventDefault();event.returnValue=''}
    });
    return restore();
  }
  return {init,write,save,rememberImage,refreshLabel,dateLabel};
})();
