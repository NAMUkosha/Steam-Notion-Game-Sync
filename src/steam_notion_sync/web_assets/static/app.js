'use strict';
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="session-token"]').content;
const dialog = $('setup-dialog');
let settings = {}, step = 0, working = false, polling = false, steamVerified = false, updatePlanReady = false;
let queryJob = null, pausePending = false, cancelRequested = null;
let checkScanMode = 'quick';
const steps = ['setup-key', 'setup-profile', 'setup-notion'];
function refreshSetupStatus() {
  const keySaved = Boolean(settings.has_steam_key && !$('steam-key').value.trim());
  const profileSaved = Boolean(settings.steam_ready && keySaved && $('steam-url').value === settings.steam_url);
  const tokenSaved = Boolean(settings.has_notion_token && !$('notion-token').value.trim());
  const notionSaved = Boolean(settings.notion_ready && tokenSaved && mode() === 'connect' && $('notion-url').value === settings.notion_url);
  const completed = [keySaved || steamVerified, profileSaved || steamVerified, notionSaved];
  ['steam-saved-icon','notion-saved-icon'].forEach((id,i) => {
    $(id).classList.toggle('hidden', ![settings.steam_ready, settings.notion_ready][i]);
  });
  document.querySelectorAll('.steps li').forEach((el,i) => {
    $(`step-${i}-saved-icon`).classList.toggle('hidden', !completed[i]);
    el.setAttribute('data-complete', String(completed[i]));
    el.title = completed[i] ? (i < 2 && steamVerified ? 'Verified this session' : 'Saved on this computer') : 'Not set up or has unsaved changes';
  });
  $('key-memory').textContent = keySaved ? 'Saved on this computer. Leave blank to keep it.' : steamVerified ? 'Verified this session. Save Setup to keep it.' : $('steam-key').value.trim() ? 'Unsaved API key.' : '';
  $('profile-memory').textContent = steamVerified ? 'Verified this session.' : profileSaved ? 'Saved on this computer.' : $('steam-url').value.trim() ? 'Unsaved profile. Continue to verify it.' : '';
  $('token-memory').textContent = tokenSaved ? 'Saved on this computer. Leave blank to keep it.' : $('notion-token').value.trim() ? 'Unsaved integration token.' : '';
}
function message(id, text = '', error = false) {
  if(error){const name={ 'updates-message':'library','manual-message':'manual','family-message':'family'}[id];if(name)$(`${name}-sheet`).classList.remove('hidden');}
 $(id).classList.remove('success-message'); $(id).textContent = text; $(id).classList.toggle('error', error); }
function celebrateSuccess(id, title, detail='', animate=true) {
  message(id,title+(detail?'\n'+detail:''));$(id).classList.add('success-message');
  const source={'updates-message':'library','manual-message':'manual','family-message':'family'}[id];
  if(!animate||source!==activeTab||typeof globalThis.confetti!=='function')return;
  const options={particleCount:44,spread:55,startVelocity:42,gravity:1.4,ticks:85,decay:0.9,
    colors:['#f472b6','#38bdf8','#facc15','#a78bfa'],disableForReducedMotion:true,zIndex:60};
  globalThis.confetti({...options,angle:60,origin:{x:0,y:0.65}});
  globalThis.confetti({...options,angle:120,origin:{x:1,y:0.65}});
}
async function api(path, options = {}) {
  const response = await fetch(path, {...options, headers: {'Content-Type':'application/json', 'X-Session-Token':token}});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check your inputs and try again.');
  return data;
}
const post = (path, body) => api(path, {method:'POST', ...(body ? {body:JSON.stringify(body)} : {})});
function controls() {
  for (const el of document.querySelectorAll('input,textarea,button')) {
    if (el.id.startsWith('tour-') || ['open-tour','open-setup','close-setup','skip-setup','pause-query','cancel-query','tab-library','tab-family','tab-manual'].includes(el.id)) continue;
    el.disabled = working || polling;
  }
  const selected = selectedCategories();
  const needsSteam = selected.some(key => ['games','activity','achievements'].includes(key));
  $('check-updates').disabled ||= !settings.notion_ready || !selected.length || (needsSteam && !settings.steam_ready);
  $('apply-updates').disabled ||= !updatePlanReady;
  $('family-preview').disabled ||= !settings.configured || !$('family-file').files.length;
  $('manual-preview').disabled ||= !settings.notion_ready || !$('manual-ids').value.trim();
  $('setup-back').disabled ||= step === 0;
}
function renderStep(focus = true) {
  steps.forEach((id,i) => $(id).classList.toggle('hidden', i !== step));
  document.querySelectorAll('.steps li').forEach((el,i) => {
    if (i === step) el.setAttribute('aria-current','step'); else el.removeAttribute('aria-current');
  });
  $('setup-progress').value = step + 1;
  $('setup-next').textContent = step === 2 ? (mode() === 'create' ? 'Create & save' : 'Save setup') : 'Continue';
  refreshSetupStatus();
  controls();
  if (focus) $(steps[step]).querySelector('input').focus();
}
function openSetup() {
  if (dialog.open) return;
  dialog.showModal();
  renderStep();
}
function closeSetup() { dialog.close(); $('open-setup').focus(); }
$('open-setup').onclick = openSetup;

const tour = $('tour-dialog');
const tourKey = 'syncade.tour.seen';
let tourPage = 0;
let firstVisit = false;

