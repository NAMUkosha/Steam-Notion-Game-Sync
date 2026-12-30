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
async function boot(overrides={},responses={},localStorage){
  const settings={configured:true,steam_ready:true,notion_ready:true,has_steam_key:true,has_notion_token:true,has_data_source:true,
    steam_url:'https://steamcommunity.com/id/example',notion_url:'https://www.notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',...overrides};
  const elements=new Map();
  for(const match of template.matchAll(/<([\w-]+)\b[^>]*\bid="([\w-]+)"[^>]*>/g)){const element=new Element(match[2],match[1]);for(const name of (match[0].match(/class="([^"]*)"/)?.[1]||'').split(/\s+/).filter(Boolean))element.classList.add(name);elements.set(match[2],element);}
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
  const requests=[],bursts=[];
  const context={localStorage,document,URL,setTimeout,console,confetti:options=>bursts.push(options),fetch:async(url,options)=>{
    requests.push(url);
    if(url==='/api/updates/status'&&!responses[url])return {ok:true,json:async()=>({job:null})};
    if(url==='/api/settings'&&!responses[url])return {ok:true,json:async()=>settings};
    assert.ok(responses[url],'Unexpected request '+url);
    return {ok:true,json:async()=>responses[url](options)};
  }};
  vm.runInNewContext(source,context);
  await new Promise(resolve=>setImmediate(resolve));
  return {get,progress,requests,radios,categories,bursts};
}
test('saved connections show green checks and use the saved Steam profile link',async()=>{
  const {get,progress,requests}=await boot();
  for(const id of ['steam-saved-icon','notion-saved-icon','step-0-saved-icon','step-1-saved-icon','step-2-saved-icon'])assert.equal(get(id).classList.contains('hidden'),false,id);
  assert.equal(get('steam-status').textContent,'Saved');
  assert.equal(get('steam-profile-link').href,'https://steamcommunity.com/id/example');
  assert.ok(progress.every(item=>item.attrs['data-complete']==='true'));
  assert.equal(get('setup-dialog').open,false);
  assert.deepEqual(requests,['/api/settings','/api/updates/status']);
});
test('first visit shows the tour before setup and allows skipping without storage',async()=>{
  const {get}=await boot({configured:false,steam_ready:false,notion_ready:false,has_steam_key:false,has_notion_token:false,has_data_source:false,steam_url:'',notion_url:''});
  for(const id of ['steam-saved-icon','notion-saved-icon','step-0-saved-icon','step-1-saved-icon','step-2-saved-icon'])assert.equal(get(id).classList.contains('hidden'),true,id);
  assert.equal(get('tour-dialog').open,true);
  assert.equal(get('setup-dialog').open,false);
  get('tour-skip').onclick();
  assert.equal(get('tour-dialog').open,false);
  assert.equal(get('setup-dialog').open,true);
  assert.equal(get('steam-status').textContent,'Not set up');
  get('skip-setup').onclick();
  assert.equal(get('sync-panel').inert,true);
  get('open-setup').onclick();
  assert.equal(get('setup-dialog').open,true);
});
test('edited API keys clear the draft checks without claiming the saved active connection disappeared',async()=>{
  const {get}=await boot();
  get('steam-key').change('new-unsaved-key');
  assert.equal(get('step-0-saved-icon').classList.contains('hidden'),true);
  assert.equal(get('step-1-saved-icon').classList.contains('hidden'),true);
  assert.equal(get('step-2-saved-icon').classList.contains('hidden'),false);
  assert.equal(get('sync-panel').inert,false);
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
  assert.equal(get('check-overview').classList.contains('hidden'),false);
  assert.equal(get('updates-message').classList.contains('success-message'),false);
  assert.ok(get('updates-message').textContent.includes('could not be checked'));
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
  assert.equal(get('pause-query').textContent,'Resume');
  assert.equal(get('pause-query').attrs['aria-pressed'],'true');
  assert.equal(get('pause-query-note').classList.contains('hidden'),false);
  assert.equal(get('update-task').textContent,'Checking retail prices');
  assert.equal(get('cancel-query').classList.contains('hidden'),false);
  await get('pause-query').onclick();
  assert.equal(get('pause-query').textContent,'Pause');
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
  assert.equal(get('pause-query').textContent,'Resume');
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

test('check modes preserve selected types and send the selected mode',async()=>{
  const bodies=[];
  const {get,categories}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':options=>{bodies.push(JSON.parse(options.body));return {overview:{},groups:[],has_changes:false};},
  });
  await get('check-updates').onclick();
  assert.equal(bodies[0].scan_mode,'quick');
  get('preset-full').onchange();
  assert.ok(categories.every(input=>input.checked));
  categories.find(input=>input.value==='artwork').checked=false;
  categories[0].onchange();
  assert.equal(get('preset-full').checked,true);
  assert.equal(get('preset-quick').checked,false);
  await get('check-updates').onclick();
  assert.equal(bodies[1].scan_mode,'full');
  assert.ok(!bodies[1].categories.includes('artwork'));
  get('preset-quick').onchange();
  assert.equal(get('preset-quick').checked,true);
  assert.equal(get('preset-full').checked,false);
  assert.equal(categories.find(input=>input.value==='artwork').checked,false);
  assert.equal(get('selected-tags').children.length,5);
});

test('stage progress restores after refresh and distinguishes stage totals from item totals',async()=>{
  const {get}=await boot({}, {
    '/api/updates/status':()=>({job:{id:'staged',mode:'check',status:'completed',scan_mode:'quick',categories:['artwork','tags','prices'],
      task:'Check completed',stage:4,stages:['Reading Notion records','Checking artwork & icons','Checking missing tags','Checking retail prices'],current:300,total:300},preview:null}),
  });
  assert.ok(get('update-detail').textContent.includes('Step 4 of 4'));
  assert.equal(get('update-bar').max,4);
  assert.equal(get('update-bar').value,4);
  assert.equal(get('update-detail').classList.contains('hidden'),false);
});


test('source tabs switch full panels and retain manual input',async()=>{
  const {get}=await boot();
  get('manual-ids').value='570';
  get('tab-manual').onclick();
  assert.equal(get('manual-view').classList.contains('hidden'),false);
  assert.equal(get('library-view').classList.contains('hidden'),true);
  assert.equal(get('tab-manual').attrs['aria-selected'],'true');
  get('tab-family').onclick();get('tab-manual').onclick();
  assert.equal(get('manual-ids').value,'570');
  assert.equal(get('family-view').classList.contains('hidden'),true);
});

test('data tags can be removed and restored without changing Full mode',async()=>{
  const {get,categories}=await boot();
  get('preset-full').onchange();
  get('selected-tags').children[0].onclick();
  assert.equal(categories[0].checked,false);
  assert.equal(get('preset-full').checked,true);
  get('categories-clear').onclick();
  assert.equal(get('check-updates').disabled,true);
  get('categories-all').onclick();
  assert.equal(get('selected-tags').children.length,6);
  assert.equal(get('check-updates').disabled,false);
  assert.equal(get('preset-full').checked,true);
});

test('manual flow awaits review before applying and reports failures',async()=>{
  const {get,requests}=await boot({}, {
    '/api/settings/connect?steam=false':()=>({}),
    '/api/manual/preview':()=>({rows:[{app_id:570,name:'Game',kind:'create'}]}),
    '/api/manual/apply':()=>({rows:[{app_id:570,name:'Game',kind:'failed'}]}),
  });
  get('manual-ids').value='570';
  await get('manual-preview').onclick();
  assert.equal(get('manual-workflow').children[0].children[1].attrs['aria-current'],'step');
  assert.equal(get('manual-apply').classList.contains('hidden'),false);
  assert.ok(!requests.includes('/api/manual/apply'));
  await get('manual-apply').onclick();
  assert.equal(get('manual-workflow').children[0].children[2].attrs['data-state'],'error');
});


test('family check uses the same review and apply lifecycle',async()=>{
  const {get,requests}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/family/preview':()=>({rows:[{name:'Shared game',kind:'create',changes:[]}],counts:{create:1,update:0,unchanged:0,blocked:0},skipped_unplayed:0}),
    '/api/family/apply':()=>({rows:[{name:'Shared game',kind:'created'}]}),
  });
  get('family-file').files=[{size:100}];
  await get('family-preview').onclick();
  assert.equal(get('family-workflow').children[0].children[1].attrs['aria-current'],'step');
  assert.equal(get('family-apply').classList.contains('hidden'),false);
  assert.ok(!requests.includes('/api/family/apply'));
  await get('family-apply').onclick();
  assert.equal(get('family-workflow').children[0].children[2].attrs['data-state'],'complete');
});

