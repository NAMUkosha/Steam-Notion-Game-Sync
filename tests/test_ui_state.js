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
  const categories=['games','activity','artwork','tags','prices','achievements'].map(key=>elements.get('check-'+key));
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
    if(url==='/api/updates/status'&&!responses[url])return {ok:true,json:async()=>({job:null})};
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
  assert.deepEqual(requests,['/api/settings','/api/updates/status']);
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
    '/api/updates/check?background=true':options=>{selected=JSON.parse(options.body).categories;return {overview:{create:0,update:5,unchanged:2},groups:[{label:'Artwork & icons',status:'ready',count:5,attention:0,rows}],has_changes:true};},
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

test('background apply shows progress and failed items can be retried without another check',async()=>{
  let mode='idle', applied=0;
  const {get,requests}=await boot({}, {
    '/api/updates/status':()=>mode==='idle'?{job:null}:{retry_available:mode==='first',job:{mode:'apply',status:'completed',task:'Updates completed',current:2,total:2,
      created:0,updated:mode==='first'?1:2,skipped:0,failures:mode==='first'?[{name:'Failed game',kind:'failed'}]:[],rows:mode==='first'?[{name:'Failed game',kind:'failed'}]:[]}},
    '/api/updates/apply?background=true':()=>{mode='first';applied++;return {job_id:'first'};},
    '/api/updates/apply?background=true&retry=true':()=>{mode='retry';applied++;return {job_id:'retry'};},
  });
  await get('apply-updates').onclick();
  assert.equal(get('retry-updates').classList.contains('hidden'),false);
  assert.equal(get('update-success').textContent,'1 updated');
  assert.equal(get('update-failed').textContent,'1 failed');
  assert.equal(get('update-bar').value,2);
  assert.equal(get('update-groups').children.length,1);
  await get('retry-updates').onclick();
  assert.equal(get('retry-updates').classList.contains('hidden'),true);
  assert.equal(get('update-failed').textContent,'0 failed');
  assert.equal(applied,2);
  assert.ok(!requests.some(url=>url.includes('/connect')||url.includes('/check')));
});

test('refresh restores the reviewed background check and incomplete checks do not claim all games are current',async()=>{
  const {get}=await boot({}, {
    '/api/updates/status':()=>({job:{mode:'check',status:'completed',task:'Check completed',current:4,total:4},
      preview:{overview:{create:0,update:1,unchanged:3,attention:1,incomplete:true},has_changes:true,
      groups:[{label:'Achievements',status:'error',count:0,attention:1,rows:[]}]}}),
  });
  assert.equal(get('apply-updates').classList.contains('hidden'),false);
  assert.equal(get('count-unchanged').textContent,'—');
  assert.ok(get('updates-message').textContent.includes('need attention'));
});

test('pause stays enabled while checking and resume uses the same job without another check',async()=>{
  let paused=false, finished=false;
  const status=()=>({job:{id:'query-job',mode:'check',status:finished?'completed':'running',paused,
    task:finished?'Check completed':'Checking retail prices',current:1,total:3,name:'Example'},preview:null});
  const commands=[];
  const {get,requests}=await boot({}, {
    '/api/updates/status':status,
    '/api/updates/pause':options=>{
      const body=JSON.parse(options.body);commands.push(body);paused=body.paused;return status();
    },
  });
  assert.equal(get('check-updates').disabled,true);
  assert.equal(get('pause-query').disabled,false);
  assert.equal(get('pause-query').classList.contains('hidden'),false);
  await get('pause-query').onclick();
  assert.equal(get('pause-query').textContent,'Resume query');
  assert.equal(get('pause-query').attrs['aria-pressed'],'true');
  assert.equal(get('pause-query-note').classList.contains('hidden'),false);
  assert.ok(get('update-task').textContent.startsWith('Paused'));
  await get('pause-query').onclick();
  assert.equal(get('pause-query').textContent,'Pause query');
  assert.equal(get('pause-query-note').classList.contains('hidden'),true);
  assert.deepEqual(commands,[{job_id:'query-job',paused:true},{job_id:'query-job',paused:false}]);
  finished=true;
  await new Promise(resolve=>setTimeout(resolve,750));
  assert.equal(get('pause-query').classList.contains('hidden'),true);
  assert.equal(get('check-updates').disabled,false);
  assert.ok(!requests.some(url=>url.includes('/check')||url.includes('/connect')));
});

