'use strict';
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="session-token"]').content;
const dialog = $('setup-dialog');
let settings = {}, step = 0, working = false, polling = false, steamVerified = false, updatePlanReady = false;
let queryJob = null, pausePending = false;
let checkScanMode = 'quick';
const steps = ['setup-key', 'setup-profile', 'setup-notion'];
function refreshSetupStatus() {
  const keySaved = Boolean(settings.has_steam_key && !$('steam-key').value.trim());
  const profileSaved = Boolean(settings.steam_ready && keySaved && $('steam-url').value === settings.steam_url);
  const tokenSaved = Boolean(settings.has_notion_token && !$('notion-token').value.trim());
  const notionSaved = Boolean(settings.notion_ready && tokenSaved && mode() === 'connect' && $('notion-url').value === settings.notion_url);
  const completed = [keySaved || steamVerified, profileSaved || steamVerified, notionSaved];
  ['setup-saved-icon','steam-saved-icon','notion-saved-icon'].forEach((id,i) => {
    $(id).classList.toggle('hidden', ![settings.configured, settings.steam_ready, settings.notion_ready][i]);
  });
  document.querySelectorAll('.steps li').forEach((el,i) => {
    $(`step-${i}-saved-icon`).classList.toggle('hidden', !completed[i]);
    el.setAttribute('data-complete', String(completed[i]));
    el.title = completed[i] ? (i < 2 && steamVerified ? 'Verified this session' : 'Saved on this computer') : 'Not set up or has unsaved changes';
  });
  $('open-setup').setAttribute('aria-label', settings.configured ? 'Setup — saved on this computer' : 'Setup');
  $('key-memory').textContent = keySaved ? 'Saved on this computer. Leave blank to keep it.' : steamVerified ? 'Verified this session. Save Setup to keep it.' : $('steam-key').value.trim() ? 'Unsaved API key.' : '';
  $('profile-memory').textContent = steamVerified ? 'Verified this session.' : profileSaved ? 'Saved on this computer.' : $('steam-url').value.trim() ? 'Unsaved profile. Continue to verify it.' : '';
  $('token-memory').textContent = tokenSaved ? 'Saved on this computer. Leave blank to keep it.' : $('notion-token').value.trim() ? 'Unsaved integration token.' : '';
}
function message(id, text = '', error = false) { $(id).textContent = text; $(id).classList.toggle('error', error); }
async function api(path, options = {}) {
  const response = await fetch(path, {...options, headers: {'Content-Type':'application/json', 'X-Session-Token':token}});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check your inputs and try again.');
  return data;
}
const post = (path, body) => api(path, {method:'POST', ...(body ? {body:JSON.stringify(body)} : {})});
function controls() {
  for (const el of document.querySelectorAll('input,textarea,button')) {
    if (['open-setup','close-setup','skip-setup','pause-query'].includes(el.id)) continue;
    el.disabled = working || polling;
  }
  const selected = selectedCategories();
  const needsSteam = selected.some(key => ['games','activity','achievements'].includes(key));
  $('check-updates').disabled ||= !settings.notion_ready || !selected.length || (needsSteam && !settings.steam_ready);
  $('apply-updates').disabled ||= !updatePlanReady;
  $('family-preview').disabled ||= !settings.configured || !$('family-file').files.length;
  $('manual-preview').disabled ||= !settings.notion_ready;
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
function openSetup() { if (!dialog.open) { dialog.showModal(); renderStep(); } }
function closeSetup() { dialog.close(); $('open-setup').focus(); }
$('open-setup').onclick = openSetup;
$('close-setup').onclick = closeSetup; $('skip-setup').onclick = closeSetup;
$('setup-back').onclick = () => { step--; message('setup-message'); renderStep(); };
const mode = () => document.querySelector('input[name="mode"]:checked').value;
function destination() {
  $('notion-url-label').textContent = mode() === 'create' ? 'Parent page URL' : 'Database URL';
  $('source-memory').textContent = mode() === 'create' ? 'Creates a new database when you save.' : settings.has_data_source && !$('notion-url').value ? 'Your saved Notion data source will be reused. Leave this blank to keep it.' : '';
  $('setup-next').textContent = step === 2 ? (mode() === 'create' ? 'Create & save' : 'Save setup') : 'Continue';
}
for (const radio of document.querySelectorAll('input[name="mode"]')) radio.onchange = () => { destination(); refreshSetupStatus(); };
async function readSettings(fill = true) {
  settings = await api('/api/settings');
  if (fill) {
    $('steam-url').value = settings.steam_url;
    $('notion-url').value = settings.notion_url;
    $('key-memory').textContent = settings.has_steam_key ? 'Saved on this computer. Leave blank to keep it.' : '';
    $('token-memory').textContent = settings.has_notion_token ? 'Saved on this computer. Leave blank to keep it.' : '';
    $('steam-key').placeholder = settings.has_steam_key ? 'Saved API key' : 'Enter your Steam Web API key';
    $('notion-token').placeholder = settings.has_notion_token ? 'Saved integration token' : 'ntn_…';
    document.querySelector('input[name="mode"][value="connect"]').checked = true;
    destination();
  }
  $('steam-status').textContent = settings.steam_ready ? 'Saved on this computer' : 'Not set up';
  $('notion-status').textContent = settings.notion_ready ? 'Saved on this computer' : 'Not set up';
  const profileLink = $('steam-profile-link');
  profileLink.href = 'https://steamcommunity.com/my/';
  try {
    const url = new URL(settings.steam_url);
    if (['https:','http:'].includes(url.protocol) && ['steamcommunity.com','www.steamcommunity.com'].includes(url.hostname)) profileLink.href = url.href;
  } catch (_) { /* Keep the official signed-in-profile fallback. */ }
  const notionLink = $('notion-destination-link');
  notionLink.href = 'https://www.notion.so/';
  let hasDestination = false;
  try {
    const url = new URL(settings.notion_url);
    if (['https:','http:'].includes(url.protocol) && ['notion.so','www.notion.so','app.notion.com'].includes(url.hostname)) {
      notionLink.href = url.href; hasDestination = true;
    }
  } catch (_) {}
  $('tooltip-notion').textContent = hasDestination ? 'Open your Notion database' : 'Open Notion';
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
      await post('/api/steam/validate',{api_key:$('steam-key').value,profile_url:$('steam-url').value});
      steamVerified = true; step = 2;
    } else {
      if (!steamVerified) throw new Error('Go back and verify your Steam profile first.');
      if (!$('notion-token').value.trim() && !settings.has_notion_token) throw new Error('Enter your Notion integration token.');
      if (!$('notion-url').value.trim() && (mode() === 'create' || !settings.has_data_source)) throw new Error('Enter a Notion page or database URL.');
      const result = await post('/api/notion/prepare',{token:$('notion-token').value,target_url:$('notion-url').value,target_mode:mode()});
      // Switch to the returned database before saving so retries never create another one.
      if (result.database_id) $('notion-url').value = `https://www.notion.so/${result.database_id.replaceAll('-','')}`;
      document.querySelector('input[name="mode"][value="connect"]').checked = true;
      await post('/api/settings/save');
      $('steam-key').value = ''; $('notion-token').value = '';
      await readSettings();
      clearConfirmations();
      closeSetup(); message('app-message','Setup saved on this computer.');
    }
  } catch (error) { message('setup-message',error.message,true); }
  finally { working = false; renderStep(dialog.open); }
};
for (const id of ['steam-key','steam-url']) $(id).addEventListener('input',()=>{steamVerified=false;refreshSetupStatus();});
for (const id of ['notion-token','notion-url']) $(id).addEventListener('input',refreshSetupStatus);
function selectTab(tab) {
  for (const name of ['library','manual','family']) {
    $(`${name}-view`).classList.toggle('hidden',name !== tab);
    $(`tab-${name}`).setAttribute('aria-pressed',String(name === tab));
  }
}
$('tab-library').onclick = () => selectTab('library'); $('tab-manual').onclick = () => selectTab('manual'); $('tab-family').onclick = () => selectTab('family');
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
$('manual-ids').oninput=()=>{$('manual-apply').classList.add('hidden');$('manual-rows').replaceChildren();message('manual-message');};
$('manual-preview').onclick=async()=>{
  clearConfirmations();working=true;controls();$('manual-apply').classList.add('hidden');message('manual-message','Checking games. Large batches may take a few minutes…');
  try { await post('/api/settings/connect?steam=false');const data=await post('/api/manual/preview',{app_ids:$('manual-ids').value});renderManual(data.rows);message('manual-message','Preview ready. Nothing has been changed.');$('manual-apply').classList.toggle('hidden',!data.rows.some(row=>['create','update'].includes(row.kind))); }
  catch(error){message('manual-message',error.message,true)}finally{working=false;controls();}
};
$('manual-apply').onclick=async()=>{
  working=true;controls();message('manual-message','Updating Notion. Keep this page open…');
  try {const data=await post('/api/manual/apply');renderManual(data.rows);message('manual-message',`Finished: ${data.rows.filter(r=>r.kind==='created').length} added, ${data.rows.filter(r=>r.kind==='updated').length} updated, ${data.rows.filter(r=>r.kind==='failed').length} failed.`);}
  catch(error){message('manual-message',error.message,true)}finally{working=false;$('manual-apply').classList.add('hidden');controls();}
};
controls();working=true;controls();
readSettings().then(async()=>{working=false;controls();if(!settings.configured)openSetup();const state=await api('/api/updates/status');if(state.job)await watchUpdates(state);}).catch(error=>{working=false;controls();message('app-message',error.message,true);openSetup();});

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
function clearConfirmations(){
  updatePlanReady=false;
  for(const id of ['apply-updates','retry-updates','manual-apply','family-apply'])$(id).classList.add('hidden');
}
function updateOverview(data) {
  for(const key of ['create','update','unchanged'])$(`count-${key}`).textContent=data?data[key]:'—';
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
      const note=document.createElement('p');note.className='hint';note.textContent=group.message||`${group.attention} ${group.attention===1?'item needs':'items need'} attention.`;section.append(note);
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
  clearConfirmations();$('update-groups').replaceChildren();updateOverview(null);
  message('updates-message','Selection changed. Check updates to refresh the preview.');controls();
};
function refreshCheckPreset() {
  const all=[...document.querySelectorAll('input[name="update-category"]')].every(input=>input.checked);
  $('preset-quick').setAttribute('aria-pressed',String(all&&checkScanMode==='quick'));
  $('preset-full').setAttribute('aria-pressed',String(all&&checkScanMode==='full'));
  $('preset-custom').classList.toggle('hidden',all);
  $('preset-description').textContent=(all?'':'Custom selection · ')+(checkScanMode==='quick'
    ?'Quick scan: update games, playtime and achievements; fill missing prices, tags and artwork. Existing images are not rechecked.'
    :'Full scan: refresh prices and achievements from Steam, verify all external image links, and fill missing tags. This takes longer.');
}
function selectCheckPreset(mode) {
  checkScanMode=mode;
  for(const input of document.querySelectorAll('input[name="update-category"]'))input.checked=true;
  clearConfirmations();$('update-groups').replaceChildren();updateOverview(null);
  refreshCheckPreset();message('updates-message','Check preset changed. Run Check updates to refresh the preview.');controls();
}
$('preset-quick').onclick=()=>selectCheckPreset('quick');
$('preset-full').onclick=()=>selectCheckPreset('full');
function showUpdatePreview(data) {
  if(['quick','full'].includes(data.scan_mode))checkScanMode=data.scan_mode;
  const checkedTypes=data.groups.map(group=>group.key).filter(Boolean);
  if(checkedTypes.length)for(const input of document.querySelectorAll('input[name="update-category"]'))input.checked=checkedTypes.includes(input.value);
  refreshCheckPreset();
  updateOverview(data.overview);renderUpdateGroups(data.groups,data.schema_changes||[]);updatePlanReady=data.has_changes;
  if(data.overview.incomplete)$('count-unchanged').textContent='—';
  $('apply-updates').classList.toggle('hidden',!updatePlanReady);
  const issues=data.groups.some(group=>group.status==='error'||group.attention);
  const attention=data.overview.attention||0;
  message('updates-message',(data.has_changes?'Review the changes, then apply updates.':issues?'Review the items that need attention below.':'All checked games are up to date.')+(attention?` ${attention} games need attention; their existing data is kept.`:''));
}
function showUpdateProgress(job) {
  if(job.mode==='check'&&['quick','full'].includes(job.scan_mode)) {
    checkScanMode=job.scan_mode;
    if(job.categories)for(const input of document.querySelectorAll('input[name="update-category"]'))input.checked=job.categories.includes(input.value);
    refreshCheckPreset();
  }
  queryJob=job.mode==='check'&&job.status==='running'?job:null;
  const pauseButton=$('pause-query');
  pauseButton.classList.toggle('hidden',!queryJob);
  pauseButton.disabled=pausePending||!queryJob;
  pauseButton.textContent=job.paused?'Resume query':'Pause query';
  pauseButton.setAttribute('aria-pressed',String(Boolean(job.paused)));
  $('pause-query-note').classList.toggle('hidden',!queryJob||!job.paused);
  $('update-progress').classList.remove('hidden');
  const checking=job.mode==='check';
  const staged=checking&&job.stages?.length;
  $('update-detail').classList.toggle('hidden',!staged);
  if(staged)$('update-detail').textContent=`${job.name?job.name+' · ':''}${job.status==='completed'?'All selected stages completed':job.total?job.current+' of '+job.total+' items in this stage':job.stage===1?'Preparing this stage':'No items require checking in this stage'}`;
  $('update-task').textContent=`${queryJob&&job.paused?'Paused · ':''}${job.task}${job.name?' · '+job.name:''}${job.total?' · '+job.current+' of '+job.total+(checking?' items':' games'):''}`;
  $('update-bar').max=Math.max(1,job.total);
  if(job.total)$('update-bar').value=job.current;else $('update-bar').removeAttribute('value');
  if(staged) {
    $('update-task').textContent=`${job.paused?'Paused · ':''}${job.task} · Stage ${job.stage} of ${job.stages.length}`;
    $('update-bar').max=job.stages.length;
    $('update-bar').value=job.status==='completed'?job.stages.length:Math.max(0,job.stage-1);
    $('update-bar').setAttribute('aria-label','Check stages completed');
  } else $('update-bar').setAttribute('aria-label','Games processed');
  const success=(job.created||0)+(job.updated||0), skipped=job.skipped||0;
  $('update-success').textContent=checking?`${job.current} checked`:`${success} updated${skipped?' · '+skipped+' skipped':''}`;
  $('update-remaining').textContent=job.total?`${Math.max(0,job.total-job.current)} remaining`:'';
  $('update-failed').textContent=checking?'':`${(job.failures||[]).length} failed`;
}
$('pause-query').onclick=async()=>{
  if(!queryJob||pausePending)return;
  const requested=queryJob;
  pausePending=true;$('pause-query').disabled=true;
  try {
    const data=await post('/api/updates/pause',{job_id:requested.id,paused:!requested.paused});
    showUpdateProgress(data.job);
  }catch(error){message('updates-message',error.message,true)}
  finally{pausePending=false;$('pause-query').disabled=!queryJob;}
};
async function watchUpdates(initial=null) {
  polling=true;controls();
  try {
    let state=initial;
    while(true) {
      state=state||await api('/api/updates/status');
      const job=state.job;
      if(!job)return;
      showUpdateProgress(job);
      if(job.status!=='running') {
        $('retry-updates').classList.toggle('hidden',!state.retry_available);
        if(job.mode==='check'&&state.preview)showUpdatePreview(state.preview);
        if(job.mode==='apply') {
          const rows=job.rows||[];
          $('update-groups').replaceChildren();
          rows.filter(row=>row.kind==='failed').forEach(row=>$('update-groups').append(resultRow(row)));
          message('updates-message',job.error||`Finished: ${job.created||0} added, ${job.updated||0} updated, ${job.skipped||0} skipped, ${(job.failures||[]).length} failed.${job.schema_updated?' '+job.schema_updated+' database properties prepared.':''}`,job.status==='failed');
        } else if(job.error)message('updates-message',job.error,true);
        return;
      }
      await new Promise(resolve=>setTimeout(resolve,700));state=null;
    }
  } finally {polling=false;controls();}
}
$('check-updates').onclick=async()=>{
  const categories=selectedCategories();if(!categories.length)return;
  working=true;controls();clearConfirmations();$('update-groups').replaceChildren();updateOverview(null);
  $('check-updates').textContent='Checking…';
  $('update-progress').classList.add('hidden');
  message('updates-message','Checking selected types. First checks may take several minutes.');
  try {
    const useSteam=categories.some(key=>['games','activity','achievements'].includes(key))||(categories.includes('artwork')&&settings.steam_ready);
    await post(useSteam?'/api/settings/connect':'/api/settings/connect?steam=false');
    const data=await post('/api/updates/check?background=true',{categories,scan_mode:checkScanMode});
    if(data.job_id)await watchUpdates();else showUpdatePreview(data);
  }catch(error){message('updates-message',error.message,true)}finally{working=false;$('check-updates').textContent='Check updates';controls();}
};
async function startUpdates(retry=false) {
  working=true;clearConfirmations();controls();
  message('updates-message',retry?'Retrying failed items…':'Applying reviewed updates…');
  try {
    await post('/api/updates/apply?background=true'+(retry?'&retry=true':''));
    await watchUpdates();
  }catch(error){message('updates-message',error.message+' Refresh this page to reconnect to any running sync.',true)}
  finally{working=false;controls();}
}
$('apply-updates').onclick=()=>startUpdates();
$('retry-updates').onclick=()=>startUpdates(true);
for(const anchor of document.querySelectorAll('.tooltip-anchor')) {
  anchor.addEventListener('pointerleave',()=>anchor.classList.remove('tooltip-dismissed'));
  anchor.addEventListener('focusout',()=>anchor.classList.remove('tooltip-dismissed'));
}
document.addEventListener('keydown',event=>{if(event.key==='Escape')for(const anchor of document.querySelectorAll('.tooltip-anchor'))anchor.classList.add('tooltip-dismissed');});