test('an up-to-date check skips review and apply',async()=>{
  const {get}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>({overview:{create:0,update:0,unchanged:10},groups:[],has_changes:false}),
  });
  await get('check-updates').onclick();
  const stages=get('library-workflow').children[0].children;
  assert.equal(stages[0].children[1].textContent,'Complete');
  assert.equal(stages[1].children[1].textContent,'Not needed');
  assert.equal(stages[2].children[1].textContent,'Not needed');
  assert.equal(get('apply-updates').classList.contains('hidden'),true);
});


test('up-to-date and successful apply fire identical short side cannons',async()=>{
  const completed={job:{id:'done',mode:'apply',status:'completed',task:'Finished',current:1,total:1,created:1,updated:0,failures:[],rows:[]}};
  const {get,bursts}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>({overview:{create:0,update:0,unchanged:10},groups:[],has_changes:false}),
    '/api/updates/apply?background=true':()=>({job_id:'done'}),
    '/api/updates/status':()=>completed,
  });
  assert.equal(bursts.length,0,'refreshing a completed job must not replay confetti');
  await get('check-updates').onclick();
  assert.equal(bursts.length,2);
  assert.equal(bursts[0].angle,60);assert.equal(bursts[0].origin.x,0);
  assert.equal(bursts[1].angle,120);assert.equal(bursts[1].origin.x,1);
  assert.equal(bursts[0].disableForReducedMotion,true);
  assert.equal(get('check-overview').classList.contains('hidden'),true);
  assert.equal(get('updates-message').textContent,'Everything is up to date!');
  await get('apply-updates').onclick();
  assert.equal(bursts.length,4);
  assert.deepEqual(bursts.slice(0,2),bursts.slice(2));
  assert.ok(get('updates-message').textContent.startsWith('Library updated!'));
});

