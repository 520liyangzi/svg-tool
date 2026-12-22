/* Optional developer tests. Run with node test_template.js. */
'use strict';
const assert=require('assert').strict;
const vm=require('vm');
const fs=require('fs');
const path=require('path');
const tool=require('./web/template.js');
const svg='<svg data-icon="demo"><text>中文 "$&" \\ \n &amp; \u2028 $\' ` ${topoData}</text></svg>';
const body=tool.fromImages([svg]);
assert.deepEqual(body,[{tag:'',legend:[],data:[{image:svg,subTag:'',additionalInfo:[]}]}]);
body[0].legend=[{icon:'<svg/>',text:"O'Reilly"}];
body[0].data[0].additionalInfo=[{text:'</script> test " quote'}];
body.push({tag:'B',extra:{flag:true},data:[{image:'<svg/>',subTag:'R'}]});
const input=JSON.stringify(body);
const parsed=tool.readBody(input);
assert.deepEqual(parsed.body,body);
assert.equal(parsed.entries.length,2);
assert.equal(parsed.entries[1].subTag,'R');
assert.equal(parsed.entries[0].svg,svg);
for (const bad of ['{}','[]','[{"data":[{}]}]','[{"data":null}]','[{"data":[]}]','??']){
  assert.throws(()=>tool.readBody(bad));
}
for (const quote of ["'",'"','`','']){
 const expr=quote?'JSON.parse('+quote+tool.TOKEN+quote+')':tool.TOKEN;
 const template='<script>const a='+expr+';const b='+expr+';JSON.stringify([a,b])</script>';
 const html=tool.interpolate(template,body);
 assert.equal(html.split('</script>').length,2);
 const script=html.slice(8,-9);
 assert.deepEqual(JSON.parse(vm.runInNewContext(script)),[body,body]);
}
assert.equal(tool.interpolate('a'+tool.TOKEN+'b'+tool.TOKEN,body,true),'a'+input+'b'+input);
assert.throws(()=>tool.interpolate('<html/>',body));
const demo=fs.readFileSync(path.join(__dirname,'examples/interactive.html'),'utf8');
new vm.Script(tool.interpolate(demo,body).split('<script>')[1].split('</script>')[0]);
console.log('TopoData shape, preservation, replacement, quoted contexts and example OK');
