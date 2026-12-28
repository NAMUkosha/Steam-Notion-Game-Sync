const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../src/steam_notion_sync/web_assets/static/family-export.js'), 'utf8');
const me = 76561198000000000n, other = me + 1n;
function vint(value) {
  value = BigInt(value); const bytes=[];
  while(value > 127n){bytes.push(Number(value & 127n)|128);value >>= 7n;}
  bytes.push(Number(value));return bytes;
}
const scalar=(field,value)=>[...vint(field*8),...vint(value)];
const fixed=(field,value)=>[...vint(field*8+1),...Array.from({length:8},(_,i)=>Number((BigInt(value)>>BigInt(i*8))&255n))];
const message=(field,bytes)=>[...vint(field*8+2),...vint(bytes.length),...bytes];
const text=(field,value)=>message(field,Buffer.from(value));
function library(){
  const app=[...scalar(1,1245620),...text(6,'ELDEN RING'),...scalar(13,60),...scalar(12,1600000000),...scalar(14,1),...fixed(2,other)];
  return [...message(1,app),...fixed(2,me)];
}
function summary(){
  const entry=(owner,seconds)=>[...fixed(1,owner),...scalar(2,1245620),...scalar(4,1700000000),...scalar(5,seconds)];
  return [...message(1,entry(me,7200)),...message(1,entry(other,999999))];
}
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.style={};this.textContent='';}
  append(...nodes){this.children.push(...nodes)}
  remove(){}
  setAttribute(){}
  addEventListener(){}
  insertBefore(node,before){this.children.splice(this.children.indexOf(before),0,node)}
}
async function run({origin='https://store.steampowered.com',denySummary=false,emptyLibrary=false,denyLibrary=false}={}){
  const calls=[],alerts=[],body=new Element('body');let blob;
  const document={body,createElement:tag=>new Element(tag),getElementById:()=>null};
  Object.defineProperty(document,'cookie',{get(){throw Error('Cookie reads are forbidden in exporter')}});
  const context={location:{origin},document,alert:x=>alerts.push(x),Map,BigInt,Uint8Array,TextDecoder,Blob,AbortController,
    setTimeout,clearTimeout,btoa:value=>Buffer.from(value,'binary').toString('base64'),
    URL:{createObjectURL(value){blob=value;return 'blob:local-test'},revokeObjectURL(){}},
    fetch:async(url,options)=>{
      calls.push({url,options});let bytes=[],status=200,result='1';
      if(url.includes('GetSharedLibraryApps')){bytes=emptyLibrary?[]:library();if(denyLibrary){status=401;result='8'}}
      else if(url.includes('GetFamilyGroupForUser'))bytes=scalar(1,123);
      else if(url.includes('GetPlaytimeSummary')){bytes=summary();if(denySummary){status=403;result='15'}}
      else throw Error('Unexpected network destination');
      return {ok:status===200,status,headers:{get:key=>key==='x-eresult'?result:null},arrayBuffer:async()=>Uint8Array.from(bytes).buffer};
    }};
  await vm.runInNewContext(source,context);
  return {calls,alerts,body,payload:blob?JSON.parse(await blob.text()):null};
}
test('exports only this user time, merges optional seconds summary as minutes',async()=>{
  const result=await run();
  assert.equal(result.calls.length,3);
  for(const call of result.calls){assert.ok(call.url.startsWith('/um/FamilyGroups/'));assert.equal(call.options.credentials,'same-origin')}
  assert.equal(result.payload.response.owner_steamid,String(me));
  const game=result.payload.response.apps[0];
  assert.equal(game.rt_playtime,120);
  assert.equal(game.rt_last_played,1700000000);
  assert.equal(result.payload.export_info.personal_summary_loaded,true);
  assert.equal(JSON.stringify(result.payload).includes(String(other)),false);
  assert.equal('owner_steamids' in game,false);
  assert.equal('family_groupid' in result.payload,false);
});
test('library export remains available when separate summary is denied',async()=>{
  const result=await run({denySummary:true});
  assert.equal(result.payload.response.apps[0].rt_playtime,60);
  assert.equal(result.payload.export_info.personal_summary_loaded,false);
});
test('running outside official Steam Store does not make any requests',async()=>{
  const result=await run({origin:'http://127.0.0.1:8765'});
  assert.equal(result.calls.length,0);assert.equal(result.alerts.length,1);assert.equal(result.payload,null);
});
test('empty and unauthorized responses show an error instead of saving empty files',async()=>{
  for(const options of [{emptyLibrary:true},{denyLibrary:true}]){
    const result=await run(options);
    assert.equal(result.payload,null);assert.equal(result.calls.length,1);
    const status=result.body.children[0].children[1].textContent;
    assert.match(status,/Sign in|sign in/);
  }
});