test('unavailable Steam metrics do not block an up-to-date result',async()=>{
  const {get,bursts}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>({overview:{create:0,update:0,attention:1},has_changes:false,groups:[{
      label:'Retail prices',status:'ready',count:0,attention:1,rows:[{name:'Game',kind:'unavailable',message:'Steam data is unavailable or private. Existing values are kept.'}]
    }]}),
  });
  await get('check-updates').onclick();
  assert.equal(get('updates-message').textContent,'Everything is up to date!');
  assert.equal(get('update-groups').children.length,0);
  assert.equal(get('library-workflow').children[0].children[1].children[1].textContent,'Not needed');
  assert.equal(bursts.length,2);
});

test('individual retry failures are skipped in an up-to-date result',async()=>{
  const {get,bursts}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>({overview:{create:0,update:0,attention:1},has_changes:false,groups:[{
      label:'Achievements',status:'ready',count:0,attention:1,rows:[{name:'Game',kind:'unavailable',message:'Could not read Steam data after retries. Existing values are kept; check again later.'}]
    }]}),
  });
  await get('check-updates').onclick();
  assert.equal(get('updates-message').textContent,'Everything is up to date!');
  assert.equal(get('check-overview').classList.contains('hidden'),true);
  assert.equal(get('update-groups').children.length,0);
  assert.equal(get('library-workflow').children[0].children[1].children[1].textContent,'Not needed');
  assert.equal(bursts.length,2);
});

test('incomplete checks and partially failed applies never celebrate',async()=>{
  let statusCalls=0;
  const {get,bursts}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>({overview:{create:0,update:0,incomplete:true},groups:[],has_changes:false}),
    '/api/updates/apply?background=true':()=>({job_id:'failed'}),
    '/api/updates/status':()=>++statusCalls===1?{job:null}:{job:{id:'failed',mode:'apply',status:'completed',task:'Finished',current:1,total:1,failures:[{name:'Game'}],rows:[]}},
  });
  await get('check-updates').onclick();
  assert.equal(bursts.length,0);
  assert.ok(!get('updates-message').textContent.includes('up to date'));
  await get('apply-updates').onclick();
  assert.equal(bursts.length,0);
  assert.equal(get('updates-message').classList.contains('success-message'),false);
});