test('refreshing a paused query restores Resume query and does not restart it',async()=>{
  let finished=false;
  const {get,requests}=await boot({}, {
    '/api/updates/status':()=>({job:{id:'existing-job',mode:'check',status:finished?'completed':'running',paused:!finished,
      task:'Checking achievements',current:18,total:32},preview:null}),
    '/api/updates/pause':options=>{
      assert.deepEqual(JSON.parse(options.body),{job_id:'existing-job',paused:false});finished=true;
      return {job:{id:'existing-job',mode:'check',status:'completed',paused:false,task:'Check completed',current:32,total:32}};
    },
  });
  assert.equal(get('pause-query').textContent,'Resume query');
  assert.equal(get('pause-query').disabled,false);
  assert.equal(get('pause-query-note').classList.contains('hidden'),false);
  assert.equal(get('update-bar').value,18);
  await get('pause-query').onclick();
  await new Promise(resolve=>setTimeout(resolve,750));
  assert.equal(get('pause-query').classList.contains('hidden'),true);
  assert.ok(!requests.some(url=>url.includes('/check')||url.includes('/connect')));
});

test('a schema-only check previews necessary database properties and enables Apply updates',async()=>{
  const {get}=await boot({}, {
    '/api/updates/status':()=>({job:{id:'schema-job',mode:'check',status:'completed',task:'Check completed',current:0,total:0},
      preview:{overview:{create:0,update:0,unchanged:0},has_changes:true,groups:[],schema_changes:[
        {name:'Retail Price',type:'number',action:'add'},
        {name:'Achievement Progress',type:'formula',action:'add'},
        {name:'Achievement completion',type:'formula',action:'convert'},
      ]}}),
  });
  assert.equal(get('apply-updates').classList.contains('hidden'),false);
  assert.equal(get('apply-updates').disabled,false);
  const section=get('update-groups').children[0];
  assert.equal(section.children[0].textContent,'Database properties');
  const rows=section.children.filter(el=>el.tag==='article');
  assert.equal(rows.length,3);
  assert.equal(rows[0].children[1].textContent,'Add Number (CNY)');
  assert.equal(rows[2].children[1].textContent,'Convert Number to Formula');
});

test('presets keep custom checkboxes and send the selected scan depth',async()=>{
  const bodies=[];
  const {get,categories}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':options=>{bodies.push(JSON.parse(options.body));return {overview:{},groups:[],has_changes:false};},
  });
  await get('check-updates').onclick();
  assert.equal(bodies[0].scan_mode,'quick');
  get('preset-full').onclick();
  assert.ok(categories.every(input=>input.checked));
  categories.find(input=>input.value==='artwork').checked=false;
  categories[0].onchange();
  assert.equal(get('preset-custom').classList.contains('hidden'),false);
  await get('check-updates').onclick();
  assert.equal(bodies[1].scan_mode,'full');
  assert.ok(!bodies[1].categories.includes('artwork'));
  get('preset-quick').onclick();
  assert.equal(get('preset-custom').classList.contains('hidden'),true);
  assert.ok(categories.every(input=>input.checked));
});

test('stage progress restores after refresh and distinguishes stage totals from item totals',async()=>{
  const {get}=await boot({}, {
    '/api/updates/status':()=>({job:{id:'staged',mode:'check',status:'completed',scan_mode:'quick',categories:['artwork','tags','prices'],
      task:'Check completed',stage:4,stages:['Reading Notion records','Checking artwork & icons','Checking missing tags','Checking retail prices'],current:300,total:300},preview:null}),
  });
  assert.ok(get('update-task').textContent.includes('Stage 4 of 4'));
  assert.equal(get('update-bar').max,4);
  assert.equal(get('update-bar').value,4);
  assert.equal(get('update-detail').classList.contains('hidden'),false);
});