function showTourPage(page) {
  tourPage = Math.max(0, Math.min(2, page));
  for (let i = 0; i < 3; i++) {
    $(`tour-slide-${i}`).hidden = i !== tourPage;
    $(`tour-dot-${i}`).classList.toggle('current', i === tourPage);
  }
  $('tour-back').disabled = tourPage === 0;
  const label = tourPage < 2 ? 'Next' : firstVisit ? 'Get started' : 'Done';
  $('tour-next').setAttribute('aria-label', label);
  $('tour-next').title = label;
  $('tour-next').classList.toggle('finishing', tourPage === 2);
  $('tour-finish').hidden = tourPage !== 2;
  $('tour-finish').textContent = label;
  if (tourPage === 0 && document.activeElement === $('tour-back')) $('tour-next').focus();
}
function openTour(intro = false) {
  if (dialog.open || tour.open) return;
  firstVisit = intro;
  const dismiss = intro ? 'Skip' : 'Close';
  $('tour-skip').setAttribute('aria-label', dismiss);
  $('tour-skip').title = dismiss;
  showTourPage(0);
  tour.showModal();
}
function closeTour() {
  tour.close();
  if (firstVisit) {
    firstVisit = false;
    try { localStorage.setItem(tourKey, '1'); } catch { /* Storage may be disabled. */ }
    openSetup();
  }
}
function welcome() {
  if (settings.configured || dialog.open || tour.open) return;
  try {
    if (localStorage.getItem(tourKey)) return openSetup();
  } catch { /* Setup remains available without browser storage. */ }
  openTour(true);
}
$('open-tour').onclick = () => openTour();
$('tour-skip').onclick = closeTour;
$('tour-next').onclick = () => tourPage === 2 ? closeTour() : showTourPage(tourPage + 1);
$('tour-back').onclick = () => {
  if (tourPage === 1) $('tour-next').focus();
  showTourPage(tourPage - 1);
};
tour.addEventListener('cancel', event => { event.preventDefault(); closeTour(); });
tour.addEventListener('keydown', event => {
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
  event.preventDefault();
  showTourPage(tourPage + (event.key === 'ArrowLeft' ? -1 : 1));
});
$('close-setup').onclick = closeSetup; $('skip-setup').onclick = closeSetup;
$('setup-back').onclick = () => { step--; message('setup-message'); renderStep(); };
const mode = () => document.querySelector('input[name="mode"]:checked').value;
function destination() {
  $('notion-url-label').textContent = mode() === 'create' ? 'Parent page URL' : 'Database URL';
  $('source-memory').textContent = mode() === 'create' ? 'Share a Notion page with your integration, then paste its link here. Create & save adds an empty library to that page.' : settings.has_data_source && !$('notion-url').value ? 'Your saved Notion data source will be reused. Leave this blank to keep it.' : '';
  $('setup-next').textContent = step === 2 ? (mode() === 'create' ? 'Create & save' : 'Save setup') : 'Continue';
}
for (const radio of document.querySelectorAll('input[name="mode"]')) radio.onchange = () => { destination(); refreshSetupStatus(); };
function renderConnections() {
  const count = settings.game_count;
  const steam = Number.isInteger(count) ? count.toLocaleString() + (count === 1 ? ' game' : ' games') : 'Saved';
  $('steam-status').textContent = settings.steam_ready ? steam : 'Not set up';
  const title = settings.notion_title || 'Saved';
  $('notion-status').textContent = settings.notion_ready ? title : 'Not set up';
  $('notion-status').title = $('notion-status').textContent;
  const link = $('open-library');
  link.classList.add('hidden');
  if (!settings.notion_ready || !settings.notion_url) return;
  try {
    const url = new URL(settings.notion_url);
    if (!['https://www.notion.so','https://notion.so','https://app.notion.com'].includes(url.origin)) return;
    const id = url.pathname.replaceAll('-', '').match(/([a-f0-9]{32})[/]?$/i);
    if (!id) return;
    link.href = 'https://www.notion.so/' + id[1];
    link.classList.remove('hidden');
  } catch (_) { /* A saved data source may have no usable database URL. */ }
}
async function connectSaved(useSteam) {
  const result = await post(useSteam ? '/api/settings/connect' : '/api/settings/connect?steam=false');
  if (useSteam && Number.isInteger(result.game_count)) settings.game_count = result.game_count;
  if (result.title) settings.notion_title = result.title;
  if (result.database_id) settings.notion_url = 'https://www.notion.so/' + result.database_id.replaceAll('-', '');
  renderConnections();
}
async function readSettings(fill = true) {
  settings = await api('/api/settings');
  $('sync-panel').inert = !settings.configured;
  $('open-setup').classList.toggle('needs-setup', !settings.configured);
  if (fill) {
    $('steam-url').value = settings.steam_url;
    $('notion-url').value = settings.notion_url;
    $('key-memory').textContent = settings.has_steam_key ? 'Saved on this computer. Leave blank to keep it.' : '';
    $('token-memory').textContent = settings.has_notion_token ? 'Saved on this computer. Leave blank to keep it.' : '';
    $('steam-key').placeholder = settings.has_steam_key ? 'Saved API key' : 'Enter your Steam Web API key';
    $('notion-token').placeholder = settings.has_notion_token ? 'Saved integration token' : 'ntn_…';
    const initialMode = settings.notion_ready || settings.has_data_source || settings.notion_url ? 'connect' : 'create';
    for (const radio of document.querySelectorAll('input[name="mode"]')) radio.checked = radio.value === initialMode;
    destination();
  }
  renderConnections();
  const profileLink = $('steam-profile-link');
  profileLink.href = 'https://steamcommunity.com/my/';
  try {
    const url = new URL(settings.steam_url);
    if (['https:','http:'].includes(url.protocol) && ['steamcommunity.com','www.steamcommunity.com'].includes(url.hostname)) profileLink.href = url.href;
  } catch (_) { /* Keep the official signed-in-profile fallback. */ }
  refreshSetupStatus();
  controls();
}
$('setup-form').onsubmit = async event => {
  event.preventDefault();
  if (working || polling) return;
  message('setup-message');
  if (step === 0) {
    if (!$('steam-key').value.trim() && !settings.has_steam_key) { message('setup-message','Enter your Steam API key to continue.',true); $('steam-key').focus(); return; }
    step = 1; renderStep(); return;
  }
  working = true; controls();
  $('setup-next').textContent = step === 1 ? 'Checking…' : 'Saving…';
  try {
    if (step === 1) {
      if (!$('steam-url').value.trim()) throw new Error('Enter your Steam profile URL.');
      const verified = await post('/api/steam/validate',{api_key:$('steam-key').value,profile_url:$('steam-url').value});
      steamVerified = true; step = 2;
      if (Number.isInteger(verified.game_count)) message('setup-message', 'Steam connected · ' + verified.game_count + (verified.game_count === 1 ? ' game' : ' games'));
    } else {
      if (!steamVerified) throw new Error('Go back and verify your Steam profile first.');
      if (!$('notion-token').value.trim() && !settings.has_notion_token) throw new Error('Enter your Notion integration token.');
      if (!$('notion-url').value.trim() && (mode() === 'create' || !settings.has_data_source)) throw new Error('Enter a Notion page or database URL.');
      const result = await post('/api/notion/prepare',{token:$('notion-token').value,target_url:$('notion-url').value,target_mode:mode()});
      // Switch to the returned database before saving so retries never create another one.
      if (result.database_id) $('notion-url').value = `https://www.notion.so/${result.database_id.replaceAll('-','')}`;
      document.querySelector('input[name="mode"][value="connect"]').checked = true;
      const firstSetup = !settings.configured;
      await post('/api/settings/save');
      $('steam-key').value = ''; $('notion-token').value = '';
      await readSettings();
      clearConfirmations();
      step = 0; steamVerified = false;
      closeSetup();
      message('app-message', firstSetup ? 'Connected! Choose Start check to preview changes, then Apply updates to save them in Notion.' : 'Connections saved on this computer.');
    }
  } catch (error) { message('setup-message',error.message,true); }
  finally { working = false; renderStep(dialog.open); }
};
for (const id of ['steam-key','steam-url']) $(id).addEventListener('input',()=>{steamVerified=false;refreshSetupStatus();});
for (const id of ['notion-token','notion-url']) $(id).addEventListener('input',refreshSetupStatus);
let activeTab='library';
function selectTab(tab) {
  activeTab=tab;
  $('category-picker').open=false;
  for (const name of ['library','manual','family']) {
    $(`${name}-sheet`).classList.remove('sheet-enter');
    $(`${name}-view`).classList.toggle('hidden',name !== tab);
    $(`tab-${name}`).setAttribute('aria-selected',String(name === tab));
    $(`tab-${name}`).setAttribute('tabindex',name === tab ? '0' : '-1');
  }
  fitFolderTabs();
}
$('tab-library').onclick = () => selectTab('library'); $('tab-manual').onclick = () => selectTab('manual'); $('tab-family').onclick = () => selectTab('family');
const tabOrder=['library','family','manual'];
// Keep the sloped edge the same physical width regardless of label length.
function fitFolderTab(button, bounds) {
  const svg=button.querySelector('.folder-shape');
  const {width,left}=svg.getBoundingClientRect();
  if(width<60)return false;
  const cap=Math.min(34,Math.max(22,Math.round(width*.2)));
  const curve=`V1 H${width-cap} L${width-1} 48`;
  svg.setAttribute('viewBox',`0 0 ${width} 48`);
  // Continue the selected outline along the paper's top edge in a single stroke.
  const selected=button.getAttribute('aria-selected')==='true';
  const edge=selected
    ? `M${bounds.left-left+1} 52 V48 H1 ${curve} H${bounds.right-left-1} V52`
    : `M1 48 ${curve}`;
  svg.querySelector('.tab-edge').setAttribute('d',edge);
  // Cover the lower half of neighboring strokes beneath the selected tab.
  svg.querySelector('.tab-fill').setAttribute('d',`M1 48 ${curve} ${selected?'V50H1':''}Z`);
  return true;
}
function fitFolderTabs(){
  const tabs=$('tab-library').parentElement;
  if(!tabs?.getBoundingClientRect)return;
  const bounds=tabs.getBoundingClientRect();
  const ready=tabOrder.every(name=>fitFolderTab($(`tab-${name}`),bounds));
  tabs.toggleAttribute('data-outline',ready);
}
fitFolderTabs();
if(typeof ResizeObserver==='function'){
  const observer=new ResizeObserver(fitFolderTabs);
  observer.observe($('tab-library').parentElement);
  for(const name of tabOrder)observer.observe($(`tab-${name}`));
}