test('notebook workspaces stay hidden until a check starts, then reset with configuration',async()=>{
  let resolveCheck;
  const {get,categories}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>new Promise(resolve=>resolveCheck=resolve),
  });
  for(const name of ['library','family','manual'])assert.equal(get(`${name}-sheet`).classList.contains('hidden'),true);
  const pending=get('check-updates').onclick();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(get('library-sheet').classList.contains('hidden'),false);
  assert.equal(get('check-overview').classList.contains('hidden'),true);
  resolveCheck({overview:{create:1,update:0},groups:[],has_changes:true});
  await pending;
  categories[0].checked=false;categories[0].onchange();
  assert.equal(get('library-sheet').classList.contains('hidden'),true);
});


test('switching tabs during checks retains the workspace without replaying its intro',async()=>{
  let resolveCheck;
  const {get,bursts}=await boot({}, {
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>new Promise(resolve=>resolveCheck=resolve),
  });
  const pending=get('check-updates').onclick();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(get('library-sheet').classList.contains('sheet-enter'),true);
  assert.equal(get('update-progress').classList.contains('hidden'),false);
  get('tab-family').onclick();
  assert.equal(get('library-sheet').classList.contains('sheet-enter'),false);
  resolveCheck({overview:{create:0,update:0,unchanged:5},groups:[],has_changes:false});
  await pending;
  assert.equal(bursts.length,0,'background completion must not celebrate on another tab');
  get('tab-library').onclick();
  assert.equal(get('library-sheet').classList.contains('hidden'),false);
  assert.equal(get('library-sheet').classList.contains('sheet-enter'),false);
  assert.equal(get('updates-message').textContent,'Everything is up to date!');
});


test('cancel a paused check, discard the workspace and reset all default options',async()=>{
  let state='running';
  const job=()=>({id:'cancel-me',mode:'check',status:state,paused:state==='running',task:'Checking artwork & icons',current:1,total:3,scan_mode:'full',categories:['artwork']});
  const {get,categories,requests,bursts}=await boot({}, {
    '/api/updates/status':()=>({job:state==='done'?null:job()}),
    '/api/updates/cancel':options=>{assert.deepEqual(JSON.parse(options.body),{job_id:'cancel-me'});state='cancelling';return {job:job()};},
  });
  assert.equal(get('pause-query').textContent,'Resume');
  assert.equal(get('cancel-query').disabled,false);
  await get('cancel-query').onclick();
  assert.equal(get('update-task').textContent,'Cancelling check…');
  assert.equal(get('check-updates').disabled,true);
  state='done';await new Promise(resolve=>setTimeout(resolve,750));
  assert.equal(get('library-sheet').classList.contains('hidden'),true);
  assert.equal(get('preset-quick').checked,true);
  assert.ok(categories.every(c=>c.checked));
  assert.equal(get('check-updates').disabled,false);
  assert.equal(get('apply-updates').classList.contains('hidden'),true);
  assert.equal(bursts.length,0);
  assert.ok(!requests.includes('/api/updates/apply?background=true'));
});

test('finishing the tour opens setup and later visits go straight to setup',async()=>{
  const memory=new Map();
  const storage={getItem:key=>memory.get(key),setItem:(key,value)=>memory.set(key,value)};
  const {get}=await boot({configured:false},{},storage);
  assert.equal(get('tour-back').disabled,true);
  assert.equal(get('tour-next').attrs['aria-label'],'Next');
  assert.equal(get('tour-skip').attrs['aria-label'],'Skip');
  assert.equal(get('tour-finish').hidden,true);
  get('tour-next').onclick();
  assert.equal(get('tour-slide-1').hidden,false);
  get('tour-back').onclick();
  assert.equal(get('tour-slide-0').hidden,false);
  get('tour-next').onclick();
  get('tour-next').onclick();
  assert.equal(get('tour-finish').textContent,'Get started');
  get('tour-next').onclick();
  assert.equal(get('setup-dialog').open,true);
  const next=await boot({configured:false},{},storage);
  assert.equal(next.get('tour-dialog').open,false);
  assert.equal(next.get('setup-dialog').open,true);
});

