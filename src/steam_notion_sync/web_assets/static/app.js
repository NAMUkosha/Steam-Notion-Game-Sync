'use strict';
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="session-token"]').content;
const dialog = $('setup-dialog');
let settings = {}, step = 0, working = false, polling = false, steamVerified = false;
const steps = ['setup-key', 'setup-profile', 'setup-notion'];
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
    if (['open-setup','close-setup','skip-setup'].includes(el.id)) continue;
    el.disabled = working || polling;
  }
  $('preview-button').disabled ||= !settings.configured;
  $('artwork-check').disabled ||= !settings.notion_ready;
  $('tags-check').disabled ||= !settings.notion_ready;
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
for (const radio of document.querySelectorAll('input[name="mode"]')) radio.onchange = destination;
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
      $('sync-button').classList.add('hidden'); $('manual-apply').classList.add('hidden');
      closeSetup(); message('app-message','Setup saved on this computer.');
    }
  } catch (error) { message('setup-message',error.message,true); }
  finally { working = false; renderStep(dialog.open); }
};
for (const id of ['steam-key','steam-url']) $(id).addEventListener('input',()=>{steamVerified=false;});
function selectTab(tab) {
  for (const name of ['library','manual']) {
    $(`${name}-view`).classList.toggle('hidden',name !== tab);
    $(`tab-${name}`).setAttribute('aria-pressed',String(name === tab));
  }
}
$('tab-library').onclick = () => selectTab('library'); $('tab-manual').onclick = () => selectTab('manual');
function summary(data) {
  const labels = {create:'New games',update:'Updates',unchanged:'Unchanged'};
  $('preview-result').replaceChildren();
  for (const key of Object.keys(labels)) {
    const metric = document.createElement('div'); metric.className='metric';
    const count=document.createElement('strong'); count.textContent=data[key];
    const label=document.createElement('span'); label.textContent=labels[key]; metric.append(count,label); $('preview-result').append(metric);
  }
}
$('preview-button').onclick = async () => {
  clearConfirmations();working=true;controls();message('library-message','Reading Steam and Notion…');
  $('sync-button').classList.add('hidden'); $('progress').classList.add('hidden');$('change-list').replaceChildren();$('artwork-apply').classList.add('hidden');
  $('preview-button').textContent='Checking…';
  try {
    await post('/api/settings/connect');
    const data=await post('/api/preview');summary(data);renderChanges(data.items || []);
    if (data.create || data.update) { $('sync-button').classList.remove('hidden'); message('library-message','Preview ready. Nothing has been changed.'); }
    else message('library-message','Your library is up to date.');
  } catch(error) { message('library-message',error.message,true); }
  finally { working=false;controls();$('preview-button').textContent='Preview changes'; }
};
$('sync-button').onclick = async () => {
  working=true;controls();
  try {
    const data=await post('/api/sync'); polling=true;
    $('sync-button').classList.add('hidden');$('progress').classList.remove('hidden');
    $('failure-list').replaceChildren();message('library-message');poll(data.job_id);
  } catch(error) { message('library-message',error.message,true); }
  finally { working=false;controls(); }
};
async function poll(id) {
  try {
    const job=await api(`/api/jobs/${id}`);
    $('sync-progress').value=job.total?Math.round(job.current/job.total*100):100;
    $('progress-text').textContent=`Syncing ${job.current} of ${job.total}…`;
    if(job.status==='running') { setTimeout(()=>poll(id),800);return; }
    polling=false;controls();
    if(job.status==='failed') throw new Error(job.error);
    $('progress-text').textContent=`Finished: ${job.created} added, ${job.updated} updated, ${job.unchanged} unchanged, ${job.failures.length} failed.`;
    for(const failure of job.failures) {const li=document.createElement('li');li.textContent=`${failure.name}: ${failure.error}`;$('failure-list').append(li);}
  } catch(error) { polling=false;controls();message('library-message',error.message,true);$('progress-text').textContent='Progress unavailable. Preview again before retrying.'; }
}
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
readSettings().then(()=>{working=false;controls();if(!settings.configured)openSetup();}).catch(error=>{working=false;controls();message('app-message',error.message,true);openSetup();});

