const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const template=fs.readFileSync(path.join(__dirname,'../src/steam_notion_sync/web_assets/templates/index.html'),'utf8');
const source=fs.readFileSync(path.join(__dirname,'../src/steam_notion_sync/web_assets/static/app.js'),'utf8');
class Element {
  constructor(id,tag='div'){
    this.children=[];this.id=id;this.tag=tag;this.value='';this.textContent='';this.files=[];this.disabled=false;this.open=false;this.checked=false;this.attrs={};this.listeners={};
    const classes=new Set();this.classList={add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c),toggle(c,value){if(value??!classes.has(c)){classes.add(c);return true}classes.delete(c);return false}};
  }
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=[...items]}
  setAttribute(k,v){this.attrs[k]=v} removeAttribute(k){delete this.attrs[k]}
  addEventListener(type,fn){(this.listeners[type]??=[]).push(fn)}
  change(value){this.value=value;for(const fn of this.listeners.input||[])fn()}
  showModal(){this.open=true}close(){this.open=false}focus(){}
}
async function boot(overrides={},responses={}){
  const settings={configured:true,steam_ready:true,notion_ready:true,has_steam_key:true,has_notion_token:true,has_data_source:true,
    steam_url:'https://steamcommunity.com/id/example',notion_url:'https://www.notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',...overrides};
  const elements=new Map();
  for(const match of template.matchAll(/<([\w-]+)\b[^>]*\bid="([\w-]+)"[^>]*>/g))elements.set(match[2],new Element(match[2],match[1]));
  for(const match of template.matchAll(/<input\b[^>]*id="([\w-]+)"[^>]*>/g)){
    const el=elements.get(match[1]);el.value=match[0].match(/value="([^"]*)"/)?.[1]||'';el.checked=/\bchecked\b/.test(match[0]);
  }
  const categories=['games','activity','artwork','tags'].map(key=>elements.get('check-'+key));
  const get=id=>{assert.ok(elements.has(id),'Unknown interface element: '+id);return elements.get(id)};
  const radios=[new Element('connect','input'),new Element('create','input')];radios[0].value='connect';radios[0].checked=true;radios[1].value='create';
  const progress=[0,1,2].map(i=>new Element('step-'+i,'li'));
  for(const [id,input] of [['setup-key','steam-key'],['setup-profile','steam-url'],['setup-notion','notion-token']])get(id).querySelector=()=>get(input);
  const document={addEventListener(){},createElement:tag=>new Element('',tag),getElementById:get,querySelector:selector=>{
    if(selector==='meta[name="session-token"]')return {content:'synthetic-session'};
    if(selector==='input[name="mode"]:checked')return radios.find(r=>r.checked);
    if(selector==='input[name="mode"][value="connect"]')return radios[0];
    throw Error('Unexpected selector: '+selector);
  },querySelectorAll:selector=>{
    if(selector==='input[name="update-category"]')return categories;
    if(selector==='input[name="update-category"]:checked')return categories.filter(el=>el.checked);
    if(selector==='.tooltip-anchor')return [];
    if(selector==='.steps li')return progress;
    if(selector==='input[name="mode"]')return radios;
    if(selector==='input,textarea,button')return [...elements.values()].filter(e=>['input','textarea','button'].includes(e.tag));
    throw Error('Unexpected selector: '+selector);
  }};
  const requests=[];
  const context={document,URL,setTimeout,console,fetch:async(url,options)=>{
    requests.push(url);
    if(url==='/api/settings')return {ok:true,json:async()=>settings};
    assert.ok(responses[url],'Unexpected request '+url);
    return {ok:true,json:async()=>responses[url](options)};
  }};
  vm.runInNewContext(source,context);
  await new Promise(resolve=>setImmediate(resolve));
  return {get,progress,requests,radios,categories};
}
test('saved connections show green checks and use the saved Steam profile link',async()=>{
  const {get,progress,requests}=await boot();
  for(const id of ['setup-saved-icon','steam-saved-icon','notion-saved-icon','step-0-saved-icon','step-1-saved-icon','step-2-saved-icon'])assert.equal(get(id).classList.contains('hidden'),false,id);
  assert.equal(get('steam-status').textContent,'Saved on this computer');
  assert.equal(get('steam-profile-link').href,'https://steamcommunity.com/id/example');
  assert.ok(progress.every(item=>item.attrs['data-complete']==='true'));
  assert.equal(get('setup-dialog').open,false);
  assert.deepEqual(requests,['/api/settings']);
});
test('first-time setup has no saved checks and opens the setup dialog',async()=>{
  const {get}=await boot({configured:false,steam_ready:false,notion_ready:false,has_steam_key:false,has_notion_token:false,has_data_source:false,steam_url:'',notion_url:''});
  for(const id of ['setup-saved-icon','steam-saved-icon','notion-saved-icon','step-0-saved-icon','step-1-saved-icon','step-2-saved-icon'])assert.equal(get(id).classList.contains('hidden'),true,id);
  assert.equal(get('setup-dialog').open,true);
  assert.equal(get('steam-status').textContent,'Not set up');
});
test('edited API keys clear the draft checks without claiming the saved active connection disappeared',async()=>{
  const {get}=await boot();
  get('steam-key').change('new-unsaved-key');
  assert.equal(get('step-0-saved-icon').classList.contains('hidden'),true);
  assert.equal(get('step-1-saved-icon').classList.contains('hidden'),true);
  assert.equal(get('step-2-saved-icon').classList.contains('hidden'),false);
  assert.equal(get('setup-saved-icon').classList.contains('hidden'),false);
  assert.equal(get('key-memory').textContent,'Unsaved API key.');
});
test('changing Notion destination clears its saved step and non-Steam links use a safe profile fallback',async()=>{
  const {get}=await boot({steam_url:'javascript:alert(1)'});
  assert.equal(get('steam-profile-link').href,'https://steamcommunity.com/my/');
  get('notion-url').change('https://www.notion.so/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb');
  assert.equal(get('step-2-saved-icon').classList.contains('hidden'),true);
});

test('one check sends selected types, renders grouped previews and invalidates confirmation on selection change',async()=>{
  let selected;
  const rows=Array.from({length:5},(_,i)=>({name:'Game '+i,kind:'repair',changes:[{field:'cover',label:'Page cover',before:'Missing',after:'Verified'}]}));
  const {get,categories,requests}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check':options=>{selected=JSON.parse(options.body).categories;return {overview:{create:0,update:5,unchanged:2},groups:[{label:'Artwork & icons',status:'ready',count:5,attention:0,rows}],has_changes:true};},
  });
  categories.forEach(el=>{el.checked=el.value==='artwork';});
  await get('check-updates').onclick();
  assert.deepEqual(selected,['artwork']);
  assert.equal(get('count-update').textContent,5);
  const group=get('update-groups').children[0];
  assert.equal(group.children.filter(el=>el.tag==='article').length,3);
  const details=group.children.find(el=>el.tag==='details');
  assert.equal(details.children[1].children.length,2);
  assert.equal(get('apply-updates').classList.contains('hidden'),false);
  assert.ok(!requests.some(url=>url.includes('/apply')),'Checking must not write');
  categories[0].checked=true;categories[0].onchange();
  assert.equal(get('apply-updates').classList.contains('hidden'),true);
  assert.equal(get('apply-updates').disabled,true);
  assert.equal(get('count-update').textContent,'—');
});