test('tour replay supports keyboard navigation and leaves configured sessions untouched',async()=>{
  const {get,requests}=await boot();
  const tour=get('tour-dialog');
  assert.equal(tour.open,false);
  get('manual-ids').change('123');
  get('open-tour').onclick();
  const key=key=>tour.listeners.keydown[0]({key,preventDefault(){}});
  key('ArrowLeft');
  assert.equal(get('tour-slide-0').hidden,false);
  key('ArrowRight');
  key('ArrowRight');
  assert.equal(get('tour-skip').attrs['aria-label'],'Close');
  assert.equal(get('tour-finish').hidden,false);
  assert.equal(get('tour-finish').textContent,'Done');
  get('tour-next').onclick();
  assert.equal(tour.open,false);
  get('open-tour').onclick();
  assert.equal(get('tour-slide-0').hidden,false);
  tour.listeners.cancel[0]({preventDefault(){}});
  assert.equal(tour.open,false);
  assert.equal(get('setup-dialog').open,false);
  assert.equal(get('manual-ids').value,'123');
  assert.deepEqual(requests,['/api/settings','/api/updates/status']);
});

test('Manage stays available and sync unlocks only after both connections are saved',async()=>{
  let saved=false;
  const {get}=await boot({},{
    '/api/settings':()=>({configured:saved,steam_ready:true,notion_ready:saved,
      steam_url:'https://steamcommunity.com/id/example',has_steam_key:true,notion_url:''}),
    '/api/steam/validate':()=>({}),
    '/api/notion/prepare':()=>({}),
    '/api/settings/save':()=>{saved=true;return {}}
  },{getItem:()=> '1'});
  const submit=()=>get('setup-form').onsubmit({preventDefault(){}});
  const manage=get('open-setup');
  assert.equal(manage.disabled,false);
  assert.equal(manage.classList.contains('needs-setup'),true);
  assert.equal(get('sync-panel').inert,true);
  await submit();
  await submit();
  get('notion-token').change('synthetic');
  get('notion-url').change('https://www.notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa');
  assert.equal(get('sync-panel').inert,true);
  await submit();
  assert.equal(get('sync-panel').inert,false);
  assert.equal(manage.classList.contains('needs-setup'),false);
  assert.equal(get('setup-dialog').open,false);
  manage.onclick();
  assert.equal(get('setup-key').classList.contains('hidden'),false);
});

test('Connections links only to the saved Notion database and preserves existing setup', async()=>{
  const {get,radios}=await boot({game_count:1,notion_title:'My games'});
  assert.equal(radios.find(r=>r.checked).value,'connect');
  assert.equal(get('steam-status').textContent,'1 game');
  assert.equal(get('notion-status').textContent,'My games');
  assert.equal(get('open-library').classList.contains('hidden'),false);
  assert.equal(get('open-library').href,'https://www.notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa');
  const invalid=await boot({notion_url:'https://www.notion.so.example.org/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'});
  assert.equal(invalid.get('open-library').classList.contains('hidden'),true);
});

test('only new libraries default to create, including when an old setup has just a source ID', async()=>{
  const fresh=await boot({configured:false,notion_ready:false,has_data_source:false,notion_url:''});
  assert.equal(fresh.radios.find(r=>r.checked).value,'create');
  assert.equal(fresh.get('open-library').classList.contains('hidden'),true);
  const old=await boot({notion_url:'',has_data_source:true});
  assert.equal(old.radios.find(r=>r.checked).value,'connect');
});

test('unverified icons and unmatched rows skip review without hiding real changes',async()=>{
  const artwork={key:'artwork',label:'Artwork & icons',status:'ready',count:0,attention:2,
    rows:[{name:'Spacewar',kind:'unverified'},{name:'',kind:'unverified'}]};
  const {get}=await boot({},{
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>({overview:{create:0,update:0,attention:2},groups:[artwork],has_changes:false}),
  });
  await get('check-updates').onclick();
  assert.equal(get('updates-message').textContent,'Everything is up to date!');
  assert.equal(get('update-groups').children.length,0);
  assert.equal(get('check-overview').classList.contains('hidden'),true);
  assert.equal(get('apply-updates').classList.contains('hidden'),true);
  const mixed=await boot({},{
    '/api/settings/connect':()=>({}),
    '/api/updates/check?background=true':()=>({overview:{create:0,update:1,attention:2},has_changes:true,
      groups:[artwork,{key:'games',status:'ready',label:'Games & details',count:1,rows:[{name:'Game',kind:'update'}]}]}),
  });
  await mixed.get('check-updates').onclick();
  assert.match(mixed.get('updates-message').textContent,/game list is up to date/);
  assert.equal(mixed.get('update-groups').children.length,1);
  assert.equal(mixed.get('apply-updates').classList.contains('hidden'),false);
});