function changeValue(value, field) {
  if (value === null || value === undefined || value === '') return 'Not set';
  if (field === 'playtime') return `${value} h`;
  if (field === 'last_played') {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString('en-US', {year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short'});
  }
  return String(value);
}
function renderChanges(items) {
  $('change-list').replaceChildren();
  for (const kind of ['create','update']) {
    const rows=items.filter(item=>item.kind===kind);
    if (!rows.length) continue;
    const group=document.createElement('details');group.open=true;group.className='change-group';
    const heading=document.createElement('summary');heading.textContent=`${kind==='create'?'New games':'Updates'} (${rows.length})`;
    const list=document.createElement('div');list.className='change-rows';
    for (const item of rows) {
      const row=document.createElement('article');row.className='change-row';
      const link=document.createElement('a');link.textContent=item.name;link.href=item.store_url;link.target='_blank';link.rel='noopener noreferrer';
      const id=document.createElement('span');id.className='hint';id.textContent=`AppID ${item.app_id}`;
      const title=document.createElement('div');title.className='change-title';title.append(link,id);row.append(title);
      if (kind==='update') {
        const changes=document.createElement('dl');changes.className='field-changes';
        for (const change of item.changes) {
          const dt=document.createElement('dt');dt.textContent=change.label;
          const dd=document.createElement('dd');
          const before=document.createElement('span');before.className='before';before.textContent=changeValue(change.before,change.field);
          const arrow=document.createElement('span');arrow.textContent=' → ';
          const after=document.createElement('span');after.textContent=changeValue(change.after,change.field);
          dd.append(before,arrow,after);changes.append(dt,dd);
        }
        row.append(changes);
      }
      list.append(row);
    }
    group.append(heading,list);$('change-list').append(group);
  }
}

function renderArtwork(rows) {
  $('artwork-rows').replaceChildren();
  for(const row of rows) {
    const article=document.createElement('article');article.className='change-row';
    const name=document.createElement('strong');name.textContent=row.name;
    const detail=document.createElement('p');detail.className='hint';
    const fields=(row.fields||[]).map(field=>({cover:'page cover',artwork:'artwork property',icon:'square game icon'}[field]||field)).join(' and ');
    detail.textContent=row.kind==='repair'?`Replace ${fields}. ${row.message||''}`:row.kind==='repaired'?`Repaired. ${row.message||''}`:row.message;
    article.append(name,detail);$('artwork-rows').append(article);
  }
}
$('artwork-check').onclick=async()=>{
  clearConfirmations();working=true;controls();$('artwork-panel').classList.remove('hidden');$('artwork-apply').classList.add('hidden');$('sync-button').classList.add('hidden');
  message('artwork-message','Checking image links. This may take a few minutes; no changes are being written.');
  try {
    await post(settings.configured?'/api/settings/connect':'/api/settings/connect?steam=false');
    const data=await post('/api/artwork/preview');renderArtwork(data.rows);
    const count=data.rows.filter(row=>row.kind==='repair').length;
    message('artwork-message',count?`${count} artwork repairs ready for review. Ratings, reviews, names and AppIDs stay unchanged.`:data.rows.length?'No verified repairs available. Review the items below.':'No missing or broken artwork found.');
    $('artwork-apply').classList.toggle('hidden',!count);
  }catch(error){message('artwork-message',error.message,true)}finally{working=false;controls()}
};
$('artwork-apply').onclick=async()=>{
  working=true;controls();message('artwork-message','Repairing artwork. Keep this page open…');
  try {const data=await post('/api/artwork/apply');renderArtwork(data.rows);message('artwork-message',`${data.rows.filter(row=>row.kind==='repaired').length} repaired; ${data.rows.filter(row=>row.kind==='failed').length} failed. Refresh Notion to check the images.`);}
  catch(error){message('artwork-message',error.message,true)}finally{working=false;$('artwork-apply').classList.add('hidden');controls()}
};

function renderTags(rows) {
  $('tags-rows').replaceChildren();
  const labels={fill:'Add',filled:'Added',skipped:'Skipped',unavailable:'Unavailable',failed:'Failed'};
  for(const row of rows) {
    const article=document.createElement('article');article.className='change-row';
    const title=document.createElement('strong');title.textContent=row.name;
    const detail=document.createElement('p');detail.className='hint';
    detail.textContent=[labels[row.kind],(row.tags||[]).join(', '),row.message].filter(Boolean).join(' · ');
    article.append(title,detail);$('tags-rows').append(article);
  }
}
function clearConfirmations(){for(const id of ['sync-button','artwork-apply','tags-apply','manual-apply'])$(id).classList.add('hidden');}
$('tags-check').onclick=async()=>{
  working=true;controls();clearConfirmations();$('tags-panel').classList.remove('hidden');
  message('tags-message','Checking missing tags. This may take a few minutes; no changes are being written.');
  try {
    await post(settings.configured?'/api/settings/connect':'/api/settings/connect?steam=false');
    const data=await post('/api/tags/preview');renderTags(data.rows);
    const count=data.rows.filter(row=>row.kind==='fill').length;
    message('tags-message',count?`${count} games have tags ready to add. Existing tags stay unchanged.`:data.rows.length?'No tags could be retrieved. Review the items below.':'No missing tags found.');
    $('tags-apply').classList.toggle('hidden',!count);
  }catch(error){message('tags-message',error.message,true)}finally{working=false;controls()}
};
$('tags-apply').onclick=async()=>{
  working=true;controls();message('tags-message','Adding missing tags. Keep this page open…');
  try {const data=await post('/api/tags/apply');renderTags(data.rows);message('tags-message',`${data.rows.filter(row=>row.kind==='filled').length} filled; ${data.rows.filter(row=>row.kind==='skipped').length} kept unchanged; ${data.rows.filter(row=>row.kind==='failed').length} failed.`);}
  catch(error){message('tags-message',error.message,true)}finally{working=false;$('tags-apply').classList.add('hidden');controls()}
};