for(const name of tabOrder)$(`tab-${name}`).addEventListener('keydown',event=>{
  let next;
  if(event.key==='ArrowRight')next=tabOrder[(tabOrder.indexOf(name)+1)%3];
  if(event.key==='ArrowLeft')next=tabOrder[(tabOrder.indexOf(name)+2)%3];
  if(event.key==='Home')next=tabOrder[0];
  if(event.key==='End')next=tabOrder[2];
  if(next){event.preventDefault();selectTab(next);$(`tab-${next}`).focus();}
});
const workflowPhases={};
for(const name of tabOrder)$(`${name}-sheet`).addEventListener('animationend',()=>{$(`${name}-sheet`).classList.remove('sheet-enter');});
function getWorkflowPhase(name){return workflowPhases[name]||0;}
function workflow(name, phase, status='running', detail='') {
  const sheet=$(`${name}-sheet`);
  if(sheet.classList.contains('hidden')){
    sheet.classList.remove('hidden');
    if(activeTab===name)sheet.classList.add('sheet-enter');
  }
  workflowPhases[name]=phase;
  const host=$(`${name}-workflow`);host.classList.remove('hidden');host.replaceChildren();
  const list=document.createElement('ol');list.className='workflow-steps';list.setAttribute('aria-label','Task stages');
  ['Check','Review','Apply'].forEach((label,i)=>{
    const item=document.createElement('li');
    const state=i<phase?'complete':i===phase?status:status==='skipped'?'skipped':'pending';
    item.setAttribute('data-state',state);
    if(i===phase)item.setAttribute('aria-current','step');
    const title=document.createElement('strong');title.textContent=`${i<phase?'✓':i+1}  ${label}`;
    const note=document.createElement('span');note.textContent=i<phase?'':i===phase?({running:phase===1?'Awaiting review':'In progress',complete:'Complete',error:'Needs attention',skipped:'Complete',paused:'Paused',cancelling:'Cancelling'}[status]||status):status==='skipped'?'Not needed':'';
    item.append(title,note);list.append(item);
  });host.append(list);
  if(detail){const note=document.createElement('p');note.className='hint';note.textContent=detail;host.append(note);}
  const start=$(name==='library'?'check-updates':`${name}-preview`);
  start.classList.toggle('primary',phase!==1);
  if(phase===1)start.textContent='Check again';
  else if(status!=='running')start.textContent='Start check';
  if(name!=='library' && status==='running' && phase!==1){const bar=document.createElement('progress');bar.setAttribute('aria-label',phase===0?'Checking games':'Applying updates');host.append(bar);}
}
function resetWorkflow(name){$(`${name}-sheet`).classList.remove('sheet-enter');$(`${name}-sheet`).classList.add('hidden');delete workflowPhases[name];$(`${name}-workflow`).classList.add('hidden');const start=$(name==='library'?'check-updates':`${name}-preview`);start.classList.add('primary');start.textContent='Start check';}
const fieldNames={'Steam 链接':'Store link','封面':'Artwork','游戏标签':'Tags',cover:'Page cover',icon:'Page icon'};
const kinds={create:'New',update:'Fill missing details',unchanged:'No changes',failed:'Failed',created:'Added',updated:'Updated'};
function renderManual(rows) {
  $('manual-rows').replaceChildren();
  for(const row of rows) {
    const card=document.createElement('article');card.className='manual-row';
    const image=document.createElement(row.info?.image?'img':'div');
    if(row.info?.image){image.src=row.info.image;image.alt='';image.width=112;image.height=52;image.loading='lazy';image.referrerPolicy='no-referrer';}else image.className='image-placeholder';
    const body=document.createElement('div'),title=document.createElement('strong'),detail=document.createElement('p');
    title.textContent=`${row.name||'Unknown game'} · ${row.app_id}`;
    detail.textContent=[kinds[row.kind],(row.fields||[]).map(x=>fieldNames[x]||x).join(', '),row.message].filter(Boolean).join(' · ');
    body.append(title,detail);card.append(image,body);$('manual-rows').append(card);
  }
}
$('manual-ids').oninput=()=>{$('manual-apply').classList.add('hidden');$('manual-rows').replaceChildren();message('manual-message');resetWorkflow('manual');controls();};
$('manual-preview').onclick=async()=>{
  clearConfirmations();$('manual-rows').replaceChildren();workflow('manual',0);working=true;controls();$('manual-apply').classList.add('hidden');message('manual-message');
  try { await connectSaved(false);const data=await post('/api/manual/preview',{app_ids:$('manual-ids').value});renderManual(data.rows);workflow('manual',data.rows.some(row=>row.kind!=='unchanged')?1:0,data.rows.some(row=>row.kind!=='unchanged')?'running':'skipped');message('manual-message');if(data.rows.length&&data.rows.every(r=>r.kind==='unchanged'))celebrateSuccess('manual-message','All up to date!');$('manual-apply').classList.toggle('hidden',!data.rows.some(row=>['create','update'].includes(row.kind))); }
  catch(error){workflow('manual',getWorkflowPhase('manual'),'error');message('manual-message',error.message,true)}finally{working=false;controls();}
};
$('manual-apply').onclick=async()=>{
  workflow('manual',2);working=true;controls();$('manual-apply').classList.add('hidden');$('manual-rows').replaceChildren();message('manual-message');
  try {const data=await post('/api/manual/apply');renderManual(data.rows);workflow('manual',2,data.rows.some(r=>r.kind==='failed')?'error':'complete');message('manual-message',`Finished: ${data.rows.filter(r=>r.kind==='created').length} added, ${data.rows.filter(r=>r.kind==='updated').length} updated, ${data.rows.filter(r=>r.kind==='failed').length} failed.`);if(data.rows.length&&data.rows.every(r=>['created','updated','unchanged'].includes(r.kind)))celebrateSuccess('manual-message','Library updated!',`${data.rows.filter(r=>r.kind==='created').length} added · ${data.rows.filter(r=>r.kind==='updated').length} updated`);}
  catch(error){workflow('manual',getWorkflowPhase('manual'),'error');message('manual-message',error.message,true)}finally{working=false;$('manual-apply').classList.add('hidden');controls();}
};
controls();working=true;controls();
readSettings().then(async()=>{working=false;controls();welcome();const state=await api('/api/updates/status');if(state.job)await watchUpdates(state);}).catch(error=>{working=false;controls();message('app-message',error.message,true);if(!tour.open)openSetup();});