$('family-file').onchange=()=>{clearConfirmations();$('family-rows').replaceChildren();message('family-message');controls();};
$('family-export-helper').onclick=event=>{event.preventDefault();message('family-message','Drag this link to your bookmarks bar first. Then open Steam Store and click that saved bookmark.');};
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
  working=true;controls();clearConfirmations();message('family-message','Checking the account and comparing your import with Notion. No changes are being written.');
  $('family-rows').replaceChildren();
  try{
    await post('/api/settings/connect');
    const response=await fetch('/api/family/preview',{method:'POST',headers:{'X-Session-Token':token,'Content-Type':'application/octet-stream'},body:file});
    const data=await response.json();
    if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Could not read this export.');
    renderFamily(data.rows);
    const c=data.counts;
    message('family-message',`Account matched. ${c.create} new, ${c.update} updates, ${c.unchanged} unchanged, ${c.blocked} need attention. ${data.skipped_unplayed} unplayed games excluded.`);
    $('family-apply').classList.toggle('hidden',!(c.create+c.update));
  }catch(error){message('family-message',error.message,true)}finally{working=false;controls();}
};
$('family-apply').onclick=async()=>{
  working=true;controls();message('family-message','Importing family games. Keep this page open…');
  try{const data=await post('/api/family/apply');renderFamily(data.rows);message('family-message',`${data.rows.filter(row=>row.kind==='created').length} added; ${data.rows.filter(row=>row.kind==='updated').length} updated; ${data.rows.filter(row=>row.kind==='unchanged').length} kept unchanged; ${data.rows.filter(row=>row.kind==='failed').length} failed.`);}
  catch(error){message('family-message',error.message,true)}finally{working=false;$('family-apply').classList.add('hidden');controls();}
};
