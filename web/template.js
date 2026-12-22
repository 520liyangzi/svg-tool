/* Pure input / template functions. Shared by the web UI and offline Node tests. */
(function (root) {
  'use strict';
  const TOKEN = '${topoData}';
  function fromImages(images) {
    return [{tag:'', legend:[], data:images.map(image=>({image, subTag:'', additionalInfo:[]}))}];
  }
  function readBody(input) {
    let body;
    try { body=JSON.parse(input.replace(/^\uFEFF/, '')); }
    catch (e) { throw Error('JSON 解析失败，检查引号、转义及逗号。'+e.message); }
    if (!Array.isArray(body)||!body.length) throw Error('顶层需要非空的 List<TopoData> 数组，例如 [{"data":[{"image":"<svg/>"}]}]。');
    const entries=[];
    body.forEach((group,i)=>{
      const key='['+i+']';
      if (!group || !Array.isArray(group.data)) throw Error(key+'.data 需要是图片数组。');
      if (group.legend!=null&&!Array.isArray(group.legend)) throw Error(key+'.legend 需要是数组。');
      group.data.forEach((obj,j)=>{
        const path=key+'.data['+j+']';
        if (!obj || typeof obj.image!=='string' || !obj.image.trim()) throw Error(path+'.image 需要填写 SVG 原文。');
        if (obj.additionalInfo!=null&&!Array.isArray(obj.additionalInfo)) throw Error(path+'.additionalInfo 需要是数组。');
        entries.push({path,svg:obj.image,tag:group.tag,subTag:obj.subTag,group:i,num:j});
      });
    });
    if (!entries.length) throw Error('没有找到图片，请检查 data 数组。');
    // Do not discard optional/extension fields or rebuild the supplied body.
    return {body,entries};
  }
  function escapeHtml(s) {
    return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
      .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
  }
  function interpolate(html,body,literal=false) {
    if (!html.includes(TOKEN)) throw Error('HTML 中没有找到占位符 '+TOKEN+'。请检查大小写和花括号。');
    const json=JSON.stringify(body);
    if (literal) return html.split(TOKEN).join(json);
    const safe=json.replace(/</g,'\\u003c').replace(/\u2028/g,'\\u2028').replace(/\u2029/g,'\\u2029');
    // Match original offsets only. JSON may itself contain "$&", "$'" or the token.
    const fragments=html.split(TOKEN);
    let source=fragments[0], inScript=false, parts=[];
    for (let i=0;i<fragments.length-1;i++){
      const prev=fragments[i], next=fragments[i+1];
      const tags=prev.match(/<\/?script\b[^>]*>/ig);
      if(tags) inScript=!tags[tags.length-1].startsWith('</');
      const quote=prev.slice(-1);
      const wrapped=(quote==="'"||quote==='"'||quote.charCodeAt(0)===96) && next.startsWith(quote);
      let insert=safe;
      if (inScript && wrapped) {
        insert=JSON.stringify(safe).slice(1,-1);
        if (quote==="'") insert=insert.replace(/'/g,"\\'");
        if (quote.charCodeAt(0)===96) insert=insert.replace(/[`$]/g,c=>'\\'+c);
      } else if (!inScript) {
        insert=escapeHtml(json);
      }
      parts.push(insert+next);
    }
    return source+parts.join('');
  }
  const api={TOKEN,fromImages,readBody,interpolate};
  if (typeof module!=='undefined'&&module.exports) module.exports=api;
  else root.Topo=api;
})(typeof window!=='undefined'?window:globalThis);