function changeValue(value, field) {
  if (value === null || value === undefined || value === '') return 'Not set';
  if (Array.isArray(value)) return value.length ? value.join(', ') : 'Not set';
  if (field === 'playtime') return `${value} h`;
  if (field === 'last_played') {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString('en-US', {year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short'});
  }
  return String(value);
}
function selectedCategories() { return [...document.querySelectorAll('input[name="update-category"]:checked')].map(input=>input.value); }
function clearConfirmations(scope=null){
  if(!scope||scope==='library')updatePlanReady=false;
  for(const name of ['library','manual','family']){
    if(scope&&scope!==name)continue;
    if(workflowPhases[name]===1){resetWorkflow(name);message(name==='library'?'updates-message':`${name}-message`,'Run a new check to refresh these results.');}
    for(const id of name==='library'?['apply-updates','retry-updates']:[`${name}-apply`])$(id).classList.add('hidden');
  }
}
function updateOverview(data) {
  $('check-overview').classList.toggle('hidden',!data || Boolean(!data.create && !data.update && !data.incomplete && !data.attention));
  for(const key of ['create','update'])$(`count-${key}`).textContent=data?data[key]:'—';
}
function resultRow(item) {
  const article=document.createElement('article');article.className='change-row';
  const name=document.createElement('strong');name.textContent=item.name||'Unknown game';article.append(name);
  if(item.kind==='create') {const note=document.createElement('p');note.className='hint';note.textContent='New game';article.append(note);}
  if(item.changes?.length) {
    const dl=document.createElement('dl');dl.className='field-changes';
    for(const change of item.changes) {
      const label=document.createElement('dt');label.textContent=change.label;
      const value=document.createElement('dd');value.textContent=`${changeValue(change.before,change.field)} → ${changeValue(change.after,change.field)}`;
      dl.append(label,value);
    }
    article.append(dl);
  }
  if(item.message) {const note=document.createElement('p');note.className='hint';note.textContent=item.message;article.append(note);}
  return article;
}
function renderUpdateGroups(groups, schemaChanges=[]) {
  $('update-groups').replaceChildren();
  if(schemaChanges.length) {
    const section=document.createElement('section');section.className='update-group';
    const heading=document.createElement('h3');heading.textContent='Database properties';heading.className='schema-heading';section.append(heading);
    const note=document.createElement('p');note.className='hint';note.textContent='These properties will be prepared when you apply updates. Existing columns and custom formulas are reused.';section.append(note);
    for(const change of schemaChanges)section.append(resultRow({name:change.name,message:`${change.action==='convert'?'Convert Number to':'Add'} ${change.type==='formula'?'Formula':change.name.toLowerCase().includes('price')?'Number (CNY)':'Number'}`}));
    $('update-groups').append(section);
  }
  for(const group of groups) {
    const section=document.createElement('section');section.className='update-group';
    const header=document.createElement('div');header.className='result-heading';
    const title=document.createElement('h3');title.textContent=group.label;
    const count=document.createElement('span');count.className='result-count';
    count.textContent=group.status==='error'?'Not checked':`${group.count} ${group.count===1?'game':'games'} to update`;
    header.append(title,count);section.append(header);
    if(group.status==='error'||group.attention) {
      const note=document.createElement('p');note.className='hint';note.textContent=group.message||`${group.attention} ${group.attention===1?'item':'items'} could not be checked.`;section.append(note);
    }
    const ready=group.rows.filter(row=>['create','update','repair','fill'].includes(row.kind));
    const other=group.rows.filter(row=>!['create','update','repair','fill'].includes(row.kind));
    const rows=[...ready,...other];
    rows.slice(0,3).forEach(row=>section.append(resultRow(row)));
    if(rows.length>3) {
      const details=document.createElement('details');details.className='results-more';
      const summary=document.createElement('summary');summary.textContent=`Show all ${rows.length} items`;
      const remainder=document.createElement('div');rows.slice(3).forEach(row=>remainder.append(resultRow(row)));
      details.ontoggle=()=>{summary.textContent=details.open?'Show fewer':`Show all ${rows.length} items`;};
      details.append(summary,remainder);section.append(details);
    }
    $('update-groups').append(section);
  }
}
for(const input of document.querySelectorAll('input[name="update-category"]'))input.onchange=()=>{
  refreshCheckPreset();
  clearConfirmations('library');$('update-groups').replaceChildren();updateOverview(null);
  resetWorkflow('library');$('update-progress').classList.add('hidden');message('updates-message');controls();
};
const categoryLabels={games:'Games & details',activity:'Playtime & last played',artwork:'Artwork & icons',tags:'Missing tags',prices:'Retail prices',achievements:'Achievements'};
function refreshCheckPreset() {
  $('preset-quick').checked=checkScanMode==='quick';
  $('preset-full').checked=checkScanMode==='full';
  $('selected-tags').replaceChildren();
  for(const input of document.querySelectorAll('input[name="update-category"]'))if(input.checked){
    const chip=document.createElement('button');chip.type='button';chip.className='data-tag';
    chip.textContent=categoryLabels[input.value]+' ×';chip.disabled=working||polling;
    chip.setAttribute('aria-label','Remove '+categoryLabels[input.value]);
    chip.onclick=()=>{input.checked=false;input.onchange();};$('selected-tags').append(chip);
  }
  if(!selectedCategories().length){const note=document.createElement('span');note.className='hint';note.textContent='Choose at least one data type';$('selected-tags').append(note);}
}
function selectCheckPreset(mode) {
  checkScanMode=mode;
  clearConfirmations('library');$('update-groups').replaceChildren();updateOverview(null);resetWorkflow('library');$('update-progress').classList.add('hidden');
  refreshCheckPreset();message('updates-message');controls();
}
$('preset-quick').onchange=()=>selectCheckPreset('quick');
$('preset-full').onchange=()=>selectCheckPreset('full');
for(const [id,checked] of [['categories-all',true],['categories-clear',false]])$(id).onclick=()=>{
  const inputs=[...document.querySelectorAll('input[name="update-category"]')];
  inputs.forEach(input=>input.checked=checked);inputs[0].onchange();
};
refreshCheckPreset();
function showUpdatePreview(data, celebrate=false) {
  if(['quick','full'].includes(data.scan_mode))checkScanMode=data.scan_mode;
  const checkedTypes=data.groups.map(group=>group.key).filter(Boolean);
  if(checkedTypes.length)for(const input of document.querySelectorAll('input[name="update-category"]'))input.checked=checkedTypes.includes(input.value);
  refreshCheckPreset();
  const groups=data.groups.map(group=>{
    const rows=group.rows.filter(row=>row.kind!=='unavailable' && row.kind!=='unverified');
    return {...group,rows,attention:Math.max(0,(group.attention||0)-(group.rows.length-rows.length))};
  });
  const attention=groups.reduce((total,group)=>total+group.attention,0);
  const blocked=groups.some(group=>group.rows.some(row=>row.kind==='blocked'));
  updateOverview({...data.overview,attention});renderUpdateGroups(groups.filter(group=>group.rows.length || group.status==='error' || group.attention),data.schema_changes||[]);updatePlanReady=data.has_changes;
  $('apply-updates').classList.toggle('hidden',!updatePlanReady);
  const issues=Boolean(data.overview.incomplete||groups.some(group=>group.status==='error'||group.attention));
  workflow('library',data.has_changes||blocked?1:0,data.has_changes||blocked?'running':'skipped');
  $('update-progress').classList.add('hidden');
  message('updates-message',issues?'Some Steam data could not be checked.':'');
  if (!issues && data.overview.create === 0) {
    if (!data.has_changes) {
      celebrateSuccess('updates-message','Everything is up to date!','',celebrate);
    } else if (checkedTypes.includes('games')) {
      celebrateSuccess('updates-message','Your game list is up to date!','Review optional updates below.',false);
    }
  }
}
function resetCancelledCheck() {
  cancelRequested=null;queryJob=null;updatePlanReady=false;
  checkScanMode='quick';
  for(const input of document.querySelectorAll('input[name="update-category"]'))input.checked=true;
  refreshCheckPreset();clearConfirmations('library');resetWorkflow('library');
  $('update-progress').classList.add('hidden');$('update-groups').replaceChildren();updateOverview(null);
  $('pause-query').classList.add('hidden');$('cancel-query').classList.add('hidden');
  message('updates-message');controls();
}
function showUpdateProgress(job) {
  const cancelling=job.status==='cancelling';
  if(cancelling)cancelRequested=job.id;
  workflow('library',job.mode==='check'?0:2,cancelling?'cancelling':job.status==='failed'?'error':job.status==='completed'?'complete':job.paused?'paused':'running');
  if(job.mode==='check'&&['quick','full'].includes(job.scan_mode)) {
    checkScanMode=job.scan_mode;
    if(job.categories)for(const input of document.querySelectorAll('input[name="update-category"]'))input.checked=job.categories.includes(input.value);
    refreshCheckPreset();
  }
  queryJob=job.mode==='check'&&job.status==='running'?job:null;
  const pauseButton=$('pause-query'),cancelButton=$('cancel-query');
  pauseButton.classList.toggle('hidden',!queryJob);
  pauseButton.disabled=pausePending||!queryJob||Boolean(cancelRequested);
  pauseButton.textContent=job.paused?'Resume':'Pause';
  pauseButton.classList.toggle('primary',Boolean(job.paused));
  pauseButton.setAttribute('aria-pressed',String(Boolean(job.paused)));
  cancelButton.classList.toggle('hidden',!queryJob&&!cancelling);
  cancelButton.disabled=Boolean(cancelRequested)||pausePending;
  cancelButton.textContent=cancelling?'Cancelling…':'Cancel';
  $('pause-query-note').classList.toggle('hidden',!queryJob||!job.paused);
  $('update-progress').classList.remove('hidden');
  const checking=job.mode==='check',staged=checking&&job.stages?.length;
  $('update-detail').classList.toggle('hidden',!staged||cancelling);
  if(staged)$('update-detail').textContent=`Step ${job.stage} of ${job.stages.length}`;
  $('update-task').textContent=cancelling?'Cancelling check…':job.task;
  $('update-bar').max=Math.max(1,job.total);
  if(job.total)$('update-bar').value=job.current;else $('update-bar').removeAttribute('value');
  if(staged) {
    $('update-bar').max=job.stages.length;
    $('update-bar').value=job.status==='completed'?job.stages.length:Math.max(0,job.stage-1)+(job.total?Math.min(1,job.current/job.total):0);
    $('update-bar').setAttribute('aria-label','Check progress');
  } else $('update-bar').setAttribute('aria-label','Games processed');
  if(cancelling)$('update-bar').removeAttribute('value');
  const success=(job.created||0)+(job.updated||0), skipped=job.skipped||0;
  $('update-success').textContent=cancelling?'':checking?(job.total?`${job.current} / ${job.total} checked`:''):`${success} updated${skipped?' · '+skipped+' skipped':''}`;
  $('update-remaining').textContent=!cancelling&&job.name?job.name:'';
  $('update-failed').textContent=checking?'':`${(job.failures||[]).length} failed`;
}
$('pause-query').onclick=async()=>{
  if(!queryJob||pausePending||cancelRequested)return;
  const requested=queryJob;
  pausePending=true;$('pause-query').disabled=true;$('cancel-query').disabled=true;
  try {
    const data=await post('/api/updates/pause',{job_id:requested.id,paused:!requested.paused});
    showUpdateProgress(data.job);
  }catch(error){message('updates-message',error.message,true)}
  finally{pausePending=false;$('pause-query').disabled=!queryJob;$('cancel-query').disabled=!queryJob;}
};
$('cancel-query').onclick=async()=>{
  if(!queryJob||cancelRequested)return;
  cancelRequested=queryJob.id;
  $('cancel-query').disabled=true;$('pause-query').disabled=true;
  try {
    const state=await post('/api/updates/cancel',{job_id:cancelRequested});
    if(state.job)showUpdateProgress(state.job);else if(!polling)resetCancelledCheck();
    if(!polling&&state.job)await watchUpdates(state);
  }catch(error){cancelRequested=null;message('updates-message',error.message,true);$('cancel-query').disabled=!queryJob;$('pause-query').disabled=!queryJob;}
};
async function watchUpdates(initial=null, celebrate=false) {
  polling=true;controls();
  try {
    let state=initial;
    while(true) {
      state=state||await api('/api/updates/status');
      const job=state.job;
      if(!job){if(cancelRequested)resetCancelledCheck();return;}
      if(cancelRequested===job.id&&job.status!=='cancelling'){await new Promise(resolve=>setTimeout(resolve,250));state=null;continue;}
      showUpdateProgress(job);
      if(!['running','cancelling'].includes(job.status)) {
        $('retry-updates').classList.toggle('hidden',!state.retry_available);
        if(job.mode==='check'&&state.preview)showUpdatePreview(state.preview,celebrate&&job.status==='completed'&&!job.error);
        if(job.mode==='apply') {
          const rows=job.rows||[];
          $('update-groups').replaceChildren();
          rows.filter(row=>row.kind==='failed').forEach(row=>$('update-groups').append(resultRow(row)));
          message('updates-message',job.error||`Finished: ${job.created||0} added, ${job.updated||0} updated, ${job.skipped||0} skipped, ${(job.failures||[]).length} failed.${job.schema_updated?' '+job.schema_updated+' database properties prepared.':''}`,job.status==='failed');
          if((job.failures||[]).length)workflow('library',2,'error');
          if(job.status==='completed'&&!job.error&&!(job.failures||[]).length){$('check-overview').classList.add('hidden');$('update-progress').classList.add('hidden');celebrateSuccess('updates-message','Library updated!',`${job.created||0} added · ${job.updated||0} updated`,celebrate);}
        } else if(job.error)message('updates-message',job.error,true);
        return;
      }
      await new Promise(resolve=>setTimeout(resolve,700));state=null;
    }
  } finally {polling=false;controls();}
}
$('check-updates').onclick=async()=>{
  const categories=selectedCategories();if(!categories.length)return;
  workflow('library',0);$('category-picker').open=false;working=true;controls();clearConfirmations();$('update-groups').replaceChildren();updateOverview(null);
  message('app-message');
  $('check-updates').textContent='Checking…';
  $('update-progress').classList.remove('hidden');
  $('update-task').textContent='Connecting…';$('update-detail').classList.add('hidden');$('pause-query').classList.add('hidden');$('cancel-query').classList.add('hidden');$('pause-query-note').classList.add('hidden');$('update-bar').removeAttribute('value');
  for(const id of ['update-success','update-remaining','update-failed'])$(id).textContent='';
  message('updates-message');
  try {
    const useSteam=categories.some(key=>['games','activity','achievements'].includes(key))||(categories.includes('artwork')&&settings.steam_ready);
    await connectSaved(useSteam);
    const data=await post('/api/updates/check?background=true',{categories,scan_mode:checkScanMode});
    if(data.job_id)await watchUpdates(null,true);else showUpdatePreview(data,true);
  }catch(error){$('update-progress').classList.add('hidden');workflow('library',0,'error');message('updates-message',error.message,true)}finally{working=false;$('check-updates').textContent=workflowPhases.library===1?'Check again':'Start check';controls();}
};
async function startUpdates(retry=false) {
  workflow('library',2);working=true;clearConfirmations();controls();
  updateOverview(null);$('update-groups').replaceChildren();
  $('update-progress').classList.remove('hidden');$('update-task').textContent='Applying updates…';$('update-detail').classList.add('hidden');$('update-bar').removeAttribute('value');
  for(const id of ['update-success','update-remaining','update-failed'])$(id).textContent='';
  message('updates-message');
  try {
    await post('/api/updates/apply?background=true'+(retry?'&retry=true':''));
    await watchUpdates(null,true);
  }catch(error){workflow('library',2,'error');message('updates-message',error.message+' Refresh this page to reconnect to any running sync.',true)}
  finally{working=false;controls();}
}
$('apply-updates').onclick=()=>startUpdates();
$('retry-updates').onclick=()=>startUpdates(true);
for(const anchor of document.querySelectorAll('.tooltip-anchor')) {
  anchor.addEventListener('pointerleave',()=>anchor.classList.remove('tooltip-dismissed'));
  anchor.addEventListener('focusout',()=>anchor.classList.remove('tooltip-dismissed'));
}
document.addEventListener('keydown',event=>{if(event.key==='Escape')for(const anchor of document.querySelectorAll('.tooltip-anchor'))anchor.classList.add('tooltip-dismissed');});

$('family-file').onchange=()=>{clearConfirmations('family');$('family-rows').replaceChildren();message('family-message');resetWorkflow('family');controls();};
$('family-export-helper').onclick=event=>{event.preventDefault();message('family-help-message','Drag this link to your bookmarks bar first. Then open Steam Store and click that saved bookmark.');};
function renderFamily(rows) {
  $('family-rows').replaceChildren();
  for (const row of rows) {
    if(row.kind==='unchanged'&&!row.message)continue;
    const article=document.createElement('article');article.className='change-row';
    const name=document.createElement('strong');name.textContent=row.name;
    const detail=document.createElement('p');detail.className='hint';
    const labels={create:'New game',update:'Update times',unchanged:'Kept unchanged',blocked:'Needs attention',created:'Added',updated:'Updated',failed:'Failed'};
    detail.textContent=[labels[row.kind],...(row.changes||[]).map(change=>`${change.label}: ${changeValue(change.before,change.field)} → ${changeValue(change.after,change.field)}`),row.message].filter(Boolean).join(' · ');
    article.append(name,detail);$('family-rows').append(article);
  }
}
$('family-preview').onclick=async()=>{
  const file=$('family-file').files[0];
  if(!file)return;
  if(file.size>10*1024*1024){message('family-message','Choose a file smaller than 10 MB.',true);return;}
  workflow('family',0);working=true;controls();clearConfirmations();message('family-message');
  $('family-rows').replaceChildren();
  try{
    await connectSaved(true);
    const response=await fetch('/api/family/preview',{method:'POST',headers:{'X-Session-Token':token,'Content-Type':'application/octet-stream'},body:file});
    const data=await response.json();
    if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Could not read this export.');
    renderFamily(data.rows);
    const c=data.counts;
    workflow('family',c.create+c.update||c.blocked?1:0,c.create+c.update||c.blocked?'running':'skipped');
    message('family-message',`Account matched. ${c.create} new, ${c.update} updates, ${c.unchanged} unchanged, ${c.blocked} need attention. ${data.skipped_unplayed} unplayed games excluded.`);
    $('family-apply').classList.toggle('hidden',!(c.create+c.update));
    if(data.rows.length&&!c.create&&!c.update&&!c.blocked)celebrateSuccess('family-message','All up to date!');
  }catch(error){workflow('family',getWorkflowPhase('family'),'error');message('family-message',error.message,true)}finally{working=false;controls();}
};
$('family-apply').onclick=async()=>{
  workflow('family',2);working=true;controls();$('family-apply').classList.add('hidden');$('family-rows').replaceChildren();message('family-message');
  try{const data=await post('/api/family/apply');renderFamily(data.rows);workflow('family',2,data.rows.some(r=>r.kind==='failed')?'error':'complete');message('family-message',`${data.rows.filter(row=>row.kind==='created').length} added; ${data.rows.filter(row=>row.kind==='updated').length} updated; ${data.rows.filter(row=>row.kind==='unchanged').length} kept unchanged; ${data.rows.filter(row=>row.kind==='failed').length} failed.`);if(data.rows.length&&data.rows.every(r=>['created','updated','unchanged'].includes(r.kind)))celebrateSuccess('family-message','Library updated!',`${data.rows.filter(r=>r.kind==='created').length} added · ${data.rows.filter(r=>r.kind==='updated').length} updated`);}
  catch(error){workflow('family',getWorkflowPhase('family'),'error');message('family-message',error.message,true)}finally{working=false;$('family-apply').classList.add('hidden');controls();}
};

document.addEventListener('click',event=>{if(!$('category-picker').contains(event.target))$('category-picker').open=false;});
document.addEventListener('keydown',event=>{if(event.key==='Escape')$('category-picker').open=false;});
